"""Restrict E1 Lambda to authenticated HTTP API v2 web routes."""

import json

from web_identity import WEB_ROUTES, get_web_owner


class GateError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def response(status, message):
    return {
        "statusCode": status,
        "headers": {
            "content-type": "application/json",
            "cache-control": "no-store",
        },
        "body": json.dumps({"message": message}),
    }


def create_guarded_handler(downstream, review_routes):
    allowed_routes = frozenset(WEB_ROUTES) | frozenset(review_routes)

    def handler(event, context=None):
        if not isinstance(event, dict):
            return response(400, "Invalid request event")

        if event.get("version") != "2.0":
            return response(400, "Unsupported event version")

        route = event.get("routeKey")

        if not isinstance(route, str):
            return response(400, "Missing route")

        if route not in allowed_routes:
            return response(404, "Route not found")

        request = event.get("requestContext")

        if not isinstance(request, dict):
            return response(403, "Authentication required")

        http = request.get("http")

        if not isinstance(http, dict):
            return response(400, "Invalid HTTP context")

        expected_method = route.split(" ", 1)[0]

        if http.get("method") != expected_method:
            return response(400, "HTTP method mismatch")

        if request.get("routeKey") != route:
            return response(400, "Route context mismatch")

        authorizer = request.get("authorizer")

        if not isinstance(authorizer, dict):
            return response(403, "Authentication required")

        jwt = authorizer.get("jwt")

        if not isinstance(jwt, dict):
            return response(403, "JWT context required")

        if not isinstance(jwt.get("claims"), dict):
            return response(403, "Invalid identity claims")

        try:
            get_web_owner(event, GateError)
        except GateError as exc:
            return response(exc.status, str(exc))

        return downstream(event, context)

    return handler
