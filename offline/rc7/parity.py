"""Run on the pinned RC6 container to compare its predictor to a full RC7 job."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

root = Path("/tmp/reference")
subprocess.run(
    [
        sys.executable,
        "/app/bundle/predict.py",
        "--bundle",
        "/app/bundle",
        "--image",
        "/lab/sample.png",
        "--output-dir",
        str(root),
        "--threads",
        "2",
    ],
    check=True,
    stdout=sys.stderr,
)
candidate = Path("/candidate")
assert {p.name for p in root.iterdir()} == {p.name for p in candidate.iterdir()}
assert len(list(root.iterdir())) == 13
hashes = {}
for p in sorted(root.iterdir()):
    other = candidate / p.name
    if p.name == "result.json":
        a, b = json.loads(p.read_bytes()), json.loads(other.read_bytes())
        for key in (
            "model_load_seconds",
            "single_warm_forward_and_postprocess_seconds",
        ):
            a.pop(key)
            b.pop(key)
        assert a == b
    else:
        assert p.read_bytes() == other.read_bytes(), p.name
        hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
print(
    json.dumps({"exact": hashes, "report_equal_excluding_two_timings": True}, indent=2)
)
