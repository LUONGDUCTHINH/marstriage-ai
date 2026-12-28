"""Offline submission-stage failures. No SDK transport or live review table."""

import io
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from unittest.mock import Mock, patch

import pytest
from mask_inventory import inventory
from PIL import Image
from reconciliation.masks import MemoryBucket
from review_backend import Principal, ReviewError, ReviewService, S3Masks

JOB = "a" * 32
REQUEST = "b" * 32


@pytest.fixture
def bucket():
    return MemoryBucket("synthetic")


def submit(bucket, *, corrupt=False, request=REQUEST):
    writer = bucket.writer(corrupt=corrupt)
    service = ReviewService(
        writer, S3Masks(writer, bucket.bucket), None, None, bucket.bucket
    )
    service.get_or_register = Mock(
        return_value={"revision": 0, "status": "PENDING", "source": {}}
    )
    buf = io.BytesIO()
    Image.new("L", (256, 256), 3).save(buf, "PNG")
    return writer.submit(
        service,
        Principal("owner", "reviewer", True),
        JOB,
        request,
        0,
        "CORRECT",
        "test",
        buf.getvalue(),
    )


def fail(bucket, code):
    with (
        patch.object(bucket, "commit", return_value=False) as commit,
        pytest.raises(ReviewError) as err,
    ):
        submit(bucket, corrupt=code == "C32")
    assert err.value.status == 409
    assert commit.call_count == int(code == "C29")
    assert not bucket.events
    (row,) = bucket.reconcile()
    assert row.status == "CANDIDATE" and row.attempts == (code,)
    return row.ref


@pytest.mark.parametrize("code", ["C29", "C32"])
def test_reversible_once(bucket, code):
    ref = fail(bucket, code)
    body = bucket.objects[ref]
    bucket.reconcile(isolate=True)
    assert not bucket.objects and bucket.quarantine == {ref: body}
    assert bucket.reconcile(isolate=True) == [] and len(bucket.audit) == 1
    assert bucket.restore(ref) and not bucket.restore(ref)
    assert bucket.reconcile(isolate=True)[0].status == "HOLD_UNRESOLVED"
    assert bucket.objects[ref] == body


@pytest.mark.parametrize("code", ["C29", "C32"])
def test_retry_wins_over_old_report(bucket, code):
    ref = fail(bucket, code)
    saved = submit(bucket)
    assert saved["correction"]["version_id"] == ref.version
    assert submit(bucket) == saved
    assert bucket.reconcile(isolate=True)[0].status == "REFERENCED"
    assert len(bucket.events) == 1 and not bucket.quarantine


def test_retry_after_isolation(bucket):
    ref = fail(bucket, "C32")
    bucket.reconcile(isolate=True)
    event = submit(bucket)
    assert event["correction"]["version_id"] != ref.version
    assert not bucket.restore(ref)
    assert len(bucket.objects) == 1 and ref in bucket.quarantine


def test_inflight_shared_version(bucket):
    ref = fail(bucket, "C29")
    ready, release = Event(), Event()
    commit = bucket.commit

    def paused(*args):
        ready.set()
        assert release.wait(5)
        return commit(*args)

    with (
        patch.object(bucket, "commit", side_effect=paused),
        ThreadPoolExecutor(1) as pool,
    ):
        future = pool.submit(submit, bucket)
        try:
            assert ready.wait(5)
            assert bucket.reconcile(isolate=True)[0].status == "HOLD_UNRESOLVED"
            assert ref in bucket.objects
        finally:
            release.set()
        assert future.result()["correction"]["version_id"] == ref.version
    assert bucket.reconcile(isolate=True)[0].status == "REFERENCED"


@pytest.mark.parametrize("committed", [True, False])
def test_unknown_commit(bucket, committed):
    commit = bucket.commit

    def ambiguous(*args):
        if committed:
            commit(*args)
        raise TimeoutError

    with (
        patch.object(bucket, "commit", side_effect=ambiguous),
        pytest.raises(TimeoutError),
    ):
        submit(bucket)
    status = "REFERENCED" if committed else "HOLD_UNRESOLVED"
    assert bucket.reconcile(isolate=True)[0].status == status
    assert not bucket.quarantine


def test_version_not_key(bucket):
    submit(bucket)
    (live,) = bucket.objects
    other = replace(live, version="older")
    bucket.objects[other] = bucket.objects[live]
    bucket.attempts[other].append("C29")
    bucket.reconcile(isolate=True)
    assert set(bucket.objects) == {live} and set(bucket.quarantine) == {other}


def test_incomplete_or_invalid_history(bucket):
    ref = fail(bucket, "C29")
    assert (
        inventory(bucket.bucket, bucket.objects, [], bucket.attempts)[0].status
        == "HOLD_INCOMPLETE"
    )
    for bad in (
        None,
        {},
        {"decision": "CORRECT", "correction": {}},
        {"decision": "APPROVE", "correction": {"key": ref.key}},
    ):
        bucket.events[JOB, REQUEST] = bad
        assert bucket.reconcile(isolate=True)[0].status == "HOLD_INCOMPLETE"
        assert ref in bucket.objects


@pytest.mark.parametrize("change", ["body", "key", "version", "bucket", "attempts"])
def test_integrity_holds(bucket, change):
    ref = fail(bucket, "C32")
    changed = {"key": "predictions/x", "version": "null", "bucket": "foreign"}
    other = replace(ref, **{change: changed[change]}) if change in changed else ref
    body = bucket.objects.pop(ref)
    bucket.objects[other] = b"broken" if change == "body" else body
    bucket.attempts[other] = [] if change == "attempts" else ["C32"]
    assert bucket.reconcile(isolate=True)[0].status.startswith("HOLD_")
    assert not bucket.quarantine


def test_competing_requests_same_job(bucket):
    winner = submit(bucket)
    with pytest.raises(ReviewError, match="Concurrent review conflict"):
        submit(bucket, request="d" * 32)
    bucket.reconcile(isolate=True)
    (kept,) = bucket.objects
    assert kept.key == winner["correction"]["key"]
    assert len(bucket.quarantine) == 1 and len(bucket.events) == 1


@pytest.mark.parametrize(
    "message", ["Concurrent review conflict", "Correction checksum mismatch"]
)
def test_error_text_alone_never_allows_isolation(bucket, message):
    with (
        patch.object(bucket, "commit", side_effect=ReviewError(409, message)),
        pytest.raises(ReviewError),
    ):
        submit(bucket)
    assert bucket.reconcile(isolate=True)[0].status == "HOLD_UNRESOLVED"
    assert not bucket.quarantine


def test_missing_referenced_version_holds_other_objects(bucket):
    submit(bucket)
    (ref,) = bucket.objects
    moved = replace(ref, version="new")
    bucket.objects[moved] = bucket.objects.pop(ref)
    bucket.attempts[moved] = ["C29"]
    assert bucket.reconcile(isolate=True)[0].status == "HOLD_INCOMPLETE"
    assert not bucket.quarantine
