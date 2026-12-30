"""Full browser rehearsal with isolated loopback, memory-only AWS doubles and local fixtures."""

import base64
import hashlib
import io
import json
import multiprocessing
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock

from check_pipe import CONFIG, isolated
from relay import PREFIX, confirm, results, transfer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
JOB = CONFIG["approvedJob"]
VERSION = "offline-input"
fixture = json.loads(
    re.search(
        r'id="data">([^<]+)<', (ROOT / "artifacts/e1_38/preview.html").read_text()
    )[1]
)
image = base64.b64decode(fixture["image"])
replay = os.environ.get("E1_REPLAY_70") == "1"
if replay:
    saved = ROOT / "artifacts/e1_70"
    manifest = json.loads((saved / "completed.json").read_text())
    image = (saved / "Mars.jpg").read_bytes()
    assert hashlib.sha256(image).hexdigest() == manifest["input_sha256"]
    assert set(manifest["outputs"]) == set(fixture["result"]["files"])
    for name, meta in manifest["outputs"].items():
        data = (saved / "results" / name).read_bytes()
        assert len(data) == meta["size_bytes"]
        assert hashlib.sha256(data).hexdigest() == meta["sha256"]
        fixture["assets"][name] = base64.b64encode(data).decode()
        fixture["result"]["files"][name].update(
            size_bytes=len(data), sha256=meta["sha256"]
        )
    fixture["result"]["model_version"] = manifest["model_version"]
mime = "image/jpeg" if replay else "image/png"
ext = "jpg" if replay else "png"
sha = hashlib.sha256(image)
checksum = base64.b64encode(sha.digest()).decode()


def doubles():
    jobs, control, s3, client = [Mock() for _ in range(4)]
    jobs.name = PREFIX + "-jobs"
    control.name = PREFIX + "-dispatch-control"
    owner = "cognito:offline:demo"
    row = dict(
        job_id=JOB,
        owner=owner,
        status="UPLOAD_PENDING",
        input_key=f"inputs/jobs/{JOB}/image.{ext}",
        sha256=sha.hexdigest(),
        checksum_sha256=checksum,
        content_type=mime,
        size_bytes=len(image),
    )
    jobs.get_item.side_effect = lambda **kw: {"Item": dict(row)}

    def update(**kw):
        assert row["status"] == "UPLOAD_PENDING" and kw["Key"] == {"job_id": JOB}
        assert "attribute_not_exists(input_version_id)" in kw["ConditionExpression"]
        assert kw["ExpressionAttributeValues"][":owner"] == owner
        row.update(
            status="UPLOADED", input_version_id=kw["ExpressionAttributeValues"][":v"]
        )

    jobs.update_item.side_effect = update
    s3.head_object.return_value = dict(
        VersionId=VERSION,
        ContentType=mime,
        ContentLength=len(image),
        ChecksumSHA256=checksum,
        ServerSideEncryption="AES256",
    )
    objects = {}

    def get(**kw):
        key = kw["Key"]
        version, data = objects[key]
        assert kw["VersionId"] == version
        return dict(VersionId=version, Body=io.BytesIO(data))

    s3.get_object.side_effect = get
    rows = {}
    control.get_item.side_effect = lambda Key, **kw: {"Item": rows.get(Key["name"], {})}

    def put(Item, **kw):
        assert not rows
        rows["e1-single"] = Item

    control.put_item.side_effect = put

    def wait(_):
        rows["e1-watch"] = dict(
            job_id=JOB,
            valid_until=220,
            watch_at=100,
            watch_revision=f"arn:aws:ecs:ap-southeast-2:000000000000:task-definition/{PREFIX}-queue-worker:1",
        )

    client.meta.endpoint_url = "https://lambda.ap-southeast-2.amazonaws.com"
    client.meta.config.region_name = "ap-southeast-2"
    client.meta.config.retries = {"total_max_attempts": 1}
    client.meta.config.read_timeout = 810

    def invoke(**kw):
        assert row["status"] == "UPLOADED" and json.loads(kw["Payload"]) == {
            "job_id": JOB
        }
        if replay:
            time.sleep(0.4)  # Exercise the pending response before completion.
        run = JOB + "-" + "a" * 32
        marker = dict(
            job_id=run,
            status="SUCCEEDED",
            input_key=row["input_key"],
            input_version_id=VERSION,
            input_sha256=sha.hexdigest(),
            model_version=fixture["result"]["model_version"],
            outputs={},
        )
        for name, rec in fixture["result"]["files"].items():
            key = f"predictions/{run}/{name}"
            marker["outputs"][name] = dict(rec, key=key)
            objects[key] = (
                rec["version_id"],
                base64.b64decode(fixture["assets"][name]),
            )
        data = json.dumps(marker).encode()
        key = f"predictions/{run}/completed.json"
        objects[key] = ("marker", data)
        row.update(
            status="SUCCEEDED",
            attempt_count=1,
            result_key=key,
            result_bucket=PREFIX + "-artifacts-" + "0" * 12,
            model_version=marker["model_version"],
            result_sha256=hashlib.sha256(data).hexdigest(),
            result_version_id="marker",
        )
        return dict(StatusCode=200, Payload=io.BytesIO(b'{"state":"STOPPED"}'))

    client.invoke.side_effect = invoke
    ports = dict(
        jobs=jobs,
        control=control,
        s3=s3,
        invoke_client=client,
        account="0" * 12,
        pin=dict(job=JOB, owner_digest=hashlib.sha256(owner.encode()).hexdigest()),
    )
    return ports, wait, row, objects


