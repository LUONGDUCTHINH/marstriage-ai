# E1.29 · Sydney · HOLD

The E1 root calls this child through ../integration.tf with a null default. No backend,
provider credentials, live variable file, deployment stage, Lambda permission, ECS
service, trigger or scheduled task is included. An omitted or null input plans
zero child resources **from empty state**. After a future deployment, null
would plan deletion. Never use it as a pause switch.

## Offline acceptance

From the repository root run `.venv/bin/python infra/aws-e1/integration/check.py`.
Requires Python with boto3, Terraform (tested 1.17.2), and the E1 lock file
and cached AWS provider 6.73.0 for this machine. The runner copies four Terraform files, the guard and one mock test to a temporary directory with an empty HOME.
It uses fmt, validate and mock test plans. It never opens the parent backend.
Tests use a synthetic account and the exact approved RC8 manifest digest.

The empty case has zero resource changes. The synthetic case checks an exact
18-resource inventory, nine route keys and scope against the Python handlers,
CORS, the worker deployment loader, dispatcher validator and IAM role pairing.
Mutable tags and a mismatched account must fail validation. This does not prove
AWS authorization, deployed ZIP equivalence, networking or model performance.

## Root composition

The root maps the five fields of `cloud_candidate` to this module. The account
comes from the same `expected_account_id` as the guarded Sydney provider.
The root depends on the existing artifacts bucket and worker task role.
Do not add another module call. See [root acceptance](../README.md) for testing.

## Before a separately authorized deployment

1. Inventory existing names and Terraform ownership first. Save existing E1
   bucket CORS or record absence. S3 CORS replaces the entire rule set.
   Reconcile or import existing resources before planning. Preserve E1 bucket
   versioning, public access blocks, encryption, queues, tables and Lambda locks.
   Keep the E0 API and default stage untouched because four job routes overlap.
2. Verify the existing Cognito public client, pool, owner mapping and access
   scope `marstriage-api/jobs.access`. Reuse requires accepting the same token
   audience across E0 and E1. If isolation is required, review a dedicated client.
   Use code + PKCE, callback `http://localhost:5173/auth/callback` and logout
   `http://localhost:5173/`. The E1.19 loopback mock is not a live OAuth client.
   Send bearer tokens only to API Gateway. PUT the original bytes to the signed
   S3 URL with exact signed headers, letting the browser set Content-Length.
   Check preflight, version IDs, owner isolation and negative JWT cases before demo.
   [HTTP API JWT validation](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html)
3. Recheck the RC8 tag and ARM64 digest before any approved real plan.
   Review ECR findings separately. Never supply the local index or an RC7 tag.
   The entrypoint guard is part of the task definition, so re-review its exact
   contents and IAM launch permissions on any change.
4. Verify the existing subnet has an IGW route, DNS and available addresses.
   Use a same-VPC worker security group with no ingress and TCP 443 egress
   for AWS APIs. The future launch uses a public IP. No NAT gateway, new
   endpoints, load balancer, always-on worker or Container Insights. Each task
   uses 2 vCPU and 4 GiB. Budget for duration including startup, public IPv4,
   ECR storage, logs, API calls, data transfer and existing services. One message
   per worker is not a spend cap. No new chargeable resources from offline tests.
5. Compare deployed RC1 ZIPs with current source and review the two environment
   patches in module.integration.handoff.e1. The root leaves both patches disconnected,
   retaining the empty reviewer list until specific owners are approved.
   Keep DISPATCH_ENABLED false and reserved concurrency zero. The two policy
   candidates are data only. Review RunTask revision, cluster restrictions,
   StopTask scope and PassRole against actual policies and boundaries.
   [ECS authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonelasticcontainerservice.html)
6. A separate runtime decision must cover the disabled default endpoint, HTTP stage, throttling, scoped
   invocation grant, dispatcher policy, one bounded dispatch, timeout/stop and
   independent relock. Check pending jobs, queue including invisible messages,
   DLQ, lease and running tasks first. A tick may scan multiple pending jobs.
   Never replay consumed A01. Require a fresh authorization before any unlock.
   Review worker logs (7 days), existing API/dispatcher logs (14 days), Lambda
   errors/throttles, queue age, DLQ and ECS exit code. Exclude tokens, signed
   URLs, images and request bodies from logs. No alarms or paging are provisioned.

## Future rollback boundary

If activation is later approved, first stop admission and dispatch, restore
locks, remove invocation grants and verify in-flight tasks and delayed writes.
Preserve versioned objects, job records, queue evidence and logs. Restore prior
CORS and environment settings from the recorded baseline. Review a scoped
reversal plan for new resources only. Do not destroy the parent stack or shared
E0 resources. No cloud rollback is needed for this offline preparation.

## RC8 runtime checks

The only accepted `rc8_manifest_digest` is the E1.27 private ECR Linux ARM64
manifest `sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85`.
The original RC8 image and the nine setuid files it contains are unchanged.
The two Perl ECR findings stay open. The runtime controls only apply to
this task definition. Running the image directly bypasses this wrapper.

One container runs as UID and GID 10001 with a read-only root, all capabilities
dropped and no shared task volume or root initializer. The isolated Python
entrypoint embeds guard.py. It rejects unexpected arguments and loader settings,
sets Linux no-new-privileges, checks the kernel status and all five capability
sets, then execs the fixed worker. Restrict RunTask and overrides separately.
The guard cannot protect a replaced task definition or code loaded before it.

The worker creates a private mode 0700 directory in /dev/shm with umask 077.
The 32 MiB free-space floor is a local precaution, not a sizing guarantee.
If the mount is missing, too small or unwritable, or prctl is unavailable,
startup fails before the SDK loads. No fallback to UID 0. Fargate support,
peak memory and maximum input size remain unverified. Review these in a
separately approved isolated test before any real job.

From the repository root run `sh offline/rc8/check_guard.sh` with the
local RC8 index, E1.25 reference output, private synthetic fixture and Python
environment available. Docker uses no network, no real credentials and no
pre-set no-new-privileges flag. Only the test mounts an SDK double. Each
Python process importing it checks inherited privileges. The script verifies
the manifest, 13 results, tamper rejection and parity excluding two timings.
