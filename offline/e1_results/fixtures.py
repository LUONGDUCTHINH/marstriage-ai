"""Generate synthetic examples through the pure RC1 results function."""

import hashlib
import io
import json
from copy import deepcopy
from pathlib import Path

import aws_job
import job_results
import numpy as np
import predict
from PIL import Image

HERE = Path(__file__).resolve().parent
PIPELINE = Path(predict.__file__).with_name("pipeline.json")
CFG = json.loads(PIPELINE.read_bytes())
JOB = "1" * 32
EXEC = JOB + "-" + "2" * 32
OWNER = "synthetic-owner"
PREFIX = "predictions/" + EXEC + "/"
PIN = "mock-marker-v1"
BUCKET = "offline-only"
NAMES = sorted(job_results.E1_FILE_TYPES)
MAPS = ("entropy", "calibrated_entropy", "confidence", "terrain_concern")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def put(path, obj):
    path.write_bytes(encode(obj))


def assets(folder):
    folder.mkdir()
    y, x = np.mgrid[:256, :256]
    a = y + 14 * np.sin(x / 40) + 5 * np.sin((x + y) / 17)
    # Procedural class fields only. No weights, dataset or model forward pass.
    logits = np.stack(
        [
            (90 - a) / 12,
            3 - abs(a - 127) / 14,
            (a - 165) / 14,
            7 - ((x - 161) / 17) ** 2 - ((y - 147) / 12) ** 2,
        ],
        axis=-1,
    )
    maps, report = predict.postprocess(logits, CFG)
    color = predict.PALETTE[maps["mask"]]
    shade = (0.85 + 0.10 * np.sin(a / 3) + 0.04 * np.cos(x / 2))[:, :, None]
    rgb = (color * shade).astype("uint8")
    image = Image.fromarray(rgb)
    image.save(folder / "input_resized.png")
    Image.fromarray(maps["mask"]).save(folder / "mask_ids.png")
    colored = Image.fromarray(color)
    colored.save(folder / "mask_color.png")
    Image.blend(image, colored, 0.45).save(folder / "overlay.png")
    for name in MAPS:
        np.save(folder / (name + ".npy"), maps[name].astype("<f4"), allow_pickle=False)
        Image.fromarray(np.rint(maps[name] * 255).astype("uint8")).save(
            folder / (name + "_preview.png")
        )
    digest = sha((folder / "input_resized.png").read_bytes())
    report.update(
        model_version=CFG["model_version"],
        model_sha256=CFG["model_files_sha256"]["model.safetensors"],
        image_sha256=digest,
        device="cpu",
        original_size_wh=[256, 256],
        output_size_hw=[256, 256],
        class_names={str(i): v for i, v in enumerate(predict.CLASS_NAMES)},
        predicted_pixel_fraction={
            str(i): float((maps["mask"] == i).mean()) for i in range(4)
        },
        temperature=CFG["temperature"],
        review_threshold=CFG["review_threshold"],
        review_score_definition=CFG["review_score_definition"],
        review_score_temperature=1.0,
        uncertainty_note="Synthetic normalized entropy. Unflagged does not mean safe.",
        terrain_concern_note="Synthetic. " + predict.LIMITATION,
        physical_risk_validated=False,
        model_load_seconds=0.0,
        single_warm_forward_and_postprocess_seconds=0.0,
        output_schema_version="marstriage-research-v1",
        outputs={
            p.name: dict(bytes=p.stat().st_size, sha256=sha(p.read_bytes()))
            for p in folder.iterdir()
        },
    )
    put(folder / "result.json", report)
    aws_job.verify_outputs(folder, digest, CFG)
    return digest


def marker(folder, digest):
    outputs = {}
    for name in NAMES:
        raw = (folder / name).read_bytes()
        outputs[name] = dict(
            key=PREFIX + name,
            size_bytes=len(raw),
            sha256=sha(raw),
            version_id="mock-" + sha(raw)[:20],
        )
    return dict(
        job_id=EXEC,
        status="SUCCEEDED",
        model_version=CFG["model_version"],
        input_key="inputs/jobs/" + JOB + "/image.png",
        input_version_id="mock-input-v1",
        input_sha256=digest,
        outputs=outputs,
    )


