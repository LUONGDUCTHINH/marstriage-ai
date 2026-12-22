# Segmentation and review evaluation

Trí owns evaluation. Hùng provides the checkpoint, aligned logits and model
configuration. Install the optional dependencies from the repository root.

```bash
python -m pip install -e ".[evaluation]"
python -m marstriage_ai.evaluation --help
```

## Score an image in Python

This synthetic example includes one ignored pixel. The prediction and
reference share the class order defined in [the data package](../data/README.md).

```python
import numpy as np
from marstriage_ai.data import IGNORE_INDEX
from marstriage_ai.evaluation import Calibration, confusion, review_score, segmentation

truth = np.array([[0, 3, IGNORE_INDEX]], dtype=np.uint8)
logits = np.array([[[4, 0, 0, 0], [0, 1, 0, 3], [0, 0, 0, 0]]], dtype=float)
counts = confusion(truth, logits.argmax(axis=-1))
metrics = segmentation(counts)
assert metrics["valid_pixels"] == 2 and metrics["miou"] == 1.0
cal = Calibration()
cal.add(logits, truth)
print(cal.summary()["ece"], review_score(logits))
```

For multiple images, sum the four-by-four confusion matrices before calling
`segmentation`. Rows represent reference classes and columns represent
predictions. The report includes per-class support, false positives, false
negatives and IoU. Mean IoU omits classes with zero union. Undefined ratios
are null. Calibration pools labeled pixels for 15-bin expected calibration
error (ECE) and negative log-likelihood (NLL).

## Required local inputs

The file workflow consumes existing prepared masks, images and pre-softmax
predictions. The raw loader's cache metadata cannot replace a split manifest.
Keep inputs, model files and generated artifacts outside Git.

| Input | Required contents |
|---|---|
| Prepared CSV | One row per annotation with `sample_id`, `image_id`, `product_id`, `group_id`, `source_split`, `split`, `annotation_variant`, `eligible`, `dataset_version`, `source_revision`, `source_image_sha256`, `source_pixel_sha256`, `image_path`, `mask_path`, `processed_image_sha256` and `processed_mask_sha256`. |
| Prepared files | RGB images and aligned single-channel class masks. Paths are relative to the parent of the manifest directory unless `--data-root` is supplied. |
| Prediction CSV | `sample_id,model_sha256,processed_image_sha256,logits_path,logits_sha256`. Paths are relative to the CSV. Supply finite floating H×W×4 logits as a .npy file or under the `logits` key of a .npz archive. |
| Model identity | SHA-256 of the specific checkpoint file that generated the predictions. Select learned checkpoints on validation only. |

Use `true` or `false` for eligibility. Source train maps to the crowd
annotation and can supply prepared train and validation rows. Expert variants
`test_min1`, `test_min2` and `test_min3` share image identities in the test
partition. Score them separately. The evaluator checks group, image, source
byte and decoded-pixel identities across splits, reserving unscorable expert
images as well. Perceptual near-duplicate screening belongs to preparation.

## Freeze and assess

The following PowerShell example uses the local tri-v1 directory convention.
Set the input paths to the prepared run and model outputs you have. Each
command writes a new directory and rejects existing output paths.

```powershell
$m = 'artifacts/tri-data-v1/run-a/manifests/dataset_v1.csv'
$b = 'artifacts/tri-intensity-v1'
$sha = (Get-FileHash "$b/val/model.json" -Algorithm SHA256).Hash.ToLowerInvariant()
python -m marstriage_ai.evaluation freeze --manifest $m --predictions "$b/val/predictions.csv" --model-sha256 $sha --output reports/eval/policy
python -m marstriage_ai.evaluation assess --manifest $m --predictions "$b/val/predictions.csv" --policy reports/eval/policy/policy.json --partition development_assessment --output reports/eval/development
python -m marstriage_ai.evaluation assess --manifest $m --predictions "$b/test/predictions.csv" --policy reports/eval/policy/policy.json --partition test_min3 --output reports/eval/test_min3
```

1. **Freeze on validation.** The input index may contain only eligible validation
   IDs. Seed 42 partitions at least four whole validation groups into roughly
   half for calibration, one quarter for routing and the remainder for assessment.
   Fit temperature by weighted NLL on up to 512 sampled labeled pixels per
   calibration image. The fit requires all four classes. The tuning cutoff
   uses the highest-ranked fraction of image scores, with a default budget
   of 20% rounded up. Equality routes the image, so ties can increase workload.
2. **Preserve the policy.** Save the policy digest before expert assessment.
   The ranking score is the mean of the highest 10% of pixel entropies,
   rounded up, using raw softmax probabilities and dividing by log(4).
   Scoring includes letterbox padding. Reference code 255 is excluded from
   segmentation, calibration and correction metrics. Temperature affects
   confidence separately.
3. **Assess the frozen rule.** The primary expert variant is `test_min3`.
   Compare each cohort against no routing and a seeded random queue of
   equal size. Coverage is the retained image fraction. Risk is the number
   of wrong retained labeled pixels divided by all retained labeled pixels.
   High-error images have at least 5% pixel error. The report also measures
   big-rock false-positive capture. Never tune against expert results.

For the published E1 checkpoint, supply its digest and add
`--release-pipeline services/research_v1/inference/bundle/pipeline.json` to
`freeze`. This preserves the [release constants](../../services/research_v1/inference/bundle/pipeline.json),
including temperature 2.134896971053441 and raw entropy threshold
0.5229944672944172. Historical reproduction requires the original split,
weights and outputs. Applying E1 to a different split is a separate experiment.
Disclose any prior use of assessment groups for checkpoint selection.

Each assessment writes `uncertainty_metrics.json`, `per_image.json`,
`calibration.png` and `risk_coverage.png`. Development assessment alone also
writes `demo.json` and available examples of missed high-error images,
big-rock false positives and highest uncertainty. Keep the code revision,
dataset manifest, policy, input indexes and environment with each run.

## Human correction evidence

Keep the original model prediction, external reference annotation and final
human event separate. A flag measures queue workload. To estimate actual
error reduction, provide `--reviews reviews.csv` to `assess` with columns
`sample_id,decision,event_path,event_sha256,original_mask_path,correction_path`.
Paths are relative to that CSV. Link [final backend events](../../services/research_v1/api/review_backend.py)
to the same source image, model, versioned original prediction and reviewer.
Keep reviewers blind to independent expert references.

For `CORRECT`, supply a separate versioned grayscale PNG with class IDs 0–3.
Compare before and after on the same valid reference pixels. `APPROVE` and
explicit `NOT_REVIEWED` retain the original prediction. Leave artifact fields
empty for `NOT_REVIEWED`. A missing event or unresolved `REJECT` prevents a
whole-cohort estimate. With no linked corrections, paired effectiveness
remains unmeasured.
