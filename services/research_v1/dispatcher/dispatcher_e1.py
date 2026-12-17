import json
import logging
import os
import re
import time
import uuid
from datetime import UTC, datetime

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.config import Config
from botocore.exceptions import ClientError

LOG = logging.getLogger(__name__)
LOG.setLevel(logging.INFO)


def conditional_failure(error):
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"


def timestamp():
    return datetime.now(UTC).isoformat()


PREFIX = "marstriage-ai-e1-dev"
WORKER_FAMILY = f"{PREFIX}-queue-worker"


def validate_config(config, account, region):
    if not isinstance(config, dict):
        raise ValueError("Invalid dispatcher configuration")

    if region != "ap-southeast-2":
        raise ValueError("Unexpected deployment region")

    if not re.fullmatch(r"[0-9]{12}", account):
        raise ValueError("Invalid AWS account")

    expected = {
        "jobs_table": f"{PREFIX}-jobs",
        "control_table": f"{PREFIX}-dispatch-control",
        "queue_url": (
            f"https://sqs.{region}.amazonaws.com/{account}/{PREFIX}-inference-jobs"
        ),
        "cluster": (f"arn:aws:ecs:{region}:{account}:cluster/{PREFIX}"),
    }

    for key, value in expected.items():
        if config.get(key) != value:
            raise ValueError(f"Unexpected E1 configuration: {key}")

    task_prefix = f"arn:aws:ecs:{region}:{account}:task-definition/{WORKER_FAMILY}:"

    if not re.fullmatch(
        re.escape(task_prefix) + r"[1-9][0-9]*",
        str(config.get("task_definition", "")),
    ):
        raise ValueError("Invalid E1 task definition")

    for key, prefix in [
        ("subnet", "subnet-"),
        ("security_group", "sg-"),
    ]:
        if not re.fullmatch(
            re.escape(prefix) + r"(?:[0-9a-f]{8}|[0-9a-f]{17})",
            str(config.get(key, "")),
        ):
            raise ValueError(f"Invalid network configuration: {key}")

    if config.get("assign_public_ip") not in ("ENABLED", "DISABLED"):
        raise ValueError("Explicit networking mode required")

    return config


def validate_task_arn(task, config):
    prefix = config["cluster"].replace(":cluster/", ":task/") + "/"

    if not isinstance(task, str) or not re.fullmatch(
        re.escape(prefix) + r"[0-9a-f]{32}", task
    ):
        raise ValueError("Task is outside the E1 cluster")

    return task


