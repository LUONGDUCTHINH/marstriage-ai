import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from unittest.mock import Mock

import controlled
import pytest
import single_api
import web_identity
from dispatcher_e1 import Dispatcher
from emergency import token_for

JOB = "3" * 32
OWNER = "cognito:https://login.invalid:user"
DIGEST = hashlib.sha256(OWNER.encode()).hexdigest()
CLUSTER = "arn:aws:ecs:ap-southeast-2:000000000000:cluster/marstriage-ai-e1-dev"
TASK = CLUSTER.replace(":cluster/", ":task/") + "/" + JOB


class Rig:
    def __init__(self):
        self.time = 0
        self.stop = []
        self.lock = Lock()
        self.spent = False
        self.ecs = Mock()
        self.queue = Mock()
        self.queue.get_queue_attributes.return_value = {
            "Attributes": dict.fromkeys(controlled.COUNTS, "0")
        }
        self.ecs.list_tasks.return_value = {"taskArns": []}
        self.ecs.run_task.return_value = {"tasks": [{"taskArn": TASK}]}
        self.ecs.describe_tasks.side_effect = lambda **kw: {
            "tasks": [
                {
                    "taskArn": TASK,
                    "clusterArn": CLUSTER,
                    "startedBy": token_for(JOB),
                    "taskDefinitionArn": "revision",
                    "launchType": "FARGATE",
                    "lastStatus": "STOPPED" if self.stop else "RUNNING",
                }
            ]
        }
        self.ecs.stop_task.side_effect = self.stopping
        self.d = Dispatcher(
            Mock(),
            Mock(),
            self.queue,
            self.ecs,
            dict(
                cluster=CLUSTER,
                queue_url="fixture",
                task_definition="revision",
                subnet="subnet",
                security_group="sg",
                assign_public_ip="ENABLED",
            ),
        )
        self.beat = dict(
            job_id=JOB, watch_revision="revision", watch_at=0, valid_until=720
        )
        self.d.control.get_item.return_value = {"Item": self.beat}
        self.d.control.update_item.side_effect = self.consume
        self.item = dict(
            job_id=JOB,
            status="UPLOADED",
            owner=OWNER,
            input_key=f"inputs/jobs/{JOB}/image.png",
            input_version_id="v1",
            sha256="a" * 64,
        )
        self.d.jobs.get_item.return_value = {"Item": self.item}
        self.context = Mock()
        self.context.get_remaining_time_in_millis.side_effect = lambda: (
            780000 - self.time * 1000
        )

    def consume(
        self, Key, ConditionExpression, UpdateExpression, ExpressionAttributeValues
    ):
        with self.lock:
            assert Key == {"name": "e1-single"}
            if "active_task" in UpdateExpression:
                assert self.spent and ExpressionAttributeValues[":a"] == TASK
                return
            assert "valid_until=:expiry" in ConditionExpression
            assert "watch_revision=:revision" in UpdateExpression
            assert "attribute_not_exists(launch_token)" in ConditionExpression
            assert (
                "phase=:armed" in ConditionExpression
                and "phase=:spent" in UpdateExpression
            )
            assert ExpressionAttributeValues[":end"] == self.time + 720
            if self.spent:
                raise ValueError("spent")
            self.spent = True

    def stopping(self, **kw):
        assert kw["task"] == TASK and kw["cluster"] == CLUSTER
        self.stop.append(self.time)

    def wait(self, n):
        self.time += n

    def run(self):
        return controlled.execute(
            self.d,
            JOB,
            DIGEST,
            self.context,
            lambda: self.time,
            lambda: self.time,
            self.wait,
        )


def test_hold(monkeypatch):
    monkeypatch.delenv("DISPATCH_ENABLED", raising=False)
    monkeypatch.delenv("SINGLE_API_ENABLED", raising=False)
    assert controlled.handler({}, None) == {"state": "HOLD"}
    assert single_api.handler({}, None)["statusCode"] == 503


def test_stop_boundary():
    r = Rig()
    assert r.run()["state"] == "STOPPED"
    assert r.stop == [630]
    assert r.ecs.run_task.call_args.kwargs["count"] == 1
    assert (
        json.loads(r.queue.send_message.call_args.kwargs["MessageBody"])["job_id"]
        == JOB
    )
    r.d.jobs.scan.assert_not_called()


