"""Offline controller integration. Loopback transport, temporary SQLite and mock ports."""

import base64
import hashlib
import http.client
import multiprocessing
import os
import re
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock

import app
import operator_entry  # noqa: F401
from build import CONFIG
from demo_handoff import browser_handoff


def isolated(pipe, ready, home, receipt=False):
    os.environ["HOME"] = home
    original = app.server.Server

    class Ephemeral(original):
        def __init__(self, address, handler):
            super().__init__((address[0], 0), handler)
            app.server.origin = "http://localhost:" + str(self.server_address[1])
            ready.send(self.server_address[1])

    app.server.Server = Ephemeral
    # No browser or outbound client. The test sends only loopback HTTP to the claim handler.
    app.serve(
        dict(
            CONFIG,
            controllerReceipt=receipt,
            runtime="ONE_JOB",
            startBefore=int(time.time() * 1000) + 90000,
        ),
        pipe,
    )


def check(home):
    ctx = multiprocessing.get_context("spawn")
    receiver, sender = ctx.Pipe(False)
    ready, notify = ctx.Pipe(False)
    proc = ctx.Process(target=isolated, args=(sender, notify, home))
    proc.start()
    sender.close()
    notify.close()
    try:
        assert ready.poll(8)
        port = ready.recv()
        host = f"localhost:{port}"

        def request(method, path, body=None, extra=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
            conn.request(method, path, body, {"Host": host, **(extra or {})})
            res = conn.getresponse()
            raw = res.read()
            conn.close()
            return res.status, raw

        status, html = request("GET", "/aws")
        assert status == 200
        token = re.search(rb'"claimToken": "([a-f0-9]{64})"', html)[1].decode()
        data = (
            Path(__file__).resolve().parents[3]
            / "artifacts/e1_59/results/input_resized.png"
        ).read_bytes()
        headers = {
            "Content-Type": "application/octet-stream",
            "Origin": "http://" + host,
            "X-E1-Session": token,
        }
        assert (
            request(
                "POST", "/claim", data, dict(headers, Origin="https://wrong.invalid")
            )[0]
            == 403
        )
        import threading

        result = []

        def post():
            result.append(request("POST", "/claim", data, headers)[0])

        thread = threading.Thread(target=post)
        thread.start()
        name = "marstriage-ai-e1-dev"
        jobs, control, s3, client = [Mock() for _ in range(4)]
        jobs.name = name + "-jobs"
        control.name = name + "-dispatch-control"
        job = CONFIG["approvedJob"]
        owner = "cognito:offline:demo"
        digest = hashlib.sha256(data)
        pin = dict(job=job, owner_digest=hashlib.sha256(owner.encode()).hexdigest())
        jobs.get_item.return_value = {
            "Item": dict(
                job_id=job,
                owner=owner,
                status="UPLOADED",
                input_key=f"inputs/jobs/{job}/image.png",
                input_version_id="v1",
                sha256=digest.hexdigest(),
                size_bytes=len(data),
                content_type="image/png",
            )
        }
        s3.head_object.return_value = dict(
            VersionId="v1",
            ContentLength=len(data),
            ContentType="image/png",
            ChecksumSHA256=base64.b64encode(digest.digest()).decode(),
            ServerSideEncryption="AES256",
        )
        rows = {}
        control.get_item.side_effect = lambda Key, **kw: {
            "Item": rows.get(Key["name"], {})
        }

        def put(Item, **kw):
            rows[Item["name"]] = Item

        control.put_item.side_effect = put

        def wait(_):
            rows["e1-watch"] = dict(
                job_id=job,
                valid_until=220,
                watch_at=100,
                watch_revision=f"arn:aws:ecs:ap-southeast-2:000000000000:task-definition/{name}-queue-worker:1",
            )

        client.meta.endpoint_url = "https://lambda.ap-southeast-2.amazonaws.com"
        client.meta.config.region_name = "ap-southeast-2"
        client.meta.config.retries = {"total_max_attempts": 1}
        client.meta.config.read_timeout = 810
        client.invoke.return_value = {"StatusCode": 200, "Payload": Mock()}
        client.invoke.return_value["Payload"].read.return_value = b'{"state":"STOPPED"}'
        state = browser_handoff(
            image_pipe=receiver,
            start_before_ms=105000,
            approved=True,
            jobs=jobs,
            control=control,
            s3=s3,
            invoke_client=client,
            account="0" * 12,
            pin=pin,
            clock=lambda: 100,
            wait=wait,
        )
        thread.join(5)
        assert result == [204] and state == "STOPPED" and client.invoke.call_count == 1
        assert request("POST", "/claim", data, headers)[0] == 409
        assert b'id="hold"' in request("GET", "/aws")[1]
        print(
            "PASS loopback to private pipe, owner, hash, mock admission, duplicate rejected, HOLD page"
        )
    finally:
        proc.terminate()
        proc.join(5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        check(home)
