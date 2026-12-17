"""Opt-in local model-to-API integration test. No live AWS calls."""

import hashlib
import io
import json
import os
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from aws_job import run_job
from job_results import get_results
from PIL import Image
from queue_worker import Worker, run_inference
from review_backend import (
    MODEL_VERSION,
    Principal,
    ReviewError,
    source_snapshot,
)

BUCKET = "synthetic-e1"
JOB = "a" * 32
TOKEN = "b" * 32
EXECUTION = f"{JOB}-{TOKEN}"
OWNER = "synthetic-owner"
INPUT = f"inputs/jobs/{JOB}/image.png"
MARKER = f"predictions/{EXECUTION}/completed.json"


class VersionedS3:
    def __init__(self):
        self.objects = {}
        self.reads = []
        self.links = []

    def put_object(self, Bucket, Key, Body, **kwargs):
        versions = self.objects.setdefault((Bucket, Key), {})

        if kwargs.get("IfNoneMatch") == "*":
            assert not versions, "Unexpected overwrite"

        version = f"v{len(versions) + 1}"
        versions[version] = bytes(Body)

        return {"VersionId": version}

    def get_object(self, Bucket, Key, VersionId=None, **kwargs):
        self.reads.append((Bucket, Key, VersionId))

        versions = self.objects[(Bucket, Key)]

        version = VersionId or list(versions)[-1]

        return {
            "Body": io.BytesIO(versions[version]),
            "VersionId": version,
            "ContentLength": len(versions[version]),
        }

    def generate_presigned_url(self, operation, **kwargs):
        assert operation == "get_object"

        params = kwargs["Params"]

        assert params["VersionId"] in self.objects[(params["Bucket"], params["Key"])]

        self.links.append(kwargs)

        return "https://example.invalid/signed"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_model_to_pinned_api():
    bundle_path = os.environ.get("E1_BUNDLE")

    if not bundle_path:
        pytest.skip("Set E1_BUNDLE to run real model inference")

    bundle = Path(bundle_path).resolve(strict=True)

    s3 = VersionedS3()

    buffer = io.BytesIO()

    Image.new(
        "RGB",
        (256, 256),
        (110, 95, 75),
    ).save(buffer, format="PNG")

    image = buffer.getvalue()

    uploaded = s3.put_object(
        Bucket=BUCKET,
        Key=INPUT,
        Body=image,
        IfNoneMatch="*",
    )

    deployment = {
        "region": "ap-southeast-2",
        "model_bucket": BUCKET,
        "model_version": MODEL_VERSION,
    }

    item = {
        "job_id": JOB,
        "owner": OWNER,
        "status": "RUNNING",
        "input_key": INPUT,
        "input_version_id": uploaded["VersionId"],
        "sha256": sha(image),
    }

    env = {
        "JOB_ID": EXECUTION,
        "INPUT_KEY": INPUT,
        "INPUT_VERSION_ID": item["input_version_id"],
        "INPUT_SHA256": item["sha256"],
    }

    # Actual inference and output validation.
    completion = run_job(
        s3,
        deployment,
        env,
        bundle,
    )

    assert completion["status"] == "SUCCEEDED"

    assert completion["result"] == (f"s3://{BUCKET}/{MARKER}")

    version = completion["result_version_id"]

    raw = s3.objects[(BUCKET, MARKER)][version]

    assert completion["result_sha256"] == sha(raw)

    marker = json.loads(raw)

    assert len(marker["outputs"]) == 13

    print("PASS: real_model_inference_and_artifacts")
    print("PASS: producer_manifest_version_and_checksum")

    # Simulate the worker subprocess transport using
    # the real completion record generated above.
    def fake_process(*args, **kwargs):
        kwargs["stdout"].write(json.dumps(completion).encode() + b"\n")

        process = Mock()
        process.returncode = 0

        return process

    with patch(
        "queue_worker.subprocess.Popen",
        side_effect=fake_process,
    ):
        reference = run_inference(
            item,
            EXECUTION,
            deployment,
        )

    assert reference == (
        MARKER,
        version,
        sha(raw),
    )

    print("PASS: worker_completion_protocol")

    # Actual Worker.finish implementation,
    # capturing the DynamoDB update request.
    table = Mock()

    worker = Worker(
        table,
        Mock(),
        "synthetic-queue",
        deployment,
    )

    worker.finish(item, TOKEN, reference)

    update = table.update_item.call_args.kwargs
    values = update["ExpressionAttributeValues"]

    assert values[":done"] == "SUCCEEDED"
    assert values[":version"] == version
    assert values[":sha256"] == sha(raw)

    assert "lease_token = :token" in (update["ConditionExpression"])

    job = {
        **item,
        "status": values[":done"],
        "model_version": values[":model"],
        "result_bucket": values[":bucket"],
        "result_key": values[":key"],
        "result_version_id": values[":version"],
        "result_sha256": values[":sha256"],
    }

    print("PASS: worker_database_reference")

    # Create a newer manifest version.
    newer = s3.put_object(
        Bucket=BUCKET,
        Key=MARKER,
        Body=b'{"status":"CHANGED"}',
    )

    assert newer["VersionId"] != version

    def load_job(job_id, owner):
        if job_id != JOB or owner != OWNER:
            raise ReviewError(404, "Job not found")

        return job

    def respond(status, body):
        return status, body

    def results_api(owner=OWNER):
        return get_results(
            JOB,
            owner,
            load_job,
            s3,
            BUCKET,
            respond,
            ReviewError,
        )

    def review_api(owner=OWNER):
        return source_snapshot(
            Principal(owner, owner, True),
            JOB,
            load_job,
            s3,
            BUCKET,
        )

    status, payload = results_api()

    assert status == 200
    assert len(payload["files"]) == 13

    assert len(s3.links) == 13

    assert all(link["ExpiresIn"] == 300 for link in s3.links)

    print("PASS: results_api_pinned_manifest")

    snapshot = review_api()

    assert snapshot["marker_version_id"] == version
    assert snapshot["marker_sha256"] == sha(raw)
    assert snapshot["model_version"] == MODEL_VERSION

    assert all(requested == version for _, key, requested in s3.reads if key == MARKER)

    print("PASS: review_api_pinned_manifest")
    print("PASS: newer_manifest_does_not_replace_original")

    # Ownership must be checked before accessing S3.
    before = len(s3.reads)

    for api in (results_api, review_api):
        with pytest.raises(ReviewError) as exc:
            api("different-owner")

        assert exc.value.status == 404

    assert len(s3.reads) == before

    print("PASS: cross_owner_access_rejected")

    # Both APIs must reject a corrupt manifest reference.
    job["result_sha256"] = "0" * 64

    for api in (results_api, review_api):
        with pytest.raises(ReviewError) as exc:
            api()

        assert exc.value.status == 409

    print("PASS: manifest_checksum_mismatch_rejected")

    job["result_sha256"] = sha(raw)
    job.pop("result_version_id")

    before = len(s3.reads)

    for api in (results_api, review_api):
        with pytest.raises(ReviewError) as exc:
            api()

        assert exc.value.status == 409

    assert len(s3.reads) == before

    print("PASS: missing_version_rejected_before_s3")

    print("MODEL-TO-API MANIFEST INTEGRATION: PASS")
