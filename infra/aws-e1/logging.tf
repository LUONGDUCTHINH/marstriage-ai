locals {
  api_lambda_name        = "${local.name_prefix}-review-api"
  dispatcher_lambda_name = "${local.name_prefix}-dispatcher"
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.api_lambda_name}"
  retention_in_days = 14

  tags = {
    Component = "HumanReviewAPI"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_cloudwatch_log_group" "dispatcher" {
  name              = "/aws/lambda/${local.dispatcher_lambda_name}"
  retention_in_days = 14

  tags = {
    Component = "Dispatcher"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_iam_role_policy" "api_logging" {
  name = "${local.name_prefix}-api-logging"
  role = aws_iam_role.review_api.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Sid    = "WriteOwnLambdaLogs"
      Effect = "Allow"

      Action = [
        "logs:CreateLogStream",
        "logs:PutLogEvents"
      ]

      Resource = "arn:aws:logs:${var.aws_region}:${var.expected_account_id}:log-group:/aws/lambda/${local.api_lambda_name}:log-stream:*"
    }]
  })

  depends_on = [aws_cloudwatch_log_group.api]
}

resource "aws_iam_role_policy" "dispatcher_logging" {
  name = "${local.name_prefix}-dispatcher-logging"
  role = aws_iam_role.dispatcher.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Sid    = "WriteOwnLambdaLogs"
      Effect = "Allow"

      Action = [
        "logs:CreateLogStream",
        "logs:PutLogEvents"
      ]

      Resource = "arn:aws:logs:${var.aws_region}:${var.expected_account_id}:log-group:/aws/lambda/${local.dispatcher_lambda_name}:log-stream:*"
    }]
  })

  depends_on = [aws_cloudwatch_log_group.dispatcher]
}
