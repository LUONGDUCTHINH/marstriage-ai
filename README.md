# MARSTRIAGE-AI

**Martian terrain segmentation, uncertainty estimation and human-in-the-loop review**

**Research candidate · Local CPU inference and human review available · AWS runtime HOLD**

A rover image can contain thousands of uncertain pixels. MARSTRIAGE-AI groups those pixels into four terrain classes and gives each image a review score. A reviewer can inspect the prediction, correct a region and export the original mask, the correction and a record linking them to the input.

[Portfolio case study](docs/portfolio/README.md) · [Demo script](docs/portfolio/DEMO.md) · [Local CPU viewer](frontend/e1-offline/local/README.md) · [Model card](services/research_v1/inference/bundle/MODEL_CARD.md)

## Run the offline demo

- **Portable demo** — Extract the prepared offline kit and open `index.html`. Its synthetic example supports inspection, editing, review and export without Python, model weights or a network connection.
- **Real inference on the prepared Mac** — Open [Start-E1.command](frontend/e1-offline/Start-E1.command) in Finder or use the command below from the project root. This requires the existing Python environment and the private model bundle. A fresh clone contains source and documentation only.

```sh
.venv/bin/python -I -B frontend/e1-offline/local/server.py
```

Open the printed loopback address. Select **Thử ảnh tổng hợp** to run the model on the local example, or choose a square PNG or JPEG up to 10 MiB and 4096 pixels per side. Export the history and masks before reloading. Press Control+C in Terminal to stop the server.

This research prototype supports interpretation of imagery. Terrain concern is illustrative and cannot establish traversability or physical safety. Cloud execution remains on hold.

## Research objectives

- Compare TinyUNet, DeepLabV3+ and SegFormer-B0 for four-class AI4MARS segmentation (soil, bedrock, sand and big rock).
- Evaluate a compact checkpoint using validation and held-out test results, without selecting models on the test set.
- Calibrate predictive probabilities and prioritize uncertain predictions for human review.
- Preserve model provenance, original predictions, corrections and audit history.
- Develop an AWS-oriented inference and review architecture while retaining compatibility with the earlier E0 workflow.

## Research results

### Model comparison

| Model | Validation mIoU | Primary test mIoU (`test_min3`) | Primary test big rock IoU |
| --- | ---: | ---: | ---: |
| TinyUNet | 63.68% | 72.34% | 19.18% |
| DeepLabV3+ | 80.56% | 83.35% | 47.22% |
| SegFormer-B0 E0 | 83.04% | 81.61% | 40.27% |
| SegFormer-B0 E1 (selected) | 83.11% | 76.97% | 22.88% |

The validation rule selected E1 by a margin of 0.07 percentage points over E0. DeepLabV3+ scored highest on the primary test variant. These single runs show a generalization gap, especially for big rocks. The annotation variants share images. On `test_min3`, 35 of 322 images had no valid pixels and 34.64% of all pixels had valid labels. No independent test measured the combined calibration and review workflow.

### Calibration and review prioritization

| Metric | Development assessment result |
| --- | ---: |
| Expected calibration error (before → after) | 2.55% → 0.57% |
| Negative log-likelihood (before → after) | 0.183926 → 0.115761 |
| Temperature | 2.134896971 |
| Images flagged for review | 145 / 690 (21.01%) |
| High-error image capture | 44.53% |
| Big rock false-positive capture | 80.92% |

The frozen review rule flags predictions when the mean of the top 10% of **uncalibrated normalized pixel entropy** is at least 0.5229944672944172. Temperature-scaled confidence and entropy are additional outputs; they do not replace the original review score.

The policy misses some errors, including confident errors. Unflagged predictions are not necessarily correct or safe. No improvement from actual human corrections has been measured.

### Selected model

