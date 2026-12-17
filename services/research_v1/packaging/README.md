# MARSTRIAGE-AI E1 Lambda Packaging

## Release identity

- Release candidate: lambda-rc1
- Application source: 4f06b734bc0b29808b6a5618d7959ad3ab45f741
- Runtime: AWS Lambda Python 3.13
- Architecture: Linux ARM64
- Build OS: Amazon Linux 2023
- Build Python: 3.13.18

## Deployment artifacts

| Component | Handler | ZIP size | Files |
|---|---|---:|---:|
| API | review_lambda.handler | 23.23 MiB | 2423 |
| Dispatcher | dispatcher_e1.handler | 17.02 MiB | 2273 |

## Dependency management

Runtime dependencies and CI testing dependencies are maintained
in separate SHA256-locked requirements files.

The API includes eight Python distributions and 26 native ELF
binaries. The Dispatcher includes seven Python distributions
and no native ELF binaries.

The build image is pinned by digest in base_image.txt.

## Local validation

| Validation | Result |
|---|---|
| Security regression | 43/43 |
| Backend contract regression | 48/48 |
| Real model-to-API integration | 1/1 |
| Native wheel provenance | 26/26 |
| Package file integrity | 4696/4696 |
| Staging runtime checkpoints | 21/21 |
| Extracted ZIP runtime checkpoints | 21/21 |
| Deterministic ZIP rebuild | PASS |
| Independent release rebuild | PASS |
| Linux ARM64 local security CI | 43/43 |

These validation groups may overlap and must not be interpreted
as a total number of independent test cases.

## Security assessment

Trivy and Syft identified all expected Python distributions.
Trivy reported zero Python vulnerability findings on 2026-12-17.

Grype reported zero matches for the embedded Pillow and
Auditwheel SBOMs, including an AlmaLinux 8 contextual rescan.

Native binary provenance and architecture were verified.

The scanners do not establish exhaustive native advisory coverage.
Zero detected vulnerabilities does not imply zero security risk.
Native residual risk assessment remains a deployment gate.

## Application hardening

- PNG correction masks are signature-checked before decoding.
- Pillow decoding is restricted to PNG for review masks.
- Unsupported E1 model versions are rejected before S3 access.
- Completion manifests require version IDs and SHA256 integrity.
- Cross-owner access is rejected.
- Dispatcher execution is disabled by default.

## Reproduction

Run from the repository root:

    bash services/research_v1/packaging/run_security_ci.sh

Reproduce the historical RC1 deployment packages:

    bash services/research_v1/packaging/rebuild_rc1.sh

The RC1 rebuild restores the recorded application source commit
rather than the current working tree.

Release metadata and expected hashes are stored under releases/.

## CI scope

The E1 security workflow runs 43 regression tests using a pinned
Lambda base image and hash-locked dependencies.

AWS operations are simulated. No cloud credentials are required.

The workflow does not currently run the real model integration,
all 48 backend contract checks, vulnerability rescans, or the
independent deployment ZIP rebuild.

## Deployment status

LOCAL RELEASE CANDIDATE ONLY.

Cloud deployment approval remains pending. Live managed Lambda
execution, JWT signature verification, API Gateway integration,
and end-to-end cloud validation remain outstanding.

Deployment ZIPs, wheels, vulnerability databases, raw local
evidence and credentials are excluded from version control.
