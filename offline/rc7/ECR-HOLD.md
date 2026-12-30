# E1.23 · RC7 private ECR handoff · HOLD

**E1.24 decision · NO-GO.** The [updated review](SECURITY.md) supersedes
the E1.23 scan. Keep these RC7 commands for historical reference only.
Do not run them or substitute a different image under the RC7 tag.
A new candidate requires independent verification, pins and approval.
Confirm authorization to transfer the bundled model to this private repository.

The locally verified OCI index contains a Linux ARM64 manifest and a second
unknown-platform descriptor. This template deliberately publishes **only**
Linux ARM64. It does not transfer the index or its additional attestation data.
If release provenance requires the full index, stop and review that separately.
Do not substitute the local index digest for the single-platform ECR digest.

## Future approved push only

Run from the private project root on the verified Mac. Supply the independently
confirmed E1 account ID and the explicit approval flag only after review. The
subshell exits before any AWS command when either prerequisite is missing.
The tag must be new. On an interrupted or ambiguous push, inspect the existing
tag and compare digests before any retry. Never delete or overwrite RC6.

```bash
(
  set -euo pipefail
  test "${RC7_PUSH_APPROVED:-HOLD}" = "APPROVED" || exit 1
  : "${EXPECTED_E1_ACCOUNT_ID:?Missing independently verified E1 account}"
  region=ap-southeast-2
  repo=marstriage-ai/dev/inference
  tag=segformer-b0-e1-20261201-rc7
  src=marstriage-ai:e1-local-rc7
  index=sha256:55d43dc0cb3eae1a776f93c9a412fda6751058fb3a705534017176902d25d356
  arm=sha256:aae393a452cb907a6e5bddc177f8e8853a792ff1069a0d74b0a207a5ca27ff14
  test "$(docker context show)" = desktop-linux
  test "$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}} {{.Config.User}}' "$src")" = "$index linux/arm64 10001"
  e1aws() { aws --no-cli-pager --profile default --region "$region" "$@"; }
  account=$(e1aws sts get-caller-identity --query Account --output text)
  test "$account" = "$EXPECTED_E1_ACCOUNT_ID"
  registry="$account.dkr.ecr.$region.amazonaws.com"
  dst="$registry/$repo:$tag"
  details=$(e1aws ecr describe-repositories --registry-id "$account" --repository-names "$repo" --query 'repositories[0]' --output json)
  printf '%s' "$details" | python3 -c 'import json,sys
r=json.load(sys.stdin)
if r["repositoryUri"]!=sys.argv[1] or r["imageTagMutability"]!="IMMUTABLE" or not r["imageScanningConfiguration"]["scanOnPush"]: sys.exit("Repository guard failed")' "$registry/$repo"
  tags=$(e1aws ecr list-images --registry-id "$account" --repository-name "$repo" --filter tagStatus=TAGGED --query 'imageIds[].imageTag' --output json)
  printf '%s' "$tags" | python3 -c 'import json,sys
tags=json.load(sys.stdin)
if not isinstance(tags,list) or sys.argv[1] in tags: sys.exit("Stop and inspect existing tag")' "$tag"
  docker image tag "$src" "$dst"
  test "$(docker image inspect --format '{{.Id}}' "$dst")" = "$index"
  e1aws ecr get-login-password | docker login --username AWS --password-stdin "$registry"
  docker image push --platform linux/arm64 "$dst"
  digest=$(e1aws ecr describe-images --registry-id "$account" --repository-name "$repo" --image-ids "imageTag=$tag" --query 'imageDetails[0].imageDigest' --output text)
  test "$digest" = "$arm" || { echo "Digest mismatch. HOLD."; exit 1; }
  printf 'Verified RC7 manifest %s. Runtime HOLD.\n' "$digest"
)
```

Review ECR scan completion and the immutable digest separately. No Terraform
action, Lambda call, dispatcher grant or runtime change is part of this step.
