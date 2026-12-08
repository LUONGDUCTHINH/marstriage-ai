"""Frozen MARSTRIAGE-AI E1 CPU inference; research use only."""

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image

CLASS_NAMES = ["Soil", "Bedrock", "Sand", "Big rock"]
PALETTE = np.array(
    [[139, 90, 43], [145, 145, 145], [235, 205, 135], [190, 60, 60]], dtype=np.uint8
)
LIMITATION = "Illustrative terrain concern only; not physical risk, traversability, or operational safety validation. Human review required as appropriate; unflagged does not mean safe."


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def letterbox(image, prep):
    h, w = prep["target_hw"]
    scale = min(w / image.width, h / image.height)
    nw, nh = (
        max(1, min(w, round(image.width * scale))),
        max(1, min(h, round(image.height * scale))),
    )
    canvas = Image.new("RGB", (w, h), 0)
    canvas.paste(
        image.convert("RGB").resize((nw, nh), Image.Resampling.BILINEAR),
        ((w - nw) // 2, (h - nh) // 2),
    )
    return np.asarray(canvas, dtype=np.uint8).copy()


def normalize(rgb, prep):
    x = rgb.astype(np.float32) * np.float32(prep["rescale_factor"])
    x = (x - np.asarray(prep["image_mean"], dtype=np.float32)) / np.asarray(
        prep["image_std"], dtype=np.float32
    )
    return np.ascontiguousarray(x.transpose(2, 0, 1))


def postprocess(logits, config):
    z = np.asarray(logits, dtype=np.float64)
    if z.shape != (256, 256, 4) or not np.isfinite(z).all():
        raise ValueError("Invalid upsampled logits")

    def probabilities(t):
        x = z.reshape(-1, 4) / t
        x -= x.max(axis=1, keepdims=True)
        e = np.exp(x)
        return e / e.sum(axis=1, keepdims=True)

    def entropy(p):
        return np.clip(
            -(p * np.log(np.maximum(p, 1e-300))).sum(axis=1) / math.log(4), 0, 1
        )

    raw, cal = probabilities(1.0), probabilities(config["temperature"])
    pred = raw.argmax(axis=1)
    if not np.array_equal(pred, cal.argmax(axis=1)):
        raise RuntimeError("Temperature changed class prediction")
    h_raw, h_cal = entropy(raw), entropy(cal)
    weights = np.array(config["terrain_weights"], dtype=np.float64)
    expected = cal @ weights
    mix = config["uncertainty_weight"]
    concern = (1 - mix) * expected + mix * h_cal
    k = max(1, math.ceil(h_raw.size * 0.1))
    score = float(np.partition(h_raw, h_raw.size - k)[-k:].mean())

    def map2(v):
        return v.reshape(256, 256)

    maps = {
        "mask": map2(pred).astype(np.uint8),
        "entropy": map2(h_raw),
        "calibrated_entropy": map2(h_cal),
        "confidence": map2(cal.max(axis=1)),
        "terrain_concern": map2(concern),
    }
    metrics = {
        "uncertainty_top10_mean_entropy": score,
        "review_required": bool(score >= config["review_threshold"]),
        "mean_calibrated_confidence": float(cal.max(axis=1).mean()),
        "mean_calibrated_entropy": float(h_cal.mean()),
        "mean_expected_concern": float(expected.mean()),
        "mean_terrain_concern": float(concern.mean()),
    }
    return maps, metrics


class Predictor:
    def __init__(self, bundle, threads=2):
        from importlib.metadata import version

        import torch
        from transformers import SegformerForSemanticSegmentation

        self.torch = torch
        self.bundle = Path(bundle)
        self.config = read_json(self.bundle / "pipeline.json")
        for pkg, expected in self.config["runtime_versions"].items():
            actual = version(pkg)
            allowed = {expected}

            # Official Linux CPU wheels include a local version suffix.
            if pkg in {"torch", "torchvision"}:
                allowed.add(f"{expected}+cpu")

            if actual not in allowed:
                raise RuntimeError(
                    f"Runtime version mismatch: {pkg} {actual} not in {sorted(allowed)}"
                )
        for name, digest in self.config["model_files_sha256"].items():
            if sha256(self.bundle / "model" / name) != digest:
                raise RuntimeError(f"Model file mismatch: {name}")
        self.prep = read_json(self.bundle / "model/preprocessing.json")
        if threads < 1:
            raise ValueError("threads must be positive")
        torch.set_num_threads(threads)
        started = time.perf_counter()
        self.model, info = SegformerForSemanticSegmentation.from_pretrained(
            str(self.bundle / "model"),
            local_files_only=True,
            use_safetensors=True,
            output_loading_info=True,
        )
        if any(
            info.get(k)
            for k in (
                "missing_keys",
                "unexpected_keys",
                "mismatched_keys",
                "error_msgs",
            )
        ):
            raise RuntimeError(f"Checkpoint loading mismatch: {info}")
        if (
            list(self.model.config.hidden_sizes) != [32, 64, 160, 256]
            or self.model.config.num_labels != 4
            or [self.model.config.id2label[i] for i in range(4)] != CLASS_NAMES
            or sum(p.numel() for p in self.model.parameters()) != 3715172
        ):
            raise RuntimeError("Architecture or label mismatch")
        self.model = self.model.float().eval().requires_grad_(False).to("cpu")
        self.load_seconds = time.perf_counter() - started

    def predict(self, image):
        import torch.nn.functional as F

        started = time.perf_counter()
        rgb = letterbox(image, self.prep)
        tensor = self.torch.from_numpy(normalize(rgb, self.prep)).unsqueeze(0)
        with self.torch.inference_mode():
            logits = self.model(pixel_values=tensor).logits
            logits = F.interpolate(
                logits, size=(256, 256), mode="bilinear", align_corners=False
            )
            z = logits[0].permute(1, 2, 0).cpu().numpy()
        maps, report = postprocess(z, self.config)
        report.update(
            {
                "model_sha256": self.config["model_files_sha256"]["model.safetensors"],
                "model_version": self.config["model_version"],
                "device": "cpu",
                "original_size_wh": list(image.size),
                "output_size_hw": [256, 256],
                "class_names": dict(enumerate(CLASS_NAMES)),
                "predicted_pixel_fraction": {
                    str(i): float((maps["mask"] == i).mean()) for i in range(4)
                },
                "temperature": self.config["temperature"],
                "review_threshold": self.config["review_threshold"],
                "review_score_definition": self.config["review_score_definition"],
                "review_score_temperature": 1.0,
                "uncertainty_note": "Normalized entropy is not an error probability. Full output including letterbox padding.",
                "terrain_concern_note": LIMITATION,
                "physical_risk_validated": False,
                "model_load_seconds": self.load_seconds,
                "single_warm_forward_and_postprocess_seconds": time.perf_counter()
                - started,
            }
        )
        return rgb, maps, report

    def run_file(self, image_path, output_dir):
        image_path, output_dir = Path(image_path), Path(output_dir)
        if output_dir.exists():
            raise FileExistsError(output_dir)
        if image_path.stat().st_size > 10 * 1024 * 1024:
            raise ValueError("Image exceeds 10 MiB")
        with Image.open(image_path) as im:
            if im.format not in {"PNG", "JPEG"} or im.width * im.height > 16_777_216:
                raise ValueError("Use PNG/JPEG, at most 16 megapixels")
            im.load()
            image = im.convert("RGB")
        # Warm forward; report measures the next complete preprocessing/forward/postprocess call.
        self.predict(image)
        rgb, maps, report = self.predict(image)
        report["image_sha256"] = sha256(image_path)
        output_dir.mkdir(parents=True, exist_ok=False)
        mask = maps["mask"]
        input_image = Image.fromarray(rgb)
        colored = Image.fromarray(PALETTE[mask])
        input_image.save(output_dir / "input_resized.png")
        Image.fromarray(mask).save(output_dir / "mask_ids.png")
        colored.save(output_dir / "mask_color.png")
        Image.blend(input_image, colored, 0.45).save(output_dir / "overlay.png")
        for key in ("entropy", "calibrated_entropy", "confidence", "terrain_concern"):
            np.save(
                output_dir / f"{key}.npy",
                maps[key].astype(np.float32),
                allow_pickle=False,
            )
            Image.fromarray(
                np.rint(np.clip(maps[key], 0, 1) * 255).astype(np.uint8)
            ).save(output_dir / f"{key}_preview.png")
        report["output_schema_version"] = "marstriage-research-v1"
        report["outputs"] = {
            p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)}
            for p in sorted(output_dir.iterdir())
        }
        (output_dir / "result.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    print(
        json.dumps(
            Predictor(args.bundle, args.threads).run_file(args.image, args.output_dir),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
