"""Offline candidate wrapper, restricted to a single authenticated owner and job."""

import hashlib
import json
import os
import re

from entrypoint_guard import GateError, response
from web_identity import WEB_ROUTES, get_web_owner


def handler(event, context):
    if os.getenv("SINGLE_API_ENABLED") != "true":
        return response(503, "HOLD")
    try:
        route = event["routeKey"]
        if route not in WEB_ROUTES:
            return response(403, "Job access only")
        owner = get_web_owner(event, GateError)
        job = os.environ["APPROVED_JOB"]
        if (
            not re.fullmatch("[0-9a-f]{32}", job)
            or hashlib.sha256(owner.encode()).hexdigest() != os.environ["OWNER_DIGEST"]
        ):
            return response(403, "Access denied")
        if route == "POST /web/jobs":
            if event.get("isBase64Encoded"):
                return response(400, "Expected JSON")
            requested = json.loads(event["body"])["request_id"]
        else:
            requested = event["pathParameters"]["job_id"]
        if requested != job:
            return response(403, "Job not admitted")
    except (GateError, KeyError, TypeError, ValueError, AttributeError):
        return response(403, "Access denied")
    from review_lambda import handler as guarded

    return guarded(event, context)
