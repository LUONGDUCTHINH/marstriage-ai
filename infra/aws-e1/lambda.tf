variable "review_hold_probe" {
  description = "Temporary concurrency for the HOLD response only. Requires separate approval."
  type        = bool
  default     = false
  nullable    = false
  validation {
    condition     = !var.review_hold_probe || (var.gateway_phase == "open" && var.single_job_hold != null && var.cloud_candidate != null)
    error_message = "A HOLD probe requires the open gateway and a pinned candidate."
  }
}

locals {
  lambda_release_manifest = jsondecode(file(
    "${path.module}/../../services/research_v1/packaging/releases/lambda-rc1/zip_report.json"
  ))

  lambda_release_dir = abspath(
    "${path.module}/../../artifacts/aws_e1/lambda_packaging/candidates/lambda-rc1/dist"
  )

  api_lambda_zip = local.stage_hold ? "${local.hold_dir}/api.zip" : "${local.lambda_release_dir}/${local.lambda_release_manifest.packages.api.filename}"

  dispatcher_lambda_zip = local.stage_hold ? "${local.hold_dir}/dispatcher.zip" : "${local.lambda_release_dir}/${local.lambda_release_manifest.packages.dispatcher.filename}"
}

resource "aws_lambda_function" "api" {
  function_name = local.api_lambda_name
  description   = var.on_demand != "off" ? "E1.73 on-demand" : local.stage_hold ? "E1.47 candidate - HOLD" : "MARSTRIAGE-AI E1 Review and Job API - Lambda RC1"

  role          = aws_iam_role.review_api.arn
  handler       = local.stage_hold ? local.hold_config.api.handler : "review_lambda.handler"
  runtime       = "python3.13"
  architectures = ["arm64"]
  package_type  = "Zip"

  filename         = local.api_lambda_zip
  source_code_hash = filebase64sha256(local.api_lambda_zip)

  memory_size = 512
  timeout     = 30
  publish     = false

  reserved_concurrent_executions = (var.review_hold_probe || local.demo_window || var.on_demand == "enabled") ? 1 : 0

  ephemeral_storage {
    size = 512
  }

  environment {
    variables = merge({
      JOBS_TABLE           = aws_dynamodb_table.jobs.name
      ARTIFACTS_BUCKET     = aws_s3_bucket.artifacts.bucket
      REVIEW_TABLE_NAME    = aws_dynamodb_table.human_reviews.name
      REVIEWER_OWNERS_JSON = "[]"
    }, local.stage_hold ? local.hold_config.api.environment_patch : tomap({}))
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.api.name
  }

  tags = {
    Component          = "HumanReviewAPI"
    ApplicationRelease = var.on_demand != "off" ? "e173" : local.stage_hold ? "e147-hold" : "lambda-rc1"
    SourceCommit       = local.stage_hold ? "unreleased" : local.lambda_release_manifest.source_commit
  }

  lifecycle {
    precondition {
      condition = !var.review_hold_probe || try(
        local.hold_config.api.handler == "single_api.handler" &&
        local.hold_config.api.environment_patch.SINGLE_API_ENABLED == "false" &&
        local.hold_config.dispatcher.environment_patch.DISPATCH_ENABLED == "false", false
      )
      error_message = "A probe requires the pinned HOLD handler and disabled business logic."
    }

    precondition {
      condition = (
        local.name_prefix == "marstriage-ai-e1-dev" &&
        var.aws_region == "ap-southeast-2"
      )
      error_message = "Lambda deployment is restricted to E1 development in Sydney."
    }

    precondition {
      condition = (
        local.lambda_release_manifest.source_commit == "4f06b734bc0b29808b6a5618d7959ad3ab45f741" &&
        (var.on_demand != "off" ? filesha256(local.api_lambda_zip) == "ca74e4a029b57fa27e16d8317120e44b97d3d06bd1b5058eb73bb87b16e0e5e5" : local.stage_hold ? filesha256(local.api_lambda_zip) == "308f9c6063f748391d95ecd6f304bc5d932d4d3e27542872591ed8f3a24086ae" : filebase64sha256(local.api_lambda_zip) == local.lambda_release_manifest.packages.api.source_code_hash_base64)
      )
      error_message = "API Lambda RC1 release integrity verification failed."
    }
  }

  depends_on = [
    aws_iam_role_policy.api_application,
    aws_iam_role_policy.review_dynamodb,
    aws_iam_role_policy.api_logging
  ]
}

resource "aws_lambda_function" "dispatcher" {
  function_name = local.dispatcher_lambda_name
  description   = var.on_demand != "off" ? "E1.73 on-demand" : local.stage_hold ? "E1.47 candidate - HOLD" : "MARSTRIAGE-AI E1 Dispatcher - Lambda RC1"

  role          = aws_iam_role.dispatcher.arn
  handler       = local.stage_hold ? local.hold_config.dispatcher.handler : "dispatcher_e1.handler"
  runtime       = "python3.13"
  architectures = ["arm64"]
  package_type  = "Zip"

  filename         = local.dispatcher_lambda_zip
  source_code_hash = filebase64sha256(local.dispatcher_lambda_zip)

  memory_size = 256
  timeout     = local.stage_hold ? local.hold_config.dispatcher.timeout : 60
  publish     = false

  reserved_concurrent_executions = (local.demo_window || var.on_demand == "enabled") ? 1 : 0

  ephemeral_storage {
    size = 512
  }

  environment {
    variables = merge({
      DISPATCH_ENABLED = "false"
    }, local.stage_hold ? local.hold_config.dispatcher.environment_patch : tomap({}))
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.dispatcher.name
  }

  tags = {
    Component          = "Dispatcher"
    ApplicationRelease = var.on_demand != "off" ? "e173" : local.stage_hold ? "e147-hold" : "lambda-rc1"
    SourceCommit       = local.stage_hold ? "unreleased" : local.lambda_release_manifest.source_commit
  }

  lifecycle {
    precondition {
      condition = (
        local.name_prefix == "marstriage-ai-e1-dev" &&
        var.aws_region == "ap-southeast-2"
      )
      error_message = "Lambda deployment is restricted to E1 development in Sydney."
    }

    precondition {
      condition = (
        local.lambda_release_manifest.source_commit == "4f06b734bc0b29808b6a5618d7959ad3ab45f741" &&
        (var.on_demand != "off" ? filesha256(local.dispatcher_lambda_zip) == "cb19532e3bf7cbf5945f36927e5bf188a66255c5e71f216450f61ee0643684ca" : local.stage_hold ? filesha256(local.dispatcher_lambda_zip) == "b4c9b5a4b6d7850e92eca06b7bd64bbcb1230a95f1539f736b3a0a514881c9bd" : filebase64sha256(local.dispatcher_lambda_zip) == local.lambda_release_manifest.packages.dispatcher.source_code_hash_base64)
      )
      error_message = "Dispatcher Lambda release integrity verification failed."
    }
  }

  depends_on = [
    aws_iam_role_policy.dispatcher_data,
    aws_iam_role_policy.dispatcher_logging
  ]
}
