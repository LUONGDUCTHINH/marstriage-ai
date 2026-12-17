import base64
import hashlib
import io
import json
import os
import platform
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

MODE = sys.argv[1]
PACKAGE = Path("/package").resolve()

assert platform.machine() == "aarch64"
assert sys.version_info[:2] == (3, 13)

sys.path.insert(0, str(PACKAGE))

ISSUER = "https://identity.example.invalid/e1"
CLIENT = "synthetic-client"
SUBJECT = "synthetic-reviewer"
OWNER = f"cognito:{ISSUER}:{SUBJECT}"

JOB = "a" * 32
TOKEN = "b" * 32

BUCKET = "synthetic-e1-artifacts"
JOBS = "synthetic-e1-jobs"
REVIEWS = "synthetic-e1-reviews"

CTX = SimpleNamespace(
    aws_request_id="synthetic-runtime-test",
    get_remaining_time_in_millis=lambda: 30000,
)

os.environ.update(
    {
        "AWS_REGION": "ap-southeast-2",
        "AWS_DEFAULT_REGION": "ap-southeast-2",
        "AWS_ACCESS_KEY_ID": "SYNTHETICACCESSKEY",
        "AWS_SECRET_ACCESS_KEY": "synthetic-secret-key",
        "AWS_EC2_METADATA_DISABLED": "true",
        "JOBS_TABLE": JOBS,
        "ARTIFACTS_BUCKET": BUCKET,
        "REVIEW_TABLE_NAME": REVIEWS,
        "REVIEWER_OWNERS_JSON": json.dumps([OWNER]),
    }
)

for name in (
    "AWS_SESSION_TOKEN",
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
    "COGNITO_ISSUER",
    "COGNITO_CLIENT_ID",
):
    os.environ.pop(name, None)

checks = []


def passed(name):
    checks.append(name)
    print("PASS:", name)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def event(route, subject=SUBJECT, body=None):
    return {
        "version": "2.0",
        "routeKey": route,
        "requestContext": {
            "routeKey": route,
            "http": {
                "method": route.split(" ", 1)[0],
            },
            "authorizer": {
                "jwt": {
                    "claims": {
                        "iss": ISSUER,
                        "client_id": CLIENT,
                        "token_use": "access",
                        "sub": subject,
                        "scope": "marstriage-api/jobs.access",
                    }
                }
            },
        },
        "pathParameters": {"job_id": JOB},
        "body": json.dumps(body) if body else None,
    }


def invoke(handler, request, expected):
    result = handler(request, CTX)

    assert result["statusCode"] == expected, result
    assert result["headers"]["cache-control"] == "no-store"

    return json.loads(result["body"])


def check_origin(module):
    assert Path(module.__file__).resolve().is_relative_to(PACKAGE)


if MODE == "api-unconfigured":
    import review_lambda

    check_origin(review_lambda)

    invoke(
        review_lambda.handler,
        event("GET /web/jobs/{job_id}"),
        503,
    )

    passed("identity_unconfigured_fail_closed")


