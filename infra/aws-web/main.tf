terraform {
  required_version = ">= 1.10.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.73.0"
    }
  }
  backend "s3" {
    key          = "marstriage-ai/e1/web/terraform.tfstate"
    region       = "ap-southeast-2"
    encrypt      = true
    use_lockfile = true
  }
}
variable "expected_account_id" {
  type = string
}
provider "aws" {
  region              = "ap-southeast-2"
  allowed_account_ids = [var.expected_account_id]
  default_tags {
    tags = { Project = "marstriage-ai", ManagedBy = "Terraform", Environment = "demo" }
  }
}
resource "aws_s3_bucket" "site" {
  bucket_prefix = "marstriage-e174-web-"
}
resource "aws_s3_bucket_public_access_block" "site" {
  bucket                  = aws_s3_bucket.site.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "marstriage-e174-web"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}
resource "aws_cloudfront_distribution" "site" {
  enabled             = true
  wait_for_deployment = false
  comment             = "MarsTriage AI E1.74"
  default_root_object = "index.html"
  is_ipv6_enabled     = true
  origin {
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_id                = "site"
    origin_access_control_id = aws_cloudfront_origin_access_control.site.id
  }
  default_cache_behavior {
    target_origin_id       = "site"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    viewer_protocol_policy = "redirect-to-https"
    compress               = true
    min_ttl                = 0
    default_ttl            = 60
    max_ttl                = 300
    forwarded_values {
      query_string = false
      cookies { forward = "none" }
    }
  }
  restrictions {
    geo_restriction { restriction_type = "none" }
  }
  viewer_certificate { cloudfront_default_certificate = true }
}
resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  depends_on = [aws_s3_bucket_public_access_block.site]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = [for key in ["index.html", "aws", "auth/callback"] : "${aws_s3_bucket.site.arn}/${key}"]
      Condition = { StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.site.arn } }
    }]
  })
}
output "origin" { value = "https://${aws_cloudfront_distribution.site.domain_name}" }

# Publish explicit paths only. OAuth query parameters stay in the browser.
resource "aws_s3_object" "page" {
  for_each      = toset(["index.html", "aws", "auth/callback"])
  bucket        = aws_s3_bucket.site.id
  key           = each.key
  source        = "${path.module}/../../artifacts/e1_74/index.html"
  source_hash   = filesha256("${path.module}/../../artifacts/e1_74/index.html")
  content_type  = "text/html; charset=utf-8"
  cache_control = "no-store"
}
