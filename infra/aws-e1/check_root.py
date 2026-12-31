"""Exercise the root and local module without credentials, state or a registry."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MANIFEST = Path("services/research_v1/packaging/releases/lambda-rc1/zip_report.json")
DIST = Path("artifacts/aws_e1/lambda_packaging/candidates/lambda-rc1/dist")
PREFIX = "marstriage-ai-e1-dev"
ACCOUNT = "000000000000"


def verify(plans):
    def managed(name):
        changes = [r for r in plans[name]["resource_changes"] if r["mode"] == "managed"]
        assert all(r["change"]["actions"] == ["create"] for r in changes)
        return {r["address"]: r["change"]["after"] for r in changes}

    hold = managed("single_hold")
    extra = set(hold) - set(managed("candidate"))
    assert len(extra) == 15 and all(k.startswith("module.activation.") for k in extra)
    for addr, obj in hold.items():
        if "aws_lambda_function." in addr:
            assert obj["reserved_concurrent_executions"] == 0
        if "aws_cloudwatch_event_rule." in addr:
            assert obj["state"] == "DISABLED"
    assert hold['module.integration.aws_apigatewayv2_api.web["e1"]'][
        "disable_execute_api_endpoint"
    ]
    print("HOLD preview", len(extra), "additions, locked functions and disabled rule")
    for mode in ("staged", "open"):
        preview = managed("gateway_" + mode)
        assert set(preview) - set(hold) == {
            'module.integration.aws_apigatewayv2_deployment.web["e1"]'
        }
        assert set(hold) <= set(preview)
        for addr, obj in preview.items():
            if "aws_apigatewayv2_api." in addr:
                assert obj["disable_execute_api_endpoint"] == (mode == "staged")
            elif "aws_apigatewayv2_stage." in addr:
                assert obj["auto_deploy"] is False
            elif "aws_apigatewayv2_deployment." not in addr:
                assert obj == hold[addr], addr
    base, candidate = managed("baseline"), managed("candidate")
    assert len(base) == 25 and not any(k.startswith("module.") for k in base)
    assert set(base) == {k for k in candidate if not k.startswith("module.")}
    added = set(candidate) - set(base)
    assert len(added) == 18
    assert all(k.startswith("module.integration.") for k in added)
    assert Counter(k.split(".")[2] for k in added) == {
        "aws_ecs_cluster": 1,
        "aws_ecs_task_definition": 1,
        "aws_iam_role": 1,
        "aws_iam_role_policy": 1,
        "aws_s3_bucket_cors_configuration": 1,
        "aws_cloudwatch_log_group": 1,
        "aws_apigatewayv2_api": 1,
        "aws_apigatewayv2_authorizer": 1,
        "aws_apigatewayv2_integration": 1,
        "aws_apigatewayv2_route": 9,
    }
    assert {k for k in added if ".aws_iam_role_policy." in k} == {
        'module.integration.aws_iam_role_policy.pull["e1"]'
    }
    assert not any(
        k.startswith(
            (
                "aws_lambda_permission.",
                "aws_ecs_service.",
                "aws_apigatewayv2_stage.",
                "aws_scheduler_schedule.",
            )
        )
        for k in base
    )
    task = candidate['module.integration.aws_ecs_task_definition.worker["e1"]']
    (worker,) = json.loads(task["container_definitions"])
    assert worker["user"] == "10001:10001" and not worker.get("privileged")
    assert worker["image"].endswith(
        "@sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    )
    assert worker["entryPoint"][-1] == (HERE / "integration/guard.py").read_text()
    assert worker["command"] == ["rc8-worker"]
    api = {
        "JOBS_TABLE": PREFIX + "-jobs",
        "REVIEW_TABLE_NAME": PREFIX + "-reviews",
        "ARTIFACTS_BUCKET": PREFIX + "-artifacts-" + ACCOUNT,
        "REVIEWER_OWNERS_JSON": "[]",
    }
    dispatcher = {"DISPATCH_ENABLED": "false"}
    for graph in (base, candidate):
        for fn in ("api", "dispatcher"):
            f = graph["aws_lambda_function." + fn]
            assert f["reserved_concurrent_executions"] == 0 and not f["publish"]
            assert (
                f["source_code_hash"]
                == base["aws_lambda_function." + fn]["source_code_hash"]
            )
        assert graph["aws_lambda_function.api"]["environment"][0]["variables"] == api
        assert (
            graph["aws_lambda_function.dispatcher"]["environment"][0]["variables"]
            == dispatcher
        )
    web = candidate['module.integration.aws_apigatewayv2_api.web["e1"]']
    assert web["disable_execute_api_endpoint"] is True
    role = candidate['module.integration.aws_iam_role.execution["e1"]']
    (trust,) = json.loads(role["assume_role_policy"])["Statement"]
    assert trust["Principal"] == {"Service": "ecs-tasks.amazonaws.com"}
    assert trust["Condition"] == {
        "StringEquals": {"aws:SourceAccount": ACCOUNT},
        "ArnLike": {"aws:SourceArn": f"arn:aws:ecs:ap-southeast-2:{ACCOUNT}:*"},
    }
    policy = candidate['module.integration.aws_iam_role_policy.pull["e1"]']
    token, pull, logs = json.loads(policy["policy"])["Statement"]
    assert token == {
        "Effect": "Allow",
        "Action": ["ecr:GetAuthorizationToken"],
        "Resource": "*",
    }
    assert (
        pull["Resource"]
        == f"arn:aws:ecr:ap-southeast-2:{ACCOUNT}:repository/marstriage-ai/dev/inference"
    )
    assert set(pull["Action"]) == {
        "ecr:BatchGetImage",
        "ecr:GetDownloadUrlForLayer",
        "ecr:BatchCheckLayerAvailability",
    }
    assert (
        logs["Resource"]
        == f"arn:aws:logs:ap-southeast-2:{ACCOUNT}:log-group:/ecs/{PREFIX}/worker:log-stream:rc8/worker/*"
    )
    assert set(logs["Action"]) == {"logs:CreateLogStream", "logs:PutLogEvents"}
    print(
        "Verified 25 baseline resources, 18 additions and locked Lambda environments."
    )


def check(tmp):
    root = tmp / "infra/aws-e1"
    for folder in ("", "integration", "activation"):
        (root / folder).mkdir(parents=True)
        for src in (HERE / folder).glob("*.tf"):
            shutil.copy(src, root / folder)
    shutil.copy(HERE / "integration/guard.py", root / "integration")
    shutil.copy(HERE / ".terraform.lock.hcl", root)
    test = HERE / "tests/root.tftest.hcl"
    assert 'mock_provider "aws"' in test.read_text()
    assert re.findall(r"command\s*=\s*(\w+)", test.read_text()) == [
        "plan"
    ] * test.read_text().count('run "')
    (root / "tests").mkdir()
    shutil.copy(test, root / "tests")
    (tmp / MANIFEST).parent.mkdir(parents=True)
    shutil.copy(REPO / MANIFEST, tmp / MANIFEST)
    archives = Path("artifacts/e1_47")
    (tmp / archives).mkdir(parents=True)
    for component in ("api", "dispatcher", "observer"):
        shutil.copy(REPO / archives / (component + ".zip"), tmp / archives)
    demand = Path("artifacts/e1_73")
    (tmp / demand).mkdir(parents=True)
    for component in ("api", "dispatcher", "observer"):
        shutil.copy(REPO / demand / (component + ".zip"), tmp / demand)
    (tmp / DIST).mkdir(parents=True)
    for name in ("e1-api-arm64-rc1.zip", "e1-dispatcher-arm64-rc1.zip"):
        shutil.copy(REPO / DIST / name, tmp / DIST)
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(tmp),
        CHECKPOINT_DISABLE="1",
        TF_IN_AUTOMATION="1",
        AWS_EC2_METADATA_DISABLED="true",
    )

    def tf(*args):
        return subprocess.run(
            ["terraform", *args],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )

    tf("fmt", "-check", "-recursive")
    tf(
        "init",
        "-no-color",
        "-input=false",
        "-backend=false",
        "-lockfile=readonly",
        "-plugin-dir=" + str(HERE / ".terraform/providers"),
    )
    print(tf("validate", "-no-color").stdout)
    result = tf("test", "-verbose", "-json")
    plans = {}
    for line in result.stdout.splitlines():
        event = json.loads(line)
        if "test_plan" in event:
            plans[event["@testrun"]] = event["test_plan"]
        elif "test_summary" in event or event.get("@level") == "warn":
            print(event["@message"])
    verify(plans)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    with tempfile.TemporaryDirectory() as folder:
        try:
            check(Path(folder))
        except subprocess.CalledProcessError as exc:
            print(exc.stderr)
            for line in exc.stdout.splitlines():
                if line.startswith("{"):
                    event = json.loads(line)
                    if "diagnostic" in event:
                        print(
                            event["diagnostic"]["summary"],
                            event["diagnostic"]["detail"],
                        )
                else:
                    print(line)
            raise SystemExit(exc.returncode) from exc
