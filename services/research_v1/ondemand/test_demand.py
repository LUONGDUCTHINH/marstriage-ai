"""No credentials or network. Exercise the real gate, dispatcher and SDK shapes."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from unittest.mock import Mock

import boto3
import demand_api as api
import demand_runtime as runtime
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from test_single import CLUSTER, DIGEST, JOB, OWNER, TASK, Rig


def test_hold(monkeypatch):
    monkeypatch.delenv("ON_DEMAND", raising=False)
    monkeypatch.delenv("WATCH_ENABLED", raising=False)
    assert api.handler({}, None)["statusCode"] == 503
    assert runtime.worker({}, None) == runtime.watch({}, None) == "HOLD"


def test_transaction():
    item = Rig().item
    writes = api.admission(item, "v1", DIGEST, 100)
    lock, quota, update = writes
    assert lock["Put"]["Item"]["name"] == {"S": "e1-single"}
    assert ":spent" not in lock["Put"]["ConditionExpression"]
    assert quota["Update"]["ExpressionAttributeValues"][":limit"] == {"N": "10"}
    assert "#c < :limit" in quota["Update"]["ConditionExpression"]
    assert (
        "attribute_not_exists(input_version_id)"
        in update["Update"]["ConditionExpression"]
    )
    db = boto3.client(
        "dynamodb",
        region_name="ap-southeast-2",
        aws_access_key_id="mock",
        aws_secret_access_key="mock",
    )
    with Stubber(db) as stub:
        stub.add_response("transact_write_items", {}, {"TransactItems": writes})
        db.transact_write_items(TransactItems=writes)
        stub.assert_no_pending_responses()


def test_quota():
    t = int(datetime(2026, 12, 30, 17, tzinfo=UTC).timestamp())
    assert api.day_key(t - 1) == "e173-day-2026-12-30"
    assert api.day_key(t) == "e173-day-2026-12-31"
    rows = {}
    table = Mock()
    table.get_item.side_effect = lambda Key, ConsistentRead: {
        "Item": rows.get(Key["name"], {})
    }
    for used in range(11):
        rows[api.day_key(t - 1)] = {"used": used}
        result = api.capacity(table, t - 1)
        if used == 10:
            assert result["statusCode"] == 429
        else:
            assert result is None
    assert api.capacity(table, t) is None
    for phase in ("ARMED", "SPENT"):
        rows["e1-single"] = dict(mode="e173", phase=phase, valid_until=t + 10)
        assert api.capacity(table, t)["statusCode"] == 409
    assert api.capacity(table, t + 7200)["statusCode"] == 409
    rows["e1-single"] = {"phase": "FINISHED"}
    assert api.capacity(table, t)["statusCode"] == 409
    rows["e1-single"]["mode"] = "e173"
    assert api.capacity(table, t) is None


@pytest.mark.parametrize(
    "case,status",
    [("bad", 409), ("duplicate", 409), ("busy", 409), ("limit", 429), ("ok", 200)],
)
def test_complete(case, status):
    legacy, db, invoke = Mock(), Mock(), Mock()
    pending = dict(
        Rig().item,
        status="UPLOAD_PENDING",
        size_bytes=5,
        checksum_sha256="digest",
        content_type="image/png",
    )
    legacy.load_job.return_value = Rig().item if case == "duplicate" else pending
    legacy.S3.head_object.return_value = dict(
        VersionId="v1",
        ContentLength=5,
        ChecksumSHA256="wrong" if case == "bad" else "digest",
        ContentType="image/png",
        ServerSideEncryption="AES256",
    )
    legacy.response.side_effect = lambda code, body: {"statusCode": code}
    if case in ("busy", "limit"):
        reasons = [{"Code": "None"} for _ in range(3)]
        reasons[int(case == "limit")]["Code"] = "ConditionalCheckFailed"
        db.transact_write_items.side_effect = ClientError(
            {
                "Error": {"Code": "TransactionCanceledException"},
                "CancellationReasons": reasons,
            },
            "TransactWriteItems",
        )
    invoke.invoke.return_value = {"StatusCode": 202}
    assert api.complete(legacy, db, invoke, JOB, OWNER, DIGEST)["statusCode"] == status
    assert invoke.invoke.call_count == int(case == "ok")
    assert db.transact_write_items.call_count == int(case not in ("bad", "duplicate"))


def setup_rig():
    r = Rig()
    r.beat.update(mode="e173", phase="ARMED", owner_digest=DIGEST, valid_until=115)

    def update(**kw):
        if ":done" in kw["ExpressionAttributeValues"]:
            assert "launch_token=:t" in kw["ConditionExpression"]
            r.beat["phase"] = "FINISHED"
        else:
            r.consume(**kw)

    r.d.control.update_item.side_effect = update
    return r


def run(r):
    return runtime.dispatch(r.d, JOB, DIGEST, r.context, lambda: r.time, r.wait)


def test_timeout_and_duplicate():
    r = setup_rig()
    assert run(r) == "FINISHED"
    assert r.stop == [630]
    r.context.get_remaining_time_in_millis.side_effect = lambda: 900000
    assert run(r) == "REJECTED"
    r.ecs.run_task.assert_called_once()


def test_missing_heartbeat():
    r = setup_rig()
    r.d.control.get_item.side_effect = lambda Key, ConsistentRead: {
        "Item": r.beat if Key == runtime.KEY else {}
    }
    assert run(r) == "EXPIRED"
    r.ecs.run_task.assert_not_called()


def test_ambiguous():
    r = setup_rig()
    r.ecs.run_task.side_effect = TimeoutError
    assert run(r) == "UNCONFIRMED_HOLD"
    r.ecs.run_task.assert_called_once()
    assert r.beat["phase"] != "FINISHED"


def test_no_release_while_running():
    r = setup_rig()
    assert not runtime.finish(r.d.control, r.ecs, JOB, CLUSTER, "revision", TASK)
    r.d.control.update_item.assert_not_called()


def test_racing_dispatch():
    r = setup_rig()
    r.stop.append(1)

    def submit(_):
        try:
            return run(r)
        except ValueError:
            return "REJECTED"

    with ThreadPoolExecutor(6) as pool:
        outcomes = list(pool.map(submit, range(12)))
    assert outcomes.count("FINISHED") == 1
    r.ecs.run_task.assert_called_once()
