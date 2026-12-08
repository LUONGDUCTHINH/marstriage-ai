# Standalone route candidate. Supply existing staging API/integration/JWT authorizer IDs.
variable "review_http_api_id" { type = string }
variable "review_http_integration_id" { type = string }
variable "review_jwt_authorizer_id" { type = string }
resource "aws_apigatewayv2_route" "review_routes" {
  for_each = toset(["GET /web/jobs/{job_id}/review", "POST /web/jobs/{job_id}/review", "GET /web/jobs/{job_id}/review/history", "GET /web/jobs/{job_id}/review/correction", "GET /web/reviews"])
  api_id = var.review_http_api_id
  route_key = each.value
  target = "integrations/${var.review_http_integration_id}"
  authorization_type = "JWT"
  authorizer_id = var.review_jwt_authorizer_id
  authorization_scopes = ["marstriage-api/jobs.access"]
}
