"""Inventory Perl module paths in every pinned RC8 layer. Never extract or run it."""

import hashlib
import json
import subprocess
import tarfile
import tempfile
from pathlib import Path

INDEX = "sha256:18c3f6f6569b4dc47980271446bdbba3e96fae3a5055aff1150c4c87506936e2"
MANIFEST = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"


def blob(archive, digest):
    algorithm, key = digest.split(":")
    if algorithm != "sha256":
        raise ValueError("unexpected digest")
    member = archive.getmember("blobs/sha256/" + key)
    if not member.isfile():
        raise ValueError("expected regular file")
    stream = archive.extractfile(member)
    if hashlib.file_digest(stream, "sha256").hexdigest() != key:
        raise ValueError("digest mismatch")
    stream.seek(0)
    return stream


def inspect(archive):
    manifest = json.load(blob(archive, MANIFEST))
    config = json.load(blob(archive, manifest["config"]["digest"]))
    if (config["os"], config["architecture"]) != ("linux", "arm64"):
        raise ValueError("unexpected platform")
    layers = manifest["layers"]
    if len(layers) != 8:
        raise ValueError("unexpected layer count")
    matches = []
    for layer in layers:
        with tarfile.open(fileobj=blob(archive, layer["digest"]), mode="r|*") as files:
            for member in files:
                if (
                    ("/" + member.name)
                    .lower()
                    .endswith(("/module/load.pm", "/cpan/meta/yaml.pm"))
                ):
                    matches.append(member.name)
    print(
        json.dumps(
            dict(manifest=MANIFEST, verified_layers=len(layers), matches=matches)
        )
    )
    if matches:
        raise SystemExit("Review package paths before proceeding")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "local.tar"
        subprocess.run(
            [
                "docker",
                "--context",
                "desktop-linux",
                "image",
                "save",
                "-o",
                str(path),
                INDEX,
            ],
            check=True,
        )
        with tarfile.open(path, "r:") as archive:
            inspect(archive)
