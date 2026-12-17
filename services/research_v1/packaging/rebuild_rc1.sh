#!/usr/bin/env bash
set -euo pipefail

REPO="$(git rev-parse --show-toplevel)"
cd "$REPO"

PACKAGING="$REPO/services/research_v1/packaging"
RELEASE="$PACKAGING/releases/lambda-rc1"
ROOT="$REPO/artifacts/aws_e1/lambda_packaging"

BASE="$(cat "$PACKAGING/base_image.txt")"
SOURCE="4f06b734bc0b29808b6a5618d7959ad3ab45f741"

git cat-file -e "$SOURCE^{commit}"

mkdir -p "$ROOT"

WORK="$(mktemp -d "$ROOT/rebuild-rc1.XXXXXX")"

echo "REBUILD DIRECTORY: $WORK"

mkdir -p \
  "$WORK/wheelhouse" \
  "$WORK/staging/api" \
  "$WORK/staging/dispatcher" \
  "$WORK/runtime" \
  "$WORK/dist"

cp "$RELEASE/candidate_manifest.json" "$WORK/"
cp "$RELEASE/"*-SHA256SUMS.txt "$WORK/"

docker pull --platform linux/arm64 "$BASE"

echo "===== DOWNLOADING LOCKED WHEELS ====="

docker run --rm \
  --pull never \
  --platform linux/arm64 \
  --user "$(id -u):$(id -g)" \
  -e HOME=/tmp \
  --mount "type=bind,source=$PACKAGING,target=/locks,readonly" \
  --mount "type=bind,source=$WORK/wheelhouse,target=/wheels" \
  --entrypoint /var/lang/bin/python \
  "$BASE" \
  -m pip --isolated download \
  --disable-pip-version-check \
  --no-cache-dir \
  --index-url https://pypi.org/simple \
  --only-binary=:all: \
  --require-hashes \
  --dest /wheels \
  -r /locks/api-arm64.lock.txt

echo "===== OFFLINE INSTALLATION ====="

docker run --rm \
  --pull never \
  --platform linux/arm64 \
  --network none \
  --read-only \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --user "$(id -u):$(id -g)" \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m \
  -e HOME=/tmp \
  --mount "type=bind,source=$PACKAGING,target=/locks,readonly" \
  --mount "type=bind,source=$WORK/wheelhouse,target=/wheels,readonly" \
  --mount "type=bind,source=$WORK/staging,target=/out" \
  --entrypoint /bin/bash \
  "$BASE" \
  -c '
    set -euo pipefail
    umask 022

    for COMPONENT in api dispatcher; do
      python -m pip --isolated install \
        --disable-pip-version-check \
        --ignore-installed \
        --no-index \
        --no-cache-dir \
        --no-compile \
        --only-binary=:all: \
        --require-hashes \
        --find-links /wheels \
        --target "/out/$COMPONENT" \
        -r "/locks/$COMPONENT-arm64.lock.txt"
    done
  '

echo "===== RESTORING COMMITTED SOURCE ====="

python3 - "$WORK" "$SOURCE" <<'PY'
import hashlib
import subprocess
import sys
from pathlib import Path

work = Path(sys.argv[1])
commit = sys.argv[2]

for component in ("api", "dispatcher"):
    folder = f"services/research_v1/{component}"

    paths = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", commit, folder],
        text=True,
    ).splitlines()

    paths = [
        p for p in paths
        if p.endswith(".py")
        and Path(p).parent.as_posix() == folder
    ]

    assert len(paths) == (10 if component == "api" else 1)

    target = work / "staging" / component

    for path in paths:
        data = subprocess.check_output(
            ["git", "show", f"{commit}:{path}"]
        )

        dest = target / Path(path).name

        assert not dest.exists()

        dest.write_bytes(data)
        dest.chmod(0o644)

    expected = {}

    for line in (
        work / f"{component}-SHA256SUMS.txt"
    ).read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert name not in expected
        expected[name] = digest

    actual = {}

    for path in target.rglob("*"):
        assert not path.is_symlink()

        if path.is_file():
            name = path.relative_to(target).as_posix()
            actual[name] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()

    differences = [
        name for name in sorted(set(actual) | set(expected))
        if actual.get(name) != expected.get(name)
    ]

    if differences:
        print("DIFFERENT FILES:", differences[:30])
        raise AssertionError(
            f"{len(differences)} rebuilt file differences"
        )

    print(f"{component}: {len(actual)} FILES IDENTICAL")

print("INDEPENDENT STAGING REBUILD: PASS")
PY

echo "===== REBUILT APPLICATION RUNTIME ====="

for MODE in api-unconfigured api dispatcher; do
  COMPONENT=api

  if [ "$MODE" = "dispatcher" ]; then
    COMPONENT=dispatcher
  fi

  docker run --rm \
    --pull never \
    --platform linux/arm64 \
    --network none \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --user 10001:10001 \
    --memory 512m \
    --cpus 2 \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=128m \
    -e HOME=/tmp \
    -e AWS_EC2_METADATA_DISABLED=true \
    --mount "type=bind,source=$WORK/staging/$COMPONENT,target=/package,readonly" \
    --mount "type=bind,source=$PACKAGING/runtime_smoke.py,target=/runtime_smoke.py,readonly" \
    --entrypoint /var/lang/bin/python \
    "$BASE" \
    -I -S -B /runtime_smoke.py "$MODE" \
    2>&1 | tee "$WORK/runtime/$MODE.log"

done

python3 - "$WORK" "$RELEASE" <<'PY'
import json
import sys
from pathlib import Path

work = Path(sys.argv[1])
release = Path(sys.argv[2])

expected = json.loads(
    (release / "runtime_report.json").read_text()
)

results = {}

for mode, original in expected["modes"].items():
    log = (work / "runtime" / f"{mode}.log").read_text()

    reports = [
        json.loads(line)
        for line in log.splitlines()
        if line.startswith('{"mode":')
    ]

    assert len(reports) == 1
    assert reports[0] == original, mode

    results[mode] = reports[0]

assert sum(r["passed"] for r in results.values()) == 21

report = {**expected, "modes": results}

(work / "runtime/runtime_report.json").write_text(
    json.dumps(report, indent=2) + "\n"
)

print("INDEPENDENT RUNTIME PARITY: 21/21 PASS")
PY

echo "===== REBUILDING DEPLOYMENT ZIPS ====="

docker run --rm \
  --pull never \
  --platform linux/arm64 \
  --network none \
  --read-only \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --user "$(id -u):$(id -g)" \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=128m \
  --mount "type=bind,source=$WORK,target=/candidate,readonly" \
  --mount "type=bind,source=$WORK/dist,target=/out" \
  --mount "type=bind,source=$PACKAGING/build_zip.py,target=/build_zip.py,readonly" \
  --entrypoint /var/lang/bin/python \
  "$BASE" \
  -I -S -B /build_zip.py

python3 - "$WORK" "$RELEASE" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

work = Path(sys.argv[1])
release = Path(sys.argv[2])

expected = json.loads(
    (release / "zip_report.json").read_text()
)

actual = json.loads(
    (work / "dist/zip_report.json").read_text()
)

assert actual == expected

for component, package in expected["packages"].items():
    path = work / "dist" / package["filename"]

    digest = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()

    assert digest == package["sha256"]

    print(f"{component}: {digest}")
    print("ORIGINAL RELEASE HASH: IDENTICAL")

print("INDEPENDENT RELEASE REBUILD: PASS")
PY

echo "REBUILD ARTIFACTS: $WORK"
