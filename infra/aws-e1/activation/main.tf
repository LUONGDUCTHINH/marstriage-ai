# HOLD module. Provider inherited from the guarded Sydney root.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.73.0"
    }
  }
}
variable "demo_window" {
  type     = bool
  default  = false
  nullable = false
  validation {
    condition     = !var.demo_window || (var.wiring != null && var.preview != null && var.deployment_id != null)
    error_message = "Live wiring, deployment and job are required."
  }
}
variable "wiring" {
  type = object({
    account      = string
    api          = string
    observer_zip = string
    handoff = object({
      api_environment_patch        = map(string)
      dispatcher_environment_patch = map(string)
    })
  })
  default = null
}
variable "preview" {
  type = object({
    job          = string
    owner_digest = string
  })
  default = null
  validation {
    condition     = var.preview == null ? true : can(regex("^[a-f0-9]{32}$", var.preview.job)) && can(regex("^[a-f0-9]{64}$", var.preview.owner_digest))
    error_message = "Require one job ID and one digest."
  }
}
locals {
  account     = try(var.wiring.account, "000000000000")
  region      = "ap-southeast-2"
  name        = "marstriage-ai-e1-dev"
  api         = try(var.wiring.api, "offline123")
  ecs         = "arn:aws:ecs:${local.region}:${local.account}"
  cluster     = "${local.ecs}:cluster/${local.name}"
  revision    = "${local.ecs}:task-definition/${local.name}-queue-worker:1"
  table       = "arn:aws:dynamodb:${local.region}:${local.account}:table/${local.name}"
  candidate   = var.preview == null ? {} : { one = var.preview }
  jobs        = { create = "POST/web/jobs", complete = "POST/web/jobs/*/complete-upload", status = "GET/web/jobs/*", results = "GET/web/jobs/*/results" }
  demand      = var.on_demand != "off"
  running     = var.demo_window || var.on_demand == "enabled"
  job_pattern = local.demand ? "e173${join("", [for i in range(28) : "?"])}" : try(var.preview.job, "HOLD")
  match_tag   = local.demand ? "StringLike" : "StringEquals"
  grants = [
    { Effect = "Allow", Action = "ecs:RunTask", Resource = local.revision, Condition = { ArnEquals = { "ecs:cluster" = local.cluster }, (local.match_tag) = { "aws:RequestTag/e1-job" = local.job_pattern } } },
    { Effect = "Allow", Action = "ecs:ListTasks", Resource = "*", Condition = { ArnEquals = { "ecs:cluster" = local.cluster } } },
    { Effect = "Allow", Action = "ecs:DescribeTasks", Resource = "${local.ecs}:task/${local.name}/*" },
    { Effect = "Allow", Action = "iam:PassRole", Resource = [for role in ["worker-task", "worker-execution"] : "arn:aws:iam::${local.account}:role/${local.name}-${role}"], Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } } },
    { Effect = "Allow", Action = "ecs:StopTask", Resource = "${local.ecs}:task/${local.name}/*", Condition = { (local.match_tag) = { "aws:ResourceTag/e1-job" = local.job_pattern } } },
    { Effect = "Allow", Action = "ecs:TagResource", Resource = "${local.ecs}:task/${local.name}/*", Condition = { (local.match_tag) = { "ecs:CreateAction" = "RunTask", "aws:RequestTag/e1-job" = local.job_pattern } } },
    { Effect = "Deny", Action = ["dynamodb:Scan", "dynamodb:UpdateItem"], Resource = "${local.table}-jobs" },
    { Effect = "Deny", Action = "dynamodb:UpdateItem", Resource = "${local.table}-dispatch-control", Condition = { Null = { "dynamodb:LeadingKeys" = "true" } } },
    { Effect = "Deny", Action = "dynamodb:UpdateItem", Resource = "${local.table}-dispatch-control", Condition = { "ForAnyValue:StringNotEquals" = { "dynamodb:LeadingKeys" = ["e1-single"] } } }
  ]
}

data "aws_caller_identity" "guard" {
  for_each = local.candidate
  lifecycle {
    postcondition {
      condition     = self.account_id == local.account
      error_message = "The standalone fixture requires a synthetic account."
    }
  }
}

variable "deployment_id" {
  type    = string
  default = null
}

