"""Generate a network-disabled E1.37 replay from the guarded API and private evidence."""

import base64
import hashlib
import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT / "artifacts/e1_37"
OUT = ROOT / "artifacts/e1_38"
BUCKET = "fixture"
ORIGIN = "https://objects.invalid"


def encode(data):
    return base64.b64encode(data).decode()


def fixture():
    marker = (SOURCE / "completed.json").read_bytes()
    digest = hashlib.sha256(marker).hexdigest()
    assert (
        digest + "  completed.json" in (SOURCE / "SHA256SUMS").read_text().splitlines()
    )
    m = json.loads(marker)
    image = (ROOT / "artifacts/e1_35/image.png").read_bytes()
    assert hashlib.sha256(image).hexdigest() == m["input_sha256"]
    jid = m["job_id"].split("-")[0]
    assets = {}
    for name, record in m["outputs"].items():
        assert Path(name).name == name
        raw = (SOURCE / "results" / name).read_bytes()
        assert (
            len(raw) == record["size_bytes"]
            and hashlib.sha256(raw).hexdigest() == record["sha256"]
        )
        assets[name] = encode(raw)

    env = dict(
        AWS_REGION="ap-southeast-2",
        JOBS_TABLE="jobs",
        ARTIFACTS_BUCKET=BUCKET,
        REVIEW_TABLE_NAME="reviews",
        COGNITO_ISSUER="https://identity.invalid",
        COGNITO_CLIENT_ID="offline",
    )
    table, s3 = MagicMock(), MagicMock()
    sys.path.insert(0, str(ROOT / "services/research_v1/api"))
    with (
        patch.dict(os.environ, env, clear=True),
        patch("boto3.resource") as resource,
        patch("boto3.client", return_value=s3),
    ):
        resource.return_value.Table.return_value = table
        from review_lambda import handler

    def call(route, body=None, expected=200, **changes):
        claims = dict(
            iss=env["COGNITO_ISSUER"],
            client_id="offline",
            sub="viewer",
            token_use="access",
            scope="marstriage-api/jobs.access",
        )
        claims.update(changes)
        event = dict(
            version="2.0",
            routeKey=route,
            pathParameters={"job_id": jid},
            body=json.dumps(body or {}),
            requestContext=dict(
                http={"method": route.split()[0]},
                routeKey=route,
                authorizer={"jwt": {"claims": claims}},
            ),
        )
        response = handler(event, MagicMock())
        assert response["statusCode"] == expected, (route, response["statusCode"])
        return json.loads(response["body"])

    def sign(operation, *, Params, ExpiresIn, HttpMethod):
        assert Params["Bucket"] == BUCKET
        url = ORIGIN + "/" + Params["Key"] + "?X-Amz-Signature=offline"
        if operation == "put_object":
            assert HttpMethod == "PUT" and ExpiresIn == 600
            return url
        assert operation == "get_object" and HttpMethod == "GET" and ExpiresIn == 300
        return url + "&versionId=" + quote(Params["VersionId"], safe="")

    s3.generate_presigned_url.side_effect = sign
    route = "GET /web/jobs/{job_id}"
    call(route, expected=403, scope="")
    call(route, expected=403, token_use="id")
    call(route + "/review", expected=403)
    table.get_item.assert_not_called()
    body = dict(
        request_id=jid,
        size_bytes=len(image),
        content_type="image/png",
        sha256=m["input_sha256"],
    )
    created = call("POST /web/jobs", body)
    item = table.put_item.call_args.kwargs["Item"]
    assert item["input_key"] == m["input_key"]
    table.get_item.return_value = {"Item": item}
    call(route + "/results", expected=404, sub="other")
    s3.get_object.assert_not_called()
    s3.head_object.return_value = dict(
        ContentLength=len(image),
        ContentType="image/png",
        ChecksumSHA256=encode(hashlib.sha256(image).digest()),
        VersionId=m["input_version_id"],
    )
    done = call("POST /web/jobs/{job_id}/complete-upload")
    item.update(status="UPLOADED", input_version_id=done["input_version_id"])
    pending = call(route)
    call(route + "/results", expected=409)
    item.update(
        status="SUCCEEDED",
        result_bucket=BUCKET,
        result_version_id="fixture",
        result_key="predictions/" + m["job_id"] + "/completed.json",
        result_sha256=digest,
        model_version=m["model_version"],
    )
    s3.get_object.return_value = dict(Body=io.BytesIO(marker), VersionId="fixture")
    result = call(route + "/results")
    s3.get_object.assert_called_once_with(
        Bucket=BUCKET, Key=item["result_key"], VersionId="fixture"
    )
    ready = call(route)

    # Keep only transport fields and substitute all identifiers after validating the original manifest.
    def status(row):
        return {k: row[k] for k in ("job_id", "status", "sha256", "input_version_id")}

    data = dict(
        body=body,
        created=created,
        done=done,
        pending=status(pending),
        ready=status(ready),
        result=result,
    )
    for i, ref in enumerate(result["files"].values()):
        ref["version_id"] = f"fixture+v/{i}="
        ref["url"] = (
            ref["url"].split("&")[0] + "&versionId=" + quote(ref["version_id"], safe="")
        )
    for row in [done, data["pending"], data["ready"]]:
        row["input_version_id"] = "offline-input"
    safe = (
        json.dumps(data)
        .replace(m["job_id"], "1" * 32 + "-" + "2" * 32)
        .replace(jid, "1" * 32)
    )
    assert m["input_version_id"] not in safe and jid not in safe
    return dict(json.loads(safe), assets=assets, image=encode(image))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with checks enabled")
    data = fixture()
    front = HERE.parent
    js = "\n".join(
        (front / name).read_text()
        for name in ["view.js", "local/aws_bridge.js", "local/aws_replay.js"]
    )
    panel = """<section id="localInput" class="row"><div><small>E1.37 · ẢNH TỔNG HỢP</small>
    <h2>Phát lại kết quả Fargate</h2><p>API và S3 mô phỏng · Chỉ xem · Không gửi dữ liệu lên AWS</p></div>
    <button id="replay">Xem kết quả</button></section>"""
    page = (
        (front / "page.html")
        .read_text()
        .replace("STYLE_HERE", (front / "view.css").read_text())
        .replace("<!--LOCAL_INPUT-->", panel)
        .replace("REVIEW_HERE", "")
        .replace("SCRIPT_HASH", encode(hashlib.sha256(js.encode()).digest()))
        .replace("JS_HERE", js)
        .replace("DATA_HERE", json.dumps(data).replace("<", r"\u003c"))
    )
    assert "connect-src 'none'" in page
    OUT.mkdir(mode=0o700, exist_ok=True)
    (OUT / "preview.html").write_text(page)
    print(
        "PASS guarded API, identity and owner denial, reviewer 403, pending 409, pinned manifest, 13 assets"
    )
