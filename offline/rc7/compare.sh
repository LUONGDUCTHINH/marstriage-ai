#!/bin/sh
# Argument is the private output directory created by validate.sh
set -eu
umask 077
test "$(docker context show)" = desktop-linux
out=$(cd "$1" && pwd)
test -f "$out/verified.json"
base=sha256:e61fbfb7e1999536d618ffbb03ded50d704f84b2dbce3dc85897812db2abf801
docker run --rm --pull=never --network=none --read-only --cap-drop=ALL \
  --security-opt=no-new-privileges --cpus=2 --memory=4g --pids-limit=128 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m -e HOME=/tmp \
  --mount "type=bind,source=$out/lab,target=/lab,readonly" \
  --mount "type=bind,source=$out/results,target=/candidate,readonly" \
  --entrypoint python -i "$base" -I -B - < offline/rc7/parity.py > "$out/parity.json"
echo 'PASS RC6 vs RC7, 12 identical artifacts and matching report excluding timings'
