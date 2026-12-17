output "review_table_name" {
  value = aws_dynamodb_table.human_reviews.name
}

output "review_table_arn" {
  value = aws_dynamodb_table.human_reviews.arn
}

output "review_owner_index_arn" {
  value = "${aws_dynamodb_table.human_reviews.arn}/index/review-owner-index"
}

output "artifacts_bucket_name" {
  value = aws_s3_bucket.artifacts.bucket
}

output "artifacts_bucket_arn" {
  value = aws_s3_bucket.artifacts.arn
}

output "artifacts_prefixes" {
  value = {
    inputs      = "inputs/jobs/"
    predictions = "predictions/"
    reviews     = "reviews/"
  }
}

output "jobs_table_name" {
  value = aws_dynamodb_table.jobs.name
}

output "jobs_table_arn" {
  value = aws_dynamodb_table.jobs.arn
}

output "dispatch_control_table_name" {
  value = aws_dynamodb_table.dispatch_control.name
}

output "dispatch_control_table_arn" {
  value = aws_dynamodb_table.dispatch_control.arn
}

output "inference_queue_url" {
  value = aws_sqs_queue.inference_jobs.url
}

output "inference_queue_arn" {
  value = aws_sqs_queue.inference_jobs.arn
}

output "inference_dlq_url" {
  value = aws_sqs_queue.inference_dlq.url
}

output "inference_dlq_arn" {
  value = aws_sqs_queue.inference_dlq.arn
}

output "api_role_arn" {
  value = aws_iam_role.review_api.arn
}

output "dispatcher_role_arn" {
  value = aws_iam_role.dispatcher.arn
}

output "worker_task_role_arn" {
  value = aws_iam_role.worker_task.arn
}
