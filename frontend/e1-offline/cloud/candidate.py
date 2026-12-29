"""Build private HOLD page from approved offline snapshots. No SDK or credentials."""

import hashlib
import json
import os
import re
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

from build import OUT, build

ART = OUT.parent
DEST = ART / "e1_47"
HOST = "localhost:5173"


def configuration():
    plan = ART / "e1_44/hold.tfplan"
    pin = "0fd8e216995b4f1da4e6ef8b1d1f1d2709d389a7bf7ced6ef0dd169be3f4f6b8"
    if hashlib.sha256(plan.read_bytes()).hexdigest() != pin:
        raise ValueError("Plan mismatch")
    with zipfile.ZipFile(plan) as z:
        state = json.loads(z.read("tfstate"))
    cfg = json.loads((ART / "e1_45/candidate.tfvars.json").read_text())
    if cfg != json.loads((ART / "e1_44/candidate.tfvars.json").read_text()):
        raise ValueError("Candidate mismatch")

    def resource(kind):
        [entry] = [
            i["attributes"]
            for r in state["resources"]
            if r["type"] == "aws_apigatewayv2_" + kind and r["name"] == "web"
            for i in r["instances"]
        ]
        return entry

    api = resource("api")
    auth = resource("authorizer")
    account = cfg["expected_account_id"]
    client = cfg["cloud_candidate"]["client_id"]
    job = cfg["single_job_hold"]["job"]
    bucket = state["outputs"]["artifacts_bucket_name"]["value"]
    issuer = (
        "https://cognito-idp.ap-southeast-2.amazonaws.com/"
        + cfg["cloud_candidate"]["pool_id"]
    )
    if not (
        re.fullmatch(r"[0-9]{12}", account)
        and re.fullmatch("[a-z0-9]+", client)
        and re.fullmatch("[0-9a-f]{32}", job)
        and re.fullmatch("[a-z0-9]+", api["id"])
        and api["disable_execute_api_endpoint"]
        and auth["api_id"] == api["id"]
        and auth["jwt_configuration"] == [{"issuer": issuer, "audience": [client]}]
        and bucket == "marstriage-ai-e1-dev-artifacts-" + account
        and json.loads((ART / "e1_45/frontend-hold.json").read_text())
        == {"runtime": "HOLD", "approvedJob": job}
    ):
        raise ValueError("Invalid HOLD configuration")
    return dict(
        runtime="HOLD",
        approvedJob=job,
        frontendOrigin="http://" + HOST,
        clientId=client,
        issuerOrigin=f"https://marstriage-dev-{account}.auth.ap-southeast-2.amazoncognito.com",
        apiOrigin=f"https://{api['id']}.execute-api.ap-southeast-2.amazonaws.com",
        bucketOrigin=f"https://{bucket}.s3.ap-southeast-2.amazonaws.com",
    )


def handler(page):
    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never log callback codes.

        def do_GET(self):
            if self.headers.get("Host") != HOST or urlsplit(self.path).path not in (
                "/",
                "/auth/callback",
            ):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy", "connect-src 'none'; frame-ancestors 'none'"
            )
            self.end_headers()
            self.wfile.write(page)

    return Callback


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    page = build(configuration()).encode()
    DEST.mkdir(exist_ok=True)
    (DEST / "index.html").write_bytes(page)
    (DEST / "mock.html").write_text(build())
    if args.preview:
        with HTTPServer(("127.0.0.1", 5173), handler(page)) as server:
            server.serve_forever()
