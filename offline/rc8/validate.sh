#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
test "$(docker context show)" = desktop-linux
umask 077
mkdir -p artifacts/e1_25
out=$(mktemp -d "$PWD/artifacts/e1_25/run-XXXXXXXX")
echo "$out"
mkdir "$out/lab"
cp offline/rc7/stubs/boto3.py "$out/lab/"
cp artifacts/aws_e1/runtime_testing/e1_10_1/20261228T031156Z_qh2tfqvz/fixtures/assets/input_resized.png "$out/lab/sample.png"
chmod 755 "$out/lab"
chmod 644 "$out/lab/"*
image=$(docker image inspect --format '{{.Id}}' marstriage-ai:e1-local-rc8-candidate)
echo "$image" > "$out/image-id.txt"
run_isolated() {
  docker run --rm --pull=never --network=none --read-only --cap-drop=ALL \
    --security-opt=no-new-privileges --cpus=2 --memory=4g --pids-limit=128 \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m \
    --mount "type=bind,source=$out/lab,target=/lab,readonly" \
    -e AWS_EC2_METADATA_DISABLED=true -e HOME=/tmp -e AWS_REGION=ap-southeast-2 \
    -e EXPECTED_ACCOUNT_ID=000000000000 -e JOBS_TABLE=marstriage-ai-e1-dev-jobs \
    -e QUEUE_URL=https://sqs.ap-southeast-2.amazonaws.com/000000000000/marstriage-ai-e1-dev-inference-jobs \
    -e MAX_MESSAGES=1 "$@"
}
run_isolated --entrypoint python -i "$image" -IB - < offline/rc8/runtime.py > "$out/runtime.txt"
cat "$out/runtime.txt"
if run_isolated -e JOBS_TABLE=marstriage-ai-dev-jobs "$image" >"$out/wrong-table.log" 2>&1; then exit 1; fi
grep -q 'Unexpected E1 jobs table' "$out/wrong-table.log"
run_isolated -e PYTHONPATH=/lab -e BAD_INPUT=1 "$image" > "$out/rejection.txt" 2>"$out/rejection.log"
grep -q 'Input size/hash mismatch' "$out/rejection.log"
grep -qx REJECTED_NO_OUTPUT "$out/rejection.txt"
echo 'PASS E0 rejected and wrong input digest rejected without ACK'
run_isolated -e PYTHONPATH=/lab "$image" > "$out/transport.json" 2>"$out/worker.log"
grep -q 'Job succeeded' "$out/worker.log"
echo 'PASS real worker acknowledged'
.venv/bin/python -IB offline/rc7/verify.py "$out"
chmod 755 "$out/results"
chmod 644 "$out"/results/*

base=sha256:55d43dc0cb3eae1a776f93c9a412fda6751058fb3a705534017176902d25d356
docker run --rm --pull=never --network=none --read-only --cap-drop=ALL \
  --security-opt=no-new-privileges --cpus=2 --memory=4g --pids-limit=128 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m -e HOME=/tmp \
  --mount "type=bind,source=$out/lab,target=/lab,readonly" \
  --mount "type=bind,source=$out/results,target=/candidate,readonly" \
  --entrypoint python -i "$base" -I -B - < offline/rc7/parity.py > "$out/parity.json"
echo 'PASS RC7 vs RC8, 12 identical artifacts and matching report excluding timings'
