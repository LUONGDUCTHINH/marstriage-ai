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
