# E1.10.1 | Offline results contract

Runtime HOLD. This standalone lab exercises the pure [results function](../../services/research_v1/api/job_results.py) with an in-memory owner lookup and fake object store. No SDK client, Lambda entrypoint, model weights, cloud login or external server is needed. The E0 viewer and RC1 stay untouched.

## Reproduce

From the repository root in the existing Python environment, run the following commands. Build requires a new destination under an existing directory and refuses overwrite.

```sh
.venv/bin/python -B offline/e1_results/lab.py check
.venv/bin/python -B offline/e1_results/lab.py build artifacts/e1-results-demo
```

Tested with Python 3.13.9, NumPy 2.5.4, Pillow 13.0.0, jsonschema 4.26.0 and botocore 1.44.15 (exception type for manifest reads). Run in a dedicated process. The lab clears AWS environment settings and blocks socket, process and AWS credential directory access via Python audit hooks. These are test guards, not an OS sandbox.

## Wire contract

[Web route](../../services/research_v1/api/web_identity.py) GET /web/jobs/{job_id}/results maps to GET /jobs/{job_id}/results. A fixture stores the proxy envelope. Parse its body string once to obtain the HTTP JSON body. Clients receiving ordinary HTTP already have the decoded transport layer. Headers use application/json and no-store.

| Boundary | Required behavior | Source or test |
| --- | --- | --- |
| Caller | The server derives the owner from authenticated context. Load the owner's 32 lowercase hex job ID before any storage read. A foreign job returns 404 without disclosure. | [Handler](../../services/research_v1/api/handler.py), test_owner. Mocked identity only. JWT and IAM validation remain out of scope |
| Internal reference | Match bucket, execution key, input identity and version. Read the exact manifest version, 1–65536 bytes, and verify SHA-256. Its job_id includes the execution suffix. | [Manifest reader](../../services/research_v1/api/manifest_ref.py), test_binding and test_pins |
| Public success | Require 200, requested job_id without execution suffix, SUCCEEDED, segformer-b0-e1-20261201, url_ttl_seconds 300 and exactly 13 files. Validate all metadata before any links are issued. | [Draft 2020-12 schema](results.schema.json) applies to the decoded success body. test_server_inventory and test_server_metadata_before_links |
| Each file | Require HTTPS URL, exact content_type, integer size_bytes from 1 through 52428800, 64 lowercase hex sha256 and nonempty version_id other than the string null. Verify actual bytes before rendering. | test_schema, test_corrupt_bytes and test_swapped_version_and_url |
| Error | Return a message without files. Never render a failed or partially validated result. | test_error_envelopes and test_tampered_success_responses |

The schema checks structure. [Fixture validation](verify.py) also binds job, owner, exact synthetic URL, bytes, versions and manifest against the trusted local harness. The synthetic file version uses a digest prefix. Real S3 versions are opaque. Production clients must never receive internal job or manifest records. Never log or persist real signed links.

## Inventory for a future local viewer

| Names in assets/ | Media and meaning |
| --- | --- |
| input_resized.png, mask_ids.png, mask_color.png, overlay.png | image/png, 256 × 256. Single-channel mask IDs 0 Soil, 1 Bedrock, 2 Sand, 3 Big rock |
| entropy.npy, confidence.npy, calibrated_entropy.npy, terrain_concern.npy | application/octet-stream, finite float32 arrays, 256 × 256, values in [0,1]. Disable pickle |
| entropy_preview.png, confidence_preview.png, calibrated_entropy_preview.png, terrain_concern_preview.png | image/png, grayscale maps rounded to 8 bits |
| result.json | application/json, marstriage-research-v1, frozen configuration, synthetic metrics and byte lengths and digests of the other 12 files |

[Postprocessing](../../services/research_v1/inference/bundle/predict.py) runs on procedural logits. The synthetic input is the same size as its preview. The configured model ID and hash are compatibility fields and zero timings are placeholders. No inference or performance measurement occurred. Review uses the top 10% mean raw normalized entropy at or above the frozen threshold. Terrain concern is illustrative. An unflagged result provides no safety assurance.

## Scenarios

Read index.json for expected outcomes. Only success may render. The pending case returns 409, denied returns 404, and bad_manifest returns 409. The six intentionally damaged 200 examples are missing, extra, substituted, wrong_version, corrupt and unsafe_url. These six are modified test responses. They do not represent observed RC1 failures.

The next viewer should map known names to local assets only after validating the full response. Never fetch fixtures.invalid or follow embedded URLs. Keep job.json and completed.json in the private test harness. The local fixture has no real expiration or live authorization. No recovery, runtime KMS, production access or A01 outcome is established.
