"""Read an immutable, version-pinned E1 completion manifest."""

import hashlib
import re

from botocore.exceptions import ClientError

MAX_MANIFEST_BYTES = 65536


def read_pinned_manifest(s3, bucket, key, job, error):
    version = job.get("result_version_id")
    sha256 = job.get("result_sha256")

    if (
        not isinstance(version, str)
        or version in ("", "null")
        or not isinstance(sha256, str)
        or not re.fullmatch(r"[0-9a-f]{64}", sha256)
    ):
        raise error(409, "Missing or invalid pinned result reference")

    try:
        obj = s3.get_object(
            Bucket=bucket,
            Key=key,
            VersionId=version,
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {
            "NoSuchVersion",
            "NoSuchKey",
            "404",
            "NotFound",
        }:
            raise error(409, "Pinned result manifest unavailable") from exc
        raise

    body = obj["Body"]

    try:
        raw = body.read(MAX_MANIFEST_BYTES + 1)
    finally:
        body.close()

    if obj.get("VersionId") != version:
        raise error(409, "Result manifest version mismatch")

    if not 0 < len(raw) <= MAX_MANIFEST_BYTES:
        raise error(409, "Invalid result manifest size")

    if hashlib.sha256(raw).hexdigest() != sha256:
        raise error(409, "Result manifest checksum mismatch")

    return raw