class Dispatcher:
    def __init__(self, jobs, control, sqs, ecs, config):
        self.jobs = jobs
        self.control = control
        self.sqs = sqs
        self.ecs = ecs
        self.config = config
        self.owner = uuid.uuid4().hex

    def state(self):
        return self.control.get_item(
            Key={"name": "dispatcher"},
            ConsistentRead=True,
        ).get("Item", {})

    def lock(self):
        now = int(time.time())
        try:
            self.control.update_item(
                Key={"name": "dispatcher"},
                UpdateExpression="SET lock_owner=:o, lock_until=:u",
                ConditionExpression=(
                    "attribute_not_exists(lock_until) OR lock_until < :n"
                ),
                ExpressionAttributeValues={
                    ":o": self.owner,
                    ":u": now + 120,
                    ":n": now,
                },
            )
            return True
        except ClientError as error:
            if conditional_failure(error):
                return False
            raise

    def mutate(self, expression, values=None):
        self.control.update_item(
            Key={"name": "dispatcher"},
            UpdateExpression=expression,
            ConditionExpression="lock_owner=:owner",
            ExpressionAttributeValues={
                ":owner": self.owner,
                **(values or {}),
            },
        )

    def unlock(self):
        try:
            self.mutate("REMOVE lock_owner, lock_until")
        except ClientError as error:
            if not conditional_failure(error):
                raise

    def publish(self, job_id):
        self.sqs.send_message(
            QueueUrl=self.config["queue_url"],
            MessageBody=json.dumps(
                {
                    "schema_version": 1,
                    "job_id": job_id,
                }
            ),
        )
        try:
            self.jobs.update_item(
                Key={"job_id": job_id},
                UpdateExpression=("SET #s=:queued, queued_at=:t, updated_at=:t"),
                ConditionExpression="#s=:uploaded",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={
                    ":queued": "QUEUED",
                    ":uploaded": "UPLOADED",
                    ":t": timestamp(),
                },
            )
        except ClientError as error:
            # Worker may already have claimed or finished this job.
            if not conditional_failure(error):
                raise

    def publish_pending(self, context):
        sent = 0
        cursor = None
        for _ in range(10):
            if context.get_remaining_time_in_millis() < 30000:
                break
            args = {
                "FilterExpression": Attr("status").eq("UPLOADED"),
                "ProjectionExpression": "job_id",
                "Limit": 100,
                "ConsistentRead": True,
            }
            if cursor:
                args["ExclusiveStartKey"] = cursor
            page = self.jobs.scan(**args)
            for item in page["Items"]:
                if context.get_remaining_time_in_millis() < 25000:
                    return sent
                self.publish(item["job_id"])
                sent += 1
            cursor = page.get("LastEvaluatedKey")
            if not cursor:
                return sent
        if cursor:
            LOG.warning(
                "Scan incomplete; dev table should remain small. "
                "Move pending jobs to an index before scaling."
            )
        return sent

    def run_request(self, token):
        return {
            "cluster": self.config["cluster"],
            "taskDefinition": self.config["task_definition"],
            "launchType": "FARGATE",
            "platformVersion": "1.4.0",
            "count": 1,
            "clientToken": token,
            "startedBy": token,
            "networkConfiguration": {
                "awsvpcConfiguration": {
                    "subnets": [self.config["subnet"]],
                    "securityGroups": [self.config["security_group"]],
                    "assignPublicIp": self.config["assign_public_ip"],
                }
            },
        }

    def ensure_worker(self, sent):
        state = self.state()

        if state.get("active_task"):
            validate_task_arn(state["active_task"], self.config)

            response = self.ecs.describe_tasks(
                cluster=self.config["cluster"],
                tasks=[state["active_task"]],
            )
            if response.get("failures") or not response.get("tasks"):
                # Never assume a missing DescribeTasks result means stopped.
                raise RuntimeError(
                    "Cannot determine saved task status; manual review required"
                )
            task = response["tasks"][0]
            if task["lastStatus"] != "STOPPED":
                if int(time.time()) - int(state["launch_at"]) > 1200:
                    self.ecs.stop_task(
                        cluster=self.config["cluster"],
                        task=state["active_task"],
                        reason="Dispatcher task exceeded 20 minutes",
                    )
                return "ACTIVE"

            self.mutate("REMOVE active_task, launch_token, launch_at, launch_request")
            state = self.state()

        if state.get("launch_token"):
            # Stay within the minimum useful idempotency recovery window.
            if int(time.time()) - int(state["launch_at"]) > 1800:
                raise RuntimeError(
                    "Unresolved launch older than 30 minutes; "
                    "manual reconciliation required"
                )
            token = state["launch_token"]

            if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
                raise ValueError("Invalid saved launch token")

            request = json.loads(state["launch_request"])

            if request != self.run_request(token):
                raise ValueError("Saved launch request configuration mismatch")
        else:
            attributes = self.sqs.get_queue_attributes(
                QueueUrl=self.config["queue_url"],
                AttributeNames=["ApproximateNumberOfMessages"],
            )["Attributes"]
            if int(attributes["ApproximateNumberOfMessages"]) == 0 and not sent:
                return "IDLE"

            # Respect manually started workers as well.
            existing = self.ecs.list_tasks(
                cluster=self.config["cluster"],
                family=WORKER_FAMILY,
                desiredStatus="RUNNING",
                maxResults=100,
            )
            if existing.get("taskArns"):
                return "EXTERNAL_WORKER_ACTIVE"

            token = uuid.uuid4().hex
            request = self.run_request(token)
            self.mutate(
                "SET launch_token=:token, launch_at=:t, launch_request=:r",
                {
                    ":token": token,
                    ":t": int(time.time()),
                    ":r": json.dumps(request, sort_keys=True),
                },
            )

        response = self.ecs.run_task(**request)
        tasks = response.get("tasks", [])
        if not tasks:
            if response.get("failures"):
                # ECS explicitly reported no task was started.
                self.mutate("REMOVE launch_token, launch_at, launch_request")
            raise RuntimeError(
                "ECS did not return a task: " + json.dumps(response.get("failures", []))
            )

        arn = validate_task_arn(tasks[0]["taskArn"], self.config)
        self.mutate("SET active_task=:arn", {":arn": arn})
        LOG.info("Worker task registered: %s", arn)
        return "STARTED"

    def tick(self, context):
        if self.state().get("paused", False):
            return {"state": "PAUSED"}
        if not self.lock():
            return {"state": "LOCKED"}
        try:
            if self.state().get("paused", False):
                return {"state": "PAUSED"}
            sent = self.publish_pending(context)
            result = self.ensure_worker(sent)
            return {"state": result, "messages_sent": sent}
        finally:
            self.unlock()


def handler(event, context):
    if os.environ.get("DISPATCH_ENABLED") != "true":
        return {"state": "DISABLED"}

    if not isinstance(event, dict):
        raise ValueError("Invalid dispatcher event")

    config = validate_config(
        json.loads(os.environ["DISPATCH_CONFIG"]),
        os.environ["EXPECTED_ACCOUNT_ID"],
        os.environ["AWS_REGION"],
    )
    sdk_config = Config(
        connect_timeout=3,
        read_timeout=8,
        retries={"mode": "standard", "max_attempts": 2},
    )
    db = boto3.resource("dynamodb", config=sdk_config)
    dispatcher = Dispatcher(
        jobs=db.Table(config["jobs_table"]),
        control=db.Table(config["control_table"]),
        sqs=boto3.client("sqs", config=sdk_config),
        ecs=boto3.client("ecs", config=sdk_config),
        config=config,
    )

    if event.get("dry_run") is True:
        return {
            "state": "DRY_RUN",
            "paused": bool(dispatcher.state().get("paused", False)),
        }

    result = dispatcher.tick(context)
    LOG.info("Dispatcher result: %s", json.dumps(result))
    return result
