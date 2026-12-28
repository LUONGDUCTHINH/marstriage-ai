"""Offline contract tests. No AWS request is issued."""

import copy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from botocore.exceptions import ClientError
from PIL import Image
from review_backend import (
    MODEL_VERSION,
    Principal,
    ReviewError,
    ReviewService,
    S3Masks,
    digest,
)
from review_store import DynamoStore, SQLiteStore


def run_tests(marker_template, result_template):
    tests = {}
    bucket = "mock-staging"
    owner = Principal("owner-a", "reviewer-a", True)
    other = Principal("owner-b", "reviewer-b", True)
    viewer = Principal("owner-a", "viewer", False)

    class FakeS3:
        def __init__(self):
            self.objects = {}
            self.reads = 0

        def put_object(self, Bucket, Key, Body, **kwargs):
            if (Bucket, Key) in self.objects:
                raise ClientError(
                    {"Error": {"Code": "PreconditionFailed", "Message": "exists"}},
                    "PutObject",
                )
            self.objects[Bucket, Key] = (bytes(Body), "v1")
            return {"VersionId": "v1"}

        def head_object(self, Bucket, Key):
            return {"VersionId": self.objects[Bucket, Key][1]}

        def get_object(self, Bucket, Key, VersionId=None):
            self.reads += 1
            data, version = self.objects[Bucket, Key]
            if VersionId is not None and version != VersionId:
                raise RuntimeError("wrong version")
            return {"Body": io.BytesIO(data), "VersionId": version}

    def png(label=0, size=(256, 256), mode="L"):
        b = io.BytesIO()
        Image.new(mode, size, label).save(b, format="PNG")
        return b.getvalue()

    def must_fail(fn, status):
        try:
            fn()
        except ReviewError as exc:
            assert exc.status == status, (exc.status, status, str(exc))
        else:
            raise AssertionError("Expected rejection")

    s3 = FakeS3()
    jobs = {}

    def fixture(i, flagged=True):
        job_id = f"{i:032x}"
        execution = job_id + "-" + "b" * 32
        marker = copy.deepcopy(marker_template)
        result = copy.deepcopy(result_template)
        marker["job_id"] = execution
        marker["input_key"] = f"inputs/jobs/{job_id}/image.png"
        result["uncertainty_top10_mean_entropy"] = 0.8 if flagged else 0.1
        result["review_required"] = flagged
        # Synthetic, internally consistent fixture; not a new inference result.
        for name, rec in marker["outputs"].items():
            rec["key"] = f"predictions/{execution}/{name}"
        for name, data in {
            "result.json": json.dumps(result).encode(),
            "mask_ids.png": png(1),
        }.items():
            rec = marker["outputs"][name]
            rec.update(version_id="v1", sha256=digest(data), size_bytes=len(data))
            s3.put_object(Bucket=bucket, Key=rec["key"], Body=data)
        key = f"predictions/{execution}/completed.json"
        marker_bytes = json.dumps(marker).encode()
        s3.put_object(Bucket=bucket, Key=key, Body=marker_bytes)
        jobs[job_id] = {
            "job_id": job_id,
            "owner": "owner-a",
            "status": "SUCCEEDED",
            "model_version": MODEL_VERSION,
            "result_key": key,
            "result_version_id": "v1",
            "result_sha256": digest(marker_bytes),
            "result_bucket": bucket,
            "input_key": marker["input_key"],
            "input_version_id": marker["input_version_id"],
            "sha256": marker["input_sha256"],
        }
        return job_id

    def load(job_id, owner_id):
        j = jobs.get(job_id)
        if not j or j["owner"] != owner_id:
            raise ReviewError(404, "Not found")
        return copy.deepcopy(j)

    with TemporaryDirectory() as td:
        store = SQLiteStore(Path(td) / "test.sqlite")
        service = ReviewService(store, S3Masks(s3, bucket), load, s3, bucket)
        j = fixture(1)
        u = fixture(2, False)
        k = fixture(3)
        r = fixture(4)
        assert service.get_or_register(owner, j)["status"] == "PENDING"
        tests["flagged_registration"] = True
        assert service.get_or_register(owner, u)["status"] == "NOT_FLAGGED"
        tests["unflagged_manual_review"] = True
        reads = s3.reads
        must_fail(lambda: service.get_or_register(other, j), 404)
        assert s3.reads == reads
        tests["cross_owner_denied_before_s3"] = True
        must_fail(lambda: service.get_or_register(viewer, j), 403)
        assert s3.reads == reads
        tests["review_role_required"] = True
        req = "c" * 32
        ev = service.submit(owner, j, req, 0, "APPROVE")
        assert (
            ev["revision"] == 1
            and service.get_or_register(owner, j)["status"] == "APPROVED"
        )
        tests["approve_and_state"] = True
        assert (
            service.submit(owner, j, req, 0, "APPROVE") == ev
            and len(service.history(owner, j)) == 1
        )
        tests["idempotent_retry"] = True
        must_fail(lambda: service.submit(owner, j, req, 0, "REJECT", "different"), 409)
        tests["request_id_reuse_rejected"] = True
        must_fail(lambda: service.submit(owner, j, "d" * 32, 0, "APPROVE"), 409)
        tests["stale_or_final_rejected"] = True
        must_fail(lambda: service.submit(owner, k, req, 0, "REJECT"), 400)
        tests["reason_required"] = True
        assert (
            service.submit(owner, k, req, 0, "REJECT", "bad prediction")["decision"]
            == "REJECT"
        )
        tests["reject"] = True
        for invalid in [
            png(4),
            png(0, (128, 256)),
            png((1, 2, 3), mode="RGB"),
            b"not png",
        ]:
            must_fail(
                lambda invalid=invalid: service.submit(
                    owner, r, req, 0, "CORRECT", "fix", invalid
                ),
                400,
            )
        tests["invalid_masks_rejected"] = True
        mask = png(3)
        correction = service.submit(owner, r, req, 0, "CORRECT", "fix rock", mask)[
            "correction"
        ]
        assert (
            correction["sha256"] == digest(mask)
            and correction["version_id"] == "v1"
            and s3.objects[bucket, correction["key"]][0] == mask
        )
        tests["correction_version_and_hash"] = True
        assert S3Masks(s3, bucket).put(r, req, mask) == correction
        tests["correction_retry_immutable"] = True
        assert (
            service.get_or_register(owner, r)["status"] == "CORRECTED"
            and len(service.history(owner, r)) == 1
        )
        tests["audit_persisted"] = True
        # CAS: two readers have same revision; only one atomic commit succeeds.
        a = fixture(5)
        old = service.get_or_register(owner, a)
        new = {**old, "revision": 1, "status": "APPROVED"}
        event = {"job_id": a, "request_id": "e" * 32, "revision": 1}
        assert store.commit(old, new, event)
        assert (
            not store.commit(old, new, {**event, "request_id": "f" * 32})
            and len(store.history(a)) == 1
        )
        tests["atomic_compare_and_swap"] = True
        bad = fixture(6)
        jobs[bad]["status"] = "RUNNING"
        must_fail(lambda: service.get_or_register(owner, bad), 409)
        tests["incomplete_job_rejected"] = True
        bad = fixture(7)
        jobs[bad]["model_version"] = "legacy-e0"
        must_fail(lambda: service.get_or_register(owner, bad), 409)
        tests["legacy_review_not_enabled"] = True
        bad = fixture(8)
        key = jobs[bad]["result_key"]
        data, _ = s3.objects[bucket, key]
        m = json.loads(data)
        rec = m["outputs"]["result.json"]
        s3.objects[bucket, rec["key"]] = (b"{}", "v1")
        must_fail(lambda: service.get_or_register(owner, bad), 409)
        tests["tampered_result_rejected"] = True
        bad = fixture(9)
        service.get_or_register(owner, bad)
        key = jobs[bad]["result_key"]
        data, _ = s3.objects[bucket, key]
        m = json.loads(data)
        m["extra"] = "changed"
        s3.objects[bucket, key] = (json.dumps(m).encode(), "v1")
        must_fail(lambda: service.get_or_register(owner, bad), 409)
        tests["changed_manifest_rejected"] = True
        store.db.close()
        reopened = SQLiteStore(Path(td) / "test.sqlite")
        assert reopened.get_event(r, req)["correction"] == correction
        reopened.db.close()
        tests["database_reopen_persistence"] = True
    return tests


