"""Build only a network-intercepted rehearsal for test.cjs --demand."""

from app import FRONT, build, layout
from build import CONFIG

if __name__ == "__main__":
    cfg = dict(CONFIG, runtime="REHEARSAL")
    cfg.pop("approvedJob")
    out = FRONT.parents[1] / "artifacts/e1_73"
    out.mkdir(exist_ok=True, parents=True)
    (out / "index.html").write_text(
        layout(build(cfg, window=True, demand=True), True, "TEST")
    )
