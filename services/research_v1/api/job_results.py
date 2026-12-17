import json
import re

from manifest_ref import read_pinned_manifest

FILE_TYPES = {
    "input_resized.png": "image/png",
    "mask_ids.png": "image/png",
    "mask_color.png": "image/png",
    "overlay.png": "image/png",
    "entropy.npy": "application/octet-stream",
    "entropy_preview.png": "image/png",
    "result.json": "application/json",
}


def get_results(job_id, owner, load_job, s3, bucket, respond, error):
    # Authorization must happen before any S3 operation.
    job = load_job(job_id, owner)

    if job.get("status") != "SUCCEEDED":
        raise error(409, "Job results are not ready")

    key = job.get("result_key", "")
    if job.get("result_bucket") != bucket or not re.fullmatch(
        rf"predictions/{re.escape(job_id)}-[0-9a-f]{{32}}/completed\.json",
        key,
    ):
        raise error(409, "Invalid result location")

    if job.get("model_version") == E1_VERSION:
        raw = read_pinned_manifest(s3, bucket, key, job, error)
    else:
        obj = s3.get_object(Bucket=bucket, Key=key)
        try:
            raw = obj["Body"].read(65537)
        finally:
            obj["Body"].close()

    if len(raw) > 65536:
        raise error(409, "Result manifest is too large")

    try:
        marker = json.loads(raw)
    except (ValueError, UnicodeError):
        raise error(409, "Invalid result manifest") from None

    if not isinstance(marker, dict):
        raise error(409, "Invalid result manifest")

    execution_id = key.split("/")[1]
    expected_model = job.get("model_version")
    if (
        marker.get("status") != "SUCCEEDED"
        or marker.get("job_id") != execution_id
        or marker.get("input_key") != job.get("input_key")
        or marker.get("input_version_id") != job.get("input_version_id")
        or marker.get("input_sha256") != job.get("sha256")
        or not expected_model
        or marker.get("model_version") != expected_model
    ):
        raise error(409, "Result manifest does not match this job")

    records = marker.get("outputs")
    allowed_types = E1_FILE_TYPES if expected_model == E1_VERSION else FILE_TYPES
    if not isinstance(records, dict) or set(records) != set(allowed_types):
        raise error(409, "Unexpected result files")

    # Validate every record before issuing any link.
    for name, record in records.items():
        if not isinstance(record, dict):
            raise error(409, "Invalid output record")

        version = record.get("version_id")
        sha = record.get("sha256")
        size = record.get("size_bytes")

        if (
            record.get("key") != f"predictions/{execution_id}/{name}"
            or not isinstance(version, str)
            or version in ("", "null")
            or not isinstance(sha, str)
            or not re.fullmatch(r"[0-9a-f]{64}", sha)
            or type(size) is not int
            or not 0 < size <= 50 * 1024 * 1024
        ):
            raise error(409, "Invalid output metadata")

    files = {}
    for name in sorted(records):
        record = records[name]
        content_type = allowed_types[name]
        disposition = "inline" if content_type == "image/png" else "attachment"

        url = s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": bucket,
                "Key": record["key"],
                "VersionId": record["version_id"],
                "ResponseContentType": content_type,
                "ResponseCacheControl": "no-store",
                "ResponseContentDisposition": (f'{disposition}; filename="{name}"'),
            },
            ExpiresIn=300,
            HttpMethod="GET",
        )
        files[name] = {
            "url": url,
            "content_type": content_type,
            "size_bytes": record["size_bytes"],
            "sha256": record["sha256"],
            "version_id": record["version_id"],
        }

    return respond(
        200,
        {
            "job_id": job_id,
            "status": "SUCCEEDED",
            "model_version": expected_model,
            "url_ttl_seconds": 300,
            "files": files,
        },
    )


E1_VERSION = "segformer-b0-e1-20261201"
E1_FILE_TYPES = {
    **FILE_TYPES,
    **{
        name + suffix: kind
        for name in ("confidence", "calibrated_entropy", "terrain_concern")
        for suffix, kind in (
            (".npy", "application/octet-stream"),
            ("_preview.png", "image/png"),
        )
    },
}
