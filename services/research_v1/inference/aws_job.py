import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

FILES = {
    "input_resized.png",
    "mask_ids.png",
    "mask_color.png",
    "overlay.png",
    "entropy.npy",
    "entropy_preview.png",
    "result.json",
    "confidence.npy",
    "confidence_preview.png",
    "calibrated_entropy.npy",
    "calibrated_entropy_preview.png",
    "terrain_concern.npy",
    "terrain_concern_preview.png",
}
VERSION = "segformer-b0-e1-20261201"
MODEL_SHA = "fd8c0649b5ac221218245e2920170ce397a12ee365a44e5ff90285ddd1fe2e15"
PIPELINE_SHA = "5ef0bfa5c388f8318d868533585b9854c8577ec2612df6e029143e5188fa8798"
MAX_INPUT = 10 * 1024 * 1024


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def content_type(name):
    return (
        "image/png"
        if name.endswith(".png")
        else "application/json"
        if name.endswith(".json")
        else "application/octet-stream"
    )


def verify_outputs(directory, input_sha, pipeline):
    import numpy as np
    from PIL import Image

    check({p.name for p in directory.iterdir()} == FILES, "Unexpected output set")
    for name in FILES:
        p = directory / name
        check(
            p.is_file()
            and not p.is_symlink()
            and 0 < p.stat().st_size <= 50 * 1024 * 1024,
            "Invalid output file",
        )
        if name.endswith(".npy"):
            a = np.load(p, allow_pickle=False)
            check(
                a.shape == (256, 256)
                and a.dtype == np.float32
                and np.isfinite(a).all()
                and a.min() >= 0
                and a.max() <= 1,
                "Invalid map",
            )
        if name.endswith(".png"):
            with Image.open(p) as im:
                check(im.format == "PNG" and im.size == (256, 256), "Invalid PNG")
                im.load()
                if name == "mask_ids.png":
                    check(
                        set(np.unique(np.asarray(im))).issubset({0, 1, 2, 3}),
                        "Invalid labels",
                    )
    r = json.loads((directory / "result.json").read_text())
    check(
        r["model_version"] == VERSION
        and r["model_sha256"] == MODEL_SHA
        and r["image_sha256"] == input_sha
        and r["output_schema_version"] == "marstriage-research-v1",
        "Wrong inference provenance",
    )
    check(
        r["temperature"] == pipeline["temperature"]
        and r["review_threshold"] == pipeline["review_threshold"]
        and r["physical_risk_validated"] is False,
        "Wrong frozen configuration",
    )
    score = r["uncertainty_top10_mean_entropy"]
    check(
        math.isfinite(score)
        and 0 <= score <= 1
        and type(r["review_required"]) is bool
        and r["review_required"] == (score >= pipeline["review_threshold"]),
        "Wrong review decision",
    )
    check(set(r["outputs"]) == FILES - {"result.json"}, "Result inventory mismatch")
    for name, rec in r["outputs"].items():
        p = directory / name
        check(
            rec["sha256"] == digest(p) and rec["bytes"] == p.stat().st_size,
            "Output hash/size mismatch",
        )
    return r