elif MODE == "api":
    os.environ.update(
        {
            "COGNITO_ISSUER": ISSUER,
            "COGNITO_CLIENT_ID": CLIENT,
        }
    )

    import handler as job_api
    import job_results
    import review_backend
    import review_lambda
    from botocore.stub import Stubber
    from PIL import Image

    for module in (
        job_api,
        job_results,
        review_backend,
        review_lambda,
        Image,
    ):
        check_origin(module)

    handler = review_lambda.handler

    assert callable(handler)
    passed("api_entrypoint_import")

    # Reject legacy and unauthenticated invocations.
    invoke(handler, event("GET /jobs/{job_id}"), 404)
    passed("legacy_route_blocked")

    request = event("GET /web/jobs/{job_id}")
    request["requestContext"].pop("authorizer")

    invoke(handler, request, 403)
    passed("missing_authorizer_blocked")

    request = event("GET /web/jobs/{job_id}")

    request["requestContext"]["authorizer"]["jwt"]["claims"]["client_id"] = (
        "wrong-client"
    )

    invoke(handler, request, 403)
    passed("wrong_client_blocked")

    request = event("GET /web/jobs/{job_id}")

    request["requestContext"]["authorizer"]["jwt"]["claims"]["scope"] = (
        "unrelated-scope"
    )

    invoke(handler, request, 403)
    passed("missing_scope_blocked")

    table = Mock()

    with patch.object(job_api, "TABLE", table):
        upload_data = b"synthetic-image"
        digest = sha(upload_data)

        body = {
            "request_id": JOB,
            "content_type": "image/png",
            "size_bytes": len(upload_data),
            "sha256": digest,
        }

        # Real Job API and real SDK presigned URL.
        result = invoke(
            handler,
            event("POST /web/jobs", body=body),
            200,
        )

        assert result["status"] == "UPLOAD_PENDING"

        upload = result["upload"]

        assert upload["method"] == "PUT"
        assert upload["expires_in_seconds"] == 600
        assert upload["headers"]["If-None-Match"] == "*"

        query = parse_qs(urlparse(upload["url"]).query)

        assert query["X-Amz-Expires"] == ["600"]

        signed_headers = query["X-Amz-SignedHeaders"][0].split(";")

        assert "if-none-match" in signed_headers
        assert "x-amz-checksum-sha256" in signed_headers
        assert "x-amz-server-side-encryption" in signed_headers

        item = table.put_item.call_args.kwargs["Item"]

        assert item["owner"] == OWNER
        assert item["status"] == "UPLOAD_PENDING"

        assert (
            table.put_item.call_args.kwargs["ConditionExpression"]
            == "attribute_not_exists(job_id)"
        )

        passed("job_create_and_signed_upload")

        table.get_item.return_value = {"Item": item}

        result = invoke(
            handler,
            event("GET /web/jobs/{job_id}"),
            200,
        )

        assert result["job_id"] == JOB
        assert "owner" not in result
        assert "checksum_sha256" not in result

        passed("job_read_and_owner_redaction")

        invoke(
            handler,
            event(
                "GET /web/jobs/{job_id}",
                subject="other-user",
            ),
            404,
        )

        passed("cross_owner_job_access_blocked")

        # Real complete-upload logic, synthetic S3 metadata.
        checksum = base64.b64encode(bytes.fromhex(digest)).decode()

        head = {
            "ContentLength": len(upload_data),
            "ChecksumSHA256": checksum,
            "ContentType": "image/png",
            "VersionId": "input-v1",
        }

        with patch.object(
            job_api.S3,
            "head_object",
            return_value=head,
        ) as mocked_head:
            result = invoke(
                handler,
                event("POST /web/jobs/{job_id}/complete-upload"),
                200,
            )

            assert result["status"] == "UPLOADED"
            assert result["input_version_id"] == "input-v1"

            mocked_head.assert_called_once_with(
                Bucket=BUCKET,
                Key=item["input_key"],
                ChecksumMode="ENABLED",
            )

        update = table.update_item.call_args.kwargs

        assert update["ExpressionAttributeValues"][":v"] == "input-v1"

        assert update["ExpressionAttributeValues"][":owner"] == OWNER

        passed("upload_completion_version_persistence")

        # Synthetic inference manifest.
        execution = f"{JOB}-{TOKEN}"
        key = f"predictions/{execution}/completed.json"

        records = {
            name: {
                "key": f"predictions/{execution}/{name}",
                "version_id": "artifact-v1",
                "sha256": "1" * 64,
                "size_bytes": 100,
            }
            for name in job_results.E1_FILE_TYPES
        }

        marker = {
            "status": "SUCCEEDED",
            "job_id": execution,
            "input_key": item["input_key"],
            "input_version_id": "input-v1",
            "input_sha256": digest,
            "model_version": job_results.E1_VERSION,
            "outputs": records,
        }

        raw = json.dumps(marker).encode()

        completed = {
            **item,
            "status": "SUCCEEDED",
            "model_version": job_results.E1_VERSION,
            "input_version_id": "input-v1",
            "result_bucket": BUCKET,
            "result_key": key,
            "result_version_id": "manifest-v1",
            "result_sha256": sha(raw),
        }

        table.get_item.return_value = {"Item": completed}

        route = "GET /web/jobs/{job_id}/results"

        with patch.object(
            job_api.S3,
            "get_object",
            return_value={
                "Body": io.BytesIO(raw),
                "VersionId": "manifest-v1",
            },
        ) as read:
            result = invoke(handler, event(route), 200)

            read.assert_called_once_with(
                Bucket=BUCKET,
                Key=key,
                VersionId="manifest-v1",
            )

        assert len(result["files"]) == 13

        for record in result["files"].values():
            query = parse_qs(urlparse(record["url"]).query)

            assert query["versionId"] == ["artifact-v1"]
            assert query["X-Amz-Expires"] == ["300"]

        passed("pinned_manifest_and_13_signed_links")

        with patch.object(job_api.S3, "get_object") as read:
            invoke(
                handler,
                event(route, subject="other-user"),
                404,
            )

            read.assert_not_called()

        passed("cross_owner_results_blocked_before_s3")

        with patch.object(job_api.S3, "get_object") as read:
            completed["model_version"] = "unknown-model"

            invoke(handler, event(route), 409)

            read.assert_not_called()

            completed["model_version"] = job_results.E1_VERSION

        passed("unsupported_model_blocked_before_s3")

    # Actual review authorization.
    invoke(
        handler,
        event("GET /web/reviews", subject="other-user"),
        403,
    )

    passed("reviewer_entitlement_enforced")

    # Actual owner-index query using SDK Stubber.
    with Stubber(review_lambda.store.client) as stub:
        stub.add_response(
            "query",
            {
                "Items": [],
                "Count": 0,
                "ScannedCount": 0,
            },
            {
                "TableName": REVIEWS,
                "IndexName": "review-owner-index",
                "KeyConditionExpression": "review_owner = :o",
                "ExpressionAttributeValues": {
                    ":o": {"S": OWNER},
                },
                "Limit": 20,
            },
        )

        result = invoke(
            handler,
            event("GET /web/reviews"),
            200,
        )

        assert result["items"] == []
        assert result["scope"] == "owner_registered_only"

        stub.assert_no_pending_responses()

    passed("review_queue_owner_scoped_query")

    # Actual hardened PNG validation.
    buffer = io.BytesIO()

    Image.new("L", (256, 256), 1).save(
        buffer,
        format="PNG",
    )

    review_backend.validate_mask(buffer.getvalue())

    passed("png_mask_validation")

    buffer = io.BytesIO()

    Image.new("RGB", (256, 256)).save(
        buffer,
        format="JPEG",
    )

    with patch.object(review_backend.Image, "open") as decoder:
        try:
            review_backend.validate_mask(buffer.getvalue())
        except review_backend.ReviewError as exc:
            assert exc.status == 400
        else:
            raise AssertionError("JPEG accepted")

        decoder.assert_not_called()

    passed("non_png_rejected_before_decoder")