def test_dynamo():
    import boto3
    from botocore.stub import Stubber

    client = boto3.client(
        "dynamodb",
        region_name="ap-southeast-2",
        aws_access_key_id="fake",
        aws_secret_access_key="fake",
    )
    store = DynamoStore(client, "test-review-table")
    j = "a" * 32
    old = {"job_id": j, "revision": 0, "status": "PENDING"}
    new = {**old, "revision": 1, "status": "APPROVED"}
    ev = {"job_id": j, "request_id": "b" * 32, "revision": 1}
    expected = [
        {
            "Put": {
                "TableName": store.table,
                "Item": store.item(new, "STATE"),
                "ConditionExpression": "#r = :r AND #p = :p",
                "ExpressionAttributeNames": {"#r": "revision", "#p": "payload"},
                "ExpressionAttributeValues": {
                    ":r": {"N": "0"},
                    ":p": {"S": json.dumps(old, sort_keys=True, allow_nan=False)},
                },
            }
        },
        {
            "Put": {
                "TableName": store.table,
                "Item": store.item(ev, "EVENT#" + ev["request_id"]),
                "ConditionExpression": "attribute_not_exists(job_id)",
            }
        },
    ]
    with Stubber(client) as stub:
        stub.add_response(
            "put_item",
            {},
            {
                "TableName": store.table,
                "Item": store.item(old, "STATE"),
                "ConditionExpression": "attribute_not_exists(job_id)",
            },
        )
        stub.add_response(
            "get_item",
            {"Item": store.item(old, "STATE")},
            {
                "TableName": store.table,
                "Key": store.key(j, "STATE"),
                "ConsistentRead": True,
            },
        )
        assert store.initialize(old) == old
        stub.add_response("transact_write_items", {}, {"TransactItems": expected})
        assert store.commit(old, new, ev)
        stub.add_response(
            "get_item",
            {"Item": store.item(ev, "EVENT#" + ev["request_id"])},
            {
                "TableName": store.table,
                "Key": store.key(j, "EVENT#" + ev["request_id"]),
                "ConsistentRead": True,
            },
        )
        assert store.get_event(j, ev["request_id"]) == ev
        stub.add_response(
            "query",
            {"Items": [store.item(ev, "EVENT#" + ev["request_id"])]},
            {
                "TableName": store.table,
                "ConsistentRead": True,
                "KeyConditionExpression": "job_id = :j AND begins_with(#e, :p)",
                "ExpressionAttributeNames": {"#e": "entry"},
                "ExpressionAttributeValues": {":j": {"S": j}, ":p": {"S": "EVENT#"}},
            },
        )
        assert store.history(j) == [ev]
        stub.assert_no_pending_responses()
    return {"dynamodb_request_contract_stubbed": True}


# Notebook 27 and the source-integration harness merge this mapping into their reports.
test_dynamo.__test__ = False


def test_dynamo_contract() -> None:
    assert test_dynamo() == {"dynamodb_request_contract_stubbed": True}
