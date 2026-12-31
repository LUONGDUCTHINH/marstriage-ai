"""E1.73 authenticated upload admission. No ECS permissions in this process."""

import hashlib
import json
import os
import re
import time
from datetime import UTC, datetime, timedelta, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from entrypoint_guard import GateError, create_guarded_handler, response
from web_identity import get_web_owner

PREFIX = "marstriage-ai-e1-dev"
CONTROL = PREFIX + "-dispatch-control"
VN = timezone(timedelta(hours=7))
LIMIT = 10


def day_key(now):
    return "e173-day-" + datetime.fromtimestamp(now, VN).date().isoformat()


def admission(item, version, digest, now):
    # Low-level DynamoDB client. All three writes commit together or none do.
    job = item["job_id"]
    lock = {
        "name": "e1-single",
        "mode": "e173",
        "phase": "ARMED",
        "job_id": job,
        "owner_digest": digest,
        "input_sha": item["sha256"],
        "input_version": version,
    }
    return [
        {
            "Put": {
                "TableName": CONTROL,
                "Item": {
                    **{k: {"S": v} for k, v in lock.items()},
                    "valid_until": {"N": str(now + 115)},
                },
                "ConditionExpression": "attribute_not_exists(#n) OR (#m=:m AND (#p=:done OR (#p=:armed AND valid_until <= :now)))",
                "ExpressionAttributeNames": {"#n": "name", "#p": "phase", "#m": "mode"},
                "ExpressionAttributeValues": {
                    ":m": {"S": "e173"},
                    ":done": {"S": "FINISHED"},
                    ":armed": {"S": "ARMED"},
                    ":now": {"N": str(now)},
                },
            }
        },
        {
            "Update": {
                "TableName": CONTROL,
                "Key": {"name": {"S": day_key(now)}},
                "UpdateExpression": "ADD #c :one",
                "ConditionExpression": "attribute_not_exists(#c) OR #c < :limit",
                "ExpressionAttributeNames": {"#c": "used"},
                "ExpressionAttributeValues": {
                    ":one": {"N": "1"},
                    ":limit": {"N": str(LIMIT)},
                },
            }
        },
        {
            "Update": {
                "TableName": PREFIX + "-jobs",
                "Key": {"job_id": {"S": job}},
                "UpdateExpression": "SET #s=:up, input_version_id=:v, updated_at=:t",
                "ConditionExpression": "#s=:pending AND #o=:owner AND sha256=:sha AND input_key=:key AND attribute_not_exists(input_version_id)",
                "ExpressionAttributeNames": {"#s": "status", "#o": "owner"},
                "ExpressionAttributeValues": {
                    k: {"S": v}
                    for k, v in {
                        ":up": "UPLOADED",
                        ":pending": "UPLOAD_PENDING",
                        ":v": version,
                        ":owner": item["owner"],
                        ":sha": item["sha256"],
                        ":key": item["input_key"],
                        ":t": datetime.fromtimestamp(now, UTC).isoformat(),
                    }.items()
                },
            }
        },
    ]


def complete(api, db, invoke, job, owner, digest):
    item = api.load_job(job, owner)
    if item["status"] != "UPLOAD_PENDING":
        return response(409, "Already submitted")
    meta = api.S3.head_object(
        Bucket=api.BUCKET, Key=item["input_key"], ChecksumMode="ENABLED"
    )
    version = meta.get("VersionId")
    if (
        not version
        or version == "null"
        or any(
            meta.get(k) != v
            for k, v in {
                "ContentLength": item["size_bytes"],
                "ChecksumSHA256": item["checksum_sha256"],
                "ContentType": item["content_type"],
                "ServerSideEncryption": "AES256",
            }.items()
        )
    ):
        return response(409, "Invalid upload")
    try:
        db.transact_write_items(
            TransactItems=admission(item, version, digest, int(time.time()))
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        reasons = exc.response.get("CancellationReasons", [])
        if len(reasons) == 3 and reasons[1]["Code"] == "ConditionalCheckFailed":
            return response(429, "Daily quota reached")
        return response(409, "Busy or already submitted")
    # No client retry after an ambiguous acceptance. Duplicate events still need the CAS.
    result = invoke.invoke(
        FunctionName=PREFIX + "-dispatcher",
        InvocationType="Event",
        Payload=json.dumps({"job_id": job}).encode(),
    )
    if result["StatusCode"] != 202:
        return response(503, "Dispatch unconfirmed")
    return api.response(
        200, dict(job_id=job, status="UPLOADED", input_version_id=version)
    )


def capacity(table, now):
    # Early refusal before issuing a PUT URL. The transaction remains authoritative.
    def get(name):
        return table.get_item(Key={"name": name}, ConsistentRead=True).get("Item", {})

    if get(day_key(now)).get("used", 0) >= LIMIT:
        return response(429, "Daily quota reached")
    row = get("e1-single")
    if row and not (
        row.get("mode") == "e173"
        and (
            row.get("phase") == "FINISHED"
            or (row.get("phase") == "ARMED" and row["valid_until"] <= now)
        )
    ):
        return response(409, "Busy or already submitted")
    return None


def route(event, context):
    import handler as api

    owner = get_web_owner(event, GateError)
    digest = hashlib.sha256(owner.encode()).hexdigest()
    if digest != os.environ.get("OWNER_DIGEST"):
        return response(403, "Access denied")
    key = event["routeKey"]
    try:
        job = (
            json.loads(event["body"])["request_id"]
            if key == "POST /web/jobs"
            else event["pathParameters"]["job_id"]
        )
        if not re.fullmatch("e173[a-f0-9]{28}", job):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return response(400, "Invalid job")
    if key == "POST /web/jobs":
        rejected = capacity(boto3.resource("dynamodb").Table(CONTROL), int(time.time()))
        if rejected:
            return rejected
    if key == "POST /web/jobs/{job_id}/complete-upload":
        sdk = Config(
            connect_timeout=2, read_timeout=5, retries={"total_max_attempts": 1}
        )
        try:
            return complete(
                api,
                boto3.client("dynamodb", config=sdk),
                boto3.client("lambda", config=sdk),
                job,
                owner,
                digest,
            )
        except api.ApiError as exc:
            return response(exc.status, exc.message)
    return api.handler(event, context)


def handler(event, context):
    if os.getenv("ON_DEMAND") != "true" or os.getenv("AWS_REGION") != "ap-southeast-2":
        return response(503, "HOLD")
    return create_guarded_handler(route, ())(event, context)
