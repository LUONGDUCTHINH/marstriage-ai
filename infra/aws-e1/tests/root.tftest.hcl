mock_provider "aws" {
  override_during = plan
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }
  mock_data "aws_region" {
    defaults = { region = "ap-southeast-2" }
  }
  mock_resource "aws_ecs_cluster" {
    defaults = { id = "fixture", region = "ap-southeast-2", arn = "arn:aws:ecs:ap-southeast-2:000000000000:cluster/marstriage-ai-e1-dev" }
  }
  mock_resource "aws_ecs_task_definition" {
    defaults = { id = "fixture", region = "ap-southeast-2", arn_without_revision = "arn:aws:ecs:ap-southeast-2:000000000000:task-definition/marstriage-ai-e1-dev-queue-worker", arn = "arn:aws:ecs:ap-southeast-2:000000000000:task-definition/marstriage-ai-e1-dev-queue-worker:1" }
  }
}

variables {
  expected_account_id = "000000000000"
}

run "baseline" {
  command = plan

  assert {
    condition     = length(module.integration.handoff) == 0
    error_message = "No integration by default."
  }
}

run "candidate" {
  command = plan
  variables {
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition = (
      length(aws_lambda_function.api.environment[0].variables) == 4 && !contains(keys(aws_lambda_function.api.environment[0].variables), "COGNITO_CLIENT_ID") &&
      aws_lambda_function.dispatcher.environment[0].variables == tomap({ DISPATCH_ENABLED = "false" })
    )
    error_message = "HOLD must preserve both Lambda environments."
  }
}

run "reject_wrong_region" {
  command = plan
  variables {
    aws_region = "us-east-1"
  }
  expect_failures = [aws_lambda_function.api, aws_lambda_function.dispatcher]
}

run "reject_non_dev" {
  command = plan
  variables {
    environment = "prod"
  }
  expect_failures = [aws_lambda_function.api, aws_lambda_function.dispatcher]
}

run "reject_malformed_account" {
  command = plan
  variables {
    expected_account_id = "invalid"
  }
  expect_failures = [var.expected_account_id]
}

run "single_hold" {
  command = plan
  variables {
    single_job_hold = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition     = aws_lambda_function.api.handler == "single_api.handler" && aws_lambda_function.dispatcher.handler == "controlled.handler" && aws_lambda_function.api.environment[0].variables.SINGLE_API_ENABLED == "false" && aws_lambda_function.dispatcher.environment[0].variables.DISPATCH_ENABLED == "false"
    error_message = "The E1.47 handlers must remain disabled."
  }
}

run "gateway_staged" {
  command = plan
  variables {
    gateway_phase   = "staged"
    single_job_hold = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition     = aws_lambda_function.api.handler == "single_api.handler" && aws_lambda_function.dispatcher.handler == "controlled.handler" && aws_lambda_function.api.environment[0].variables.SINGLE_API_ENABLED == "false" && aws_lambda_function.dispatcher.environment[0].variables.DISPATCH_ENABLED == "false"
    error_message = "The E1.47 handlers must remain disabled."
  }
}

run "gateway_open" {
  command = plan
  variables {
    gateway_phase   = "open"
    single_job_hold = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition     = aws_lambda_function.api.handler == "single_api.handler" && aws_lambda_function.dispatcher.handler == "controlled.handler" && aws_lambda_function.api.environment[0].variables.SINGLE_API_ENABLED == "false" && aws_lambda_function.dispatcher.environment[0].variables.DISPATCH_ENABLED == "false"
    error_message = "The E1.47 handlers must remain disabled."
  }
}

run "gateway_without_pin" {
  command = plan
  variables { gateway_phase = "open" }
  expect_failures = [var.gateway_phase]
}

run "review_hold_probe" {
  command = plan
  variables {
    review_hold_probe = true
    gateway_phase     = "open"
    single_job_hold   = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition     = aws_lambda_function.api.reserved_concurrent_executions == 1 && aws_lambda_function.dispatcher.reserved_concurrent_executions == 0 && aws_lambda_function.api.handler == "single_api.handler" && aws_lambda_function.dispatcher.handler == "controlled.handler" && aws_lambda_function.api.environment[0].variables.SINGLE_API_ENABLED == "false" && aws_lambda_function.dispatcher.environment[0].variables.DISPATCH_ENABLED == "false"
    error_message = "The E1.47 handlers must remain disabled."
  }
}

run "reject_unpinned_probe" {
  command = plan
  variables { review_hold_probe = true }
  expect_failures = [var.review_hold_probe]
}

run "one_demo_window" {
  command = plan
  variables {
    demo_window_job = "33333333333333333333333333333333"
    gateway_phase   = "open"
    single_job_hold = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition = (
      aws_lambda_function.api.reserved_concurrent_executions == 1 &&
      aws_lambda_function.dispatcher.reserved_concurrent_executions == 1 &&
      aws_lambda_function.api.environment[0].variables.SINGLE_API_ENABLED == "true" &&
      aws_lambda_function.dispatcher.environment[0].variables.DISPATCH_ENABLED == "true"
    )
    error_message = "Expected the two guarded handlers."
  }
}
run "reject_demo_without_pin" {
  command = plan
  variables { demo_window_job = "33333333333333333333333333333333" }
  expect_failures = [var.demo_window_job]
}

run "on_demand_staged" {
  command = plan
  variables {
    on_demand       = "staged"
    gateway_phase   = "open"
    single_job_hold = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition = (
      aws_lambda_function.api.handler == "demand_api.handler" &&
      aws_lambda_function.dispatcher.handler == "demand_runtime.worker" &&
      aws_lambda_function.api.reserved_concurrent_executions == 0 &&
      aws_lambda_function.dispatcher.reserved_concurrent_executions == 0 &&
      aws_lambda_function.api.environment[0].variables.ON_DEMAND == "false" &&
      aws_lambda_function.dispatcher.environment[0].variables.ON_DEMAND == "false" &&
      aws_lambda_function.dispatcher.timeout == 900
    )
    error_message = "Incorrect root admission mode."
  }
}

run "on_demand_enabled" {
  command = plan
  variables {
    on_demand       = "enabled"
    gateway_phase   = "open"
    single_job_hold = { job = "33333333333333333333333333333333", owner_digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    cloud_candidate = {
      pool_id             = "ap-southeast-2_offline"
      client_id           = "offlineclient"
      subnet              = "subnet-00000000"
      security_group      = "sg-00000000"
      rc8_manifest_digest = "sha256:037cd282c5a419472a2d7c8eeb89d7c2d7aa468ebedf6e7507cf47845bbc8a85"
    }
  }

  assert {
    condition = (
      aws_lambda_function.api.handler == "demand_api.handler" &&
      aws_lambda_function.dispatcher.handler == "demand_runtime.worker" &&
      aws_lambda_function.api.reserved_concurrent_executions == 1 &&
      aws_lambda_function.dispatcher.reserved_concurrent_executions == 1 &&
      aws_lambda_function.api.environment[0].variables.ON_DEMAND == "true" &&
      aws_lambda_function.dispatcher.environment[0].variables.ON_DEMAND == "true" &&
      aws_lambda_function.dispatcher.timeout == 900
    )
    error_message = "Incorrect root admission mode."
  }
}