def rejects():
    for case in [
        "owner",
        "checksum",
        "version",
        "no_version",
        "expired",
        "mime",
        "replay",
        "size",
        "failed",
        "bytes",
        "lost",
    ]:
        ports, wait, row, _ = doubles()
        if case == "no_version":
            ports["s3"].head_object.return_value.pop("VersionId")
        if case == "owner":
            row["owner"] = "cognito:other"
        if case == "checksum":
            ports["s3"].head_object.return_value["ChecksumSHA256"] = "bad"
        if case == "mime":
            row["content_type"] = "image/png" if replay else "image/jpeg"
        if case == "size":
            row["size_bytes"] += 1
        if case == "replay":
            row["input_version_id"] = VERSION
        if case == "failed":
            row["status"] = "FAILED"
        if case == "lost":
            ports["jobs"].update_item.side_effect = TimeoutError
        pipe = Mock()
        pipe.recv_bytes.side_effect = [
            image + b"x" if case == "bytes" else image,
            b"wrong" if case == "version" else VERSION.encode(),
        ]
        assert (
            transfer(
                pipe, ports, 99000 if case == "expired" else 120000, lambda: 100, wait
            )
            == "INVALID_HOLD"
        )
        assert (
            not ports["invoke_client"].invoke.called
            and not ports["control"].put_item.called
        )
        assert ports["jobs"].update_item.call_count == int(case == "lost")
    ports, _, row, objects = doubles()
    binding = confirm(ports, image, VERSION, 120, lambda: 100)
    ports["invoke_client"].invoke(Payload=json.dumps({"job_id": JOB}))
    key = next(k for k in objects if k.endswith("/overlay.png"))
    objects[key] = (objects[key][0], b"corrupt")
    try:
        results(ports, binding)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted corrupt output")
    print(
        "PASS rejected wrong owner, version, hash, size, MIME, replay, stale, lost response and corrupt output",
        flush=True,
    )


def run(home):
    ctx = multiprocessing.get_context("spawn")
    receiver, sender = ctx.Pipe()
    ready, notify = ctx.Pipe(False)
    proc = ctx.Process(target=isolated, args=(sender, notify, home, True))
    proc.start()
    sender.close()
    notify.close()
    try:
        assert ready.poll(8)
        port = ready.recv()
        ports, wait, _, _ = doubles()
        state = []
        t = threading.Thread(
            target=lambda: state.append(
                transfer(receiver, ports, 170000, lambda: 100, wait)
            ),
            daemon=True,
        )
        t.start()
        subprocess.run(
            ["node", str(HERE / "receipt.cjs")],
            env=dict(os.environ, E1_TEST_PORT=str(port)),
            timeout=50,
            check=True,
        )
        t.join(3)
        assert (
            state == ["STOPPED"]
            and ports["jobs"].update_item.call_count == 1
            and ports["invoke_client"].invoke.call_count == 1
        )
        print("PASS one conditional update, one simulated dispatch")
    finally:
        proc.terminate()
        proc.join(5)


if __name__ == "__main__":
    rejects()
    with tempfile.TemporaryDirectory() as home:
        run(home)
        os.environ["E1_HIDE_VERSION"] = "1"
        run(home)
