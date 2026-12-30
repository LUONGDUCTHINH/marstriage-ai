"""E1.41 candidate only. No scheduler, implicit approval, retries or latch reset."""

import hashlib
import json
import os
import re
import time

import boto3
from botocore.config import Config
from dispatcher_e1 import Dispatcher, validate_config, validate_task_arn
from emergency import HEARTBEAT, LEAD, WINDOW, target, token_for

KEY = {"name": "e1-single"}
COUNTS = [
    "ApproximateNumberOfMessages",
    "ApproximateNumberOfMessagesNotVisible",
    "ApproximateNumberOfMessagesDelayed",
]


def require(ok):
    if not ok:
        raise ValueError("Single-job admission denied")


def execute(
    d,
    job_id,
    owner_digest,
    context,
    clock=time.monotonic,
    wall=time.time,
    wait=time.sleep,
):
    require(
        re.fullmatch("[a-f0-9]{32}", job_id)
        and re.fullmatch("[a-f0-9]{64}", owner_digest)
    )
    item = d.jobs.get_item(Key={"job_id": job_id}, ConsistentRead=True).get("Item", {})
    owner = item.get("owner", "")
    require(
        item.get("job_id") == job_id
        and item.get("status") == "UPLOADED"
        and owner.startswith("cognito:")
        and hashlib.sha256(owner.encode()).hexdigest() == owner_digest
        and item.get("input_version_id") not in (None, "", "null")
        and item.get("input_key")
        in [f"inputs/jobs/{job_id}/image.{ext}" for ext in ("png", "jpg")]
        and re.fullmatch("[0-9a-f]{64}", item.get("sha256", ""))
    )
    queue = d.config["queue_url"]
    cluster = d.config["cluster"]
    counts = d.sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=COUNTS)[
        "Attributes"
    ]
    require(all(counts.get(k) == "0" for k in COUNTS))
    existing = d.ecs.list_tasks(cluster=cluster, desiredStatus="RUNNING")
    require(existing.get("taskArns") == [] and not existing.get("nextToken"))
    require(context.get_remaining_time_in_millis() >= 750000)
    beat = d.control.get_item(Key=HEARTBEAT, ConsistentRead=True).get("Item", {})
    start = clock()
    now = int(wall())
    require(
        beat.get("job_id") == job_id
        and beat.get("watch_revision") == d.config["task_definition"]
        and now - 75 <= beat.get("watch_at", -1000) <= now
        and now < beat.get("valid_until", 0) <= now + WINDOW
    )
    token = token_for(job_id)
    # Only an independently provisioned, expiring ARMED row can be consumed.
    # No write in this module can re-arm it, including after an ambiguous timeout.
    d.control.update_item(
        Key=KEY,
        ConditionExpression="phase=:armed AND job_id=:j AND owner_digest=:o AND input_sha=:h AND input_version=:v AND valid_until>:now AND valid_until<=:max AND valid_until=:expiry AND attribute_not_exists(launch_token)",
        UpdateExpression="SET phase=:spent, launch_token=:t, stop_by=:end, admitted_at=:now, watch_revision=:revision",
        ExpressionAttributeValues={
            ":armed": "ARMED",
            ":spent": "SPENT",
            ":t": token,
            ":j": job_id,
            ":o": owner_digest,
            ":h": item["sha256"],
            ":v": item["input_version_id"],
            ":now": now,
            ":expiry": beat["valid_until"],
            ":revision": d.config["task_definition"],
            ":max": now + WINDOW,
            ":end": now + WINDOW,
        },
    )

    def remaining():
        return min(
            WINDOW - (clock() - start),
            now + WINDOW - wall(),
            context.get_remaining_time_in_millis() / 1000 - 25,
        )

    require(remaining() > LEAD + 30 and wall() < beat["valid_until"])
    d.sqs.send_message(
        QueueUrl=queue, MessageBody=json.dumps({"schema_version": 1, "job_id": job_id})
    )
    require(remaining() > LEAD + 30 and wall() < beat["valid_until"])
    # Recheck the exact record after sending. Do not launch if it changed.
    current = d.jobs.get_item(Key={"job_id": job_id}, ConsistentRead=True).get("Item")
    require(
        current == item and remaining() > LEAD + 30 and wall() < beat["valid_until"]
    )
    arn = None
    try:
        res = d.ecs.run_task(
            **d.run_request(token), tags=[{"key": "e1-job", "value": job_id}]
        )
        if len(res.get("tasks", [])) == 1 and not res.get("failures"):
            arn = validate_task_arn(res["tasks"][0]["taskArn"], d.config)
    except Exception:
        # The service may have accepted the request. Discover by token, never resubmit.
        pass
    if arn:
        try:
            d.control.update_item(
                Key=KEY,
                ConditionExpression="launch_token=:t AND phase=:s",
                UpdateExpression="SET active_task=:a",
                ExpressionAttributeValues={":t": token, ":s": "SPENT", ":a": arn},
            )
        except Exception:
            # Independent discovery uses startedBy even if storing the ARN failed.
            pass
    stop_requested = False
    while remaining() > 0:
        try:
            if not arn:
                found = d.ecs.list_tasks(cluster=cluster, startedBy=token)
                if found.get("nextToken") or len(found["taskArns"]) > 1:
                    return {"state": "AMBIGUOUS_HOLD", "token": token}
                if found["taskArns"]:
                    candidate = validate_task_arn(found["taskArns"][0], d.config)
                    check = d.ecs.describe_tasks(cluster=cluster, tasks=[candidate])
                    if (
                        check.get("failures")
                        or len(check.get("tasks", [])) != 1
                        or not target(
                            check["tasks"][0],
                            candidate,
                            cluster,
                            d.config["task_definition"],
                            token,
                        )
                    ):
                        return {"state": "AMBIGUOUS_HOLD", "token": token}
                    arn = candidate
            if arn:
                if remaining() <= LEAD and not stop_requested:
                    d.ecs.stop_task(
                        cluster=cluster, task=arn, reason="E1 single-job deadline"
                    )
                    stop_requested = True
                desc = d.ecs.describe_tasks(cluster=cluster, tasks=[arn])
                if not desc.get("failures") and len(desc.get("tasks", [])) == 1:
                    task = desc["tasks"][0]
                    if (
                        task.get("taskArn") == arn
                        and task.get("lastStatus") == "STOPPED"
                    ):
                        return {
                            "state": "STOPPED",
                            "task": arn,
                            "stop_requested": stop_requested,
                        }
        except Exception:
            # A failed observation is never evidence of STOPPED.
            pass
        wait(
            max(0, min(4, remaining(), remaining() - LEAD if remaining() > LEAD else 4))
        )
    # A clock jump or blocked SDK call can consume the final polling interval.
    # Attempt containment even if the deadline was missed. Never infer STOPPED.
    if arn and not stop_requested:
        try:
            d.ecs.stop_task(cluster=cluster, task=arn, reason="E1 deadline unconfirmed")
        except Exception:
            return {
                "state": "UNCONFIRMED_HOLD",
                "task": arn,
                "token": token,
                "stop_error": True,
            }
    return {"state": "UNCONFIRMED_HOLD", "task": arn, "token": token}


def handler(event, context):
    if os.getenv("DISPATCH_ENABLED") != "true":
        return {"state": "HOLD"}
    job_id = os.environ["APPROVED_JOB"]
    require(event == {"job_id": job_id})
    cfg = validate_config(
        json.loads(os.environ["DISPATCH_CONFIG"]),
        os.environ["EXPECTED_ACCOUNT_ID"],
        os.environ["AWS_REGION"],
    )
    sdk = Config(connect_timeout=2, read_timeout=4, retries={"total_max_attempts": 1})
    db = boto3.resource("dynamodb", config=sdk)
    d = Dispatcher(
        db.Table(cfg["jobs_table"]),
        db.Table(cfg["control_table"]),
        boto3.client("sqs", config=sdk),
        boto3.client("ecs", config=sdk),
        cfg,
    )
    return execute(d, job_id, os.environ["OWNER_DIGEST"], context)
