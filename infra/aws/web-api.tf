resource "aws_apigatewayv2_authorizer" "web" {
  api_id           = aws_apigatewayv2_api.jobs.id
  name             = "marstriage-cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    audience = [aws_cognito_user_pool_client.web.id]
    issuer   = "https://cognito-idp.ap-southeast-2.amazonaws.com/${aws_cognito_user_pool.web.id}"
  }
}

resource "aws_apigatewayv2_route" "web_jobs" {
  for_each = toset([
    "POST /web/jobs",
    "GET /web/jobs/{job_id}",
    "POST /web/jobs/{job_id}/complete-upload",
    "GET /web/jobs/{job_id}/results"
  ])

  api_id             = aws_apigatewayv2_api.jobs.id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.jobs.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.web.id

  authorization_scopes = [
    "${aws_cognito_resource_server.jobs.identifier}/jobs.access"
  ]
}

resource "aws_s3_bucket_cors_configuration" "web" {
  bucket = aws_s3_bucket.artifacts.id

  cors_rule {
    id              = "local-web"
    allowed_origins = ["http://localhost:5173"]
    allowed_methods = ["GET", "HEAD", "PUT"]
    allowed_headers = [
      "content-type",
      "x-amz-checksum-sha256",
      "x-amz-server-side-encryption",
      "if-none-match"
    ]
    expose_headers  = ["ETag", "x-amz-version-id"]
    max_age_seconds = 300
  }
}
