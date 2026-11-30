resource "aws_iam_role_policy" "job_api_results" {
  name = "read-versioned-inference-results"
  role = aws_iam_role.job_api.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "s3:GetObject",
        "s3:GetObjectVersion"
      ]
      Resource = "${aws_s3_bucket.artifacts.arn}/predictions/*"
    }]
  })
}

resource "aws_apigatewayv2_route" "job_results" {
  api_id             = aws_apigatewayv2_api.jobs.id
  route_key          = "GET /jobs/{job_id}/results"
  target             = "integrations/${aws_apigatewayv2_integration.jobs.id}"
  authorization_type = "AWS_IAM"
}
