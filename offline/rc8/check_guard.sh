#!/bin/sh
# Exercise the real RC8 entrypoint override with no network, AWS or Docker NNP flag.
set -eu
cd "$(dirname "$0")/../.."
test "$(docker context show)" = desktop-linux
image=sha256:18c3f6f6569b4dc47980271446bdbba3e96fae3a5055aff1150c4c87506936e2
test "$(docker image inspect --format '{{.Id}}' marstriage-ai:e1-local-rc8)" = "$image"
umask 077
mkdir -p artifacts/e1_29
out=$(mktemp -d "$PWD/artifacts/e1_29/run-XXXXXXXX")
echo "$out"
echo "$image" > "$out/image-id.txt"
mkdir "$out/lab"
cp artifacts/aws_e1/runtime_testing/e1_10_1/20261228T031156Z_qh2tfqvz/fixtures/assets/input_resized.png "$out/lab/sample.png"
# Test-only SDK replacement. Check kernel state in both Python processes.
cat > "$out/lab/boto3.py" <<'PY'
import os, sys, stat
from pathlib import Path
status = dict(x.split(":",1) for x in Path("/proc/self/status").read_text().splitlines())
assert status["NoNewPrivs"].strip()=="1" and os.getuid()==10001
assert all(int(status[k],16)==0 for k in ("CapBnd","CapEff","CapPrm","CapAmb","CapInh"))
scratch=Path(os.environ["TMPDIR"])
assert scratch.parent==Path("/dev/shm") and stat.S_IMODE(scratch.stat().st_mode)==0o700
print("verified after exec",sys.argv[0],file=sys.stderr,flush=True)
PY
sed 's@Path("/tmp/@(scratch / "@g' offline/rc7/stubs/boto3.py >> "$out/lab/boto3.py"
chmod 755 "$out/lab"
chmod 644 "$out"/lab/*
guard=$(cat infra/aws-e1/integration/guard.py)
run() {
    docker run --rm --pull=never --network=none --read-only --user 10001:10001 \
      --cap-drop ALL --cpus=2 --memory=4g \
      --mount "type=bind,source=$out/lab,target=/lab,readonly" \
      --mount "type=bind,source=$out/lab/boto3.py,target=/app/boto3.py,readonly" \
      -e AWS_EC2_METADATA_DISABLED=true -e AWS_REGION=ap-southeast-2 \
      -e EXPECTED_ACCOUNT_ID=000000000000 -e JOBS_TABLE=marstriage-ai-e1-dev-jobs \
      -e QUEUE_URL=https://sqs.ap-southeast-2.amazonaws.com/000000000000/marstriage-ai-e1-dev-inference-jobs \
      -e MAX_MESSAGES=1 "$@" --entrypoint /usr/local/bin/python "$image" -I -S -B -c "$guard" "${command_arg:-rc8-worker}"
}
reject() {
    reason=$1
    shift
    if run "$@" > "$out/$reason.log" 2>&1; then exit 1; fi
    grep -Fq "RC8 guard: $reason" "$out/$reason.log"
    if grep -q 'verified after exec' "$out/$reason.log"; then exit 1; fi
    echo "PASS rejected $reason"
}
(command_arg=override; reject "unexpected command")
command_arg=rc8-worker
reject "unexpected runtime environment" -e PYTHONPATH=/lab
reject "unexpected identity" --user 10002:10002
reject "insufficient scratch" --shm-size=16m
reject "one message only" -e MAX_MESSAGES=2
run > "$out/transport.json" 2> "$out/worker.log"
grep -F 'verified after exec /app/queue_worker.py' "$out/worker.log"
grep -q 'Job succeeded' "$out/worker.log"
.venv/bin/python -IB offline/rc7/verify.py "$out"
.venv/bin/python -IB - "$out" <<'PY'
from pathlib import Path
import json, sys
ref=Path("artifacts/e1_25/run-0VSDN2qn/results")
new=Path(sys.argv[1])/"results"
assert len(list(new.iterdir()))==13
for f in new.iterdir():
    if f.name!="result.json":
        assert f.read_bytes()==(ref/f.name).read_bytes(),f.name
        continue
    a,b=[json.loads(p.read_bytes()) for p in (f,ref/f.name)]
    for k in ("model_load_seconds","single_warm_forward_and_postprocess_seconds"):
        a.pop(k)
        b.pop(k)
    assert a==b
print("PASS RC8 parity, excluding two timings")
PY
