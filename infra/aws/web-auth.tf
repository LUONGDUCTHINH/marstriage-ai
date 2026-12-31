resource "aws_cognito_user_pool" "web" {
  name                = "marstriage-ai-dev-users"
  user_pool_tier      = "LITE"
  deletion_protection = "ACTIVE"

  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  username_configuration {
    case_sensitive = false
  }

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 7
  }

  mfa_configuration = "OPTIONAL"

  software_token_mfa_configuration {
    enabled = true
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"]
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_cognito_resource_server" "jobs" {
  user_pool_id = aws_cognito_user_pool.web.id
  identifier   = "marstriage-api"
  name         = "MarsTriage Jobs API"

  scope {
    scope_name        = "jobs.access"
    scope_description = "Access jobs owned by the signed-in user"
  }
}

resource "aws_cognito_user_pool_client" "web" {
  name         = "marstriage-ai-dev-web"
  user_pool_id = aws_cognito_user_pool.web.id

  generate_secret = false

  supported_identity_providers         = ["COGNITO"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes = [
    "openid",
    "email",
    "${aws_cognito_resource_server.jobs.identifier}/jobs.access"
  ]

  callback_urls        = ["http://localhost:5173/auth/callback", "https://d26odsqopteic0.cloudfront.net/auth/callback"]
  default_redirect_uri = "http://localhost:5173/auth/callback"
  logout_urls          = ["http://localhost:5173/", "https://d26odsqopteic0.cloudfront.net/"]

  explicit_auth_flows           = ["ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  access_token_validity  = 15
  id_token_validity      = 15
  refresh_token_validity = 1

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }

  read_attributes  = ["email", "email_verified"]
  write_attributes = ["email"]
}

resource "aws_cognito_user_pool_domain" "web" {
  domain                = "marstriage-dev-${var.expected_account_id}"
  user_pool_id          = aws_cognito_user_pool.web.id
  managed_login_version = 1
}

output "web_auth_config" {
  value = {
    region       = "ap-southeast-2"
    user_pool_id = aws_cognito_user_pool.web.id
    client_id    = aws_cognito_user_pool_client.web.id

    issuer = "https://cognito-idp.ap-southeast-2.amazonaws.com/${aws_cognito_user_pool.web.id}"

    domain_prefix = aws_cognito_user_pool_domain.web.domain
    domain_url    = "https://${aws_cognito_user_pool_domain.web.domain}.auth.ap-southeast-2.amazoncognito.com"

    redirect_uri = "http://localhost:5173/auth/callback"
    logout_uri   = "http://localhost:5173/"

    scopes = [
      "openid",
      "email",
      "${aws_cognito_resource_server.jobs.identifier}/jobs.access"
    ]
  }
}
