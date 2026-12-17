resource "aws_iam_role_policy" "api_application" {
  name = "${local.name_prefix}-api-application"
  role = aws_iam_role.review_api.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "JobLifecycle"
        Effect = "Allow"

        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem"
        ]

        Resource = aws_dynamodb_table.jobs.arn
      },
      {
        Sid    = "InputUploadAndVerification"
        Effect = "Allow"

        Action = [
          "s3:PutObject",
          "s3:GetObject"
        ]

        Resource = "${aws_s3_bucket.artifacts.arn}/inputs/jobs/*"
      },
      {
        Sid    = "PinnedPredictionRead"
        Effect = "Allow"

        Action = [
          "s3:GetObjectVersion"
        ]

        Resource = "${aws_s3_bucket.artifacts.arn}/predictions/*"
      },
      {
        Sid    = "CorrectionStorage"
        Effect = "Allow"

        Action = [
          "s3:PutObject",
          "s3:GetObject",
          "s3:GetObjectVersion"
        ]

        Resource = "${aws_s3_bucket.artifacts.arn}/reviews/*"
      }
    ]
  })
}

resource "aws_iam_role" "dispatcher" {
  name = "${local.name_prefix}-dispatcher"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Effect = "Allow"

      Principal = {
        Service = "lambda.amazonaws.com"
      }

      Action = "sts:AssumeRole"
    }]
  })

  tags = {
    Component = "Dispatcher"
  }
}

resource "aws_iam_role_policy" "dispatcher_data" {
  name = "${local.name_prefix}-dispatcher-data"
  role = aws_iam_role.dispatcher.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "PendingJobDiscovery"
        Effect = "Allow"

        Action = [
          "dynamodb:Scan",
          "dynamodb:UpdateItem"
        ]

        Resource = aws_dynamodb_table.jobs.arn
      },
      {
        Sid    = "DispatcherCoordination"
        Effect = "Allow"

        Action = [
          "dynamodb:GetItem",
          "dynamodb:UpdateItem"
        ]

        Resource = aws_dynamodb_table.dispatch_control.arn
      },
      {
        Sid    = "InferenceQueuePublish"
        Effect = "Allow"

        Action = [
          "sqs:SendMessage",
          "sqs:GetQueueAttributes"
        ]

        Resource = aws_sqs_queue.inference_jobs.arn
      }
    ]
  })
}

resource "aws_iam_role" "worker_task" {
  name = "${local.name_prefix}-worker-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Effect = "Allow"

      Principal = {
        Service = "ecs-tasks.amazonaws.com"
      }

      Action = "sts:AssumeRole"

      Condition = {
        StringEquals = {
          "aws:SourceAccount" = var.expected_account_id
        }

        ArnLike = {
          "aws:SourceArn" = "arn:aws:ecs:ap-southeast-2:${var.expected_account_id}:*"
        }
      }
    }]
  })

  tags = {
    Component = "InferenceWorker"
  }
}

resource "aws_iam_role_policy" "worker_data" {
  name = "${local.name_prefix}-worker-data"
  role = aws_iam_role.worker_task.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "InferenceJobLifecycle"
        Effect = "Allow"

        Action = [
          "dynamodb:GetItem",
          "dynamodb:UpdateItem"
        ]

        Resource = aws_dynamodb_table.jobs.arn
      },
      {
        Sid    = "InferenceQueueConsumption"
        Effect = "Allow"

        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:ChangeMessageVisibility"
        ]

        Resource = aws_sqs_queue.inference_jobs.arn
      },
      {
        Sid    = "PinnedInputRead"
        Effect = "Allow"

        Action = [
          "s3:GetObjectVersion"
        ]

        Resource = "${aws_s3_bucket.artifacts.arn}/inputs/jobs/*"
      },
      {
        Sid    = "PredictionArtifactWrite"
        Effect = "Allow"

        Action = [
          "s3:PutObject"
        ]

        Resource = "${aws_s3_bucket.artifacts.arn}/predictions/*"
      }
    ]
  })
}
