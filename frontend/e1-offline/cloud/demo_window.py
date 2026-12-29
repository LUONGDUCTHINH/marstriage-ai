"""In-memory page builder only. The E1.57 server never serves this candidate."""

from time import time

from build import CONFIG, build
from candidate import configuration


def rehearsal():
    return build(dict(CONFIG, runtime="REHEARSAL"), window=True)


def render_window(job, start_before):
    cfg = configuration()
    now = int(time() * 1000)
    if (
        job != cfg["approvedJob"]
        or type(start_before) is not int
        or not now < start_before <= now + 300000
    ):
        raise ValueError("Expected the pinned job and a short submission window")
    return build(dict(cfg, runtime="ONE_JOB", startBefore=start_before), window=True)


def window_handler(job, start_before):
    """Create a loopback handler, never bind or start a service on import."""
    from showcase import handler

    page = render_window(job, start_before)
    return handler((page.encode(), "frame-ancestors 'none'; object-src 'none'"))


def serve_approved_demo(job, start_before, image_pipe):
    """Controller entrypoint after fresh approval only. No AWS writes on startup."""
    import sys
    from pathlib import Path
    from threading import Lock

    render_window(job, start_before)

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "local"))
    import server

    cfg = dict(
        configuration(),
        runtime="ONE_JOB",
        startBefore=start_before,
        claimToken=server.TOKEN,
    )
    if cfg["approvedJob"] != job:
        raise ValueError("Job changed")
    page = build(cfg, window=True).encode()
    lock = Lock()

    def claim(image):
        # A private one-way pipe to the separate controller. No AWS credentials here.
        if time() * 1000 >= start_before or not lock.acquire(blocking=False):
            return False
        try:
            image_pipe.send_bytes(image)
            return True
        finally:
            image_pipe.close()

    server.main(cloud_page=page, claim=claim)
