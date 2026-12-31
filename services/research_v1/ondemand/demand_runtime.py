"""Separate Lambda entrypoints. Observer can discover and stop but never submit."""

import json
import os
import re
import time

import boto3
from botocore.config import Config
from emergency import HEARTBEAT, KEY, observe, target, token_for

PREFIX = "marstriage-ai-e1-dev"


def read(table, key=KEY):
    return table.get_item(Key=key, ConsistentRead=True).get("Item", {})


def finish(table, ecs, job, cluster, revision, arn):
    token = token_for(job)
    desc = ecs.describe_tasks(cluster=cluster, tasks=[arn])
    if desc.get("failures") or len(desc.get("tasks", [])) != 1:
        return False
    task = desc["tasks"][0]
    if task.get("lastStatus") != "STOPPED" or not target(
        task, arn, cluster, revision, token
    ):
        return False
    table.update_item(
        Key=KEY,
        ConditionExpression="#m=:m AND job_id=:j AND phase=:spent AND launch_token=:t",
        UpdateExpression="SET phase=:done",
        ExpressionAttributeNames={"#m": "mode"},
        ExpressionAttributeValues={
            ":m": "e173",
            ":j": job,
            ":spent": "SPENT",
            ":t": token,
            ":done": "FINISHED",
        },
    )
    return True


def dispatch(d, job, owner, context, wall=time.time, wait=time.sleep):
    from controlled import execute

    while context.get_remaining_time_in_millis() >= 750000:
        row = read(d.control)
        if (
            row.get("mode") != "e173"
            or row.get("job_id") != job
            or row.get("phase") != "ARMED"
            or row.get("owner_digest") != owner
            or wall() >= row["valid_until"]
        ):
            return "REJECTED"
        beat = read(d.control, HEARTBEAT)
        if beat.get("job_id") == job and beat.get("valid_until") == row["valid_until"]:
            break
        wait(2)
    else:
        return "EXPIRED"
    result = execute(d, job, owner, context, wall=wall, wait=wait)
    if result["state"] == "STOPPED" and finish(
        d.control,
        d.ecs,
        job,
        d.config["cluster"],
        d.config["task_definition"],
        result["task"],
    ):
        return "FINISHED"
    return "UNCONFIRMED_HOLD"


def resources():
    account = os.environ["EXPECTED_ACCOUNT_ID"]
    if (
        not re.fullmatch("[0-9]{12}", account)
        or os.environ["AWS_REGION"] != "ap-southeast-2"
    ):
        raise ValueError("Invalid deployment")
    sdk = Config(connect_timeout=2, read_timeout=4, retries={"total_max_attempts": 1})
    db = boto3.resource("dynamodb", config=sdk)
    return (
        account,
        sdk,
        db,
        db.Table(PREFIX + "-dispatch-control"),
        boto3.client("ecs", config=sdk),
    )


def worker(event, context):
    if os.getenv("ON_DEMAND") != "true" or not re.fullmatch(
        "e173[a-f0-9]{28}", event.get("job_id", "")
    ):
        return "HOLD"
    from dispatcher_e1 import Dispatcher, validate_config

    account, sdk, db, table, ecs = resources()
    cfg = validate_config(
        json.loads(os.environ["DISPATCH_CONFIG"]), account, os.environ["AWS_REGION"]
    )
    d = Dispatcher(
        db.Table(cfg["jobs_table"]), table, boto3.client("sqs", config=sdk), ecs, cfg
    )
    return dispatch(d, event["job_id"], os.environ["OWNER_DIGEST"], context)


def watch(event, context):
    if os.getenv("WATCH_ENABLED") != "true" or event != {"watch": "e173"}:
        return "HOLD"
    account, _, _, table, ecs = resources()
    row = read(table)
    if row.get("mode") != "e173" or row.get("phase") not in ("ARMED", "SPENT"):
        return "IDLE"
    job = row["job_id"]
    base = f"arn:aws:ecs:ap-southeast-2:{account}"
    state = observe(
        table,
        ecs,
        job,
        f"{base}:cluster/{PREFIX}",
        f"{base}:task-definition/{PREFIX}-queue-worker:1",
        context,
    )
    if state.endswith("_HOLD"):
        raise RuntimeError(state)
    return state
