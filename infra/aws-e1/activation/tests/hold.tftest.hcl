mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }
}
run "hold" {
  command = plan
  assert {
    condition     = length(aws_lambda_function.watch) == 0 && length(aws_cloudwatch_event_rule.watch) == 0 && length(output.patch) == 0 && length(aws_lambda_permission.job) == 0 && length(aws_apigatewayv2_stage.web) == 0 && length(aws_iam_role_policy.dispatch) == 0 && length(aws_iam_role_policy.pin) == 0
    error_message = "HOLD must be empty."
  }
}
run "preview" {
  command = plan
  variables {
    preview = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
  }
  assert {
    condition     = aws_lambda_function.watch["one"].reserved_concurrent_executions == 0 && aws_lambda_function.watch["one"].environment[0].variables.WATCH_ENABLED == "false" && aws_cloudwatch_event_rule.watch["one"].state == "DISABLED" && aws_lambda_permission.watch["one"].source_arn == local.rule_arn
    error_message = "Observer must be inert."
  }
  assert {
    condition     = toset(flatten([for s in jsondecode(aws_iam_role_policy.watch["one"].policy).Statement : s.Action])) == toset(["ecs:ListTasks", "ecs:DescribeTasks", "ecs:StopTask", "dynamodb:GetItem", "dynamodb:UpdateItem", "logs:CreateLogStream", "logs:PutLogEvents"]) && jsondecode(aws_iam_role_policy.watch["one"].policy).Statement[2].Condition.StringEquals["aws:ResourceTag/e1-job"] == var.preview.job
    error_message = "No unscoped stop or additional watcher actions."
  }
  assert {
    condition     = length(aws_lambda_permission.job) == 4 && alltrue([for p in aws_lambda_permission.job : !strcontains(p.source_arn, "*") && p.source_account == "000000000000" && p.principal == "apigateway.amazonaws.com"]) && !aws_apigatewayv2_stage.web["one"].auto_deploy
    error_message = "Only exact job paths."
  }
  assert {
    condition     = output.patch.one.api.reserved_concurrent_executions == 0 && output.patch.one.dispatcher.reserved_concurrent_executions == 0 && output.patch.one.dispatcher.environment_patch.DISPATCH_ENABLED == "false" && output.patch.one.api.environment_patch.SINGLE_API_ENABLED == "false" && output.patch.one.dispatcher.timeout == 780
    error_message = "Keep both functions disabled."
  }
  assert {
    condition     = anytrue([for st in jsondecode(aws_iam_role_policy.dispatch["one"].policy).Statement : try(st.Effect == "Deny" && st.Action == "dynamodb:UpdateItem" && st.Condition.Null["dynamodb:LeadingKeys"] == "true", false)]) && anytrue([for st in jsondecode(aws_iam_role_policy.watch["one"].policy).Statement : try(st.Action == "dynamodb:UpdateItem" && st.Condition.StringEqualsIfExists["dynamodb:ReturnValues"] == "NONE", false)])
    error_message = "Deny dispatcher writes without partition keys and forbid returned heartbeat data."
  }
  assert {
    condition     = length(aws_iam_role_policy.pin) == 2 && jsondecode(aws_iam_role_policy.dispatch["one"].policy).Statement[0].Resource == local.revision && length(jsondecode(aws_iam_role_policy.dispatch["one"].policy).Statement[3].Resource) == 2
    error_message = "Restrict task revision, roles and job."
  }
}
run "invalid" {
  command = plan
  variables {
    preview = { job = "*", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
  }
  expect_failures = [var.preview]
}

run "demand_staged" {
  command = plan
  variables {
    on_demand     = "staged"
    deployment_id = "mock"
    preview       = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    wiring = { account = "000000000000", api = "offline123", observer_zip = "e173.zip", handoff = {
      api_environment_patch        = { COGNITO_ISSUER = "mock", COGNITO_CLIENT_ID = "mock" }
      dispatcher_environment_patch = { DISPATCH_CONFIG = jsonencode({ task_definition = "arn:aws:ecs:ap-southeast-2:000000000000:task-definition/marstriage-ai-e1-dev-queue-worker:1" }) }
    } }
  }
  assert {
    condition     = output.patch.one.api.handler == "demand_api.handler" && output.patch.one.dispatcher.handler == "demand_runtime.worker" && output.patch.one.dispatcher.timeout == 900 && output.patch.one.api.environment_patch.ON_DEMAND == "false" && output.patch.one.dispatcher.reserved_concurrent_executions == 0 && aws_lambda_function.watch["one"].reserved_concurrent_executions == 0 && aws_cloudwatch_event_rule.watch["one"].state == "DISABLED" && length(aws_iam_role_policy.admit) == 1 && length(aws_lambda_permission.job) == 4
    error_message = "Unexpected demand activation."
  }
}

run "demand_enabled" {
  command = plan
  variables {
    on_demand     = "enabled"
    deployment_id = "mock"
    preview       = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    wiring = { account = "000000000000", api = "offline123", observer_zip = "e173.zip", handoff = {
      api_environment_patch        = { COGNITO_ISSUER = "mock", COGNITO_CLIENT_ID = "mock" }
      dispatcher_environment_patch = { DISPATCH_CONFIG = jsonencode({ task_definition = "arn:aws:ecs:ap-southeast-2:000000000000:task-definition/marstriage-ai-e1-dev-queue-worker:1" }) }
    } }
  }
  assert {
    condition     = output.patch.one.api.handler == "demand_api.handler" && output.patch.one.dispatcher.handler == "demand_runtime.worker" && output.patch.one.dispatcher.timeout == 900 && output.patch.one.api.environment_patch.ON_DEMAND == "true" && output.patch.one.dispatcher.reserved_concurrent_executions == 1 && aws_lambda_function.watch["one"].reserved_concurrent_executions == 1 && aws_cloudwatch_event_rule.watch["one"].state == "ENABLED" && length(aws_iam_role_policy.admit) == 1 && length(aws_lambda_permission.job) == 4
    error_message = "Unexpected demand activation."
  }
}