def test_concurrent():
    r = Rig()
    r.ecs.describe_tasks.side_effect = lambda **kw: {
        "tasks": [dict(taskArn=TASK, lastStatus="STOPPED")]
    }

    def attempt(_):
        try:
            return r.run()["state"]
        except ValueError:
            return "denied"

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(attempt, range(12)))
    assert results.count("STOPPED") == 1
    r.ecs.run_task.assert_called_once()
    r.queue.send_message.assert_called_once()
    assert not r.stop


@pytest.mark.parametrize(
    "key,value",
    [
        ("job_id", "other"),
        ("owner", "other"),
        ("input_version_id", "null"),
        ("status", "QUEUED"),
        ("sha256", ""),
    ],
)
def test_bad_job(key, value):
    r = Rig()
    r.item[key] = value
    with pytest.raises(ValueError):
        r.run()
    assert not r.spent


@pytest.mark.parametrize("key", controlled.COUNTS)
def test_queue(key):
    r = Rig()
    r.queue.get_queue_attributes.return_value["Attributes"][key] = "1"
    with pytest.raises(ValueError):
        r.run()
    assert not r.spent


def test_busy():
    r = Rig()
    r.ecs.list_tasks.return_value = {"taskArns": [TASK]}
    with pytest.raises(ValueError):
        r.run()
    assert not r.spent


def test_send_timeout():
    r = Rig()
    r.queue.send_message.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        r.run()
    with pytest.raises(ValueError):
        r.run()
    r.queue.send_message.assert_called_once()
    r.ecs.run_task.assert_not_called()


@pytest.mark.parametrize("found", [True, False])
def test_lost_launch(found):
    r = Rig()
    r.ecs.run_task.side_effect = TimeoutError
    r.ecs.list_tasks.side_effect = lambda **kw: {
        "taskArns": [TASK] if found and "startedBy" in kw else []
    }
    assert r.run()["state"] == ("STOPPED" if found else "UNCONFIRMED_HOLD")
    assert r.time == (630 if found else 720)
    r.ecs.run_task.assert_called_once()


def test_missing_confirmation():
    r = Rig()
    r.ecs.describe_tasks.side_effect = TimeoutError
    assert r.run()["state"] == "UNCONFIRMED_HOLD"
    assert r.time == 720 and r.stop == [630]


def test_stop_failure():
    r = Rig()
    r.ecs.stop_task.side_effect = TimeoutError
    assert r.run()["state"] == "UNCONFIRMED_HOLD"
    assert r.time == 720 and r.ecs.stop_task.call_count > 1


def test_api(monkeypatch):
    monkeypatch.setenv("SINGLE_API_ENABLED", "true")
    monkeypatch.setenv("APPROVED_JOB", JOB)
    monkeypatch.setenv("OWNER_DIGEST", DIGEST)
    monkeypatch.setattr(web_identity, "EXPECTED_ISSUER", "https://login.invalid")
    monkeypatch.setattr(web_identity, "EXPECTED_CLIENT_ID", "offline")
    mock = Mock()
    monkeypatch.setitem(sys.modules, "review_lambda", mock)
    claims = dict(
        iss=web_identity.EXPECTED_ISSUER,
        client_id="offline",
        sub="user",
        token_use="access",
        scope=web_identity.REQUIRED_SCOPE,
    )
    event = dict(
        routeKey="POST /web/jobs",
        requestContext={"authorizer": {"jwt": {"claims": claims}}},
        body=json.dumps({"request_id": JOB}),
    )
    single_api.handler(event, None)
    mock.handler.assert_called_once()
    event["body"] = '{"request_id":"other"}'
    assert single_api.handler(event, None)["statusCode"] == 403
    event.update(routeKey="GET /web/jobs/{job_id}", pathParameters={"job_id": JOB})
    claims["sub"] = "other"
    assert single_api.handler(event, None)["statusCode"] == 403
    mock.handler.assert_called_once()


