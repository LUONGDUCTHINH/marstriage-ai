"""Compare the synthetic plan with source contracts without loading Lambda handlers."""

import ast
import json
import runpy
from collections import Counter
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[3] / "services/research_v1"


def literal(filename, name):
    tree = ast.parse((SOURCE / "api" / filename).read_text())
    return next(
        ast.literal_eval(stmt.value)
        for stmt in tree.body
        if isinstance(stmt, ast.Assign) and stmt.targets[0].id == name
    )


def check_candidate(plan):
    resources = [r for r in plan["resource_changes"] if r["mode"] == "managed"]
    assert all(r["change"]["actions"] == ["create"] for r in resources)
    assert Counter(r["type"] for r in resources) == {
        "aws_apigatewayv2_api": 1,
        "aws_apigatewayv2_integration": 1,
        "aws_apigatewayv2_route": 9,
        "aws_apigatewayv2_authorizer": 1,
        "aws_s3_bucket_cors_configuration": 1,
        "aws_ecs_cluster": 1,
        "aws_ecs_task_definition": 1,
        "aws_cloudwatch_log_group": 1,
        "aws_iam_role": 1,
        "aws_iam_role_policy": 1,
    }

    def values(kind):
        return [r["change"]["after"] for r in resources if r["type"] == kind]

    routes = values("aws_apigatewayv2_route")
    assert {r["route_key"] for r in routes} == set(
        literal("web_identity.py", "WEB_ROUTES")
    ) | literal("review_http.py", "ROUTES")
    assert all(
        r["authorization_scopes"] == [literal("web_identity.py", "REQUIRED_SCOPE")]
        for r in routes
    )
    cors = values("aws_s3_bucket_cors_configuration")[0]["cors_rule"][0]
    assert set(cors["allowed_headers"]) == {
        "content-type",
        "if-none-match",
        "x-amz-checksum-sha256",
        "x-amz-server-side-encryption",
    }
    task = values("aws_ecs_task_definition")[0]
    (worker,) = json.loads(task["container_definitions"])
    assert (
        worker["image"]
        == "000000000000.dkr.ecr.ap-southeast-2.amazonaws.com/marstriage-ai/dev/inference@sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    )
    assert worker["user"] == "10001:10001" and worker["readonlyRootFilesystem"]
    assert not worker.get("privileged") and not worker.get("mountPoints")
    assert not task.get("volume") and not worker.get("dependsOn")
    assert worker["linuxParameters"]["capabilities"] == {"add": [], "drop": ["ALL"]}
    assert worker["entryPoint"] == [
        "/usr/local/bin/python",
        "-I",
        "-S",
        "-B",
        "-c",
        Path(__file__).with_name("guard.py").read_text(),
    ]
    assert worker["command"] == ["rc8-worker"]
    env = {item["name"]: item["value"] for item in worker["environment"]}
    assert env["MAX_MESSAGES"] == "1"
    load = runpy.run_path(str(SOURCE / "inference/aws_job.py"))["load_deployment"]
    deployment = load(SOURCE / "inference/deployment.json", env)
    assert (
        deployment["model_bucket"]
        == values("aws_s3_bucket_cors_configuration")[0]["bucket"]
    )
    handoff = plan["output_changes"]["handoff"]["after"]["e1"]
    patch = handoff["dispatcher_environment_patch"]
    config = json.loads(patch["DISPATCH_CONFIG"])
    validate = runpy.run_path(str(SOURCE / "dispatcher/dispatcher_e1.py"))[
        "validate_config"
    ]
    validate(config, patch["EXPECTED_ACCOUNT_ID"], deployment["region"])
    assert config["queue_url"] == env["QUEUE_URL"]
    statements = json.loads(handoff["dispatcher_policy_candidate"])["Statement"]
    assert statements[0]["Resource"] == config["task_definition"]
    assert set(statements[-1]["Resource"]) == {
        task["execution_role_arn"],
        task["task_role_arn"],
    }
    print("Verified 18 resources, 9 web routes, worker and dispatcher contracts.")
