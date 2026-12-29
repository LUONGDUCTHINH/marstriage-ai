"""Private, local macOS arm64 build from the prepared Python 3.13 environment."""

import argparse
import base64
import hashlib
import json
import os
import platform
import sys
import tempfile
import zipfile
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APP = "MARSTRIAGE-AI-E1.14.4"
PY = Path("runtime/lib/python3.13")
FRONT = Path("frontend/e1-offline")
SERVICE = Path("services/research_v1")
BUNDLE = Path("artifacts/docker-build-e1-rc5/bundle")
EXAMPLE = Path(
    "artifacts/aws_e1/runtime_testing/e1_10_1/20261228T031156Z_qh2tfqvz/fixtures/assets/input_resized.png"
)


def application():
    for name in (
        "page.html view.js review.js review.html view.css review.css local/input.js local/cloud.js local/cloud_mock.py local/input.css local/input.html local/server.py local/history.py local/backup.py"
    ).split():
        yield FRONT / name
    for name in (
        "api/review_backend.py api/review_http.py api/job_results.py api/review_store.py api/manifest_ref.py inference/aws_job.py inference/bundle/predict.py inference/bundle/pipeline.json"
    ).split():
        yield SERVICE / name
    for name in (
        "pipeline.json model/config.json model/model.safetensors model/preprocessing.json MODEL_CARD.md"
    ).split():
        yield BUNDLE / name
    yield EXAMPLE


def packages():
    pending = (
        (ROOT / SERVICE / "inference/bundle/requirements.txt").read_text().splitlines()
    )
    versions = {}
    while pending:
        req = Requirement(pending.pop())
        key = canonicalize_name(req.name)
        if req.marker and not req.marker.evaluate():
            continue
        dist = metadata.distribution(key)
        if dist.version not in req.specifier:
            raise RuntimeError(f"Wrong installed version for {req}")
        if key not in versions:
            versions[key] = dist.version
            pending.extend(dist.requires or [])
    return dict(sorted(versions.items()))


def assemble(z):
    hashes = {}

    def add(name, data, executable=False):
        name = str(name)
        if name in hashes or name.startswith("/") or ".." in Path(name).parts:
            raise ValueError(name)
        entry = zipfile.ZipInfo(f"{APP}/{name}")
        entry.external_attr = (0o100700 if executable else 0o100600) << 16
        entry.compress_type = zipfile.ZIP_DEFLATED
        entry.compress_level = 2
        z.writestr(entry, data)
        hashes[name] = hashlib.sha256(data).hexdigest()

    for rel in application():
        add(rel, (ROOT / rel).read_bytes())
    for name in (
        "Start-E1.command",
        "Backup.command",
        "Verify.command",
        "README.md",
        "verify_install.py",
    ):
        add(name, (HERE / name).read_bytes(), name.endswith(".command"))
    prefix = Path(sys.base_prefix)
    add("runtime/bin/python3.13", (prefix / "bin/python3.13").read_bytes(), True)
    for lib in "bz2 crypto.3 expat.1 ffi.8 lzma.5 mpdec.4 sqlite3 ssl.3 z.1".split():
        name = f"lib/lib{lib}.dylib"
        add("runtime/" + name, (prefix / name).read_bytes())
    # Only the interpreter's own standard library. Do not copy base site-packages.
    stdlib = prefix / "lib/python3.13"
    (record,) = (prefix / "conda-meta").glob("python-3.13.9-*.json")
    for file in sorted(json.loads(record.read_bytes())["files"]):
        src = prefix / file
        if not src.is_relative_to(stdlib) or not src.is_file():
            continue
        rel = src.relative_to(stdlib)
        if rel.parts[0] in {
            "site-packages",
            "test",
            "tkinter",
            "idlelib",
            "turtledemo",
            "ensurepip",
            "venv",
            "sitecustomize.py",
        } or rel.name.startswith(("_tkinter.", "_curses", "readline.")):
            continue
        if src.suffix in (".py", ".so", ".txt", ".json"):
            add(PY / rel, src.read_bytes())
    versions = packages()
    # manifest_ref imports ClientError. Include just its exception dependencies.
    for key in [*versions, "botocore"]:
        dist = metadata.distribution(key)
        for rel in sorted(dist.files or [], key=str):
            if (
                ".." in rel.parts
                or rel.is_absolute()
                or rel.suffix in (".pyc", ".pth")
                or rel.name in {"direct_url.json", "RECORD", "INSTALLER", "REQUESTED"}
            ):
                continue
            if key == "botocore" and not (
                str(rel) in {"botocore/__init__.py", "botocore/exceptions.py"}
                or str(rel).startswith("botocore/vendored/")
                or ".dist-info/" in str(rel)
            ):
                continue
            data = dist.locate_file(rel).read_bytes()
            actual = (
                base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                .decode()
                .rstrip("=")
            )
            if not rel.hash or rel.hash.mode != "sha256" or actual != rel.hash.value:
                raise ValueError(f"Installed package checksum mismatch: {rel}")
            add(PY / "site-packages" / rel, data, rel.name == "torch_shm_manager")
    add(
        "versions.json",
        json.dumps(
            dict(
                python=platform.python_version(),
                dependencies=versions,
                botocore_exceptions=metadata.version("botocore"),
            ),
            indent=2,
        ).encode(),
    )
    add("integrity.json", json.dumps(hashes, sort_keys=True).encode())
    print(len(hashes), "files", len(versions), "dependencies")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    if (sys.platform, platform.machine(), platform.python_version()) != (
        "darwin",
        "arm64",
        "3.13.9",
    ):
        parser.error("Requires the prepared macOS arm64 Python 3.13.9 environment")
    if os.path.lexists(out):
        parser.error("Output exists")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        archive = Path(tmp) / "private.zip"
        with zipfile.ZipFile(
            archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=2
        ) as z:
            assemble(z)
        os.link(archive, out)
    with out.open("rb") as f:
        print(hashlib.file_digest(f, "sha256").hexdigest(), out.name)


if __name__ == "__main__":
    main()