class Problem(Exception):
    pass


def url(name, version):
    return f"https://fixtures.invalid/{JOB}/{name}?versionId={version}"


class Store:
    def __init__(self, manifest):
        self.raw = encode(manifest)
        self.version = PIN
        self.reads = 0
        self.links = []
        self.job = dict(
            owner=OWNER,
            status="SUCCEEDED",
            model_version=CFG["model_version"],
            input_key="inputs/jobs/" + JOB + "/image.png",
            input_version_id="mock-input-v1",
            sha256=manifest["input_sha256"],
            result_bucket=BUCKET,
            result_key=PREFIX + "completed.json",
            result_version_id=PIN,
            result_sha256=sha(self.raw),
        )

    def load(self, job, who):
        if job != JOB or who != self.job["owner"]:
            raise Problem(404, "Job not found")
        return self.job

    def get_object(self, **kwargs):
        assert kwargs == dict(Bucket=BUCKET, Key=self.job["result_key"], VersionId=PIN)
        self.reads += 1
        return dict(Body=io.BytesIO(self.raw), VersionId=self.version)

    def generate_presigned_url(self, method, Params, ExpiresIn, HttpMethod):
        assert method == "get_object" and ExpiresIn == 300 and HttpMethod == "GET"
        name = Params["Key"].removeprefix(PREFIX)
        assert (
            Params["Bucket"] == BUCKET and Params["ResponseCacheControl"] == "no-store"
        )
        assert Params["ResponseContentType"] == aws_job.content_type(name)
        assert (
            Params["ResponseContentDisposition"]
            == ("inline" if name.endswith(".png") else "attachment")
            + f'; filename="{name}"'
        )
        self.links.append(name)
        return url(name, Params["VersionId"])

    def response(self, who=OWNER):
        def respond(status, body):
            return dict(
                statusCode=status,
                headers={
                    "content-type": "application/json",
                    "cache-control": "no-store",
                },
                body=json.dumps(body),
            )

        try:
            return job_results.get_results(
                JOB, who, self.load, self, BUCKET, respond, Problem
            )
        except Problem as exc:
            return respond(exc.args[0], dict(message=exc.args[1]))


def examples(man):
    good = Store(man).response()
    yield "success", good
    pending = Store(man)
    pending.job["status"] = "RUNNING"
    yield "pending", pending.response()
    yield "denied", Store(man).response("other")
    bad = Store(man)
    bad.raw += b" "
    yield "bad_manifest", bad.response()
    for case in (
        "missing",
        "extra",
        "substituted",
        "wrong_version",
        "corrupt",
        "unsafe_url",
    ):
        body = json.loads(good["body"])
        files = body["files"]
        rec = files["overlay.png"]
        if case == "missing":
            del files["confidence.npy"]
        elif case == "extra":
            files["unexpected.png"] = deepcopy(rec)
        elif case == "substituted":
            files["overlay.png"] = files["mask_color.png"]
        elif case == "wrong_version":
            rec["version_id"] = "mock-wrong"
        elif case == "corrupt":
            rec["sha256"] = "0" * 64
        elif case == "unsafe_url":
            rec["url"] = "https://other.invalid/overlay.png"
        yield case, dict(good, body=json.dumps(body))


def build(root):
    assert sha(PIPELINE.read_bytes()) == aws_job.PIPELINE_SHA
    root.mkdir(mode=0o700, exist_ok=False)
    folder = root / "assets"
    man = marker(folder, assets(folder))
    put(root / "completed.json", man)
    put(root / "job.json", Store(man).job)
    responses = root / "responses"
    responses.mkdir()
    cases = {}
    for name, response in examples(man):
        put(responses / (name + ".json"), response)
        cases[name] = dict(status=response["statusCode"], render=name == "success")
    put(
        root / "index.json",
        dict(
            synthetic=True,
            inference_executed=False,
            network=False,
            note="Offline fixture only. Model identity and zero durations are placeholders.",
            cases=cases,
        ),
    )
