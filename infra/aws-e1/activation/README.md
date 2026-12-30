# E1.48 • Single-job HOLD candidate

The Sydney root retains the E1.45 infrastructure and pins three E1.47 packages. Synthetic fixtures are plan-only. Keep the original E1.42 ZIPs and manifest intact for rollback and for the offline build.

## Reproduce from the repository root

```sh
.venv/bin/python -IB services/research_v1/packaging/build_e147.py
.venv/bin/python -IB infra/aws-e1/activation/check.py
.venv/bin/python -IB infra/aws-e1/check_root.py
.venv/bin/python -IB offline/check_ci.py
```

The Terraform checks use the local provider cache, temporary directories, backend disabled and plan-only tests. The E1.40 browser harness is described in [the frontend guide](../../../frontend/e1-offline/cloud/README.md). Its fixed ID matches the synthetic Terraform test job ID. Before live use, generate one consistent configuration for all consumers.

## Proposed control flow

1. Merge the environment patches into the existing settings only after reviewing new Lambda packages with the single_api and controlled handlers. Preserve the guard and Cognito checks. Keep the original dispatcher handler unreachable. Only the create, complete, status and results routes are candidates. No reviewer access, schedule or automatic trigger is added.
2. Pin one new job ID and the SHA-256 of the exact UTF-8 owner string returned by get_web_owner. The browser gets only the ID. The existing API conditional write prevents replacing a job. The worker and API role restrictions are required alongside the existing IAM policies. A stale SQS delivery must not be able to claim a different job.
3. Require a separate approval record in the dispatch control table under name e1-single. The conditional update requires phase ARMED, job_id, owner_digest, input_sha, input_version and an integer valid_until within the next 720 seconds. No launch_token may exist. The operator handoff limits approval lifetime to 120 seconds. Only the operator creates the row. The dispatcher never creates, deletes or resets approval. Consumption permanently changes phase to SPENT before SQS. The old dispatcher pause flag is separate and does not arm this flow.
4. One synchronous operator invocation would supervise one task. The dispatcher does not scan, run periodically, retry a launch or resend a message. Only the independent observer has a proposed periodic trigger. An ambiguous response triggers discovery by startedBy. Losing a response can leave a queued message. Reconcile the control row, job, queue, task and output manifest before any further action.
5. The 720-second budget starts before the conditional write. Request StopTask at 630 seconds and observe through the deadline. The 780-second Lambda timeout leaves room for setup and reporting. STOPPED only reports ECS state. Confirm the job status and all 13 pinned outputs separately. The browser can stop polling earlier and has no authority to stop ECS.

## Remaining live blockers

- A Lambda failure, clock jump, late launch or delayed ECS stop can exceed 720 seconds. The independent observer has only been tested offline. This is a stop target, with no hard upper bound on billing or termination latency. UNCONFIRMED_HOLD and AMBIGUOUS_HOLD require immediate operator reconciliation. Never launch a replacement to resolve uncertainty.
- Verify IAM enforcement including DynamoDB leading keys, actual API Gateway source ARNs and role restrictions in a separately approved review. Terraform mock plans do not simulate IAM. Verify tag-on-create, the stop condition on the job tag, cluster-scoped listing and effective permissions across all role policies. The latch protects cooperating code and does not prevent an administrator from resetting it.
- Verify the pinned RC8 revision and one-message worker, exclusive queue and cluster, no competing writers, authorization for residual image risk and an unexpired recovery path. Approximate queue counters alone cannot guarantee exclusivity.
- Review the actual endpoint, deployment, signed packages, callback configuration, browser CORS and coordinated rollback before proposing activation. Preserve evidence and the consumed latch. Disabling Lambda does not stop an existing ECS task.

## Independent stop and package review

The mock rule is DISABLED. The observer has reserved concurrency zero and WATCH_ENABLED=false. Only the parent root supplies actual infrastructure references. The observer runs under a separate role with no RunTask, PassRole, SQS or Lambda invocation grant. Its only proposed table write is a heartbeat on e1-watch. The dispatcher checks a consistent heartbeat matching job, approval expiry and task revision, no older than 75 seconds. The approval row stays on e1-single. Use a unique job for each approval and never reuse a spent row.

The proposed one-minute EventBridge rule must be active before admission and kept active until the task is reconciled. In the last 165 seconds the observer waits locally for the stop threshold. Both paths request stop at 630 seconds from admission. The observer can recover the ARN from startedBy and checks the ARN, cluster, task definition, Fargate launch type and launch token. It never submits a task. A failed lookup or multiple matches cannot justify stopping an unrelated task. A late invocation still requests containment. Missing confirmation, ambiguous matches and invalid identity require manual escalation. A stopped task can disappear from discovery, so preserve its ARN and logs. Monitor rule delivery, invocation failures and throttling independently before a live trial. A heartbeat proves past execution only.

The mock policy pins RunTask to revision 1, requires the job tag at launch, limits tagging to creation and conditions StopTask on the job tag. Confirm ECS action and condition support, inherited grants and explicit denies before relying on them. Validate separate operator stop access. No real IAM evaluation, CloudWatch alert delivery, signed deployment or cloud recovery drill was performed. The observer uses the same AWS region and control table as the dispatcher. A shared outage can affect both.

The E1.47 builder verifies the original E1.42 archives and replaces selected Python files while retaining dependencies. The observer omits the old dispatcher module. See artifacts/e1_47/packages.json for local digests. This is an unsigned candidate with inherited dependency risk. The ARM64 smoke test loads each archive independently under HOLD in a network-disabled container. The smoke test does not exercise live clients.

The release gate remains HOLD until the packages and digest pins are reviewed in the real root, IAM and alarms are verified, and a separately approved live run has its own RC8 risk decision and fallback stop plan.
