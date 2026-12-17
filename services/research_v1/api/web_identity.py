import os

EXPECTED_ISSUER = os.environ.get("COGNITO_ISSUER", "")
EXPECTED_CLIENT_ID = os.environ.get("COGNITO_CLIENT_ID", "")
REQUIRED_SCOPE = "marstriage-api/jobs.access"

WEB_ROUTES = {
    "POST /web/jobs": "POST /jobs",
    "GET /web/jobs/{job_id}": "GET /jobs/{job_id}",
    "POST /web/jobs/{job_id}/complete-upload": "POST /jobs/{job_id}/complete-upload",
    "GET /web/jobs/{job_id}/results": "GET /jobs/{job_id}/results",
}


def get_web_owner(event, error):
    if not EXPECTED_ISSUER or not EXPECTED_CLIENT_ID:
        raise error(503, "Identity provider is not configured")

    # API Gateway validates the JWT signature and time claims.
    # Read only the authorizer context supplied by API Gateway.
    authorizer = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {})
    claims = authorizer.get("claims", {})

    if not isinstance(claims, dict):
        raise error(403, "Authenticated access token required")

    if (
        claims.get("iss") != EXPECTED_ISSUER
        or claims.get("client_id") != EXPECTED_CLIENT_ID
        or claims.get("token_use") != "access"
    ):
        raise error(403, "Invalid access token identity")

    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject or len(subject) > 128:
        raise error(403, "Missing user identity")

    scope = claims.get("scope", "")
    if not isinstance(scope, str) or REQUIRED_SCOPE not in scope.split():
        raise error(403, "Required scope missing")

    return f"cognito:{EXPECTED_ISSUER}:{subject}"