- Version: `segformer-b0-e1-20261201`
- Parameters: 3,715,172
- Model resolution: 256 × 256
- Frozen checkpoint SHA-256: `fd8c0649b5ac221218245e2920170ce397a12ee365a44e5ff90285ddd1fe2e15`
- Frozen policy SHA-256: `a9a8af3d4367d3e46322ac82433cf11b326334fa919b8d24b806e3181dd445c9`

See the [model card](services/research_v1/inference/bundle/MODEL_CARD.md) for limitations and provenance.

## System architecture

The [local architecture and evidence](docs/portfolio/README.md#three-execution-paths) separate the browser demo, CPU viewer and simulated backend regression. The diagram below shows the **target AWS design**. Selected infrastructure exists. End-to-end cloud acceptance remains pending.

```mermaid
flowchart TD
    U[Web client / review dashboard] --> C[Cognito authentication]
    U --> A[API Gateway]
    C -. JWT authorization .-> A
    A --> L[Lambda job and review API]
    L --> J[(DynamoDB job state)]
    L --> S[(Versioned S3 input)]
    U -. Presigned upload .-> S
    J --> D[Job dispatcher]
    D --> Q[SQS]
    Q --> W[ECS Fargate ARM64 worker]
    W --> M[SegFormer-B0 E1 inference]
    M --> O[(Versioned S3 outputs)]
    W --> J
    O --> L
    L --> R[(DynamoDB review state and audit)]
    L --> X[(Separate versioned correction masks)]
    L --> U
```

The research implementation is isolated in `services/research_v1/`. The existing inference, job API and dispatcher directories are retained. The candidate worker and API require a reviewed deployment configuration and integration before staging.

### Inference and review

E1 retains the seven legacy result files and adds six calibrated confidence, entropy and terrain concern outputs:

| Output group | Files |
| --- | --- |
| Image and segmentation | `input_resized.png`, `mask_ids.png`, `mask_color.png`, `overlay.png` |
| Raw uncertainty | `entropy.npy`, `entropy_preview.png` |
| Metadata | `result.json` |
| Calibrated confidence | `confidence.npy`, `confidence_preview.png` |
| Calibrated entropy | `calibrated_entropy.npy`, `calibrated_entropy_preview.png` |
| Illustrative terrain concern | `terrain_concern.npy`, `terrain_concern_preview.png` |

The terrain concern score combines hypothetical class weights and calibrated entropy. It is an exploratory indicator, not a validated physical risk or traversability estimate.

The review backend supports owner-scoped access, lazy registration of completed E1 jobs, APPROVE / REJECT / CORRECT decisions, revision checks, idempotent retries and audit events. Correction masks are stored separately from model predictions. Final decisions cannot be reopened in RC1. The queue is owner-scoped and lists registered jobs, including terminal states; it is not a global assignment system.

### Review API candidate

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/web/jobs/{job_id}/review` | Register or retrieve review state |
| POST | `/web/jobs/{job_id}/review` | Submit a review decision |
| GET | `/web/jobs/{job_id}/review/history` | Retrieve public audit history |
| GET | `/web/jobs/{job_id}/review/correction` | Retrieve version-pinned correction URL |
| GET | `/web/reviews` | List caller's registered reviews |

See [OpenAPI](services/research_v1/docs/openapi.json) and [API handoff](services/research_v1/docs/API_HANDOFF.md). Reviewer entitlement must be determined server-side; live JWT verification and browser integration remain pending.

## Local performance and cost

Benchmarked on macOS ARM64, Python 3.13.9, two CPU threads, using synthetic square inputs and the frozen model.

| Mode | Samples | Mean (ms) | P50 (ms) | P95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| Warm prediction | 60 | 246.54 | 181.70 | 494.01 |
| Serialized run | 12 | 355.76 | 331.92 | 491.17 |
| Fresh Python process | 5 | 4789.59 | 3897.28 | 7236.97 |

Warm sequential throughput was approximately 4.06 images/s; warm process peak RSS was 267.25 MiB. The mean output size was approximately 1.20 MB per job (13 files). The serialized run includes two forwards and serialization. Process RSS is not total container memory. Fresh Python processes are not AWS cold starts; no cloud concurrency benchmark has been performed.

The Notebook 30 cost simulation uses an illustrative 2-vCPU, 4-GB, one-job-per-task configuration. For 1,000 jobs/day, modeled subtotals are USD 54.10, 103.10 and 250.10 per month for task lifetimes of 60, 120 and 300 seconds respectively. Regional rates and workload assumptions are unverified; several services and transfer costs are excluded. These figures are not a cloud bill or a pricing quote.

## Repository layout

```text
.github/                         CI and contribution workflows
docs/                            Project and research documentation
frontend/e1-offline/             Synthetic viewer and loopback CPU application
offline/e1_results/              Synthetic fixtures and E1 contract validation
infra/aws/                       Existing AWS infrastructure
notebooks/                       Research and engineering notebooks 01–31
src/marstriage_ai/               Core Python package and data loader
services/
    inference/                   Existing inference service
    job_api/                     Existing job API
    job_dispatcher/              Existing dispatcher
    research_v1/
        api/                     RC1 API and review backend
        inference/               RC1 worker and Dockerfile
            bundle/              Public source/configuration subset, no weights
        docs/                    OpenAPI and API handoff
        terraform/               Unvalidated staging candidates
        tests/                   Offline review and HTTP test harnesses
tests/                           Existing package tests
artifacts/                       Local research outputs (Git-ignored)
data/                            Local data/cache (Git-ignored)
```

## Foundation development setup

The original foundation uses Python 3.11 or newer (the existing CI configuration covers Python 3.11–3.14). The E1 research runtime was verified locally on Python 3.13.9; compatibility with all foundation CI versions is not established.

```bash
git clone https://github.com/LUONGDUCTHINH/marstriage-ai.git
cd marstriage-ai
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.

Run the existing repository checks:

```bash
python -m ruff check .
python -m ruff format --check .
python -m pytest tests/unit
python -m build
```

These are commands to run, not assertions that the full repository checks have passed for RC1.

### Load AI4MARS

```bash
python -m pip install -e ".[data]"
python -m marstriage_ai.data.ai4mars
```

The original README estimates approximately 6.47 GB for the download and 13 GB including the prepared Arrow cache. Local cache and provenance live under `data/cache/ai4mars/`; an existing `HF_HOME` takes precedence for the Hugging Face Hub cache.

```python
from marstriage_ai.data.ai4mars import load_ai4mars

ds = load_ai4mars()  # train, test_min1, test_min2, test_min3
sample_stream = load_ai4mars("train", streaming=True)
```

The loader uses the pinned `hassanjbara/AI4MARS` source. The E1 model card records dataset revision `93dbb79de6cd234799750b6129fbfb3b197582fa`. See [data documentation](docs/data/README.md). Confirm dataset and model distribution rights before distributing assets.

### Run frozen E1 inference (private release required)

Obtain the authorized Notebook 25 deployment bundle from the team. Extract it into an isolated local, Git-ignored directory, verify `SHA256SUMS`, and install its requirements in a Python 3.13 environment. From the extracted bundle directory:

```bash
python predict.py --image /path/to/image.png --output-dir /path/to/new/output --threads 2
```

The checked-in source subset alone cannot run model inference: it does not contain model weights, full model configuration or all policy evidence. The standalone CLI accepts letterboxed non-square images; the RC1 AWS adapter currently requires square input. Do not deploy the candidate Dockerfile as-is: it also requires the full private bundle and a reviewed `deployment.json`. See the [inference security release notes](services/research_v1/inference/SECURITY_RELEASE.md) for the separate ARM64 build record.

### Research reproducibility

| Notebooks | Purpose |
| --- | --- |
| 01–19 | Dataset, training, comparisons, initial deployment experiments, optimization |
| 20–24 | Evaluation, calibration, review prioritization, failures, terrain concern |
| 25–28 | Packaging, local AWS adapter, review backend and API |
| 29–31 | Local E2E, performance/security/cost, release evidence |

Notebook 20–31 execution outputs are intentionally cleared in the source repository. Reproducing later notebooks requires the upstream private artifacts and exact run IDs; a clean clone alone does not recreate the frozen release. Preserve split provenance, checkpoint hashes, dependencies and raw evidence. Do not retune against the primary test set.

## Testing and verification

[Current offline regression](docs/portfolio/README.md#verification) covers 62 pytest cases, separate HTTP and review helpers, fixture checks and browser journeys. The table below preserves earlier notebook and source integration results.

| Evidence | Reported checks passed |
| --- | ---: |
| Notebook 26 — inference integration | 9 |
| Notebook 27 — review backend | 21 |
| Notebook 28 — API integration | 28 |
| Notebook 29 — local E2E | 29 |
| Notebook 30 — security evidence checks | 9 |
| Source integration — review regression | 20 |
| Source integration — DynamoDB stub | 1 |
| Source integration — HTTP regression | 27 |

Source integration also reported zero Ruff errors and successful Python compilation for `services/research_v1/`. These are local results with overlapping checks; do not sum them as unique tests. Cloud services were simulated or stubbed in the RC1 test evidence. The full repository CI, target container and real cloud tests have not been verified by this source-integration run.

Run the combined offline regression in the prepared Python 3.13 project environment.

```sh
.venv/bin/python -IB offline/check_ci.py
```

The runner configures synthetic identity values, loads the Notebook 26 review fixture and requires the private local model. See [offline CI prerequisites](docs/operations/README.md#offline-e1-regression) for running a restored copy. Cloud runtime remains on HOLD.

## Deployment readiness

AWS application runtime remains **HOLD**. The isolated A01 attempt remains incomplete and consumed. Its post-remediation retest is deferred. Runtime KMS behavior, delayed writes and independent recovery remain unresolved. No demo step grants cloud execution authority.

Before any production release, review the following areas.

- Reconfirm the target Linux ARM64 build, locked dependencies and base image for the exact release.
- Container CVE and SBOM scans.
- Real signed Cognito JWT and reviewer entitlement checks.
- Terraform validation/plan and least-privilege IAM review.
- Verify version-pinned completion reads against live storage and reconcile unreferenced correction masks. The local checks cover version pinning. C29 and C32 remain open.
- Real DynamoDB transactions, SQS retries/DLQ, networking and load tests.
- Frontend authorization, CORS, content handling and browser E2E.
- Cloud cost verification, billing alarms, retention and rollback rehearsal.
- Global reviewer assignment if required (current queue is owner-scoped).

No automatic deployment, retraining or production rollout is implied by these instructions. Retain the previous worker and API versions for rollback.

## Team responsibilities

| Member | Role | Primary responsibility |
| --- | --- | --- |
| Thịnh | Project Lead | Scope, architecture decisions, coordination, review |
| Khoa | DevOps & Frontend | CI, developer tooling, frontend and review UI |
| Trí | Data & Evaluation | Data provenance, splits, metrics and evaluation |
| Long | AWS & Backend | Backend contracts, AWS design and infrastructure |
| Hùng | Computer Vision | Segmentation models, inference and uncertainty methods |

See [team ownership](docs/team.md) and the [contribution guide](CONTRIBUTING.md).
GitHub handles have not been assigned to the CODEOWNERS template.

## Documentation and contribution

- [Documentation index](docs/README.md)
- [Existing architecture documentation](docs/architecture/README.md)
- [Existing roadmap](docs/roadmap.md)
- [Existing AWS documentation](infra/aws/README.md)
- [Contribution guide](CONTRIBUTING.md)

The original architecture and roadmap documents may describe an earlier project phase; consult the RC1 model card, API handoff and private release evidence for the current candidate. Keep datasets, weights, credentials, presigned URLs, Terraform state and generated artifacts out of Git. Review source and CI evidence in a feature branch before merging or deploying.