resource "aws_apigatewayv2_stage" "web" {
  deployment_id = var.deployment_id
  for_each      = local.candidate
  api_id        = local.api
  name          = "$default"
  auto_deploy   = false
  default_route_settings {
    throttling_burst_limit = 2
    throttling_rate_limit  = 1
  }
}
resource "aws_lambda_permission" "job" {
  for_each       = var.preview == null ? {} : local.jobs
  statement_id   = "E1Job-${each.key}"
  action         = "lambda:InvokeFunction"
  principal      = "apigateway.amazonaws.com"
  function_name  = "${local.name}-review-api"
  source_account = local.account
  source_arn     = "arn:aws:execute-api:${local.region}:${local.account}:${local.api}/$default/${replace(each.value, "*", local.demand ? "*" : local.job_pattern)}"
}
resource "aws_iam_role_policy" "dispatch" {
  for_each = local.candidate
  name     = "single-dispatch"
  role     = "${local.name}-dispatcher"
  policy = jsonencode({ Version = "2012-10-17", Statement = concat(local.grants, [
    { Effect = "Allow", Action = "dynamodb:GetItem", Resource = "${local.table}-jobs", Condition = { ("ForAllValues:${local.match_tag}") = { "dynamodb:LeadingKeys" = [local.job_pattern] }, Null = { "dynamodb:LeadingKeys" = "false" } } }
  ]) })
}
# Prevent a stale SQS message from claiming any other job through the existing role.
resource "aws_iam_role_policy" "pin" {
  for_each = var.preview == null ? toset([]) : toset(["worker-task", "review-api"])
  name     = "single-job-pin"
  role     = "${local.name}-${each.key}"
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Deny", Action = ["dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:PutItem"], Resource = "${local.table}-jobs", Condition = { (local.demand ? "ForAnyValue:StringNotLike" : "ForAnyValue:StringNotEquals") = { "dynamodb:LeadingKeys" = [local.job_pattern] } } },
    { Effect = "Deny", Action = ["dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:PutItem"], Resource = "${local.table}-jobs", Condition = { Null = { "dynamodb:LeadingKeys" = "true" } } }
  ] })
}
output "patch" {
  value = { for k, v in local.candidate : k => {
    frontend = { approvedJob = v.job }
    api = { handler = local.demand ? "demand_api.handler" : "single_api.handler", reserved_concurrent_executions = local.running ? 1 : 0, environment_patch = merge(local.demand ? { ON_DEMAND = tostring(local.running) } : {}, {
      SINGLE_API_ENABLED   = tostring(var.demo_window), APPROVED_JOB = v.job, OWNER_DIGEST = v.owner_digest,
      COGNITO_ISSUER       = try(var.wiring.handoff.api_environment_patch.COGNITO_ISSUER, "https://cognito-idp.ap-southeast-2.amazonaws.com/ap-southeast-2_offline")
      COGNITO_CLIENT_ID    = try(var.wiring.handoff.api_environment_patch.COGNITO_CLIENT_ID, "offline")
      REVIEWER_OWNERS_JSON = "[]"
    }) }
    dispatcher = { handler = local.demand ? "demand_runtime.worker" : "controlled.handler", timeout = local.demand ? 900 : 780, reserved_concurrent_executions = local.running ? 1 : 0, environment_patch = merge(local.demand ? { ON_DEMAND = tostring(local.running) } : {}, {
      DISPATCH_ENABLED = tostring(var.demo_window), APPROVED_JOB = v.job, OWNER_DIGEST = v.owner_digest, EXPECTED_ACCOUNT_ID = local.account,
      DISPATCH_CONFIG  = try(var.wiring.handoff.dispatcher_environment_patch.DISPATCH_CONFIG, "{}")
    }) }
  } }
}

