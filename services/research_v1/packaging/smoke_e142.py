"""Run in pinned ARM64 runtime with only /packages mounted read-only."""

import hashlib
import importlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

root = Path("/packages")
assert platform.machine() == "aarch64" and sys.version_info[:2] == (3, 13)
if len(sys.argv) == 1:
    for key in ("api", "dispatcher", "observer"):
        subprocess.run([sys.executable, "-IB", __file__, key], check=True)
else:
    key = sys.argv[1]
    meta = json.loads((root / "packages.json").read_text())["packages"][key]
    path = root / (key + ".zip")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == meta["sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(path) as z:
            z.extractall(tmp)
        sys.path.insert(0, tmp)
        os.environ.update(
            AWS_EC2_METADATA_DISABLED="true",
            AWS_REGION="ap-southeast-2",
            AWS_DEFAULT_REGION="ap-southeast-2",
            JOBS_TABLE="fixture",
            ARTIFACTS_BUCKET="fixture",
            REVIEW_TABLE_NAME="fixture",
        )
        if key == "api":
            importlib.import_module("review_lambda")
        mod = importlib.import_module(meta["handler"].split(".")[0])
        assert Path(mod.__file__).parent == Path(tmp)
        result = mod.handler({}, None)
        assert result.get("state") == "HOLD" or result.get("statusCode") == 503
        print(key, "ARM64 PASS", sys.version.split()[0])
