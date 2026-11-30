import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from transformers import SegformerForSemanticSegmentation

PALETTE = np.array(
    [
        [139, 90, 43],
        [145, 145, 145],
        [235, 205, 135],
        [190, 60, 60],
    ],
    dtype=np.uint8,
)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()

    if args.threads < 1:
        raise ValueError("--threads phải lớn hơn 0.")
    if args.output_dir.exists():
        raise FileExistsError(f"Thư mục output đã tồn tại: {args.output_dir}")

    torch.set_num_threads(args.threads)

    for name in ("config.json", "model.safetensors", "preprocessing.json"):
        if not (args.model_dir / name).is_file():
            raise FileNotFoundError(args.model_dir / name)

    prep = json.loads((args.model_dir / "preprocessing.json").read_text())
    height, width = map(int, prep["target_hw"])

    if height != width or prep["resize"] != "letterbox":
        raise ValueError("Yêu cầu target vuông và preprocessing letterbox.")
    if prep.get("do_reduce_labels") is not False:
        raise ValueError("AI4MARS phải giữ nguyên label 0.")
    if prep["image_interpolation"] != "bilinear":
        raise ValueError("Image interpolation phải là bilinear.")

    with Image.open(args.image) as source:
        source.load()
        image = source.convert("RGB")

    if image.width != image.height:
        raise ValueError("Bản đầu chỉ nhận ảnh vuông. Dùng ảnh AI4MARS 1024x1024.")

    resized = image.resize(
        (width, height),
        resample=Image.Resampling.BILINEAR,
    )
    pixels = np.asarray(resized, dtype=np.float32)
    pixels *= np.float32(prep["rescale_factor"])

    mean = np.asarray(prep["image_mean"], dtype=np.float32)
    std = np.asarray(prep["image_std"], dtype=np.float32)
    if mean.shape != (3,) or std.shape != (3,) or np.any(std <= 0):
        raise ValueError("Mean/std không hợp lệ.")

    pixels = (pixels - mean) / std
    tensor = torch.from_numpy(
        np.ascontiguousarray(pixels.transpose(2, 0, 1))
    ).unsqueeze(0)

    started = time.perf_counter()
    model, loading_info = SegformerForSemanticSegmentation.from_pretrained(
        args.model_dir,
        local_files_only=True,
        use_safetensors=True,
        output_loading_info=True,
    )

    for key in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs"):
        if loading_info.get(key):
            raise RuntimeError(f"Checkpoint không khớp: {key}: {loading_info[key]}")

    model = model.to("cpu").eval()
    if model.config.num_labels != 4:
        raise ValueError("Checkpoint phải có đúng 4 lớp.")
    load_seconds = time.perf_counter() - started

    with torch.inference_mode():
        model(pixel_values=tensor)  # Warm-up.

        started = time.perf_counter()
        logits = model(pixel_values=tensor).logits
        logits = F.interpolate(
            logits,
            size=(height, width),
            mode="bilinear",
            align_corners=False,
        )
        probabilities = logits.softmax(dim=1)
        mask = probabilities.argmax(dim=1)[0].numpy().astype(np.uint8)
        entropy = (
            -(probabilities * probabilities.clamp_min(1e-8).log()).sum(dim=1)
            / math.log(4)
        )[0].numpy()
        inference_seconds = time.perf_counter() - started

    if not np.isfinite(entropy).all():
        raise RuntimeError("Entropy chứa NaN hoặc infinity.")

    args.output_dir.mkdir(parents=True, exist_ok=False)

    Image.fromarray(mask).save(args.output_dir / "mask_ids.png")
    Image.fromarray(PALETTE[mask]).save(args.output_dir / "mask_color.png")
    resized.save(args.output_dir / "input_resized.png")

    Image.blend(
        resized,
        Image.fromarray(PALETTE[mask]),
        alpha=0.45,
    ).save(args.output_dir / "overlay.png")

    np.save(args.output_dir / "entropy.npy", entropy)
    preview = (np.clip(entropy, 0, 1) * 255).round().astype(np.uint8)
    Image.fromarray(preview).save(args.output_dir / "entropy_preview.png")

    flat = entropy.ravel()
    count = max(1, math.ceil(flat.size * 0.1))
    score = float(np.partition(flat, flat.size - count)[-count:].mean())

    report = {
        "model_sha256": sha256_file(args.model_dir / "model.safetensors"),
        "image_sha256": sha256_file(args.image),
        "device": "cpu",
        "original_size_wh": list(image.size),
        "output_size_hw": [height, width],
        "class_names": model.config.id2label,
        "predicted_pixel_fraction": {
            str(label): float((mask == label).mean()) for label in range(4)
        },
        "uncertainty_top10_mean_entropy": score,
        "uncertainty_note": "Heuristic; not a calibrated error probability.",
        "model_load_seconds": load_seconds,
        "single_warm_forward_and_postprocess_seconds": inference_seconds,
    }

    (args.output_dir / "result.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
