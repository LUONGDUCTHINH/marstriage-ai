# MARSTRIAGE-AI E1 Container Security Release

## Release candidate

- Image: marstriage-ai:e1-local-rc5
- Platform: Linux ARM64
- Model: segformer-b0-e1-20261201
- Python: 3.13.18
- Runtime user: UID 10001
- Security assessment date: 2026-12-08

## Reproducibility

- Base image pinned by SHA256 digest.
- Targeted Debian security patches pinned by version.
- 48 Python distributions pinned by version and wheel SHA256.
- Offline Python dependency installation.
- Frozen checkpoint and pipeline integrity verification.

The wheelhouse and private model files must be prepared
in a separate local build context before building.
They must not be committed to Git.

The local deployment.json is a placeholder.
It must not be used to start a cloud queue worker.

Bit-for-bit image reproducibility is not guaranteed.

## Validation

- Hardened inference: PASS
- Output verification: 13/13
- RC4-to-RC5 output SHA256 parity: 12/12
- Dependency consistency: PASS
- Effective Linux capabilities: zero
- No new privileges: verified
- Peak inference process RSS: 483.72 MiB

Parity was evaluated on one synthetic input.
This does not constitute a new model accuracy evaluation.

## Vulnerability assessment

| Severity | RC3 | RC5 |
|---|---:|---:|
| Critical | 0 | 0 |
| High | 62 | 48 |
| Medium | 90 | 70 |
| Low | 116 | 100 |
| Unknown | 12 | 12 |
| Total | 280 | 230 |

## Residual risk

CVE-2025-47273 is a suspected scanner false positive
associated with pip's embedded setuptools metadata.
RC4 inspection found no package_index.py module.
The original finding is retained in the raw scan report.

Other HIGH findings have no fixed version recorded
in the current scanner report.

Proposed mitigation:
- Non-root execution.
- Read-only application filesystem.
- Restricted Linux capabilities.
- Least-privilege IAM.
- Restricted network access.
- Strict input validation.
- No arbitrary command or package installation.

These controls do not establish that all remaining
vulnerabilities are unexploitable.

Trivy reported a third-party SBOM detection warning.
Raw scan results and SBOM evidence must be retained.

## Deployment gate

Status: LOCAL VALIDATION PASSED / STAGING APPROVAL PENDING

Before deployment:
- Confirm RC5 residual vulnerability evidence.
- Review remaining HIGH and UNKNOWN findings.
- Document risk owner and approval.
- Complete GitHub CI and code review.
- Confirm isolated AWS staging configuration.
- Verify cloud security controls and IAM policies.

Production readiness has not been established.

---

# RC6 Security Update — 2026-12-14

## Security remediation

- CVE-2026-136270
- libc6: 2.41-12+deb13u5 -> 2.41-12+deb13u6
- libc-bin: 2.41-12+deb13u5 -> 2.41-12+deb13u6
- Remaining findings for this CVE: 0

## RC6 validation

- Linux ARM64 build: PASS
- Python dependency parity: 48/48
- Hardened inference: PASS
- Output verification: 13/13
- Exact RC5-RC6 output parity: 12/12
- Model integrity: PASS
- Runtime UID: 10001
- Effective Linux capabilities: zero
- No new privileges: verified
- Peak inference process RSS: 476.14 MiB
- Warm inference: 381.28 ms
- Total execution: 11.491 seconds
- CycloneDX and SPDX SBOM generation: PASS

Performance values are single-run measurements.
Output parity applies to one synthetic test fixture.

## Vulnerability summary

| Severity | RC6 |
|---|---:|
| Critical | 0 |
| High | 48 |
| Medium | 65 |
| Low | 96 |
| Unknown | 16 |
| Total | 225 |

## Residual risk assessment

- 47 HIGH findings without a fixed version in the scan.
- One suspected false positive: CVE-2025-47273.
- Installed setuptools: 84.2.1.
- Embedded pip metadata references setuptools 70.3.0.
- No package_index.py files found in site-packages.
- Original scanner findings retained without suppression.

UNKNOWN findings:
- glibc: 6 findings across 3 CVEs.
- liblzma5: 3 findings.
- libseccomp2: 7 findings.

These findings require continued monitoring and
workload-specific applicability assessment.

## Release decision

Local technical validation: PASSED.
Residual risk approval: PENDING.
Private ECR deployment: PENDING.
Cloud worker activation: NOT AUTHORIZED.
Production readiness: NOT ESTABLISHED.

No model weights, training configuration, calibration
parameters or Python dependency versions were changed.
