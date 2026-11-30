EXPECTED_ISSUER = 'https://cognito-idp.ap-southeast-2.amazonaws.com/ap-southeast-2_CdWd2raN1'
EXPECTED_CLIENT_ID = '17r2keug8olnq2mf25qs5ktvcm'
REQUIRED_SCOPE = "marstriage-api/jobs.access"

WEB_ROUTES = {
    "POST /web/jobs": "POST /jobs",
    "GET /web/jobs/{job_id}": "GET /jobs/{job_id}",
    "POST /web/jobs/{job_id}/complete-upload":
        "POST /jobs/{job_id}/complete-upload",
    "GET /web/jobs/{job_id}/results":
        "GET /jobs/{job_id}/results",
}


def get_web_owner(event, error):
    # API Gateway validates the JWT signature and time claims.
    # Read only the authorizer context supplied by API Gateway.
    authorizer = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
    )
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
