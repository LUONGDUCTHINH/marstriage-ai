# Standalone staging candidate; do not copy/apply without review.
variable "review_table_name" { type = string }
variable "staging_bucket_arn" { type = string }
variable "review_api_role_name" { type = string }
resource "aws_dynamodb_table" "human_reviews" {
  name         = var.review_table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "job_id"
  range_key    = "entry"
  attribute {
    name = "job_id"
    type = "S"
  }
  attribute {
    name = "entry"
    type = "S"
  }
  attribute {
    name = "review_owner"
    type = "S"
  }
  global_secondary_index {
    name = "review-owner-index"
    hash_key = "review_owner"
    range_key = "job_id"
    projection_type = "KEYS_ONLY"
  }
  point_in_time_recovery { enabled = true }
  server_side_encryption { enabled = true }
  deletion_protection_enabled = true
}
resource "aws_iam_role_policy" "review_api" {
  name = "marstriage-human-review-staging"
  role = var.review_api_role_name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query"], Resource = [aws_dynamodb_table.human_reviews.arn, "${aws_dynamodb_table.human_reviews.arn}/index/review-owner-index"] },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = ["${var.staging_bucket_arn}/predictions/*", "${var.staging_bucket_arn}/reviews/*"] },
      { Effect = "Allow", Action = ["s3:PutObject"], Resource = "${var.staging_bucket_arn}/reviews/*" }
    ]
  })
}
output "review_table_name" { value = aws_dynamodb_table.human_reviews.name }