elif MODE == "dispatcher":
    import dispatcher_e1 as dispatcher

    check_origin(dispatcher)

    passed("dispatcher_entrypoint_import")

    os.environ.pop("DISPATCH_ENABLED", None)

    with (
        patch.object(dispatcher.boto3, "resource") as db,
        patch.object(dispatcher.boto3, "client") as client,
    ):
        result = dispatcher.handler({}, CTX)

        assert result == {"state": "DISABLED"}
        db.assert_not_called()
        client.assert_not_called()

    passed("dispatcher_disabled_without_sdk_calls")

    account = "123456789012"
    prefix = "marstriage-ai-e1-dev"

    config = {
        "jobs_table": f"{prefix}-jobs",
        "control_table": f"{prefix}-dispatch-control",
        "queue_url": (
            "https://sqs.ap-southeast-2.amazonaws.com/"
            f"{account}/{prefix}-inference-jobs"
        ),
        "cluster": (f"arn:aws:ecs:ap-southeast-2:{account}:cluster/{prefix}"),
        "task_definition": (
            f"arn:aws:ecs:ap-southeast-2:{account}:"
            f"task-definition/{prefix}-queue-worker:1"
        ),
        "subnet": "subnet-12345678",
        "security_group": "sg-12345678",
        "assign_public_ip": "DISABLED",
    }

    os.environ.update(
        {
            "DISPATCH_ENABLED": "true",
            "EXPECTED_ACCOUNT_ID": account,
            "DISPATCH_CONFIG": json.dumps(
                {
                    **config,
                    "jobs_table": "foreign-jobs-table",
                }
            ),
        }
    )

    with (
        patch.object(dispatcher.boto3, "resource") as db,
        patch.object(dispatcher.boto3, "client") as client,
    ):
        try:
            dispatcher.handler({}, CTX)
        except ValueError:
            pass
        else:
            raise AssertionError("Foreign config accepted")

        db.assert_not_called()
        client.assert_not_called()

    passed("foreign_config_rejected_before_sdk")

    os.environ["DISPATCH_CONFIG"] = json.dumps(config)

    database = Mock()
    jobs = Mock()
    control = Mock()
    sqs = Mock()
    ecs = Mock()

    database.Table.side_effect = [jobs, control]

    control.get_item.return_value = {"Item": {"paused": True}}

    with (
        patch.object(
            dispatcher.boto3,
            "resource",
            return_value=database,
        ),
        patch.object(
            dispatcher.boto3,
            "client",
            side_effect=[sqs, ecs],
        ),
    ):
        result = dispatcher.handler(
            {"dry_run": True},
            CTX,
        )

    assert result == {
        "state": "DRY_RUN",
        "paused": True,
    }

    control.get_item.assert_called_once_with(
        Key={"name": "dispatcher"},
        ConsistentRead=True,
    )

    assert len(control.mock_calls) == 1
    assert not jobs.mock_calls
    assert not sqs.mock_calls
    assert not ecs.mock_calls

    passed("dispatcher_dry_run_read_only")

else:
    raise ValueError(f"Unknown test mode: {MODE}")

print(
    json.dumps(
        {
            "mode": MODE,
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "passed": len(checks),
            "checks": checks,
            "status": "PASS",
        }
    )
)

print("APPLICATION RUNTIME SMOKE: PASS")
