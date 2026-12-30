# Review only. Nothing consumes these values or grants invocation.
output "handoff" {
  value = { for k, v in local.instances : k => {
    api_environment_patch = {
      COGNITO_ISSUER    = local.wiring[k].issuer
      COGNITO_CLIENT_ID = v.client_id
    }
    api_invoke_candidate = {
      principal      = "apigateway.amazonaws.com"
      source_account = v.account_id
      source_arn     = "${aws_apigatewayv2_api.web[k].execution_arn}/$default/*/web/*"
      function_name  = "${local.prefix}-review-api"
      action         = "lambda:InvokeFunction"
    }
    dispatcher_environment_patch = {
      DISPATCH_ENABLED    = "false"
      EXPECTED_ACCOUNT_ID = v.account_id
      DISPATCH_CONFIG = jsonencode({
        jobs_table       = "${local.prefix}-jobs"
        control_table    = "${local.prefix}-dispatch-control"
        queue_url        = local.wiring[k].queue
        cluster          = aws_ecs_cluster.worker[k].arn
        task_definition  = aws_ecs_task_definition.worker[k].arn
        subnet           = v.subnet
        security_group   = v.security_group
        assign_public_ip = "ENABLED"
      })
    }
    dispatcher_policy_candidate = jsonencode({
      Version = "2012-10-17"
      Statement = [
        { Effect = "Allow", Action = "ecs:RunTask", Resource = aws_ecs_task_definition.worker[k].arn,
        Condition = { ArnEquals = { "ecs:cluster" = aws_ecs_cluster.worker[k].arn } } },
        { Effect = "Allow", Action = "ecs:ListTasks", Resource = "*",
        Condition = { ArnEquals = { "ecs:cluster" = aws_ecs_cluster.worker[k].arn } } },
        { Effect = "Allow", Action = ["ecs:DescribeTasks", "ecs:StopTask"], Resource = "${local.wiring[k].ecs}:task/${local.prefix}/*" },
        { Effect = "Allow", Action = "iam:PassRole", Resource = [local.wiring[k].task_role, aws_iam_role.execution[k].arn],
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } } }
      ]
    })
  } }
}

output "hold_api_id" {
  value = { for k, api in aws_apigatewayv2_api.web : k => api.id }
}