# Independent fallback. The caller cannot supply a cluster, task ARN or deadline.
locals {
  watcher    = "${local.name}-deadline"
  watch_arn  = "arn:aws:lambda:${local.region}:${local.account}:function:${local.watcher}"
  rule_arn   = "arn:aws:events:${local.region}:${local.account}:rule/${local.watcher}"
  watch_role = "arn:aws:iam::${local.account}:role/${local.watcher}"
}
resource "aws_iam_role" "watch" {
  for_each = local.candidate
  name     = local.watcher
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole"
  }] })
}
resource "aws_iam_role_policy" "watch" {
  for_each = local.candidate
  name     = "deadline-only"
  role     = aws_iam_role.watch[each.key].name
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    local.grants[1], local.grants[2], local.grants[4],
    { Effect = "Allow", Action = "dynamodb:GetItem", Resource = "${local.table}-dispatch-control",
    Condition = { "ForAllValues:StringEquals" = { "dynamodb:LeadingKeys" = ["e1-single"] }, Null = { "dynamodb:LeadingKeys" = "false" } } },
    { Effect = "Allow", Action = "dynamodb:UpdateItem", Resource = "${local.table}-dispatch-control",
    Condition = { StringEqualsIfExists = { "dynamodb:ReturnValues" = "NONE" }, "ForAllValues:StringEquals" = { "dynamodb:LeadingKeys" = ["e1-watch"], "dynamodb:Attributes" = ["name", "watch_at", "watch_revision", "job_id", "valid_until"] }, Null = { "dynamodb:LeadingKeys" = "false", "dynamodb:Attributes" = "false" } } },
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "arn:aws:logs:${local.region}:${local.account}:log-group:/aws/lambda/${local.watcher}:log-stream:*" }
  ] })
}
resource "aws_cloudwatch_log_group" "watch" {
  for_each          = local.candidate
  name              = "/aws/lambda/${local.watcher}"
  retention_in_days = 7
}
resource "aws_lambda_function" "watch" {
  for_each                       = local.candidate
  function_name                  = local.watcher
  role                           = local.watch_role
  handler                        = local.demand ? "demand_runtime.watch" : "emergency.handler"
  runtime                        = "python3.13"
  architectures                  = ["arm64"]
  filename                       = try(var.wiring.observer_zip, "observer.zip")
  source_code_hash               = filebase64sha256(try(var.wiring.observer_zip, "observer.zip"))
  timeout                        = 180
  memory_size                    = 128
  reserved_concurrent_executions = local.running ? 1 : 0
  environment {
    variables = { WATCH_ENABLED = tostring(local.running), EXPECTED_ACCOUNT_ID = local.account, APPROVED_JOB = each.value.job }
  }
  lifecycle {
    precondition {
      condition     = var.wiring == null ? true : filesha256(var.wiring.observer_zip) == (local.demand ? "9f75080795d81c031085088c6cbe6a9a41e7a4ac9e22b7adf70725408e793acc" : "96b79ab45ed5b40b8df22bf4bd386fe3e9f2093e0d473e5ac01f2bc39b4f33f6") && jsondecode(var.wiring.handoff.dispatcher_environment_patch.DISPATCH_CONFIG).task_definition == local.revision
      error_message = "Require the pinned E1.47 observer and RC8 revision 1."
    }
  }
  depends_on = [aws_iam_role_policy.watch, aws_cloudwatch_log_group.watch]
}
resource "aws_cloudwatch_event_rule" "watch" {
  for_each            = local.candidate
  name                = local.watcher
  schedule_expression = "rate(1 minute)"
  state               = local.running ? "ENABLED" : "DISABLED"
}
resource "aws_cloudwatch_event_target" "watch" {
  for_each   = local.candidate
  rule       = aws_cloudwatch_event_rule.watch[each.key].name
  arn        = local.watch_arn
  input      = jsonencode({ watch = local.demand ? "e173" : each.value.job })
  depends_on = [aws_lambda_function.watch]
}
resource "aws_lambda_permission" "watch" {
  for_each       = local.candidate
  statement_id   = "DeadlineWatch"
  function_name  = aws_lambda_function.watch[each.key].function_name
  principal      = "events.amazonaws.com"
  action         = "lambda:InvokeFunction"
  source_account = local.account
  source_arn     = local.rule_arn
}

variable "on_demand" {
  type     = string
  default  = "off"
  nullable = false
  validation {
    condition     = var.on_demand == "off" || (contains(["enabled", "staged"], var.on_demand) && !var.demo_window && var.preview != null && var.wiring != null && var.deployment_id != null)
    error_message = "On-demand and one-shot windows are mutually exclusive."
  }
}

resource "aws_iam_role_policy" "admit" {
  count = local.demand ? 1 : 0
  name  = "e173-admission"
  role  = "${local.name}-review-api"
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = "dynamodb:GetItem", Resource = "${local.table}-dispatch-control", Condition = {
    "ForAllValues:StringLike" = { "dynamodb:LeadingKeys" = ["e1-single", "e173-day-????-??-??"] }, Null = { "dynamodb:LeadingKeys" = "false" } } },
    { Effect = "Allow", Action = "lambda:InvokeFunction", Resource = "arn:aws:lambda:${local.region}:${local.account}:function:${local.name}-dispatcher" },
    { Effect = "Allow", Action = "dynamodb:PutItem", Resource = "${local.table}-dispatch-control", Condition = {
    "ForAllValues:StringEquals" = { "dynamodb:LeadingKeys" = ["e1-single"] }, Null = { "dynamodb:LeadingKeys" = "false" } } },
    { Effect = "Allow", Action = "dynamodb:UpdateItem", Resource = "${local.table}-dispatch-control", Condition = {
    "ForAllValues:StringLike" = { "dynamodb:LeadingKeys" = ["e173-day-????-??-??"] }, Null = { "dynamodb:LeadingKeys" = "false" } } }
  ] })
}
