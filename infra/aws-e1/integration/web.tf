locals {
  routes = toset([
    "POST /web/jobs",
    "GET /web/jobs/{job_id}",
    "POST /web/jobs/{job_id}/complete-upload",
    "GET /web/jobs/{job_id}/results",
    "GET /web/jobs/{job_id}/review",
    "POST /web/jobs/{job_id}/review",
    "GET /web/jobs/{job_id}/review/history",
    "GET /web/jobs/{job_id}/review/correction",
    "GET /web/reviews",
  ])
}

resource "aws_apigatewayv2_api" "web" {
  for_each                     = local.instances
  name                         = "${local.prefix}-web"
  protocol_type                = "HTTP"
  disable_execute_api_endpoint = var.gateway_phase != "open"
  cors_configuration {
    allow_origins = [local.origin, "https://d26odsqopteic0.cloudfront.net"]
    allow_methods = ["GET", "POST", "OPTIONS"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 300
  }
}

resource "aws_apigatewayv2_authorizer" "web" {
  for_each         = local.instances
  api_id           = aws_apigatewayv2_api.web[each.key].id
  name             = "${local.prefix}-cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    issuer   = local.wiring[each.key].issuer
    audience = [each.value.client_id]
  }
}

resource "aws_apigatewayv2_integration" "web" {
  for_each               = local.instances
  api_id                 = aws_apigatewayv2_api.web[each.key].id
  integration_type       = "AWS_PROXY"
  integration_method     = "POST"
  payload_format_version = "2.0"
  integration_uri        = "arn:aws:apigateway:${local.region}:lambda:path/2015-03-31/functions/arn:aws:lambda:${local.region}:${each.value.account_id}:function:${local.prefix}-review-api/invocations"
}

resource "aws_apigatewayv2_route" "web" {
  for_each             = var.integration == null ? toset([]) : local.routes
  api_id               = aws_apigatewayv2_api.web["e1"].id
  route_key            = each.key
  target               = "integrations/${aws_apigatewayv2_integration.web["e1"].id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.web["e1"].id
  authorization_scopes = [local.scope]
}

resource "aws_s3_bucket_cors_configuration" "artifacts" {
  for_each = local.instances
  bucket   = "${local.prefix}-artifacts-${each.value.account_id}"
  cors_rule {
    allowed_origins = [local.origin, "https://d26odsqopteic0.cloudfront.net"]
    allowed_methods = ["PUT", "GET", "HEAD"]
    allowed_headers = ["content-type", "if-none-match", "x-amz-server-side-encryption", "x-amz-checksum-sha256"]
    expose_headers  = ["ETag", "x-amz-version-id", "x-amz-checksum-sha256"]
    max_age_seconds = 300
  }
}

variable "gateway_phase" {
  type     = string
  default  = "hold"
  nullable = false
  validation {
    condition     = contains(["hold", "staged", "open"], var.gateway_phase)
    error_message = "Invalid gateway phase."
  }
}

resource "aws_apigatewayv2_deployment" "web" {
  for_each = var.gateway_phase == "hold" ? {} : local.instances
  api_id   = aws_apigatewayv2_api.web[each.key].id
  triggers = {
    snapshot = sha256(jsonencode([
      filesha256("${path.module}/web.tf"),
      aws_apigatewayv2_api.web[each.key].disable_execute_api_endpoint,
      aws_apigatewayv2_api.web[each.key].cors_configuration,
      aws_apigatewayv2_authorizer.web[each.key].jwt_configuration,
      aws_apigatewayv2_integration.web[each.key].integration_uri,
      { for key, route in aws_apigatewayv2_route.web : key => [route.id, route.target, route.authorizer_id, route.authorization_scopes] }
    ]))
  }
  lifecycle {
    create_before_destroy = true
  }
}

output "gateway_deployment_id" {
  value = try(aws_apigatewayv2_deployment.web["e1"].id, null)
}
