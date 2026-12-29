output "dashboard_ecr_repository_url" {
  description = "URL của ECR Repository dùng để push image với tag commit SHA"
  value       = aws_ecr_repository.dashboard_ecr.repository_url
}