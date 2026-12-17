# MARSTRIAGE-AI E1 AWS Infrastructure

## Environment

- Release: E1 (Research V1)
- Environment: Development
- AWS region: ap-southeast-2
- Infrastructure as Code: Terraform
- AWS provider: 6.73.0
- State: Isolated E1 state key in the existing S3 backend
- Frozen model: segformer-b0-e1-20261201
- Validation date: 2026-12-17

## Deployed infrastructure

| Component | Terraform resources |
|---|---:|
| DynamoDB | 3 |
| IAM roles and inline policies | 7 |
| S3 infrastructure | 6 |
| SQS infrastructure | 3 |
| Total | 19 |

Terraform validation passed with no detected drift.
Temporary diagnostic Lambda functions have been removed.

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

- Lambda dependency locking and ARM64 packaging
- CloudWatch logging configuration
- Permanent Lambda deployment
- API Gateway and Cognito integration
- Live JWT and owner authorization tests
- RC7 inference container build and security validation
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
Phase 7.6.5: Lambda dependency packaging pending.

Production readiness: NOT ESTABLISHED.
Physical terrain risk validation: NOT ESTABLISHED.
