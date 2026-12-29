"""One pre-approved browser upload, bound to a local file digest. No polling daemon."""

import base64
import hashlib
import re
import time

from admission import dispatcher_port, handoff


def after_upload(
    *,
    jobs,
    control,
    s3,
    invoke_client,
    account,
    pin,
    image,
    approved=False,
    clock=time.time,
    wait=time.sleep,
):
    """Use operator credentials only outside the browser. Never arm a different input."""
    if approved is not True or not re.fullmatch(r"[0-9]{12}", account):
        return "INVALID_HOLD"
    job = pin["job"]
    if not re.fullmatch("[a-f0-9]{32}", job) or not 0 < len(image) <= 10485760:
        return "INVALID_HOLD"
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        kind, ext = "image/png", "png"
    elif image.startswith(b"\xff\xd8\xff"):
        kind, ext = "image/jpeg", "jpg"
    else:
        return "INVALID_HOLD"
    name = "marstriage-ai-e1-dev"
    if jobs.name != name + "-jobs" or control.name != name + "-dispatch-control":
        return "INVALID_HOLD"
    digest = hashlib.sha256(image)
    key = f"inputs/jobs/{job}/image.{ext}"
    row = jobs.get_item(Key={"job_id": job}, ConsistentRead=True).get("Item", {})
    version = row.get("input_version_id")
    if not (
        row.get("status") == "UPLOADED"
        and row.get("input_key") == key
        and row.get("sha256") == digest.hexdigest()
        and row.get("size_bytes") == len(image)
        and row.get("content_type") == kind
        and isinstance(version, str)
        and version not in ("", "null")
    ):
        return "INVALID_HOLD"
    obj = s3.head_object(
        Bucket=name + "-artifacts-" + account,
        ExpectedBucketOwner=account,
        Key=key,
        VersionId=version,
        ChecksumMode="ENABLED",
    )
    expected = {
        "VersionId": version,
        "ContentLength": len(image),
        "ContentType": kind,
        "ChecksumSHA256": base64.b64encode(digest.digest()).decode(),
        "ServerSideEncryption": "AES256",
    }
    if any(obj.get(k) != v for k, v in expected.items()):
        return "INVALID_HOLD"
    return handoff(
        jobs,
        control,
        dispatcher_port(invoke_client, account),
        approval=dict(
            approved=True,
            job=job,
            owner_digest=pin["owner_digest"],
            input_version=version,
            input_sha=digest.hexdigest(),
            valid_until=int(clock()) + 120,
        ),
        revision=f"arn:aws:ecs:ap-southeast-2:{account}:task-definition/{name}-queue-worker:1",
        clock=clock,
        wait=wait,
    )


def browser_handoff(
    *,
    image_pipe,
    start_before_ms,
    approved=False,
    clock=time.time,
    wait=time.sleep,
    **ports,
):
    """Receive one preview from the loopback server, then wait for backend confirmation."""
    remaining = start_before_ms / 1000 - clock()
    if approved is not True or not 0 < remaining <= 300:
        return "INVALID_HOLD"
    try:
        if not image_pipe.poll(remaining):
            return "INVALID_HOLD"
        image = image_pipe.recv_bytes(10485760)
    except (EOFError, OSError):
        return "INVALID_HOLD"
    finally:
        image_pipe.close()
    job = ports["pin"]["job"]
    # No retries of upload, completion or dispatch, even on ambiguous responses.
    for _ in range(60):
        if clock() * 1000 >= start_before_ms:
            break
        row = (
            ports["jobs"]
            .get_item(Key={"job_id": job}, ConsistentRead=True)
            .get("Item", {})
        )
        if row.get("status") == "UPLOADED" and clock() * 1000 < start_before_ms:
            return after_upload(
                **ports, approved=True, image=image, clock=clock, wait=wait
            )
        if row and row.get("status") != "UPLOAD_PENDING":
            break
        wait(1)
    return "INVALID_HOLD"
