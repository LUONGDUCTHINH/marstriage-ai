import base64
import hashlib
import json
import platform
import stat
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath

ROOT = Path("/candidate")
OUT = Path("/out")

assert platform.machine() == "aarch64"

runtime = json.loads((ROOT / "runtime/runtime_report.json").read_text())

identity = json.loads((ROOT / "candidate_manifest.json").read_text())

assert runtime["passed"] == runtime["expected"] == 21
assert runtime["source_commit"] == identity["source_commit"]
assert identity["deployment_approved"] is False

COMPONENTS = {
    "api": {
        "filename": "e1-api-arm64-rc1.zip",
        "handler": "review_lambda.handler",
        "entrypoint": "review_lambda.py",
        "files": 2423,
    },
    "dispatcher": {
        "filename": "e1-dispatcher-arm64-rc1.zip",
        "handler": "dispatcher_e1.handler",
        "entrypoint": "dispatcher_e1.py",
        "files": 2273,
    },
}

FIXED_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_manifest(component):
    path = ROOT / f"{component}-SHA256SUMS.txt"

    result = {}

    for line in path.read_text().splitlines():
        digest, name = line.split("  ", 1)

        assert name not in result

        result[name] = digest

    return result


def mode_for(name):
    if name.startswith("bin/"):
        return 0o755

    return 0o644


def create_zip(folder, manifest, output):
    with zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
        allowZip64=False,
    ) as archive:
        for name in sorted(manifest):
            relative = PurePosixPath(name)

            assert not relative.is_absolute()
            assert ".." not in relative.parts
            assert "\\" not in name

            source = folder / name

            assert source.is_file()
            assert not source.is_symlink()

            data = source.read_bytes()

            assert sha(data) == manifest[name]

            info = zipfile.ZipInfo(
                filename=name,
                date_time=FIXED_TIMESTAMP,
            )

            info.create_system = 3

            info.external_attr = (stat.S_IFREG | mode_for(name)) << 16

            archive.writestr(
                info,
                data,
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            )


def verify_zip(path, manifest, config):
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None

        names = archive.namelist()

        assert names == sorted(manifest)
        assert len(names) == config["files"]
        assert config["entrypoint"] in names

        total_bytes = 0

        for info in archive.infolist():
            assert info.date_time == FIXED_TIMESTAMP
            assert info.create_system == 3

            mode = info.external_attr >> 16

            assert stat.S_ISREG(mode)

            assert stat.S_IMODE(mode) == mode_for(info.filename)

            data = archive.read(info.filename)

            assert sha(data) == manifest[info.filename]

            total_bytes += len(data)

        return total_bytes


report = {
    "candidate": "lambda-rc1",
    "source_commit": identity["source_commit"],
    "architecture": platform.machine(),
    "python_version": platform.python_version(),
    "zlib_version": zlib.ZLIB_RUNTIME_VERSION,
    "compression": "ZIP_DEFLATED",
    "compression_level": 9,
    "deployment_approved": False,
    "packages": {},
}

for component, config in COMPONENTS.items():
    print(f"\n===== BUILDING {component.upper()} =====")

    folder = ROOT / "staging" / component

    manifest = read_manifest(component)

    assert len(manifest) == config["files"]

    actual = {}

    for path in folder.rglob("*"):
        assert not path.is_symlink()

        if path.is_file():
            actual[path.relative_to(folder).as_posix()] = sha(path.read_bytes())

    assert actual == manifest

    output = OUT / config["filename"]

    assert not output.exists()

    create_zip(folder, manifest, output)

    # Rebuild independently and compare exact bytes.
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        second = Path(tmp) / config["filename"]

        create_zip(folder, manifest, second)

        assert output.read_bytes() == second.read_bytes()

    print("DETERMINISTIC REBUILD: PASS")

    unpacked = verify_zip(output, manifest, config)

    assert unpacked == identity["components"][component]["uncompressed_bytes"]

    compressed = output.stat().st_size

    # Conservative packaging size gates.
    assert compressed < 50 * 1024**2
    assert unpacked < 250 * 1024**2

    digest = hashlib.sha256(output.read_bytes())

    report["packages"][component] = {
        "filename": output.name,
        "handler": config["handler"],
        "files": len(manifest),
        "zip_bytes": compressed,
        "uncompressed_bytes": unpacked,
        "sha256": digest.hexdigest(),
        "source_code_hash_base64": base64.b64encode(digest.digest()).decode(),
        "reproducible": True,
        "file_integrity": True,
    }

    print("ZIP FILE INTEGRITY: PASS")
    print("HANDLER LOCATION: PASS")
    print("PACKAGE SIZE: PASS")
    print("FILES:", len(manifest))
    print(f"ZIP SIZE: {compressed / 1024**2:.2f} MiB")
    print(f"UNPACKED: {unpacked / 1024**2:.2f} MiB")
    print("SHA256:", digest.hexdigest())

(OUT / "zip_report.json").write_text(json.dumps(report, indent=2) + "\n")

(OUT / "SHA256SUMS.txt").write_text(
    "".join(f"{p['sha256']}  {p['filename']}\n" for p in report["packages"].values())
)

print("\nDETERMINISTIC LAMBDA PACKAGING: PASS")
