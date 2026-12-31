# E1.73 · AWS On-demand

The [E1.74 hosted demo](https://d26odsqopteic0.cloudfront.net/) uses this runtime.
Terraform defaults to `on_demand = "off"`. The operator enabled it for the demo.
The E1.72 backup remains separate.
The E1.72 code snapshot is commit `27c7a0f`. Keep the original E1.47 ZIPs
and the private E1.72 operator files outside Git.

## Admission and run lifecycle

1. The browser uses Cognito PKCE. It keeps tokens in memory, restores the encrypted
   draft after login, and generates a fresh e173-prefixed ID on explicit submission.
   Access remains limited to the existing authenticated owner's SHA-256 digest.
2. The guarded API checks capacity before issuing a signed PUT. After the browser
   uploads, the API checks the current S3 version, size, MIME, SHA-256 and AES256.
   A DynamoDB transaction pins the version on the pending job, sets the single
   global slot to ARMED and increments the UTC+7 calendar-day counter. Ten
   successful admissions per day across the environment. A later failure still
   counts. The date is determined at admission, including across midnight.
3. API invokes the dispatcher asynchronously. A separate scheduled observer
   supplies a matching heartbeat. An unused ARMED reservation expires after
   115 seconds. A conditional transition to SPENT must succeed before publishing
   to SQS and requesting one Fargate task. Duplicate events cannot spend twice.
4. The dispatcher monitors elapsed time independently of the browser. The
   observer also discovers the task by its deterministic startedBy token.
   The 720-second budget starts before RunTask. StopTask is requested at
   630 seconds to leave shutdown margin. SDK or service failures can delay
   actual shutdown. Verify STOPPED independently in any incident.
5. Only a verified matching STOPPED task permits the dispatcher to mark the
   slot FINISHED. Never reset SPENT by age. An ambiguous launch, lost monitor,
   failed stop or stale queue requires operator reconciliation. The worker
   consumes the existing SQS queue, so verify visible, delayed and in-flight
   messages are empty before switching. No other producers or ECS launchers
   should target this queue or cluster.
6. The page polls the read API and verifies all 13 versioned results before
   displaying them. Results can arrive before ECS finishes shutting down.
   A busy response does not trigger automatic resubmission.

## Reproduce offline

From the repository root with the project Python environment, pinned local
provider, prior E1.38 fixture, E1.47 archives, RC1 packages and Playwright installed:

```sh
python services/research_v1/ondemand/package.py
PYTHONPATH=services/research_v1/inference:services/research_v1/ondemand:services/research_v1/tests:services/research_v1/api:services/research_v1/dispatcher AWS_EC2_METADATA_DISABLED=true python -m pytest -q services/research_v1/ondemand/test_demand.py services/research_v1/tests/test_single.py services/research_v1/tests/test_entrypoint_guard.py services/research_v1/tests/test_manifest_ref.py
python frontend/e1-offline/dual/demand_preview.py
node frontend/e1-offline/cloud/test.cjs --demand
python infra/aws-e1/activation/check.py
python infra/aws-e1/check_root.py
```

The HTML rehearsal requires intercepted browser routes. It is not a standalone
AWS client. The live localhost adapter uses `app.serve(demand=True)` in the
dual frontend and requires the verified local configuration snapshots. Do not
start that adapter against an unreviewed deployment.

## Release and rollback checklist

- Check the private account, Sydney region, current owner, client, callback,
  Gateway, bucket CORS, pinned image and Lambda archive hashes. Verify conditional
  DynamoDB writes and IAM decisions on e173-prefixed keys, Lambda permissions,
  task tags and StopTask. Reassess RC8 findings before sustained operation.
- Review a separate plan for `staged` with the existing single_job_hold owner
  configuration, gateway open, demo_window_job null and probe false. This selects
  the new code with zero concurrency and a disabled observer. Never use the
  old demo window simultaneously. Keep any previous job ID only for legacy config.
- Before admitting traffic, verify old E1.72 task termination and results,
  queue emptiness and absence of other producers. Archive old e1-single/e1-watch
  rows privately. Retire old rows only with conditional checks against the exact
  observed job, phase and token under separate authorization. A legacy row blocks
  new admission. Daily counters remain intact.
- Separately review the enabled plan, ongoing EventBridge/CloudWatch costs,
  and tests with real Cognito, S3, IAM and ECS. An enabled observer runs every
  minute even while idle. Each job also consumes dispatcher Lambda time.
- To suspend, block new API admissions first, keep observer and dispatcher
  available until all tasks stop, then stage the locked configuration. For
  rollback select off with legacy demo/probe disabled, verify zero concurrency,
  disabled schedule, empty queue and saved E1.72 page. Do not reuse old plans.
