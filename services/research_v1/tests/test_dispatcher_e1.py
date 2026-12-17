"""Offline tests for E1 dispatcher isolation."""

import json
import time
from unittest.mock import Mock, patch

import pytest
from dispatcher_e1 import (
    WORKER_FAMILY,
    Dispatcher,
    handler,
    validate_config,
)

ACCOUNT = "123456789012"
REGION = "ap-southeast-2"
PREFIX = "marstriage-ai-e1-dev"

CONFIG = {
    "jobs_table": f"{PREFIX}-jobs",
    "control_table": f"{PREFIX}-dispatch-control",
    "queue_url": (
        f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/{PREFIX}-inference-jobs"
    ),
    "cluster": (f"arn:aws:ecs:{REGION}:{ACCOUNT}:cluster/{PREFIX}"),
    "task_definition": (
        f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{WORKER_FAMILY}:1"
    ),
    "subnet": "subnet-12345678",
    "security_group": "sg-12345678",
    "assign_public_ip": "DISABLED",
}


def make_dispatcher():
    return Dispatcher(Mock(), Mock(), Mock(), Mock(), CONFIG.copy())


def test_valid_e1_config():
    assert validate_config(CONFIG, ACCOUNT, REGION) == CONFIG


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("jobs_table", "marstriage-ai-dev-jobs"),
        ("control_table", "marstriage-ai-dev-dispatch-control"),
        ("queue_url", "https://example.invalid/e0"),
        ("cluster", "marstriage-ai-dev"),
        (
            "task_definition",
            f"arn:aws:ecs:{REGION}:{ACCOUNT}:"
            "task-definition/marstriage-ai-dev-queue-worker:1",
        ),
        (
            "task_definition",
            f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{WORKER_FAMILY}",
        ),
        ("subnet", ""),
        ("assign_public_ip", ""),
    ],
)
def test_invalid_config(field, value):
    config = {**CONFIG, field: value}

    with pytest.raises(ValueError):
        validate_config(config, ACCOUNT, REGION)


def test_disabled_by_default():
    with (
        patch.dict("os.environ", {}, clear=True),
        patch("dispatcher_e1.boto3") as sdk,
    ):
        assert handler({}, None) == {"state": "DISABLED"}

        assert not sdk.mock_calls


def test_invalid_config_rejected_before_sdk():
    env = {
        "DISPATCH_ENABLED": "true",
        "EXPECTED_ACCOUNT_ID": ACCOUNT,
        "AWS_REGION": REGION,
        "DISPATCH_CONFIG": json.dumps(
            {
                **CONFIG,
                "jobs_table": "marstriage-ai-dev-jobs",
            }
        ),
    }

    with (
        patch.dict("os.environ", env, clear=True),
        patch("dispatcher_e1.boto3") as sdk,
    ):
        with pytest.raises(ValueError):
            handler({}, None)

        assert not sdk.mock_calls


def test_worker_lookup_uses_e1_family():
    dispatcher = make_dispatcher()

    dispatcher.state = Mock(return_value={})

    dispatcher.sqs.get_queue_attributes.return_value = {
        "Attributes": {"ApproximateNumberOfMessages": "1"}
    }

    dispatcher.ecs.list_tasks.return_value = {"taskArns": ["synthetic-existing-task"]}

    assert dispatcher.ensure_worker(0) == ("EXTERNAL_WORKER_ACTIVE")

    args = dispatcher.ecs.list_tasks.call_args.kwargs

    assert args["family"] == WORKER_FAMILY
    assert args["cluster"] == CONFIG["cluster"]

    dispatcher.ecs.run_task.assert_not_called()


def test_saved_request_mismatch_rejected():
    dispatcher = make_dispatcher()

    token = "a" * 32

    request = dispatcher.run_request(token)

    request["cluster"] = "marstriage-ai-dev"

    dispatcher.state = Mock(
        return_value={
            "launch_token": token,
            "launch_at": int(time.time()),
            "launch_request": json.dumps(request),
        }
    )

    with pytest.raises(ValueError):
        dispatcher.ensure_worker(0)

    dispatcher.ecs.run_task.assert_not_called()


def test_foreign_active_task_rejected():
    dispatcher = make_dispatcher()

    dispatcher.state = Mock(
        return_value={
            "active_task": (
                f"arn:aws:ecs:{REGION}:{ACCOUNT}:task/marstriage-ai-dev/" + "a" * 32
            ),
        }
    )

    with pytest.raises(ValueError):
        dispatcher.ensure_worker(0)

    dispatcher.ecs.describe_tasks.assert_not_called()
    dispatcher.ecs.stop_task.assert_not_called()


def test_run_request_isolated():
    dispatcher = make_dispatcher()

    request = dispatcher.run_request("a" * 32)

    assert request["cluster"] == CONFIG["cluster"]

    assert request["taskDefinition"] == (CONFIG["task_definition"])

    assert request["count"] == 1
    assert request["launchType"] == "FARGATE"

    network = request["networkConfiguration"]["awsvpcConfiguration"]

    assert network["subnets"] == [CONFIG["subnet"]]
    assert network["securityGroups"] == [CONFIG["security_group"]]

    assert network["assignPublicIp"] == "DISABLED"
