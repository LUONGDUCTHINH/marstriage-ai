import base64
import copy
import io
import json
import tempfile
from pathlib import Path

from PIL import Image
from review_backend import MODEL_VERSION, ReviewError, ReviewService, S3Masks, digest
from review_http import create_handler
from review_queue import IndexedSQLiteStore
from web_identity import (
    EXPECTED_CLIENT_ID,
    EXPECTED_ISSUER,
    REQUIRED_SCOPE,
    get_web_owner,
)


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.reads = 0
        self.links = []

    def put_object(self, Bucket, Key, Body, **kw):
        if (Bucket, Key) in self.objects:
            from botocore.exceptions import ClientError

            raise ClientError(
                {"Error": {"Code": "PreconditionFailed", "Message": "exists"}},
                "PutObject",
            )
        self.objects[Bucket, Key] = bytes(Body)
        return {"VersionId": "v1"}

    def get_object(self, Bucket, Key, VersionId=None):
        self.reads += 1
        assert VersionId in (None, "v1")
        return {"Body": io.BytesIO(self.objects[Bucket, Key]), "VersionId": "v1"}

    def head_object(self, **kw):
        return {"VersionId": "v1"}

    def generate_presigned_url(self, op, **kw):
        self.links.append(kw)
        return "https://example.invalid/signed"


