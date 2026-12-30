"""Separate read/stop observer. No submit, rearm, queue or dispatch path."""

import hashlib
import os
import re
import time

import boto3
from botocore.config import Config

KEY = {"name": "e1-single"}
HEARTBEAT = {"name": "e1-watch"}
WINDOW = 720
LEAD = 90


def token_for(job):
    return hashlib.sha256(("e141-" + job).encode()).hexdigest()[:32]


def target(task, arn, cluster, revision, token):
    prefix = cluster.replace(":cluster/", ":task/") + "/"
    return (
        isinstance(arn, str)
        and re.fullmatch(re.escape(prefix) + "[a-f0-9]{32}", arn)
        and task.get("taskArn") == arn
        and task.get("clusterArn") == cluster
        and task.get("taskDefinitionArn") == revision
        and task.get("startedBy") == token
        and task.get("launchType") == "FARGATE"
    )


def observe(
    table, ecs, job, cluster, revision, context, wall=time.time, wait=time.sleep
):
    row = table.get_item(Key=KEY, ConsistentRead=True).get("Item", {})
    if not row or row.get("job_id") != job:
        return "HOLD"
    now = int(wall())
    if row.get("phase") == "ARMED":
        if not now < row.get("valid_until", 0) <= now + WINDOW:
            return "HOLD"
        # Probe discovery before permitting consumption of this particular approval.
        found = ecs.list_tasks(cluster=cluster, startedBy=token_for(job))
        if found.get("taskArns") != [] or found.get("nextToken"):
            return "CONFLICT_HOLD"
        table.update_item(
            Key=HEARTBEAT,
            UpdateExpression="SET watch_at=:n, watch_revision=:r, job_id=:j, valid_until=:v",
            ExpressionAttributeValues={
                ":j": job,
                ":v": row["valid_until"],
                ":n": now,
                ":r": revision,
            },
        )
        return "WATCHING"
    token = token_for(job)
    if (
        row.get("phase") != "SPENT"
        or row.get("launch_token") != token
        or row.get("watch_revision") != revision
    ):
        return "INVALID_HOLD"
    end = int(row["stop_by"])
    if end - int(row["admitted_at"]) != WINDOW or end > now + WINDOW:
        return "INVALID_HOLD"
    if end - now > LEAD + 75:
        return "WATCHING"
    arn = row.get("active_task")
    requested = False
    while context.get_remaining_time_in_millis() > 16000:
        if not arn:
            found = ecs.list_tasks(cluster=cluster, startedBy=token)
            if found.get("nextToken") or len(found["taskArns"]) > 1:
                return "AMBIGUOUS_HOLD"
            if not found["taskArns"]:
                if wall() < end + 5:
                    wait(3)
                    continue
                return "UNCONFIRMED_HOLD"
            arn = found["taskArns"][0]
        desc = ecs.describe_tasks(cluster=cluster, tasks=[arn])
        if desc.get("failures") or len(desc.get("tasks", [])) != 1:
            return "UNCONFIRMED_HOLD"
        task = desc["tasks"][0]
        if not target(task, arn, cluster, revision, token):
            return "INVALID_HOLD"
        if task.get("lastStatus") == "STOPPED":
            return "STOPPED"
        delay = end - LEAD - wall()
        if delay > 0:
            wait(min(delay, 15))
            continue
        if not requested:
            ecs.stop_task(
                cluster=cluster, task=arn, reason="E1 independent 720s deadline"
            )
            requested = True
        if wall() >= end + 5:
            return "UNCONFIRMED_HOLD"
        wait(2)
    return "UNCONFIRMED_HOLD"


def handler(event, context):
    if os.getenv("WATCH_ENABLED") != "true":
        return {"state": "HOLD"}
    account, job = os.environ["EXPECTED_ACCOUNT_ID"], os.environ["APPROVED_JOB"]
    if not (
        re.fullmatch("[0-9]{12}", account)
        and re.fullmatch("[a-f0-9]{32}", job)
        and os.environ["AWS_REGION"] == "ap-southeast-2"
        and event == {"watch": job}
    ):
        raise ValueError("Unexpected observer invocation")
    prefix = "marstriage-ai-e1-dev"
    base = f"arn:aws:ecs:ap-southeast-2:{account}"
    revision = f"{base}:task-definition/{prefix}-queue-worker:1"
    cfg = Config(connect_timeout=2, read_timeout=4, retries={"total_max_attempts": 1})
    table = boto3.resource("dynamodb", config=cfg).Table(prefix + "-dispatch-control")
    state = observe(
        table,
        boto3.client("ecs", config=cfg),
        job,
        f"{base}:cluster/{prefix}",
        revision,
        context,
    )
    print("E1 observer", state)
    if state.endswith("_HOLD"):
        raise RuntimeError(state)
    return {"state": state}
