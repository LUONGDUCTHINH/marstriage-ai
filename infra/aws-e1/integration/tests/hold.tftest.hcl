mock_provider "aws" {
  override_during = plan
  mock_resource "aws_apigatewayv2_authorizer" {
    defaults = { id = "mockauth" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }
  mock_data "aws_region" {
    defaults = { region = "ap-southeast-2" }
  }
  mock_resource "aws_ecs_cluster" {
    defaults = { arn = "arn:aws:ecs:ap-southeast-2:000000000000:cluster/marstriage-ai-e1-dev" }
  }
  mock_resource "aws_ecs_task_definition" {
    defaults = { arn = "arn:aws:ecs:ap-southeast-2:000000000000:task-definition/marstriage-ai-e1-dev-queue-worker:1" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::000000000000:role/marstriage-ai-e1-dev-worker-execution" }
  }
}
variables {
  integration = {
    account_id          = "000000000000"
    client_id           = "offlineclient"
    pool_id             = "ap-southeast-2_offline"
    subnet              = "subnet-00000000"
    security_group      = "sg-00000000"
    rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
  }
}

run "hold" {
  command = plan
  variables {
    integration = null
  }
  assert {
    condition     = length(output.handoff) == 0 && length(aws_apigatewayv2_route.web) == 0 && length(aws_ecs_task_definition.worker) == 0
    error_message = "Default must be inert."
  }
}
run "candidate" {
  command = plan
  assert {
    condition     = length(aws_apigatewayv2_route.web) == 9 && alltrue([for r in aws_apigatewayv2_route.web : r.authorization_type == "JWT" && one(r.authorization_scopes) == local.scope && r.authorizer_id == aws_apigatewayv2_authorizer.web["e1"].id])
    error_message = "Every route requires Cognito access scope."
  }
  assert {
    condition     = one(one(aws_s3_bucket_cors_configuration.artifacts["e1"].cors_rule).allowed_origins) == local.origin && one(aws_apigatewayv2_api.web["e1"].cors_configuration[0].allow_origins) == local.origin
    error_message = "CORS must be limited to one origin."
  }
  assert {
    condition     = output.handoff.e1.dispatcher_environment_patch.DISPATCH_ENABLED == "false" && aws_ecs_task_definition.worker["e1"].runtime_platform[0].cpu_architecture == "ARM64"
    error_message = "Dispatcher must remain disabled and task must use ARM64."
  }
}
run "reject_tag" {
  command = plan
  variables {
    integration = merge(var.integration, { rc8_manifest_digest = "latest" })
  }
  expect_failures = [var.integration]
}
run "wrong_account" {
  command = plan
  variables {
    integration = merge(var.integration, { account_id = "111111111111" })
  }
  expect_failures = [data.aws_caller_identity.selected]
}

run "reject_local_index" {
  command = plan
  variables {
    integration = merge(var.integration, { rc8_manifest_digest = "sha256:18c3f6f6569b4dc47980271446bdbba3e96fae3a5055aff1150c4c87506936e2" })
  }
  expect_failures = [var.integration]
}
