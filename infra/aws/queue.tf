resource "aws_sqs_queue" "inference_dlq" {
  name                      = "marstriage-ai-dev-inference-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_sqs_queue" "inference_jobs" {
  name                       = "marstriage-ai-dev-inference-jobs"
  visibility_timeout_seconds = 300
  message_retention_seconds  = 345600
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.inference_dlq.arn
    maxReceiveCount     = 5
  })

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_sqs_queue_redrive_allow_policy" "inference_dlq" {
  queue_url = aws_sqs_queue.inference_dlq.id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.inference_jobs.arn]
  })
}

resource "aws_sqs_queue_policy" "inference_tls" {
  for_each = {
    jobs = {
      url = aws_sqs_queue.inference_jobs.id
      arn = aws_sqs_queue.inference_jobs.arn
    }
    dlq = {
      url = aws_sqs_queue.inference_dlq.id
      arn = aws_sqs_queue.inference_dlq.arn
    }
  }

  queue_url = each.value.url

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "sqs:*"
      Resource  = each.value.arn
      Condition = {
        Bool = {
          "aws:SecureTransport"       = "false"
          "aws:PrincipalIsAWSService" = "false"
        }
      }
    }]
  })
}

output "inference_queue_url" {
  value = aws_sqs_queue.inference_jobs.id
}

output "inference_queue_arn" {
  value = aws_sqs_queue.inference_jobs.arn
}

output "inference_dlq_url" {
  value = aws_sqs_queue.inference_dlq.id
}

output "inference_dlq_arn" {
  value = aws_sqs_queue.inference_dlq.arn
}
