"""Integration point for the preflighted controller. Never called by the HOLD launcher."""

import multiprocessing
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "services/research_v1/dispatcher")]
from app import serve  # noqa: E402
from candidate import configuration  # noqa: E402
from relay import transfer  # noqa: E402


def run_window(*, approved=False, preflight, ports, start_before_ms):
    """Accept only a fresh, independently verified one-job window from the operator."""
    pin = ports["pin"]
    job = pin["job"]
    if approved is not True or not re.fullmatch("[a-f0-9]{32}", job):
        return "INVALID_HOLD"
    cfg = configuration()
    if (
        job == cfg["approvedJob"]
        or type(start_before_ms) is not int
        or not 0 < start_before_ms - time.time() * 1000 <= 300000
    ):
        return "INVALID_HOLD"
    # Caller verifies fresh operator authorization, actual deployed pins, emergency
    # stop and the relock guard. Never accept those values from a browser request.
    if preflight(pin, start_before_ms) is not True:
        return "INVALID_HOLD"
    key = {"Key": {"job_id": job}, "ConsistentRead": True}
    if ports["jobs"].get_item(**key).get("Item"):
        return "CONFLICT_HOLD"
    for name in ("e1-watch", "e1-single"):
        if (
            ports["control"]
            .get_item(Key={"name": name}, ConsistentRead=True)
            .get("Item")
        ):
            return "CONFLICT_HOLD"
    cfg.update(
        controllerReceipt=True,
        approvedJob=job,
        runtime="ONE_JOB",
        startBefore=start_before_ms,
    )
    ctx = multiprocessing.get_context("spawn")
    receiver, sender = ctx.Pipe(duplex=True)
    web = ctx.Process(target=serve, args=(cfg, sender))
    web.start()
    sender.close()
    try:
        status = transfer(receiver, ports, start_before_ms)
        # Keep the page available for result retrieval. Parent owns shutdown and relock.
        return status, web
    finally:
        receiver.close()
