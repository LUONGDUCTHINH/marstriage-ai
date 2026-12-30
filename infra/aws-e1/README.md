# MARSTRIAGE-AI E1 AWS Infrastructure

## Environment

- Release: E1 (Research V1)
- Environment: Development
- AWS region: ap-southeast-2
- Infrastructure as Code: Terraform
- AWS provider: 6.73.0
- State: Isolated E1 state key in the existing S3 backend
- Frozen model: segformer-b0-e1-20261201
- E1.21 inventory date: 2026-12-28

## E1.31 infrastructure-only acceptance · HOLD

From the repository root run both checks with the local E1 Python environment,
Terraform 1.17.2, cached AWS provider 6.73.0, lockfile and the two pinned RC1 ZIPs
under `artifacts/aws_e1/lambda_packaging/candidates/lambda-rc1/dist`.

```sh
.venv/bin/python -B infra/aws-e1/check_root.py
.venv/bin/python -B infra/aws-e1/integration/check.py
```

The root runner uses a clean temporary HOME, a local provider mirror, init with
the backend disabled, validate and mock plans from empty state. The child runner
checks the API, worker and dispatcher contracts. Neither runner loads real tfvars,
state, credentials or the S3 backend. Test counts cannot establish live drift.

- Omit `cloud_candidate` for the 25-resource baseline and unchanged RC1 environments.
- The candidate adds 18 resources and preserves both Lambda environments.
  Cognito and dispatch patches are review data only. The default HTTP endpoint
  is disabled. There is no stage, invoke grant or ECS launch policy. Both
  concurrency limits stay at zero, dispatch stays false and reviewers stay empty.
  The execution role can write only to the worker log stream prefix.
  The S3 CORS resource still changes browser access configuration on an existing
  bucket. Confirm it has no CORS rules before first provisioning.
- After provisioning, removing the input would propose destroying child resources.
  Keep the reviewed input stable across future plans. See the [integration gates](integration/README.md).
- A future authorized real plan requires initialization of the new local module,
  the verified RC8 ARM64 manifest digest, confirmation of existing CORS and full diff review.
  Stop on unrelated changes, deletion, replacement or weakened runtime locks.

