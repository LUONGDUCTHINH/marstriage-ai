"""Build only from the pinned base, local wheels and verified model files."""

import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = ROOT / "services/research_v1/inference"
CACHE = ROOT / "artifacts/docker-build-e1-rc5"
OUT = ROOT / "artifacts/e1_25"
RC7 = "sha256:55d43dc0cb3eae1a776f93c9a412fda6751058fb3a705534017176902d25d356"
TAG = "marstriage-ai:e1-local-rc8-candidate"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build():
    if (
        docker("context", "show") != "desktop-linux"
        or docker(
            "image", "inspect", "--format", "{{.Id}}", "marstriage-ai:e1-local-rc7"
        )
        != RC7
    ):
        raise SystemExit("Expected Docker Desktop and pinned RC7")
    if docker("image", "ls", "-q", TAG):
        raise SystemExit("RC8 tag already exists. Preserve it for review.")
    wheels = {}
    for folder in [CACHE / "wheelhouse", OUT / "wheels"]:
        for wheel in folder.glob("*.whl"):
            wheels[digest(wheel)] = wheel
    lock = HERE / "requirements-arm64.txt"
    files = {"Dockerfile": HERE / "Dockerfile", "wheels/requirements-arm64.txt": lock}
    for line in lock.read_text().splitlines():
        wheel = wheels[line.split("--hash=sha256:")[1]]
        files["wheels/" + wheel.name] = wheel
    original = (SRC / "bundle/pipeline.json").read_bytes()
    old = "5ef0bfa5c388f8318d868533585b9854c8577ec2612df6e029143e5188fa8798"
    new = "ded48806d4aa5c64fbc4d80ac34528b7b4469ee70f2578a77cb11744e9b1a4f9"
    encoded = original.replace(b'"transformers": "5.23.0"', b'"transformers": "5.25.0"')
    if (
        hashlib.sha256(original).hexdigest() != old
        or hashlib.sha256(encoded).hexdigest() != new
    ):
        raise ValueError("Pipeline pin mismatch")
    adapter = (SRC / "aws_job.py").read_bytes()
    if adapter.count(old.encode()) != 1:
        raise ValueError("Expected exactly one pipeline pin in RC7 adapter")
    adapter = adapter.replace(old.encode(), new.encode())
    pipeline = json.loads(encoded)
    for name, sha in pipeline["model_files_sha256"].items():
        p = CACHE / "bundle/model" / name
        if digest(p) != sha:
            raise ValueError(name)
        files["bundle/model/" + name] = p
    for name in [
        "bundle/predict.py",
        "queue_worker.py",
        "deployment.json",
    ]:
        files[name] = SRC / name
    with subprocess.Popen(
        [
            "docker",
            "build",
            "--network=none",
            "--platform=linux/arm64",
            "--pull=false",
            "--progress=plain",
            "-t",
            TAG,
            "-",
        ],
        stdin=subprocess.PIPE,
    ) as proc:
        with tarfile.open(fileobj=proc.stdin, mode="w|") as archive:
            for name, path in files.items():
                info = tarfile.TarInfo(name)
                info.size = path.stat().st_size
                with path.open("rb") as f:
                    archive.addfile(info, f)
            info = tarfile.TarInfo("aws_job.py")
            info.size = len(adapter)
            archive.addfile(info, io.BytesIO(adapter))
            info = tarfile.TarInfo("bundle/pipeline.json")
            info.size = len(encoded)
            archive.addfile(info, io.BytesIO(encoded))
        proc.stdin.close()
        if proc.wait():
            raise SystemExit("Build failed")
    print(
        docker(
            "image",
            "inspect",
            "--format",
            "{{.Id}} {{.Os}}/{{.Architecture}} {{.Config.User}}",
            TAG,
        )
    )


if __name__ == "__main__":
    build()
