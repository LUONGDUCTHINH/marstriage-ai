#!/bin/sh
# Use exactly the E1.24 DB for a like-for-like package comparison.
set -eu
cd "$(dirname "$0")/../.."
test "$(docker context show)" = desktop-linux
umask 077
out=${1:?Provide the RC8 validation directory}
test -f "$out/verified.json"
image=$(cat "$out/image-id.txt")
test "$image" = "$(docker image inspect --format '{{.Id}}' marstriage-ai:e1-local-rc8-candidate)"
trivy image --cache-dir "$PWD/artifacts/e1_24/cache" --image-src docker \
  --offline-scan --skip-db-update --skip-java-db-update --skip-check-update \
  --skip-version-check --skip-vex-repo-update --disable-telemetry \
  --scanners vuln,secret --no-progress --format json --output "$out/trivy.json" \
  marstriage-ai:e1-local-rc8-candidate
.venv/bin/python -IB offline/rc8/compare_scan.py "$out"
