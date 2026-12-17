#!/usr/bin/env bash

set -euo pipefail

REPO="$(git rev-parse --show-toplevel)"
PACKAGING="$REPO/services/research_v1/packaging"

BASE="$(cat "$PACKAGING/base_image.txt")"

[[ "$BASE" =~ ^public\.ecr\.aws/lambda/python@sha256:[0-9a-f]{64}$ ]]

WORK="$(mktemp -d)"

trap 'rm -rf "$WORK"' EXIT

mkdir -p "$WORK/wheelhouse"

docker pull --platform linux/arm64 "$BASE"

echo "===== HASH-LOCKED CI DEPENDENCY DOWNLOAD ====="

docker run --rm \
  --pull never \
  --platform linux/arm64 \
  --mount "type=bind,source=$PACKAGING,target=/locks,readonly" \
  --mount "type=bind,source=$WORK,target=/work" \
  --entrypoint /var/lang/bin/python \
  "$BASE" \
  -m pip --isolated download \
  --disable-pip-version-check \
  --index-url https://pypi.org/simple \
  --no-cache-dir \
  --only-binary=:all: \
  --require-hashes \
  --dest /work/wheelhouse \
  -r /locks/api-arm64.lock.txt \
  -r /locks/ci-arm64.lock.txt

echo "===== ISOLATED E1 SECURITY REGRESSION ====="

docker run --rm \
  --pull never \
  --platform linux/arm64 \
  --network none \
  --read-only \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --user 10001:10001 \
  --memory 1g \
  --cpus 2 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777 \
  --tmpfs /deps:rw,exec,nosuid,nodev,size=256m,uid=10001,gid=10001,mode=0700 \
  -e HOME=/tmp \
  -e AWS_EC2_METADATA_DISABLED=true \
  -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  --mount "type=bind,source=$REPO,target=/repo,readonly" \
  --mount "type=bind,source=$WORK/wheelhouse,target=/wheels,readonly" \
  --workdir /repo \
  --entrypoint /bin/bash \
  "$BASE" \
  -c '
    set -euo pipefail

    LOCKS=/repo/services/research_v1/packaging

    python -m pip --isolated install \
      --disable-pip-version-check \
      --ignore-installed \
      --no-index \
      --no-cache-dir \
      --no-compile \
      --only-binary=:all: \
      --require-hashes \
      --find-links /wheels \
      --target /deps \
      -r "$LOCKS/api-arm64.lock.txt" \
      -r "$LOCKS/ci-arm64.lock.txt"

    python -I -S -B -c "
import os
import platform
import sys
from pathlib import Path

assert platform.machine() == \"aarch64\"
assert sys.version_info[:2] == (3, 13)

root = Path(\"/repo/services/research_v1\")

sys.path[:0] = [
    \"/deps\",
    str(root / \"api\"),
    str(root / \"inference\"),
    str(root / \"dispatcher\"),
]

import boto3
import botocore
import pytest
import PIL
from PIL import Image, _imaging

for module in (boto3, botocore, pytest, PIL, Image, _imaging):
    assert Path(module.__file__).resolve().is_relative_to(
        Path(\"/deps\")
    )


assert os.statvfs(\"/tmp\").f_flag & os.ST_NOEXEC
assert not os.statvfs(\"/deps\").f_flag & os.ST_NOEXEC

print(\"TMPFS ISOLATION: PASS\")
print(\"PILLOW NATIVE IMPORT: PASS\")

print(\"CI DEPENDENCY PROVENANCE: PASS\")

tests = root / \"tests\"

sys.exit(pytest.main([
    str(tests / \"test_api_hardening.py\"),
    str(tests / \"test_entrypoint_guard.py\"),
    str(tests / \"test_manifest_ref.py\"),
    str(tests / \"test_dispatcher_e1.py\"),
    \"-v\",
    \"-p\", \"no:cacheprovider\",
]))
"
  '

echo "E1 SECURITY CI: PASS"
