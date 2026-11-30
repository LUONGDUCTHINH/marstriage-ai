
resource "aws_dynamodb_table" "jobs" {
  name         = "marstriage-ai-dev-jobs"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "job_id"

  attribute {
    name = "job_id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_cloudwatch_log_group" "job_api" {
  name              = "/aws/lambda/marstriage-ai-dev-job-api"
  retention_in_days = 14
}

resource "aws_iam_role" "job_api" {
  name = "marstriage-ai-dev-job-api"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "job_api" {
  name = "job-metadata-and-input-upload"
  role = aws_iam_role.job_api.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem"
        ]
        Resource = aws_dynamodb_table.jobs.arn
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:GetObjectVersion",
          "s3:PutObject"
        ]
        Resource = "${aws_s3_bucket.artifacts.arn}/inputs/jobs/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.artifacts.arn
        Condition = {
          StringLike = {
            "s3:prefix" = ["inputs/jobs/*"]
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.job_api.arn}:*"
      }
    ]
  })
}

resource "aws_lambda_function" "job_api" {
  function_name    = "marstriage-ai-dev-job-api"
  role             = aws_iam_role.job_api.arn
  handler          = "handler.handler"
  runtime          = "python3.13"
  architectures    = ["arm64"]
  timeout          = 20
  memory_size      = 256
  filename         = "${path.module}/../../artifacts/job-api-build/job-api.zip"
  source_code_hash = filebase64sha256("${path.module}/../../artifacts/job-api-build/job-api.zip")

  environment {
    variables = {
      JOBS_TABLE       = aws_dynamodb_table.jobs.name
      ARTIFACTS_BUCKET = aws_s3_bucket.artifacts.id
    }
  }

  depends_on = [
    aws_iam_role_policy.job_api,
    aws_cloudwatch_log_group.job_api
  ]
}

resource "aws_apigatewayv2_api" "jobs" {
  name          = "marstriage-ai-dev-jobs"
  protocol_type = "HTTP"

  cors_configuration {
    allow_origins = ["http://localhost:5173"]
    allow_methods = ["GET", "POST", "OPTIONS"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 300
  }
}

resource "aws_apigatewayv2_integration" "jobs" {
  api_id                 = aws_apigatewayv2_api.jobs.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.job_api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 25000
}

resource "aws_apigatewayv2_route" "jobs" {
  for_each = toset([
    "POST /jobs",
    "GET /jobs/{job_id}",
    "POST /jobs/{job_id}/complete-upload"
  ])

  api_id             = aws_apigatewayv2_api.jobs.id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.jobs.id}"
  authorization_type = "AWS_IAM"
}

resource "aws_apigatewayv2_stage" "jobs" {
  api_id      = aws_apigatewayv2_api.jobs.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = 10
    throttling_rate_limit  = 5
  }
}

resource "aws_lambda_permission" "job_api_gateway" {
  statement_id   = "AllowJobApiGateway"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.job_api.function_name
  principal      = "apigateway.amazonaws.com"
  source_arn     = "${aws_apigatewayv2_api.jobs.execution_arn}/*/*"
  source_account = var.expected_account_id
}

output "job_api_url" {
  value = aws_apigatewayv2_api.jobs.api_endpoint
}

output "jobs_table_name" {
  value = aws_dynamodb_table.jobs.name
}

output "job_api_log_group" {
  value = aws_cloudwatch_log_group.job_api.name
}

output "job_api_invoke_policy" {
  description = "Permission required by the developer caller; not automatically attached."
  value = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "execute-api:Invoke"
      Resource = [
        "${aws_apigatewayv2_api.jobs.execution_arn}/*/POST/jobs",
        "${aws_apigatewayv2_api.jobs.execution_arn}/*/GET/jobs/*",
        "${aws_apigatewayv2_api.jobs.execution_arn}/*/POST/jobs/*/complete-upload"
      ]
    }]
  })
}
