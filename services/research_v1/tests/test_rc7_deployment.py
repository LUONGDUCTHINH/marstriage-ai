"""E1 queue worker configuration must reject a mixed deployment before SDK calls."""

from pathlib import Path

import pytest
from aws_job import load_deployment

CONFIG = Path(__file__).resolve().parents[1] / "inference/deployment.json"
ENV = {
    "EXPECTED_ACCOUNT_ID": "000000000000",
    "JOBS_TABLE": "marstriage-ai-e1-dev-jobs",
    "QUEUE_URL": "https://sqs.ap-southeast-2.amazonaws.com/000000000000/marstriage-ai-e1-dev-inference-jobs",
}


def test_e1_target():
    config = load_deployment(CONFIG, ENV)
    assert config["model_bucket"] == "marstriage-ai-e1-dev-artifacts-000000000000"
    assert config["region"] == "ap-southeast-2"
    assert config["model_version"] == "segformer-b0-e1-20261201"


@pytest.mark.parametrize(
    "change",
    [
        {"AWS_REGION": "us-east-1"},
        {"AWS_DEFAULT_REGION": "us-east-1"},
        {"EXPECTED_ACCOUNT_ID": "invalid"},
        {"EXPECTED_ACCOUNT_ID": "111111111111"},
        {"JOBS_TABLE": "marstriage-ai-dev-jobs"},
        {"QUEUE_URL": ENV["QUEUE_URL"].replace("-e1-", "-")},
        {"QUEUE_URL": ENV["QUEUE_URL"].replace("-jobs", "-dlq")},
    ],
)
def test_reject_mixed_targets(change):
    with pytest.raises(ValueError):
        load_deployment(CONFIG, {**ENV, **change})


@pytest.mark.parametrize("key", list(ENV))
def test_reject_missing(key):
    with pytest.raises(ValueError):
        load_deployment(CONFIG, {k: v for k, v in ENV.items() if k != key})


def test_reject_placeholder(tmp_path):
    path = tmp_path / "deployment.json"
    path.write_text("{}")
    with pytest.raises(ValueError):
        load_deployment(path, ENV)
