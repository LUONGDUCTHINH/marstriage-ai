resource "aws_sqs_queue" "inference_dlq" {
  name = "${local.name_prefix}-inference-dlq"

  fifo_queue                 = false
  message_retention_seconds  = 1209600
  sqs_managed_sse_enabled    = true
  receive_wait_time_seconds  = 20
  visibility_timeout_seconds = 900

  lifecycle {
    prevent_destroy = true
  }

  tags = {
    Component = "InferenceDLQ"
  }
}

resource "aws_sqs_queue" "inference_jobs" {
  name = "${local.name_prefix}-inference-jobs"

  fifo_queue                 = false
  visibility_timeout_seconds = 900
  receive_wait_time_seconds  = 20
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.inference_dlq.arn
    maxReceiveCount     = 5
  })

  lifecycle {
    prevent_destroy = true
  }

  tags = {
    Component = "InferenceQueue"
  }
}

resource "aws_sqs_queue_redrive_allow_policy" "inference_dlq" {
  queue_url = aws_sqs_queue.inference_dlq.url

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.inference_jobs.arn]
  })
}
