"""Run inside the candidate with no network before the synthetic job."""

import hashlib
import importlib.metadata as md
import importlib.util
import json
import os
import platform
import subprocess
from pathlib import Path

if not __debug__:
    raise SystemExit("Assertions required")
assert platform.machine() == "aarch64" and os.getuid() == 10001
assert importlib.util.find_spec("pip") is None
assert importlib.util.find_spec("ensurepip") is None
assert md.version("transformers") == "5.25.0"
assert md.version("setuptools") == "84.2.1"
for pkg in ["login.defs", "passwd"]:
    version = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${Version}", pkg], text=True
    )
    subprocess.run(
        ["dpkg", "--compare-versions", version, "ge", "1:4.17.5-0+deb13u1"], check=True
    )
    print(pkg, version)
bundle = Path("/app/bundle")
data = (bundle / "pipeline.json").read_bytes()
assert (
    hashlib.sha256(data).hexdigest()
    == "ded48806d4aa5c64fbc4d80ac34528b7b4469ee70f2578a77cb11744e9b1a4f9"
)
for name, sha in json.loads(data)["model_files_sha256"].items():
    assert hashlib.sha256((bundle / "model" / name).read_bytes()).hexdigest() == sha
print("Verified ARM64 UID 10001, Transformers, pip removal and pinned model")
