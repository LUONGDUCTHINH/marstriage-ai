import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import boto3
from botocore.config import Config

EXPECTED_FILES = {"config.json", "preprocessing.json", "model.safetensors"}


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def download(s3, bucket, key, version, destination, expected_sha=None):
    response = s3.get_object(
        Bucket=bucket,
        Key=key,
        VersionId=version,
    )
    body = response["Body"]
    try:
        with destination.open("wb") as stream:
            for chunk in body.iter_chunks(chunk_size=1024 * 1024):
                if chunk:
                    stream.write(chunk)
    finally:
        body.close()

    if expected_sha and digest(destination) != expected_sha:
        raise RuntimeError(f"SHA-256 mismatch: {key}")


def main():
    job_id = os.environ["JOB_ID"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", job_id):
        raise ValueError("JOB_ID không hợp lệ.")

    input_key = os.environ["INPUT_KEY"]
    if not input_key.startswith("inputs/"):
        raise ValueError("INPUT_KEY phải nằm trong inputs/.")

    input_version = os.environ["INPUT_VERSION_ID"]
    input_sha = os.environ["INPUT_SHA256"]

    config = json.loads(Path("/app/deployment.json").read_text())
    bucket = config["model_bucket"]
    prefix = f"predictions/{job_id}"

    s3 = boto3.client(
        "s3",
        region_name=config["region"],
        config=Config(
            retries={"mode": "standard", "max_attempts": 5},
            connect_timeout=10,
            read_timeout=120,
        ),
    )

    with tempfile.TemporaryDirectory(prefix="marstriage-") as directory:
        root = Path(directory)
        model_dir = root / "model"
        model_dir.mkdir()

        manifest_path = root / "manifest.json"
        download(
            s3,
            bucket,
            config["manifest_key"],
            config["manifest_version_id"],
            manifest_path,
            config["manifest_sha256"],
        )
        manifest = json.loads(manifest_path.read_text())

        if manifest["schema_version"] != 1:
            raise ValueError("Manifest schema chưa hỗ trợ.")
        if manifest["model_version"] != config["model_version"]:
            raise ValueError("Model version không khớp.")
        if set(manifest["files"]) != EXPECTED_FILES:
            raise ValueError("Danh sách file checkpoint không hợp lệ.")

        for name, record in manifest["files"].items():
            expected_key = f"{config['model_prefix']}/{name}"
            if record["key"] != expected_key:
                raise ValueError(f"Model key không hợp lệ: {name}")

            target = model_dir / name
            download(
                s3,
                bucket,
                record["key"],
                record["version_id"],
                target,
                record["sha256"],
            )
            if target.stat().st_size != record["size_bytes"]:
                raise ValueError(f"Model size không khớp: {name}")

        image_path = root / "input-image"
        download(
            s3,
            bucket,
            input_key,
            input_version,
            image_path,
            input_sha,
        )

        output_dir = root / "output"
        subprocess.run(
            [
                sys.executable,
                "/app/predict.py",
                "--model-dir",
                str(model_dir),
                "--image",
                str(image_path),
                "--output-dir",
                str(output_dir),
                "--threads",
                "2",
            ],
            check=True,
        )

        outputs = {}
        for path in sorted(output_dir.iterdir()):
            if not path.is_file():
                continue

            key = f"{prefix}/{path.name}"
            with path.open("rb") as body:
                response = s3.put_object(
                    Bucket=bucket,
                    Key=key,
                    Body=body,
                    ServerSideEncryption="AES256",
                    IfNoneMatch="*",
                )
            outputs[path.name] = {
                "key": key,
                "version_id": response.get("VersionId"),
                "sha256": digest(path),
                "size_bytes": path.stat().st_size,
            }

        completed = {
            "status": "SUCCEEDED",
            "job_id": job_id,
            "model_version": config["model_version"],
            "input_key": input_key,
            "input_version_id": input_version,
            "input_sha256": input_sha,
            "outputs": outputs,
        }
        s3.put_object(
            Bucket=bucket,
            Key=f"{prefix}/completed.json",
            Body=json.dumps(completed, indent=2).encode(),
            ContentType="application/json",
            ServerSideEncryption="AES256",
            IfNoneMatch="*",
        )

        print(
            json.dumps(
                {
                    "status": "SUCCEEDED",
                    "result": f"s3://{bucket}/{prefix}/completed.json",
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
