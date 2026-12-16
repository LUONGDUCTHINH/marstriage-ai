# MARSTRIAGE-AI E1 AWS Infrastructure

## Environment

- Release: E1
- Environment: Development
- AWS region: ap-southeast-2
- Infrastructure as Code: Terraform
- AWS provider: 6.73.0
- State: Isolated E1 state key in the existing S3 backend

## Deployed resources

- DynamoDB human review table
- Dedicated Lambda execution role
- Resource-scoped DynamoDB IAM policy

## DynamoDB configuration

- Table: marstriage-ai-e1-dev-reviews
- Partition key: job_id
- Sort key: entry
- GSI: review-owner-index
- GSI partition key: review_owner
- GSI sort key: job_id
- Projection: KEYS_ONLY
- Billing: PAY_PER_REQUEST
- KMS encryption: enabled
- Point-in-time recovery: 35 days
- Deletion protection: enabled
- Terraform prevent_destroy: enabled

## Validation results

| Validation | Result |
|---|---|
| Terraform initialization | PASS |
| Terraform validation | PASS |
| Terraform drift check | No changes |
| Live DynamoDB integration | 10/10 |
| IAM policy simulation | 20/20 |
| Required permissions | 4/4 |
| Restricted permissions | 16/16 |
| Total database and IAM checks | 30/30 |

## IAM diagnostic

The initial principal simulation returned explicitDeny
for required DynamoDB permissions.

The inline policy independently returned allowed.

After adding aws:RequestedRegion=ap-southeast-2,
all 20 IAM simulation checks passed.

No IAM permissions, permissions boundaries or
AWS Organizations policies were modified.

The exact inherited SCP was not independently inspected.

## Security and isolation

- Dedicated E1 execution role.
- Resource-specific DynamoDB permissions.
- No wildcard permissions.
- No access granted to E0 tables.
- Synthetic database fixtures removed after testing.
- Original failed simulation evidence retained.

## Limitations

IAM simulation does not establish actual Lambda runtime
authorization. Runtime permission tests are required
during Phase 7.6.

Cognito authorization, live API integration and
end-to-end cloud inference remain pending.

## Evidence

Local validation artifacts:
artifacts/aws_e1/tests/

Terraform state, binary plans, credentials and raw
environment-specific artifacts must not be committed.

## Deployment status

Phase 7.5 database deployment and IAM simulation: PASS.
Phase 7.6 Lambda integration: PENDING.
Production readiness: NOT ESTABLISHED.
