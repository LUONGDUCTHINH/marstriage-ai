import base64
import json
import logging
import os
import re
from datetime import UTC, datetime
from decimal import Decimal

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from web_identity import WEB_ROUTES, get_web_owner

LOGGER = logging.getLogger()
LOGGER.setLevel(logging.INFO)

TABLE = boto3.resource("dynamodb").Table(os.environ["JOBS_TABLE"])
BUCKET = os.environ["ARTIFACTS_BUCKET"]
S3 = boto3.client(
    "s3",
    region_name=os.environ["AWS_REGION"],
    # Use the exact regional virtual host allowed by the Cloud viewer.
    endpoint_url=f"https://s3.{os.environ['AWS_REGION']}.amazonaws.com",
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)

MAX_BYTES = 10 * 1024 * 1024
TYPES = {"image/png": "png", "image/jpeg": "jpg"}


class ApiError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def response(status, body):
    def convert(value):
        if isinstance(value, Decimal):
            return int(value) if value % 1 == 0 else float(value)
        raise TypeError(type(value).__name__)

    return {
        "statusCode": status,
        "headers": {
            "content-type": "application/json",
            "cache-control": "no-store",
        },
        "body": json.dumps(body, default=convert),
    }


def now():
    return datetime.now(UTC).isoformat()


def owner_from_event(event):
    if event.get("routeKey") in WEB_ROUTES:
        return get_web_owner(event, ApiError)

    iam = event.get("requestContext", {}).get("authorizer", {}).get("iam", {})
    account = iam.get("accountId")
    principal = iam.get("userId")

    if not account or not principal:
        raise ApiError(403, "Authenticated IAM identity required")

    # Dev ownership: IAM user or IAM role, not an individual role session.
    return f"{account}:{principal.split(':', 1)[0]}"


def parse_body(event):
    raw = event.get("body") or "{}"
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode("utf-8")
        body = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ApiError(400, "Invalid JSON") from None

    if not isinstance(body, dict):
        raise ApiError(400, "JSON body must be an object")
    return body


def load_job(job_id, owner):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise ApiError(400, "Invalid job ID")

    item = TABLE.get_item(
        Key={"job_id": job_id},
        ConsistentRead=True,
    ).get("Item")

    if not item or item["owner"] != owner:
        raise ApiError(404, "Job not found")
    return item


def create_job(event, owner):
    body = parse_body(event)
    job_id = body.get("request_id", "")
    content_type = body.get("content_type")
    size = body.get("size_bytes")
    sha = body.get("sha256", "")

    if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise ApiError(400, "request_id must be a UUID hex string")
    if content_type not in TYPES:
        raise ApiError(400, "Only PNG and JPEG are supported")
    if type(size) is not int or not 1 <= size <= MAX_BYTES:
        raise ApiError(400, "size_bytes must be between 1 and 10485760")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ApiError(400, "sha256 must contain 64 lowercase hex characters")

    checksum = base64.b64encode(bytes.fromhex(sha)).decode()
    item = {
        "job_id": job_id,
        "owner": owner,
        "status": "UPLOAD_PENDING",
        "created_at": now(),
        "input_key": f"inputs/jobs/{job_id}/image.{TYPES[content_type]}",
        "content_type": content_type,
        "size_bytes": size,
        "sha256": sha,
        "checksum_sha256": checksum,
    }

    try:
        TABLE.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(job_id)",
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        existing = load_job(job_id, owner)
        for field in ("content_type", "size_bytes", "sha256"):
            if existing[field] != item[field]:
                raise ApiError(
                    409, "request_id already used for a different upload"
                ) from error
        item = existing

    if item["status"] != "UPLOAD_PENDING":
        return response(200, {"job_id": job_id, "status": item["status"]})

    url = S3.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": BUCKET,
            "Key": item["input_key"],
            "ContentType": item["content_type"],
            "ContentLength": int(item["size_bytes"]),
            "ChecksumSHA256": item["checksum_sha256"],
            "ServerSideEncryption": "AES256",
            "IfNoneMatch": "*",
        },
        ExpiresIn=600,
        HttpMethod="PUT",
    )

    return response(
        200,
        {
            "job_id": job_id,
            "status": item["status"],
            "upload": {
                "url": url,
                "method": "PUT",
                "expires_in_seconds": 600,
                "headers": {
                    "Content-Type": item["content_type"],
                    "Content-Length": str(item["size_bytes"]),
                    "x-amz-checksum-sha256": item["checksum_sha256"],
                    "x-amz-server-side-encryption": "AES256",
                    "If-None-Match": "*",
                },
            },
        },
    )


def complete_upload(job_id, owner):
    item = load_job(job_id, owner)

    if item["status"] != "UPLOAD_PENDING":
        return response(
            200,
            {
                "job_id": job_id,
                "status": item["status"],
                "input_version_id": item.get("input_version_id"),
            },
        )

    try:
        head = S3.head_object(
            Bucket=BUCKET,
            Key=item["input_key"],
            ChecksumMode="ENABLED",
        )
    except ClientError as error:
        if error.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            raise ApiError(409, "Upload has not completed") from error
        raise

    if (
        head["ContentLength"] != int(item["size_bytes"])
        or head.get("ChecksumSHA256") != item["checksum_sha256"]
        or head.get("ContentType") != item["content_type"]
    ):
        raise ApiError(409, "Uploaded object does not match job metadata")

    version_id = head.get("VersionId")
    if not version_id or version_id == "null":
        raise ApiError(409, "S3 object must have a version ID")

    try:
        TABLE.update_item(
            Key={"job_id": job_id},
            UpdateExpression="SET #s = :uploaded, input_version_id = :v, updated_at = :t",
            ConditionExpression="#s = :pending AND #o = :owner",
            ExpressionAttributeNames={"#s": "status", "#o": "owner"},
            ExpressionAttributeValues={
                ":uploaded": "UPLOADED",
                ":pending": "UPLOAD_PENDING",
                ":owner": owner,
                ":v": version_id,
                ":t": now(),
            },
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        latest = load_job(job_id, owner)
        return response(
            200,
            {
                "job_id": job_id,
                "status": latest["status"],
                "input_version_id": latest.get("input_version_id"),
            },
        )

    return response(
        200,
        {
            "job_id": job_id,
            "status": "UPLOADED",
            "input_version_id": version_id,
        },
    )


def handler(event, context):
    try:
        owner = owner_from_event(event)
        route = event.get("routeKey")
        route = WEB_ROUTES.get(route, route)
        job_id = (event.get("pathParameters") or {}).get("job_id", "")

        if route == "POST /jobs":
            return create_job(event, owner)
        if route == "POST /jobs/{job_id}/complete-upload":
            return complete_upload(job_id, owner)
        if route == "GET /jobs/{job_id}/results":
            from job_results import get_results

            return get_results(job_id, owner, load_job, S3, BUCKET, response, ApiError)

        if route == "GET /jobs/{job_id}":
            item = load_job(job_id, owner)
            return response(
                200,
                {
                    key: value
                    for key, value in item.items()
                    if key not in ("owner", "checksum_sha256")
                },
            )

        return response(404, {"message": "Route not found"})
    except ApiError as error:
        return response(error.status, {"message": error.message})
    except Exception:
        LOGGER.exception("Job API failed; request_id=%s", context.aws_request_id)
        return response(500, {"message": "Internal server error"})
