output "artifacts_bucket_name" {
  description = "Name of the private development artifacts bucket."
  value       = aws_s3_bucket.artifacts.id
}

output "artifacts_bucket_arn" {
  value = aws_s3_bucket.artifacts.arn
}

output "aws_region" {
  value = "ap-southeast-2"
}

output "artifact_paths" {
  description = "Suggested prefixes; no objects or folders are created."
  value = {
    inputs      = "s3://${aws_s3_bucket.artifacts.id}/inputs/"
    models      = "s3://${aws_s3_bucket.artifacts.id}/models/"
    predictions = "s3://${aws_s3_bucket.artifacts.id}/predictions/"
    reviews     = "s3://${aws_s3_bucket.artifacts.id}/reviews/"
  }
}