def test_record_changed_before_launch():
    r = Rig()
    r.d.jobs.get_item.side_effect = [
        {"Item": r.item},
        {"Item": dict(r.item, status="RUNNING")},
    ]
    with pytest.raises(ValueError):
        r.run()
    assert r.spent
    r.ecs.run_task.assert_not_called()


def test_clock_jump_never_reports_success():
    r = Rig()

    def delayed(**kw):
        r.time = 721
        raise TimeoutError

    r.ecs.describe_tasks.side_effect = delayed
    assert r.run()["state"] == "UNCONFIRMED_HOLD"
    assert r.stop == [721]


def test_short_budget():
    r = Rig()
    r.context.get_remaining_time_in_millis.side_effect = lambda: 749999
    with pytest.raises(ValueError):
        r.run()
    assert not r.spent


def test_ambiguous_recovery():
    r = Rig()
    r.ecs.run_task.side_effect = TimeoutError
    r.ecs.list_tasks.side_effect = [{"taskArns": []}, {"taskArns": [TASK, TASK + "b"]}]
    assert r.run()["state"] == "AMBIGUOUS_HOLD"
    r.ecs.stop_task.assert_not_called()
    r.ecs.run_task.assert_called_once()


@pytest.mark.parametrize(
    "change",
    [
        {"watch_at": -76},
        {"watch_at": 1},
        {"valid_until": 0},
        {"watch_revision": "rc0"},
        {"job_id": "other"},
    ],
)
def test_missing_watch(change):
    r = Rig()
    r.beat.update(change)
    with pytest.raises(ValueError):
        r.run()
    assert not r.spent
    r.queue.send_message.assert_not_called()


def watch(r, **extra):
    from emergency import observe

    row = dict(
        job_id=JOB,
        phase="SPENT",
        watch_revision="revision",
        admitted_at=0,
        stop_by=720,
        launch_token=token_for(JOB),
    )
    row.update(extra)
    r.d.control.get_item.return_value = {"Item": row}
    return observe(
        r.d.control, r.ecs, JOB, CLUSTER, "revision", r.context, lambda: r.time, r.wait
    )


def test_watch_armed():
    r = Rig()
    r.d.control.update_item.side_effect = None
    assert watch(r, phase="ARMED", valid_until=301) == "WATCHING"
    assert r.d.control.update_item.call_args.kwargs["Key"] == {"name": "e1-watch"}
    r.ecs.run_task.assert_not_called()


@pytest.mark.parametrize("saved", [False, True])
def test_independent_stop(saved):
    r = Rig()
    r.time = 600
    r.ecs.list_tasks.return_value = {"taskArns": [TASK]}
    assert watch(r, active_task=TASK if saved else None) == "STOPPED"
    assert r.stop == [630]
    r.ecs.run_task.assert_not_called()
    r.queue.send_message.assert_not_called()


def test_delayed_discovery():
    r = Rig()
    r.time = 718
    r.ecs.list_tasks.side_effect = [{"taskArns": []}, {"taskArns": [TASK]}]
    assert watch(r) == "STOPPED"
    assert r.stop == [721]


@pytest.mark.parametrize(
    "field", ["taskArn", "clusterArn", "taskDefinitionArn", "startedBy", "launchType"]
)
def test_foreign_task(field):
    r = Rig()
    r.time = 700
    response = r.ecs.describe_tasks.side_effect()
    response["tasks"][0][field] = "foreign"
    r.ecs.describe_tasks.side_effect = None
    r.ecs.describe_tasks.return_value = response
    assert watch(r, active_task=TASK) == "INVALID_HOLD"
    assert not r.stop


def test_watch_ambiguous():
    r = Rig()
    r.time = 701
    r.ecs.list_tasks.return_value = {"taskArns": [TASK, TASK]}
    assert watch(r) == "AMBIGUOUS_HOLD"
    assert not r.stop


def test_watch_no_confirmation():
    r = Rig()
    r.time = 630
    r.ecs.describe_tasks.return_value = r.ecs.describe_tasks.side_effect()
    r.ecs.describe_tasks.side_effect = None
    assert watch(r, active_task=TASK) == "UNCONFIRMED_HOLD"
    assert r.stop == [630]


