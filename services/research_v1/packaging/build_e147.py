"""Rebuild only changed sources against the locked E1.42 packages, offline."""

import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / "artifacts/e1_42"
OUT = BASE.parent / "e1_47"
FILES = {
    "api": ["handler.py"],
    "dispatcher": ["controlled.py", "emergency.py"],
    "observer": ["emergency.py"],
}


def package(name, files):
    source = BASE / (name + ".zip")
    meta = json.loads((BASE / "packages.json").read_text())["packages"][name]
    if hashlib.sha256(source.read_bytes()).hexdigest() != meta["sha256"]:
        raise ValueError(name)
    root = HERE.parent / ("api" if name == "api" else "dispatcher")
    dst = OUT / source.name
    with ZipFile(source) as z, ZipFile(dst, "w") as w:
        if not set(files) <= set(z.namelist()):
            raise ValueError(files)
        for i in z.infolist():
            raw = z.read(i)
            if "/" not in i.filename and (root / i.filename).is_file():
                current = (root / i.filename).read_bytes()
                if i.filename not in files and current != raw:
                    raise ValueError(i.filename)
                raw = current
            w.writestr(i, raw, compresslevel=9)
    with ZipFile(dst) as z:
        if z.testzip() or any(z.read(f) != (root / f).read_bytes() for f in files):
            raise ValueError(name)
    return dict(
        meta,
        sha256=hashlib.sha256(dst.read_bytes()).hexdigest(),
        bytes=dst.stat().st_size,
    )


if __name__ == "__main__":
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    packages = {k: package(k, v) for k, v in FILES.items()}
    (OUT / "packages.json").write_text(
        json.dumps(
            dict(runtime="HOLD", deployment_approved=False, packages=packages), indent=2
        )
    )
    print("Verified private packages", list(packages))
