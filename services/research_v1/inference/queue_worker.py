import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

LOGGER = logging.getLogger(__name__)

LEASE_SECONDS = 900
INFERENCE_TIMEOUT = 600
MAX_ATTEMPTS = 3


def utc_now():
    return datetime.now(UTC).isoformat()


def parse_message(body):
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("Message must be an object")
    if data.get("schema_version") != 1:
        raise ValueError("Unsupported message schema")
    job_id = data.get("job_id")
    if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise ValueError("Invalid job_id")
    return job_id


def validate_input(item):
    job_id = item["job_id"]
    key = item.get("input_key", "")
    if key not in {
        f"inputs/jobs/{job_id}/image.png",
        f"inputs/jobs/{job_id}/image.jpg",
    }:
        raise ValueError("Invalid input key")

    version = item.get("input_version_id")
    if not isinstance(version, str) or not version or version == "null":
        raise ValueError("Missing pinned input version")

    sha = item.get("sha256", "")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("Invalid input SHA-256")


def conditional_failure(error):
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"


def run_inference(item, execution_id, deployment):
    validate_input(item)

    env = {
        **os.environ,
        "JOB_ID": execution_id,
        "INPUT_KEY": item["input_key"],
        "INPUT_VERSION_ID": item["input_version_id"],
        "INPUT_SHA256": item["sha256"],
    }

    # Use a file so model progress output cannot fill a subprocess pipe.
    with tempfile.TemporaryFile(mode="w+b") as output:
        process = subprocess.Popen(
            [sys.executable, "/app/aws_job.py"],
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            process.wait(timeout=INFERENCE_TIMEOUT)
        except BaseException:
            # Kill the whole process group, including predict.py.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise

        output.seek(0, os.SEEK_END)
        length = output.tell()
        output.seek(max(0, length - 16000))
        tail = output.read().decode("utf-8", errors="replace")

    if process.returncode != 0:
        LOGGER.error("Inference process output:\n%s", tail)
        raise RuntimeError(f"Inference subprocess exited with {process.returncode}")

    lines = tail.strip().splitlines()
    if not lines:
        raise RuntimeError("Missing inference completion record")
    result = json.loads(lines[-1])

    result_key = f"predictions/{execution_id}/completed.json"
    expected = f"s3://{deployment['model_bucket']}/{result_key}"

    if result.get("status") != "SUCCEEDED" or result.get("result") != expected:
        raise RuntimeError("Unexpected inference completion record")

    version = result.get("result_version_id")
    sha256 = result.get("result_sha256")

    if (
        not isinstance(version, str)
        or version in ("", "null")
        or not isinstance(sha256, str)
        or not re.fullmatch(r"[0-9a-f]{64}", sha256)
    ):
        raise RuntimeError("Missing or invalid pinned completion reference")

    return result_key, version, sha256


class Worker:
    def __init__(self, table, sqs, queue_url, deployment, runner=run_inference):
        self.table = table
        self.sqs = sqs
        self.queue_url = queue_url
        self.deployment = deployment
        self.runner = runner

    def acknowledge(self, receipt):
        self.sqs.delete_message(
            QueueUrl=self.queue_url,
            ReceiptHandle=receipt,
        )

    def claim(self, job_id, token):
        now = int(time.time())
        eligible = (
            "attribute_exists(job_id) AND "
            "attribute_exists(input_version_id) AND "
            "(#s IN (:uploaded, :queued, :retry) OR "
            "(#s = :running AND lease_until < :now))"
        )

        names = {"#s": "status"}
        values = {
            ":uploaded": "UPLOADED",
            ":queued": "QUEUED",
            ":retry": "RETRY_PENDING",
            ":running": "RUNNING",
            ":now": now,
        }

        try:
            response = self.table.update_item(
                Key={"job_id": job_id},
                UpdateExpression=(
                    "SET #s = :running, lease_token = :token, "
                    "lease_until = :until, updated_at = :updated, "
                    "attempt_count = if_not_exists(attempt_count, :zero) + :one"
                ),
                ConditionExpression=(
                    eligible + " AND (attribute_not_exists(attempt_count) "
                    "OR attempt_count < :maximum)"
                ),
                ExpressionAttributeNames=names,
                ExpressionAttributeValues={
                    **values,
                    ":token": token,
                    ":until": now + LEASE_SECONDS,
                    ":updated": utc_now(),
                    ":zero": 0,
                    ":one": 1,
                    ":maximum": MAX_ATTEMPTS,
                },
                ReturnValues="ALL_NEW",
            )
            return response["Attributes"]
        except ClientError as error:
            if not conditional_failure(error):
                raise

        # Finalize a job whose last allowed attempt crashed and lease expired.
        try:
            self.table.update_item(
                Key={"job_id": job_id},
                UpdateExpression=(
                    "SET #s = :failed, updated_at = :updated, "
                    "last_error = :error REMOVE lease_token, lease_until"
                ),
                ConditionExpression=(eligible + " AND attempt_count >= :maximum"),
                ExpressionAttributeNames=names,
                ExpressionAttributeValues={
                    **values,
                    ":failed": "FAILED",
                    ":updated": utc_now(),
                    ":error": "Attempt budget exhausted",
                    ":maximum": MAX_ATTEMPTS,
                },
            )
        except ClientError as error:
            if not conditional_failure(error):
                raise
        return None

    def finish(self, item, token, completion):
        result_key, version, sha256 = completion

        expected_key = f"predictions/{item['job_id']}-{token}/completed.json"

        if (
            result_key != expected_key
            or not isinstance(version, str)
            or version in ("", "null")
            or not isinstance(sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", sha256)
        ):
            raise RuntimeError("Invalid completion reference")

        self.table.update_item(
            Key={"job_id": item["job_id"]},
            UpdateExpression=(
                "SET #s = :done, result_bucket = :bucket, "
                "result_key = :key, model_version = :model, "
                "result_version_id = :version, "
                "result_sha256 = :sha256, "
                "updated_at = :updated "
                "REMOVE lease_token, lease_until, last_error"
            ),
            ConditionExpression=(
                "#s = :running AND lease_token = :token AND lease_until > :now"
            ),
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":done": "SUCCEEDED",
                ":running": "RUNNING",
                ":token": token,
                ":now": int(time.time()),
                ":bucket": self.deployment["model_bucket"],
                ":key": result_key,
                ":version": version,
                ":sha256": sha256,
                ":model": self.deployment["model_version"],
                ":updated": utc_now(),
            },
        )

    def record_failure(self, item, token, error):
        status = (
            "FAILED" if int(item["attempt_count"]) >= MAX_ATTEMPTS else "RETRY_PENDING"
        )
        try:
            self.table.update_item(
                Key={"job_id": item["job_id"]},
                UpdateExpression=(
                    "SET #s = :next, last_error = :error, "
                    "updated_at = :updated "
                    "REMOVE lease_token, lease_until"
                ),
                ConditionExpression=(
                    "#s = :running AND lease_token = :token AND lease_until > :now"
                ),
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={
                    ":next": status,
                    ":running": "RUNNING",
                    ":token": token,
                    ":now": int(time.time()),
                    ":error": type(error).__name__,
                    ":updated": utc_now(),
                },
            )
        except ClientError as update_error:
            if not conditional_failure(update_error):
                raise

    def handle(self, message):
        job_id = parse_message(message["Body"])
        receipt = message["ReceiptHandle"]

        # Reserve enough time before claiming the job.
        self.sqs.change_message_visibility(
            QueueUrl=self.queue_url,
            ReceiptHandle=receipt,
            VisibilityTimeout=LEASE_SECONDS,
        )

        token = uuid.uuid4().hex
        item = self.claim(job_id, token)

        if item is None:
            current = self.table.get_item(
                Key={"job_id": job_id},
                ConsistentRead=True,
            ).get("Item", {})

            if current.get("status") == "SUCCEEDED":
                self.acknowledge(receipt)
                return

            # Never delete an active, missing or failed job's message.
            # Failed messages can subsequently reach the DLQ.
            if current.get("status") != "RUNNING":
                self.sqs.change_message_visibility(
                    QueueUrl=self.queue_url,
                    ReceiptHandle=receipt,
                    VisibilityTimeout=60,
                )
            return

        # Unique S3 prefix for each attempt avoids overwriting partial results.
        execution_id = f"{job_id}-{token}"
        try:
            completion = self.runner(item, execution_id, self.deployment)
            self.finish(item, token, completion)
        except Exception as error:
            LOGGER.exception("Job attempt failed: job_id=%s", job_id)
            self.record_failure(item, token, error)
            self.sqs.change_message_visibility(
                QueueUrl=self.queue_url,
                ReceiptHandle=receipt,
                VisibilityTimeout=60,
            )
            return

        # If deletion fails, redelivery sees SUCCEEDED and only acknowledges.
        self.acknowledge(receipt)
        LOGGER.info("Job succeeded: job_id=%s", job_id)


def main():
    from aws_job import load_deployment

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    deployment = load_deployment(Path("/app/deployment.json"), os.environ)
    region = deployment["region"]
    queue_url = os.environ["QUEUE_URL"]
    table_name = os.environ["JOBS_TABLE"]

    config = Config(
        retries={"mode": "standard", "max_attempts": 3},
        connect_timeout=5,
        read_timeout=30,
    )
    sqs = boto3.client("sqs", region_name=region, config=config)
    table = boto3.resource("dynamodb", region_name=region, config=config).Table(
        table_name
    )

    worker = Worker(table, sqs, queue_url, deployment)

    max_messages = int(os.environ.get("MAX_MESSAGES", "1"))
    if not 1 <= max_messages <= 100:
        raise ValueError("MAX_MESSAGES must be between 1 and 100")

    handled = 0
    empty_polls = 0

    while handled < max_messages and empty_polls < 3:
        response = sqs.receive_message(
            QueueUrl=queue_url,
            MaxNumberOfMessages=1,
            WaitTimeSeconds=20,
            VisibilityTimeout=LEASE_SECONDS,
        )
        messages = response.get("Messages", [])
        if not messages:
            empty_polls += 1
            continue

        empty_polls = 0
        for message in messages:
            try:
                worker.handle(message)
            except Exception:
                LOGGER.exception("Message processing failed; not acknowledged")
            handled += 1

    LOGGER.info("Batch finished: messages_received=%s", handled)


if __name__ == "__main__":
    main()
