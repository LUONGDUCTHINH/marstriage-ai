resource "aws_ecr_repository" "inference" {
  name                 = "marstriage-ai/dev/inference"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  encryption_configuration {
    encryption_type = "AES256"
  }

  image_scanning_configuration {
    scan_on_push = true
  }

  lifecycle {
    prevent_destroy = true
  }

  tags = {
    Component = "inference"
  }
}

output "inference_repository_name" {
  description = "ECR repository containing inference container images."
  value       = aws_ecr_repository.inference.name
}

output "inference_repository_url" {
  description = "Repository URL used when tagging and pushing images."
  value       = aws_ecr_repository.inference.repository_url
}

output "inference_registry_endpoint" {
  description = "Registry endpoint used by docker login."
  value       = split("/", aws_ecr_repository.inference.repository_url)[0]
}