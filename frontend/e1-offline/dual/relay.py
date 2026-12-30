"""Operator-side single upload confirmation. SDK clients are injected, never served."""

import base64
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[3] / "services/research_v1"
sys.path[:0] = [str(SOURCE / "dispatcher"), str(SOURCE / "api")]
from demo_handoff import after_upload  # noqa: E402
from job_results import E1_FILE_TYPES, E1_VERSION  # noqa: E402
from manifest_ref import read_pinned_manifest  # noqa: E402

PREFIX = "marstriage-ai-e1-dev"


def require(ok):
    if not ok:
        raise ValueError("Unverified job")


def get(jobs, job):
    return jobs.get_item(Key={"job_id": job}, ConsistentRead=True).get("Item", {})


def confirm(ports, image, version, deadline, clock):
    job = ports["pin"]["job"]
    jobs = ports["jobs"]
    account = ports["account"]
    require(re.fullmatch("[a-f0-9]{32}", job) and re.fullmatch("[0-9]{12}", account))
    require(
        jobs.name == PREFIX + "-jobs"
        and ports["control"].name == PREFIX + "-dispatch-control"
    )
    require(0 < len(image) <= 10485760 and clock() < deadline)
    require(isinstance(version, str) and len(version) <= 1024 and version != "null")
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        kind, ext = "image/png", "png"
    else:
        require(image.startswith(b"\xff\xd8\xff"))
        kind, ext = "image/jpeg", "jpg"
    digest = hashlib.sha256(image)
    checksum = base64.b64encode(digest.digest()).decode()
    row = get(jobs, job)
    owner = row.get("owner", "")
    require(
        owner.startswith("cognito:")
        and hashlib.sha256(owner.encode()).hexdigest() == ports["pin"]["owner_digest"]
    )
    binding = dict(
        job_id=job,
        owner=owner,
        input_key=f"inputs/jobs/{job}/image.{ext}",
        sha256=digest.hexdigest(),
        checksum_sha256=checksum,
        content_type=kind,
        size_bytes=len(image),
    )
    require(
        all(row.get(k) == v for k, v in binding.items())
        and row.get("status") == "UPLOAD_PENDING"
        and "input_version_id" not in row
    )
    head = ports["s3"].head_object(
        Bucket=PREFIX + "-artifacts-" + account,
        ExpectedBucketOwner=account,
        Key=binding["input_key"],
        ChecksumMode="ENABLED",
    )
    # A CORS-filtered PUT may omit the version. The trusted HeadObject is
    # authoritative only after checksum, size, MIME and encryption also match.
    actual = head.get("VersionId")
    require(
        isinstance(actual, str) and actual not in ("", "null") and len(actual) <= 1024
    )
    require(not version or version == actual)
    version = actual
    expected = dict(
        ContentType=kind,
        ContentLength=len(image),
        ChecksumSHA256=checksum,
        ServerSideEncryption="AES256",
    )
    require(all(head.get(k) == v for k, v in expected.items()))
    names = {"#" + k: k for k in binding}
    values = {":" + k: v for k, v in binding.items()}
    condition = " AND ".join("#" + k + " = :" + k for k in binding)
    require(clock() < deadline)
    jobs.update_item(
        Key={"job_id": job},
        UpdateExpression="SET #s=:done, input_version_id=:v, updated_at=:now",
        ConditionExpression=condition
        + " AND #s=:pending AND attribute_not_exists(input_version_id)",
        ExpressionAttributeNames={**names, "#s": "status"},
        ExpressionAttributeValues={
            **values,
            ":v": version,
            ":done": "UPLOADED",
            ":pending": "UPLOAD_PENDING",
            ":now": datetime.now(UTC).isoformat(),
        },
    )
    return dict(binding, input_version_id=version)


def results(ports, binding):
    job = binding["job_id"]
    row = get(ports["jobs"], job)
    require(all(row.get(k) == v for k, v in binding.items()))
    bucket = PREFIX + "-artifacts-" + ports["account"]
    key = row.get("result_key", "")
    require(
        row.get("status") == "SUCCEEDED"
        and row.get("attempt_count") == 1
        and row.get("model_version") == E1_VERSION
        and row.get("result_bucket") == bucket
    )
    require(
        re.fullmatch(
            rf"predictions/{job}-[a-f0-9]{{32}}/completed\.json",
            key,
        )
    )
    s3 = ports["s3"]
    marker = json.loads(read_pinned_manifest(s3, bucket, key, row, ValueError))
    run = key.split("/")[1]
    require(
        marker["status"] == "SUCCEEDED"
        and marker["job_id"] == run
        and marker["model_version"] == E1_VERSION
    )
    require(
        marker["input_sha256"] == binding["sha256"]
        and all(marker[k] == binding[k] for k in ("input_key", "input_version_id"))
    )
    outputs = marker["outputs"]
    require(set(outputs) == set(E1_FILE_TYPES))
    files = {}
    for name, item in outputs.items():
        size = item["size_bytes"]
        version = item["version_id"]
        require(
            item["key"] == f"predictions/{run}/{name}"
            and isinstance(version, str)
            and version not in ("", "null")
        )
        require(
            type(size) is int
            and 0 < size <= 16 * 1024 * 1024
            and re.fullmatch("[a-f0-9]{64}", item["sha256"])
        )
        files[name] = dict(
            size_bytes=size, sha256=item["sha256"], content_type=E1_FILE_TYPES[name]
        )
    require(sum(f["size_bytes"] for f in files.values()) <= 16 * 1024 * 1024)

    def load(name):
        rec = outputs[name]
        obj = s3.get_object(
            Bucket=bucket,
            Key=rec["key"],
            ExpectedBucketOwner=ports["account"],
            VersionId=rec["version_id"],
        )
        try:
            data = obj["Body"].read(rec["size_bytes"] + 1)
        finally:
            obj["Body"].close()
        require(
            obj.get("VersionId") == rec["version_id"]
            and len(data) == rec["size_bytes"]
            and hashlib.sha256(data).hexdigest() == rec["sha256"]
        )
        return name, base64.b64encode(data).decode()

    with ThreadPoolExecutor(4) as pool:
        assets = dict(pool.map(load, files))
    return dict(
        job_id=job,
        status="SUCCEEDED",
        model_version=E1_VERSION,
        assets=assets,
        files=files,
    )


def transfer(pipe, ports, start_before_ms, clock=time.time, wait=time.sleep):
    deadline = start_before_ms / 1000
    status = "INVALID_HOLD"
    try:
        remaining = deadline - clock()
        require(0 < remaining <= 300 and pipe.poll(remaining))
        image = pipe.recv_bytes(10485760)
        remaining = deadline - clock()
        require(remaining > 0 and pipe.poll(remaining))
        version = pipe.recv_bytes(1024).decode("ascii")
        binding = confirm(ports, image, version, deadline, clock)
        require(clock() < deadline)
        pipe.send_bytes(b'{"status":"UPLOADED"}')
        status = after_upload(
            **ports, image=image, approved=True, clock=clock, wait=wait
        )
        require(status == "STOPPED")
        pipe.send_bytes(json.dumps(results(ports, binding)).encode())
    except Exception:
        try:
            pipe.send_bytes(b'{"status":"FAILED"}')
        except OSError:
            pass
    finally:
        pipe.close()
    return status