The candidate field is now `cloud_candidate.rc8_manifest_digest`. The old
RC7 field, mutable tags, other digests and the local OCI index are invalid.
No real variable file accompanies these changes. See the [RC8 runtime checks](integration/README.md#rc8-runtime-checks).

## E1.21 inventory

| Component | Terraform resources |
|---|---:|
| DynamoDB | 3 |
| IAM roles and inline policies | 9 |
| Lambda functions | 2 |
| CloudWatch log groups | 2 |
| S3 infrastructure | 6 |
| SQS infrastructure | 3 |
| Total | 25 |

E1.21 matched 25 managed addresses in the E1 root with its state. This excludes separate recovery stacks.

## DynamoDB

Tables:

- marstriage-ai-e1-dev-reviews
- marstriage-ai-e1-dev-jobs
- marstriage-ai-e1-dev-dispatch-control

All three tables use:

- PAY_PER_REQUEST billing
- AWS-managed KMS encryption
- Point-in-time recovery
- Deletion protection
- Terraform prevent_destroy

The review table uses job_id and entry as its primary key.

The review-owner-index GSI uses review_owner and job_id,
with KEYS_ONLY projection.

## Artifact storage

The dedicated E1 S3 bucket provides:

- Block Public Access
- BucketOwnerEnforced ownership
- Object versioning
- AES256 server-side encryption
- TLS enforcement for non-service principals

Application prefixes:

- inputs/jobs/
- predictions/
- reviews/

## Inference messaging

- Dedicated E1 Standard SQS queue
- Dedicated dead-letter queue
- SSE-SQS encryption
- Visibility timeout: 900 seconds
- Long polling: 20 seconds
- Main queue retention: 4 days
- DLQ retention: 14 days
- Maximum receive count: 5

The DLQ redrive allow policy restricts source access
to the E1 inference queue.

Live DLQ redrive testing remains pending.

## IAM architecture

Three application execution roles are provisioned:

1. Review and Job API Lambda role
2. Dispatcher Lambda role
3. ECS Worker task role

Permissions are separated by application responsibility
and restricted to E1 resources and required S3 prefixes.

ECS task launch, PassRole and container execution
permissions have not yet been provisioned.

The dispatcher is disabled by default.

## Backend source integration

The E1 application source includes:

- Environment-based Cognito identity configuration
- Fail-closed authentication when unconfigured
- Nine allowlisted HTTP API v2 web routes
- Owner-scoped job access
- Server-controlled reviewer entitlement
- Version-pinned completion manifests
- SHA256 manifest integrity verification
- Lease-protected job completion updates
- E1-specific dispatcher configuration validation

The E0 application source and infrastructure remain unchanged
in this development branch.

## Infrastructure validation

| Validation group | Result |
|---|---:|
| Review DynamoDB live integration | 10/10 |
| Initial review IAM simulation | 20/20 |
| Initial Lambda runtime validation | 4/4 |
| S3 configuration | 7/7 |
| S3 live integration | 8/8 |
| Jobs and Dispatch configuration | 28/28 |
| Jobs and Dispatch live integration | 12/12 |
| Application IAM simulation | 183/183 |
| Application IAM runtime diagnostic | 16/16 |
| Application runtime fixture cleanup | 6/6 |
| Application runtime evidence checksums | 11/11 |

The application IAM simulation includes 26 allowed
and 157 denied permission cases.

The API runtime diagnostic verifies DynamoDB atomic
transactions, transaction rollback, version-specific
S3 access and selected prohibited operations.

Dispatcher and worker runtime permissions require
additional cloud execution testing.

## IAM diagnostic history

The initial principal simulation returned explicitDeny
for required DynamoDB permissions.

The inline policy independently returned allowed.

Providing aws:RequestedRegion=ap-southeast-2
resolved the initial simulation discrepancy.

No IAM permissions, permissions boundaries or AWS
Organizations policies were changed to resolve that issue.

The exact inherited SCP was not independently inspected.

## Local backend validation

| Validation group | Result |
|---|---:|
| Identity isolation (developer-confirmed) | 10/10 |
| Entrypoint security internal checks | 23/23 |
| Manifest integrity | 16/16 |
| Dispatcher isolation | 15/15 |
| Consolidated security pytest cases | 32/32 |
| Human Review regression | 20/20 |
| DynamoDB regression | 1/1 |
| HTTP API regression | 27/27 |
| Real model-to-API integration | 1/1 |
| Repository unit tests | 17/17 |

The model-to-API integration test contains ten internal
validation checkpoints. It uses the frozen SegFormer-B0
model with simulated AWS storage, DynamoDB updates
and worker subprocess transport.

The test confirms that newer S3 manifest versions do
not replace the original pinned inference reference.

These validation groups overlap and must not be summed
as independent test cases.

## Evidence

Local evidence directories:

- artifacts/aws_e1/tests/
- artifacts/aws_e1/lambda_diagnostic/
- artifacts/aws_e1/s3/
- artifacts/aws_e1/jobs_dispatch/
- artifacts/aws_e1/iam_application/
- artifacts/aws_e1/application_runtime/
- artifacts/aws_e1/backend/
- artifacts/aws_e1/terraform/

Terraform state, binary plans, credentials, private model
weights and raw environment-specific evidence must not
be committed to GitHub.

## Remaining deployment gates

- Worker logging and RC8 image provenance review
- API Gateway and Cognito integration
- Live JWT and owner authorization tests
- RC8 residual risk review and Fargate guard validation
- ECS networking, execution roles and task definitions
- Dispatcher and worker runtime IAM verification
- Live DLQ redrive and concurrency testing
- Cloud end-to-end testing
- Cloud performance and cost evaluation

The RC6 container remains preserved in private ECR.
The updated worker completion contract requires a new
validated container release before cloud worker activation.

Container residual security risks require review
before runtime activation.

## Deployment status

Phase 7.5: Database infrastructure validated.
Phase 7.6.1-3: Runtime diagnostics and data infrastructure validated.
Phase 7.6.4: Source integration and local validation passed.
E1.21 verified the deployed Lambda RC1 hashes. E1.22 is offline only.

Production readiness: NOT ESTABLISHED.
Physical terrain risk validation: NOT ESTABLISHED.

## E1.48 • Terraform review under HOLD

Retain both cloud_candidate and single_job_hold from the private E1.45 input. Dropping either can propose removal of existing infrastructure. The [activation module](activation/README.md) uses the E1.47 observer alongside the root API and dispatcher. All three require pinned ZIP digests. Concurrency remains zero, the API endpoint stays disabled and the observer rule stays disabled. No deployment, admission or automatic dispatcher trigger is included.

Run the local mock checks before a read-only plan. Never apply synthetic IDs. Inspect the saved plan privately and verify state version, hashes and runtime guards again before any separately authorized change. To prepare rollback, restore the E1.42 digests, paths and release metadata while retaining both input objects. Review a fresh plan against current state.

## E1.51 · Gateway preparation

Keep both E1.50 input objects. The default gateway_phase is hold. Staged and open are separate review scenarios. The staged configuration creates a deployment and assigns it to the existing default stage with the execute-api endpoint disabled. The open configuration additionally enables the regional endpoint. Both retain JWT protection on all nine routes, the existing four job permissions, manual stage deployment and all Lambda locks. Neither authorizes a job. Review routes lack Lambda invocation grants. Do not send test requests to the locked API.

Each preview is relative to the initial HOLD state. Replan after each authorized change. The trigger includes the endpoint flag, so moving between staged and open can replace a deployment. To close an already open gateway, plan staged first, verify the endpoint is disabled and keep the deployment until a separate removal plan has been reviewed. Protect the state and preserve the original inputs. Do not assume that clearing deployment_id detaches an existing stage.
