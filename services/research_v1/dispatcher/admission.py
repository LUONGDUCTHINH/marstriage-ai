"""Operator-side handoff. Injected ports only, no handler or production credentials."""

import hashlib
import re
import time


def handoff(
    jobs,
    control,
    dispatch_once,
    *,
    approval,
    revision,
    clock=time.time,
    wait=time.sleep,
):
    """One conditional admission after upload. Any ambiguous outcome requires HOLD."""
    job = approval["job"]
    digest = approval["owner_digest"]
    sha = approval["input_sha"]
    version = approval["input_version"]
    if not (
        approval.get("approved") is True
        and re.fullmatch("[0-9a-f]{32}", job)
        and re.fullmatch("[0-9a-f]{64}", digest)
        and re.fullmatch("[0-9a-f]{64}", sha)
        and isinstance(version, str)
        and version not in ("", "null")
        and revision
    ):
        return "INVALID_HOLD"

    def read(table, key):
        return table.get_item(Key=key, ConsistentRead=True).get("Item", {})

    def uploaded():
        row = read(jobs, {"job_id": job})
        owner = row.get("owner", "")
        return (
            row.get("job_id") == job
            and row.get("status") == "UPLOADED"
            and owner.startswith("cognito:")
            and hashlib.sha256(owner.encode()).hexdigest() == digest
            and row.get("input_version_id") == version
            and row.get("sha256") == sha
            and row.get("input_key")
            in [f"inputs/jobs/{job}/image.{ext}" for ext in ("png", "jpg")]
        )

    start = int(clock())
    expiry = approval["valid_until"]
    if (
        type(expiry) is not int
        or not start + 15 < expiry <= start + 120
        or not uploaded()
    ):
        return "INVALID_HOLD"
    row = dict(
        name="e1-single",
        phase="ARMED",
        job_id=job,
        owner_digest=digest,
        input_sha=sha,
        input_version=version,
        valid_until=expiry,
    )
    if read(control, {"name": "e1-watch"}):
        return "CONFLICT_HOLD"
    try:
        control.put_item(
            Item=row,
            ConditionExpression="attribute_not_exists(#n)",
            ExpressionAttributeNames={"#n": "name"},
        )
        for _ in range(60):
            beat = read(control, {"name": "e1-watch"})
            now = int(clock())
            if not start <= now < expiry - 5:
                break
            if beat:
                if not (
                    beat.get("job_id") == job
                    and beat.get("watch_revision") == revision
                    and beat.get("valid_until") == expiry
                    and max(start, now - 75) <= beat.get("watch_at", -1) <= now
                    and uploaded()
                    and read(control, {"name": "e1-single"}) == row
                    and start <= clock() < expiry - 5
                ):
                    return "CONFLICT_HOLD"
                # Exactly one attempt. Only Dispatcher can consume ARMED.
                return dispatch_once({"job_id": job})
            wait(2)
    except Exception:
        return "UNCONFIRMED_HOLD"
    return "EXPIRED_HOLD"


def dispatcher_port(client, account):
    """Return a one-use synchronous port. No AWS client is created here."""
    import json
    from threading import Lock

    region = "ap-southeast-2"
    config = client.meta.config
    if not (
        re.fullmatch("[0-9]{12}", account)
        and config.region_name == region
        and config.retries.get("total_max_attempts") == 1
        and config.read_timeout >= 800
        and client.meta.endpoint_url == "https://lambda.ap-southeast-2.amazonaws.com"
    ):
        raise ValueError("Unsafe dispatcher transport")
    lock = Lock()

    def send(event):
        if (
            set(event) != {"job_id"}
            or not re.fullmatch("[0-9a-f]{32}", event["job_id"])
            or not lock.acquire(blocking=False)
        ):
            return "INVALID_HOLD"
        try:
            result = client.invoke(
                FunctionName=f"arn:aws:lambda:{region}:{account}:function:marstriage-ai-e1-dev-dispatcher",
                InvocationType="RequestResponse",
                Payload=json.dumps(event).encode(),
            )
            if result.get("StatusCode") == 200 and "FunctionError" not in result:
                body = json.loads(result["Payload"].read())
                if body.get("state") == "STOPPED":
                    return "STOPPED"
        except Exception:
            pass
        return "UNCONFIRMED_HOLD"

    return send
