# E1.25 · RC8 local acceptance · AWS HOLD

The local tags `marstriage-ai:e1-local-rc8-candidate` and `marstriage-ai:e1-local-rc8`
were verified against the same image index
`sha256:18c3f6f6569b4dc47980271446bdbba3e96fae3a5055aff1150c4c87506936e2`.
BuildKit ARM64 manifest
`sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85`.
No registry digest was verified. RC7 remains the pinned control. Do not use
the RC7 push template or infer deployment approval from these results.

## Reproduction on the private Mac

The build requires Docker Desktop, the cached pinned Python 3.13 trixie base,
RC7, the private model and original wheels in artifacts/docker-build-e1-rc5,
and three additional wheels in artifacts/e1_25/wheels. Source the exact
Transformers 5.25.0, kernels 0.19.3 (Linux aarch64 abi3) and tomlkit 0.15.3
wheels from PyPI matching requirements-arm64.txt. Only hashed wheels enter
the build. The RC8 pipeline and adapter are generated in memory. The only
pipeline change is the Transformers version, with a matching pinned digest
in the adapter. Original source and model files remain untouched.

Run from the repository root. Build only on a machine without the candidate
tag. The build refuses to replace it. Existing installations can start at
validation. The synthetic input and E1.24 database must be available locally.

```sh
.venv/bin/python -IB offline/rc8/build.py
sh offline/rc8/validate.sh
.venv/bin/python -IB offline/check_ci.py
```

Pass the directory printed by validate.sh to `sh offline/rc8/scan.sh`.
The scan compares HIGH findings by package and ID, checking for new HIGH,
CRITICAL, secret and unresolved targeted findings. It does not clear residual
risks. The scripts do not promote or push images.

## Evidence

Private run artifacts/e1_25/run-0VSDN2qn. The final build log is candidate.log.
The first draft build did not update the pipeline digest in the adapter and
was superseded before acceptance. A real CPU worker ran with network disabled
and simulated SQS, DynamoDB and S3. All 13 outputs verified. RC7 produced 12
byte-identical files and equivalent JSON except two timings on this single
synthetic input. API and review rejected four tampered references. E0 table
and bad input digest were rejected. Separate regression passed 93 pytest,
20 review checks and 27 HTTP checks.

Trivy 0.77.0 with the same 2026-12-28 DB as RC7 reported 53 HIGH (previously
57), 89 MEDIUM, 93 LOW, 29 UNKNOWN, zero CRITICAL and zero secrets detected.
Patched passwd and login.defs, upgraded Transformers and removed pip and
ensurepip from the final filesystem after dependency checks. No HIGH finding
was added. The remaining HIGH findings require review before release.