def run_job(s3, config, env, bundle, runner=None):
    from PIL import Image

    bundle = Path(bundle)
    job = env["JOB_ID"]
    check(re.fullmatch(r"[0-9a-f]{32}-[0-9a-f]{32}", job), "Invalid execution ID")
    key = env["INPUT_KEY"]
    ver = env["INPUT_VERSION_ID"]
    input_sha = env["INPUT_SHA256"]
    check(
        key
        in {
            f"inputs/jobs/{job.split('-')[0]}/image.png",
            f"inputs/jobs/{job.split('-')[0]}/image.jpg",
        },
        "Invalid input key",
    )
    check(
        ver not in {"", "null"} and re.fullmatch(r"[0-9a-f]{64}", input_sha),
        "Unpinned input",
    )
    check(
        config["model_version"] == VERSION
        and digest(bundle / "pipeline.json") == PIPELINE_SHA
        and digest(bundle / "model/model.safetensors") == MODEL_SHA,
        "Wrong private bundle",
    )
    pipeline = json.loads((bundle / "pipeline.json").read_text())
    bucket = config["model_bucket"]
    prefix = f"predictions/{job}"
    with tempfile.TemporaryDirectory(prefix="marstriage-e1-") as temp:
        root = Path(temp)
        image = root / "input-image"
        out = root / "output"
        obj = s3.get_object(Bucket=bucket, Key=key, VersionId=ver)
        body = obj["Body"]
        try:
            data = body.read(MAX_INPUT + 1)
        finally:
            body.close()
        check(
            0 < len(data) <= MAX_INPUT
            and hashlib.sha256(data).hexdigest() == input_sha,
            "Input size/hash mismatch",
        )
        image.write_bytes(data)
        with Image.open(image) as im:
            expected_format = "PNG" if key.endswith(".png") else "JPEG"
            check(
                im.format == expected_format
                and im.width == im.height
                and im.width * im.height <= 16_777_216,
                "Staging requires square PNG/JPEG <=16MP",
            )
            im.verify()
        if runner is None:
            subprocess.run(
                [
                    sys.executable,
                    str(bundle / "predict.py"),
                    "--bundle",
                    str(bundle),
                    "--image",
                    str(image),
                    "--output-dir",
                    str(out),
                    "--threads",
                    "2",
                ],
                check=True,
                timeout=540,
            )
        else:
            runner(image, out)
        verify_outputs(out, input_sha, pipeline)
        outputs = {}
        for name in sorted(FILES):
            p = out / name
            target = f"{prefix}/{name}"
            response = s3.put_object(
                Bucket=bucket,
                Key=target,
                Body=p.read_bytes(),
                ContentType=content_type(name),
                ServerSideEncryption="AES256",
                IfNoneMatch="*",
            )
            version = response.get("VersionId")
            check(
                isinstance(version, str) and version not in {"", "null"},
                "Output bucket must be versioned",
            )
            outputs[name] = {
                "key": target,
                "version_id": version,
                "sha256": digest(p),
                "size_bytes": p.stat().st_size,
            }
        marker = {
            "status": "SUCCEEDED",
            "job_id": job,
            "model_version": VERSION,
            "input_key": key,
            "input_version_id": ver,
            "input_sha256": input_sha,
            "outputs": outputs,
        }
        marker_bytes = json.dumps(marker).encode()
        response = s3.put_object(
            Bucket=bucket,
            Key=f"{prefix}/completed.json",
            Body=marker_bytes,
            ContentType="application/json",
            ServerSideEncryption="AES256",
            IfNoneMatch="*",
        )
        marker_version = response.get("VersionId")
        check(
            isinstance(marker_version, str) and marker_version not in {"", "null"},
            "Completion marker not versioned",
        )
        return {
            "status": "SUCCEEDED",
            "result": f"s3://{bucket}/{prefix}/completed.json",
            "result_version_id": marker_version,
            "result_sha256": hashlib.sha256(marker_bytes).hexdigest(),
        }


def load_deployment(path, env):
    """Bind the frozen E1 dev configuration before any SDK initialization."""
    region = "ap-southeast-2"
    prefix = "marstriage-ai-e1-dev"
    config = json.loads(path.read_text())
    check(
        config
        == {"region": region, "model_version": VERSION, "resource_prefix": prefix},
        "Unexpected E1 deployment configuration",
    )
    account = env.get("EXPECTED_ACCOUNT_ID", "")
    check(re.fullmatch(r"[0-9]{12}", account), "Missing or invalid expected account")
    for key in ("AWS_REGION", "AWS_DEFAULT_REGION"):
        check(env.get(key, region) == region, "Unexpected E1 region")
    check(env.get("JOBS_TABLE") == f"{prefix}-jobs", "Unexpected E1 jobs table")
    check(
        env.get("QUEUE_URL")
        == f"https://sqs.{region}.amazonaws.com/{account}/{prefix}-inference-jobs",
        "Unexpected E1 queue",
    )
    config["model_bucket"] = f"{prefix}-artifacts-{account}"
    return config


def main():
    import boto3
    from botocore.config import Config

    config = load_deployment(Path("/app/deployment.json"), os.environ)
    s3 = boto3.client(
        "s3",
        region_name=config["region"],
        config=Config(
            retries={"mode": "standard", "max_attempts": 3},
            connect_timeout=5,
            read_timeout=30,
        ),
    )
    print(json.dumps(run_job(s3, config, os.environ, Path("/app/bundle"))), flush=True)


if __name__ == "__main__":
    main()
