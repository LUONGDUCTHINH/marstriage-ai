terraform {
  required_version = ">= 1.9"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.73.0"
    }
  }
}

# Inert unless explicitly composed by the guarded Sydney parent.
variable "integration" {
  type = object({
    account_id          = string
    pool_id             = string
    client_id           = string
    subnet              = string
    security_group      = string
    rc8_manifest_digest = string
  })
  default = null
  validation {
    condition = var.integration == null ? true : try(
      can(regex("^[0-9]{12}$", var.integration.account_id)) &&
      can(regex("^ap-southeast-2_[A-Za-z0-9]+$", var.integration.pool_id)) &&
      can(regex("^[a-z0-9]{1,128}$", var.integration.client_id)) &&
      can(regex("^subnet-([a-f0-9]{8}|[a-f0-9]{17})$", var.integration.subnet)) &&
      can(regex("^sg-([a-f0-9]{8}|[a-f0-9]{17})$", var.integration.security_group)) &&
    var.integration.rc8_manifest_digest == "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85", false)
    error_message = "Expected Sydney pool, client, account, reviewed network IDs and verified RC8 ARM64 manifest digest."
  }
}

locals {
  instances = var.integration == null ? {} : { e1 = var.integration }
  prefix    = "marstriage-ai-e1-dev"
  region    = "ap-southeast-2"
  origin    = "http://localhost:5173"
  scope     = "marstriage-api/jobs.access"
  repo      = "marstriage-ai/dev/inference"
  wiring = { for k, v in local.instances : k => {
    issuer    = "https://cognito-idp.${local.region}.amazonaws.com/${v.pool_id}"
    queue     = "https://sqs.${local.region}.amazonaws.com/${v.account_id}/${local.prefix}-inference-jobs"
    ecs       = "arn:aws:ecs:${local.region}:${v.account_id}"
    task_role = "arn:aws:iam::${v.account_id}:role/${local.prefix}-worker-task"
    image     = "${v.account_id}.dkr.ecr.${local.region}.amazonaws.com/${local.repo}@${v.rc8_manifest_digest}"
  } }
}

data "aws_caller_identity" "selected" {
  for_each = local.instances
  lifecycle {
    postcondition {
      condition     = self.account_id == each.value.account_id
      error_message = "Unexpected AWS account."
    }
  }
}
data "aws_region" "selected" {
  for_each = local.instances
  lifecycle {
    postcondition {
      condition     = self.region == local.region
      error_message = "Sydney only."
    }
  }
}
