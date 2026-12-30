"""Repack checked RC1 dependencies without installation, downloads or AWS calls."""

import hashlib
import json
import stat
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ART = HERE.parents[2] / "artifacts"
OUT = ART / "e1_42"
BASE = ART / "aws_e1/lambda_packaging/candidates/lambda-rc1/dist"
MANIFEST = json.loads((HERE / "releases/lambda-rc1/zip_report.json").read_text())[
    "packages"
]


def build(component, base, extra):
    meta = MANIFEST[base]
    original = BASE / meta["filename"]
    if hashlib.sha256(original.read_bytes()).hexdigest() != meta["sha256"]:
        raise ValueError("RC1 archive mismatch")
    with zipfile.ZipFile(original) as z:
        data = {n: z.read(n) for n in z.namelist()}
        if len(data) != meta["files"] or z.testzip():
            raise ValueError("RC1 integrity")
    if component == "observer":
        del data["dispatcher_e1.py"]
    for name in extra:
        source = HERE.parent / base / name
        if name in data or source.is_symlink():
            raise ValueError(name)
        data[name] = source.read_bytes()
    path = OUT / (component + ".zip")
    with zipfile.ZipFile(path, "w", allowZip64=False) as z:
        for name, raw in sorted(data.items()):
            if Path(name).is_absolute() or ".." in Path(name).parts or "\\" in name:
                raise ValueError(name)
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (
                stat.S_IFREG | (0o755 if name.startswith("bin/") else 0o644)
            ) << 16
            z.writestr(info, raw, zipfile.ZIP_DEFLATED, 9)
    with zipfile.ZipFile(path) as z:
        if z.namelist() != sorted(data) or any(
            z.read(n) != raw for n, raw in data.items()
        ):
            raise ValueError("ZIP verification failed")
    return {
        "handler": extra[0][:-3] + ".handler",
        "files": len(data),
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    OUT.mkdir(mode=0o700, exist_ok=True)
    specs = [
        ("api", "api", ["single_api.py"]),
        ("dispatcher", "dispatcher", ["controlled.py", "emergency.py"]),
        ("observer", "dispatcher", ["emergency.py"]),
    ]

    def packages():
        return {spec[0]: build(*spec) for spec in specs}

    first = packages()
    if packages() != first:
        raise RuntimeError("Non-reproducible")
    (OUT / "packages.json").write_text(
        json.dumps({"deployment_approved": False, "packages": first}, indent=2) + "\n"
    )
    print(first)
