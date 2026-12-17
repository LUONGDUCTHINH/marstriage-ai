"""Offline manifest integrity and worker persistence tests."""

import hashlib
import io
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError
from manifest_ref import read_pinned_manifest
from queue_worker import Worker
from review_backend import ReviewError

BUCKET = "synthetic-e1"
JOB_ID = "a" * 32
TOKEN = "b" * 32
KEY = f"predictions/{JOB_ID}-{TOKEN}/completed.json"

ORIGINAL = b'{"status":"SUCCEEDED"}'
LATEST = b'{"status":"CHANGED"}'

SHA256 = hashlib.sha256(ORIGINAL).hexdigest()


class FakeS3:
    def __init__(self):
        self.calls = []
        self.versions = {
            "v1": ORIGINAL,
            "v2": LATEST,
        }

    def get_object(self, **kwargs):
        self.calls.append(kwargs)

        version = kwargs.get("VersionId", "v2")

        if version not in self.versions:
            raise ClientError(
                {"Error": {"Code": "NoSuchVersion"}},
                "GetObject",
            )

        return {
            "Body": io.BytesIO(self.versions[version]),
            "VersionId": version,
        }


def reference(**changes):
    return {
        "result_version_id": "v1",
        "result_sha256": SHA256,
        **changes,
    }


def read(s3, job):
    return read_pinned_manifest(s3, BUCKET, KEY, job, ReviewError)


def test_original_version_is_preserved():
    s3 = FakeS3()

    assert read(s3, reference()) == ORIGINAL

    assert s3.calls == [
        {
            "Bucket": BUCKET,
            "Key": KEY,
            "VersionId": "v1",
        }
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"result_version_id": None},
        {"result_version_id": ""},
        {"result_version_id": "null"},
        {"result_sha256": None},
        {"result_sha256": "invalid"},
    ],
)
def test_invalid_reference_rejected_before_s3(changes):
    s3 = FakeS3()

    with pytest.raises(ReviewError) as exc:
        read(s3, reference(**changes))

    assert exc.value.status == 409
    assert not s3.calls


def test_missing_version_rejected():
    with pytest.raises(ReviewError) as exc:
        read(
            FakeS3(),
            reference(result_version_id="missing"),
        )

    assert exc.value.status == 409


def test_checksum_mismatch_rejected():
    with pytest.raises(ReviewError) as exc:
        read(
            FakeS3(),
            reference(result_sha256="0" * 64),
        )

    assert exc.value.status == 409


def test_wrong_returned_version_rejected():
    s3 = Mock()

    s3.get_object.return_value = {
        "Body": io.BytesIO(ORIGINAL),
        "VersionId": "v2",
    }

    with pytest.raises(ReviewError) as exc:
        read(s3, reference())

    assert exc.value.status == 409


@pytest.mark.parametrize("data", [b"", b"x" * 65537])
def test_invalid_manifest_size(data):
    s3 = Mock()

    s3.get_object.return_value = {
        "Body": io.BytesIO(data),
        "VersionId": "v1",
    }

    with pytest.raises(ReviewError) as exc:
        read(s3, reference())

    assert exc.value.status == 409


def make_worker(table):
    return Worker(
        table,
        Mock(),
        "synthetic-queue",
        {
            "model_bucket": BUCKET,
            "model_version": "segformer-b0-e1-20261201",
        },
    )


def test_worker_persists_pinned_manifest():
    table = Mock()
    worker = make_worker(table)

    worker.finish(
        {"job_id": JOB_ID},
        TOKEN,
        (KEY, "v1", SHA256),
    )

    kwargs = table.update_item.call_args.kwargs

    assert "result_version_id = :version" in kwargs["UpdateExpression"]
    assert "result_sha256 = :sha256" in kwargs["UpdateExpression"]

    values = kwargs["ExpressionAttributeValues"]

    assert values[":version"] == "v1"
    assert values[":sha256"] == SHA256
    assert values[":key"] == KEY
    assert values[":done"] == "SUCCEEDED"

    assert "lease_token = :token" in kwargs["ConditionExpression"]


@pytest.mark.parametrize(
    "completion",
    [
        (KEY, "", SHA256),
        (KEY, "null", SHA256),
        (KEY, "v1", "invalid"),
        ("predictions/wrong/completed.json", "v1", SHA256),
    ],
)
def test_worker_rejects_invalid_completion(completion):
    table = Mock()
    worker = make_worker(table)

    with pytest.raises(RuntimeError):
        worker.finish(
            {"job_id": JOB_ID},
            TOKEN,
            completion,
        )

    table.update_item.assert_not_called()