def run_tests(marker_template, result_template):
    tests = {}
    s3 = FakeS3()
    jobs = {}
    bucket = "offline"

    def owner(sub):
        return f"cognito:{EXPECTED_ISSUER}:{sub}"

    buf = io.BytesIO()
    Image.new("L", (256, 256), 1).save(buf, format="PNG")
    mask = buf.getvalue()

    def fixture(i, sub="a", flagged=True):
        job = f"{i:032x}"
        ex = job + "-" + "b" * 32
        marker = copy.deepcopy(marker_template)
        result = copy.deepcopy(result_template)
        marker["job_id"] = ex
        marker["input_key"] = f"inputs/jobs/{job}/image.png"
        result["uncertainty_top10_mean_entropy"] = 0.8 if flagged else 0.1
        result["review_required"] = flagged
        for name, rec in marker["outputs"].items():
            rec["key"] = f"predictions/{ex}/{name}"
        for name, data in {
            "result.json": json.dumps(result).encode(),
            "mask_ids.png": mask,
        }.items():
            rec = marker["outputs"][name]
            rec.update(version_id="v1", sha256=digest(data), size_bytes=len(data))
            s3.put_object(Bucket=bucket, Key=rec["key"], Body=data)
        key = f"predictions/{ex}/completed.json"
        marker_bytes = json.dumps(marker).encode()
        s3.put_object(Bucket=bucket, Key=key, Body=marker_bytes)
        jobs[job] = {
            "job_id": job,
            "owner": owner(sub),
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
        return job

    def load(job, who):
        if job not in jobs or jobs[job]["owner"] != who:
            raise ReviewError(404, "Not found")
        return copy.deepcopy(jobs[job])

    with tempfile.TemporaryDirectory() as td:
        store = IndexedSQLiteStore(Path(td) / "review.db")
        service = ReviewService(store, S3Masks(s3, bucket), load, s3, bucket)
        handler = create_handler(
            service,
            get_web_owner,
            {owner("a"), owner("b")}.__contains__,
            store.list_states,
            lambda e, c: {"statusCode": 204, "body": ""},
        )
        route = " /web/jobs/{job_id}/review"
        a = fixture(1)
        b = fixture(2, flagged=False)
        c = fixture(3, "b")
        d = fixture(4)

        def call(
            name,
            job=a,
            sub="a",
            body=None,
            q=None,
            claims=True,
            over=None,
            encoded=False,
        ):
            e = {
                "routeKey": name,
                "pathParameters": {"job_id": job},
                "queryStringParameters": q,
                "requestContext": {
                    "authorizer": {
                        "jwt": {
                            "claims": {
                                "iss": EXPECTED_ISSUER,
                                "client_id": EXPECTED_CLIENT_ID,
                                "token_use": "access",
                                "sub": sub,
                                "scope": REQUIRED_SCOPE,
                            }
                        }
                    }
                }
                if claims
                else {},
            }
            if over:
                e["requestContext"]["authorizer"]["jwt"]["claims"].update(over)
            if body is not None:
                e["body"] = body if isinstance(body, str) else json.dumps(body)
            if encoded:
                e["body"] = base64.b64encode(e["body"].encode()).decode()
                e["isBase64Encoded"] = True
            r = handler(e)
            return r["statusCode"], json.loads(r["body"]) if r["body"] else None

        def check(name, condition):
            assert condition, name
            tests[name] = True

        req = {"request_id": "c" * 32, "expected_revision": 0, "decision": "APPROVE"}
        reads = s3.reads
        check(
            "missing_auth",
            call("GET" + route, claims=False)[0] == 403 and s3.reads == reads,
        )
        check("wrong_issuer", call("GET" + route, over={"iss": "bad"})[0] == 403)
        check("wrong_scope", call("GET" + route, over={"scope": "bad"})[0] == 403)
        check("wrong_client", call("GET" + route, over={"client_id": "bad"})[0] == 403)
        check(
            "entitlement_required",
            call("GET" + route, sub="viewer")[0] == 403 and s3.reads == reads,
        )
        check(
            "cross_owner", call("GET" + route, sub="b")[0] == 404 and s3.reads == reads
        )
        check("register_flagged", call("GET" + route)[1]["status"] == "PENDING")
        check(
            "register_unflagged", call("GET" + route, b)[1]["status"] == "NOT_FLAGGED"
        )
        check("other_owner_register", call("GET" + route, c, sub="b")[0] == 200)
        check("queue_isolation", len(call("GET /web/reviews")[1]["items"]) == 2)
        page = call("GET /web/reviews", q={"limit": "1"})[1]
        check(
            "queue_pagination",
            len(page["items"]) == 1
            and len(
                call(
                    "GET /web/reviews", q={"limit": "1", "cursor": page["next_cursor"]}
                )[1]["items"]
            )
            == 1,
        )
        check("bad_cursor", call("GET /web/reviews", q={"cursor": "bad"})[0] == 400)
        check(
            "identity_in_body_rejected",
            call("POST" + route, body={**req, "owner": "b"})[0] == 400,
        )
        check(
            "duplicate_fields",
            call("POST" + route, body='{"decision":"APPROVE","decision":"REJECT"}')[0]
            == 400,
        )
        check(
            "approve",
            call("POST" + route, body=req, encoded=True)[1]["decision"] == "APPROVE",
        )
        check(
            "idempotent",
            call("POST" + route, body=req)[0] == 200
            and len(call("GET" + route + "/history")[1]["items"]) == 1,
        )
        check(
            "stale_revision",
            call("POST" + route, body={**req, "request_id": "d" * 32})[0] == 409,
        )
        check(
            "reject_requires_comment",
            call("POST" + route, b, body={**req, "decision": "REJECT"})[0] == 400,
        )
        check(
            "reject",
            call(
                "POST" + route, b, body={**req, "decision": "REJECT", "comment": "bad"}
            )[0]
            == 200,
        )
        fix = {
            **req,
            "decision": "CORRECT",
            "comment": "fix",
            "mask_base64": base64.b64encode(mask).decode(),
        }
        check(
            "invalid_mask_base64",
            call("POST" + route, d, body={**fix, "mask_base64": "!!!"})[0] == 400,
        )
        check("correct", call("POST" + route, d, body=fix)[1]["correction_available"])
        check(
            "version_pinned_correction",
            call("GET" + route + "/correction", d)[0] == 200
            and s3.links[-1]["Params"]["VersionId"] == "v1"
            and s3.links[-1]["ExpiresIn"] == 300,
        )
        links = len(s3.links)
        check(
            "correction_owner_check",
            call("GET" + route + "/correction", d, sub="b")[0] == 404
            and len(s3.links) == links,
        )
        check("correction_not_found", call("GET" + route + "/correction", a)[0] == 404)
        check("legacy_delegation", call("GET /web/jobs/{job_id}")[0] == 204)
        check(
            "public_state_redaction",
            not {"source", "owner", "reviewer"} & call("GET" + route)[1].keys(),
        )
        check(
            "public_event_redaction",
            not {"source", "owner", "reviewer", "correction"}
            & call("GET" + route + "/history")[1]["items"][0].keys(),
        )
        store.db.close()
    return tests
