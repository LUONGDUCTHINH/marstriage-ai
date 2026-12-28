"""Verify the extracted private runtime and application without starting a server."""

import hashlib
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
manifest = json.loads((root / "integrity.json").read_bytes())
for name, expected in manifest.items():
    file = root / name
    if file.resolve() != file or not file.is_file():
        sys.exit(f"Missing or redirected file: {name}")
    with file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            sys.exit(f"Damaged file: {name}")
if Path(sys.prefix).resolve() != root / "runtime" or any(
    not Path(p).resolve().is_relative_to(root) for p in sys.path
):
    sys.exit("Unexpected Python runtime path")
print("Verified", len(manifest), "files. Local macOS arm64 runtime.")