def test_watch_already_stopped():
    r = Rig()
    r.time = 710
    response = r.ecs.describe_tasks.side_effect()
    response["tasks"][0]["lastStatus"] = "STOPPED"
    r.ecs.describe_tasks.side_effect = None
    r.ecs.describe_tasks.return_value = response
    assert watch(r, active_task=TASK) == "STOPPED"
    assert not r.stop


@pytest.mark.parametrize(
    "case", ["ok", "lost", "stale", "missing", "changed", "denied", "duplicate"]
)
def test_operator_handoff(case):
    from admission import handoff
    from emergency import observe

    r = Rig()
    rows = {}
    control = Mock()

    def put(Item, ConditionExpression, ExpressionAttributeNames):
        assert (
            ConditionExpression == "attribute_not_exists(#n)"
            and ExpressionAttributeNames == {"#n": "name"}
        )
        if Item["name"] in rows:
            raise ValueError("already armed")
        rows[Item["name"]] = Item.copy()

    def beat(Key, ExpressionAttributeValues, **kw):
        v = ExpressionAttributeValues
        rows[Key["name"]] = dict(
            job_id=v[":j"],
            watch_revision=v[":r"],
            valid_until=v[":v"],
            watch_at=-1 if case == "stale" else v[":n"],
        )

    control.put_item.side_effect = put
    control.get_item.side_effect = lambda Key, ConsistentRead: {
        "Item": rows.get(Key["name"], {})
    }
    control.update_item.side_effect = beat

    def wait(n):
        r.wait(n)
        if case != "missing":
            assert (
                observe(
                    control,
                    r.ecs,
                    JOB,
                    CLUSTER,
                    "revision",
                    r.context,
                    lambda: r.time,
                    r.wait,
                )
                == "WATCHING"
            )
        if case == "changed":
            r.item["sha256"] = "b" * 64

    if case == "duplicate":
        rows["e1-single"] = {"phase": "SPENT"}

    def launch(event):
        assert event == {"job_id": JOB}
        if case == "lost":
            raise TimeoutError
        r.beat = rows["e1-watch"]
        return r.run()["state"]

    send = Mock(side_effect=launch)
    result = handoff(
        r.d.jobs,
        control,
        send,
        approval=dict(
            approved=case != "denied",
            job=JOB,
            owner_digest=DIGEST,
            input_sha="a" * 64,
            input_version="v1",
            valid_until=120,
        ),
        revision="revision",
        clock=lambda: r.time,
        wait=wait,
    )
    assert send.call_count == int(case in ("ok", "lost"))
    assert (
        result
        == {
            "ok": "STOPPED",
            "lost": "UNCONFIRMED_HOLD",
            "stale": "CONFLICT_HOLD",
            "missing": "EXPIRED_HOLD",
            "changed": "CONFLICT_HOLD",
            "denied": "INVALID_HOLD",
            "duplicate": "UNCONFIRMED_HOLD",
        }[case]
    )
    if case == "ok":
        assert r.stop == [632]


@pytest.mark.parametrize("case", ["timeout", "error", "ok", "retry"])
def test_dispatch_port(case):
    from admission import dispatcher_port

    client = Mock()
    client.meta.endpoint_url = "https://lambda.ap-southeast-2.amazonaws.com"
    client.meta.config.region_name = "ap-southeast-2"
    client.meta.config.retries = {"total_max_attempts": 2 if case == "retry" else 1}
    client.meta.config.read_timeout = 810
    if case == "retry":
        with pytest.raises(ValueError):
            dispatcher_port(client, "0" * 12)
        client.invoke.assert_not_called()
        return
    port = dispatcher_port(client, "0" * 12)
    payload = Mock()
    payload.read.return_value = b'{"state":"STOPPED"}'
    client.invoke.return_value = dict(StatusCode=200, Payload=payload)
    if case == "error":
        client.invoke.return_value["FunctionError"] = "Unhandled"
    if case == "timeout":
        client.invoke.side_effect = TimeoutError
    assert port({"job_id": JOB}) == ("STOPPED" if case == "ok" else "UNCONFIRMED_HOLD")
    assert port({"job_id": JOB}) == "INVALID_HOLD"
    client.invoke.assert_called_once()
    assert client.invoke.call_args.kwargs["InvocationType"] == "RequestResponse"
