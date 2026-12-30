#!/bin/sh
set -eu
cd "$(dirname "$0")/../../services/research_v1/inference"
base=marstriage-ai:e1-local-rc6
target=marstriage-ai:e1-local-rc7
test "$(docker context show)" = desktop-linux
test "$(docker image inspect --format '{{.Id}}' "$base")" = sha256:e61fbfb7e1999536d618ffbb03ded50d704f84b2dbce3dc85897812db2abf801
# Never send the private bundle, artifacts, credentials or test harness as context.
COPYFILE_DISABLE=1 tar -cf - Dockerfile.rc7 aws_job.py queue_worker.py deployment.json |
  docker build --platform linux/arm64 --pull=false --network=none --progress=plain \
    -f Dockerfile.rc7 -t "$target" -
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}} uid={{.Config.User}}' "$target"
