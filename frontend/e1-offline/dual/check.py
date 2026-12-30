"""Build an offline browser fixture using reserved .invalid hosts only."""

from pathlib import Path

from app import cloud_html
from build import CONFIG
from operator_entry import run_window

assert (
    run_window(
        approved=False,
        preflight=None,
        ports={"pin": {"job": "3" * 32}},
        start_before_ms=0,
    )
    == "INVALID_HOLD"
)
target = Path(__file__).resolve().parents[3] / "artifacts/e1_62"
target.mkdir(exist_ok=True, parents=True)
page = cloud_html(dict(CONFIG, runtime="REHEARSAL", claimToken="offline-claim"))
(target / "index.html").write_bytes(page)
