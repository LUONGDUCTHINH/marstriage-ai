import base64
import hashlib
from unittest.mock import Mock

import pytest
from demo_handoff import after_upload


@pytest.mark.parametrize(
    "case", ["ok", "denied", "version", "swapped", "stale", "checksum", "owner", "lost"]
)
def test_handoff(case):
    jobs, control, s3, client = [Mock() for _ in range(4)]
    name = "marstriage-ai-e1-dev"
    jobs.name = name + "-jobs"
    control.name = name + "-dispatch-control"
    image = b"\x89PNG\r\n\x1a\nfixture"
    job = "3" * 32
    owner = "cognito:mock:owner"
    pin = dict(job=job, owner_digest=hashlib.sha256(owner.encode()).hexdigest())
    digest = hashlib.sha256(image)
    jobs.get_item.return_value = {
        "Item": dict(
            status="UPLOADED",
            job_id=job,
            owner=owner if case != "owner" else "cognito:wrong",
            input_key=f"inputs/jobs/{job}/image.png",
            input_version_id="V",
            size_bytes=len(image),
            sha256=digest.hexdigest(),
            content_type="image/png",
        )
    }
    s3.head_object.return_value = dict(
        VersionId="other" if case == "version" else "V",
        ContentLength=len(image),
        ContentType="image/png",
        ServerSideEncryption="AES256",
        ChecksumSHA256="wrong"
        if case == "checksum"
        else base64.b64encode(digest.digest()).decode(),
    )
    rows = {}
    control.get_item.side_effect = lambda Key, **_: {"Item": rows.get(Key["name"], {})}

    def put(Item, **kwargs):
        assert kwargs["ConditionExpression"] == "attribute_not_exists(#n)"
        rows["e1-single"] = Item

    control.put_item.side_effect = put
    client.meta.endpoint_url = "https://lambda.ap-southeast-2.amazonaws.com"
    client.meta.config.region_name = "ap-southeast-2"
    client.meta.config.retries = {"total_max_attempts": 1}
    client.meta.config.read_timeout = 810
    client.invoke.return_value = {"StatusCode": 200, "Payload": Mock()}
    client.invoke.return_value["Payload"].read.return_value = b'{"state":"STOPPED"}'
    if case == "lost":
        client.invoke.side_effect = TimeoutError()

    def wait(_):
        rows["e1-watch"] = dict(
            job_id=job,
            valid_until=220,
            watch_at=0 if case == "stale" else 100,
            watch_revision=f"arn:aws:ecs:ap-southeast-2:000000000000:task-definition/{name}-queue-worker:1",
        )

    result = after_upload(
        jobs=jobs,
        control=control,
        s3=s3,
        invoke_client=client,
        account="0" * 12,
        pin=pin,
        image=image + b"x" if case == "swapped" else image,
        approved=case != "denied",
        clock=lambda: 100,
        wait=wait,
    )
    assert client.invoke.call_count == int(case in ("ok", "lost"))
    assert control.put_item.call_count == int(case in ("ok", "lost", "stale"))
    assert (result == "STOPPED") == (case == "ok")


@pytest.mark.parametrize("case", ["ok", "denied", "expired", "missing", "failed"])
def test_browser_preview(case, monkeypatch):
    from demo_handoff import browser_handoff

    transfer, jobs = Mock(), Mock()
    transfer.poll.return_value = case != "missing"
    transfer.recv_bytes.return_value = b"selected bytes"
    jobs.get_item.side_effect = [
        {},
        {"Item": {"status": "UPLOAD_PENDING"}},
        {"Item": {"status": "FAILED" if case == "failed" else "UPLOADED"}},
    ]
    dispatch = Mock(return_value="STOPPED")
    monkeypatch.setattr("demo_handoff.after_upload", dispatch)
    result = browser_handoff(
        image_pipe=transfer,
        jobs=jobs,
        pin={"job": "3" * 32},
        start_before_ms=99000 if case == "expired" else 120000,
        approved=case != "denied",
        clock=lambda: 100,
        wait=lambda _: None,
    )
    assert result == ("STOPPED" if case == "ok" else "INVALID_HOLD")
    assert dispatch.call_count == int(case == "ok")
    if case == "ok":
        assert dispatch.call_args.kwargs["image"] == b"selected bytes"
