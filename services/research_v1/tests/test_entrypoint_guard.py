"""Offline tests for the E1 Lambda route security boundary."""

import copy
from unittest.mock import patch

import web_identity
from entrypoint_guard import create_guarded_handler
from review_http import ROUTES

ISSUER = "https://identity.example.invalid/e1"
CLIENT = "synthetic-e1-client"

EXPECTED_ROUTES = {
    "POST /web/jobs",
    "GET /web/jobs/{job_id}",
    "POST /web/jobs/{job_id}/complete-upload",
    "GET /web/jobs/{job_id}/results",
    "GET /web/jobs/{job_id}/review",
    "POST /web/jobs/{job_id}/review",
    "GET /web/jobs/{job_id}/review/history",
    "GET /web/jobs/{job_id}/review/correction",
    "GET /web/reviews",
}


def make_event(route="POST /web/jobs"):
    return {
        "version": "2.0",
        "routeKey": route,
        "requestContext": {
            "routeKey": route,
            "http": {
                "method": route.split(" ", 1)[0],
            },
            "authorizer": {
                "jwt": {
                    "claims": {
                        "iss": ISSUER,
                        "client_id": CLIENT,
                        "token_use": "access",
                        "sub": "synthetic-user",
                        "scope": "marstriage-api/jobs.access",
                    },
                },
            },
        },
    }


def run_tests():
    calls = []
    results = {}

    def downstream(event, context):
        calls.append(event["routeKey"])
        return {"statusCode": 200}

    handler = create_guarded_handler(
        downstream,
        ROUTES,
    )

    def check(name, event, expected):
        before = len(calls)

        result = handler(event, None)

        delegated = len(calls) - before

        passed = result["statusCode"] == expected and delegated == (
            1 if expected == 200 else 0
        )

        results[name] = passed

        print(f"{'PASS' if passed else 'FAIL'}: {name} -> {result['statusCode']}")

    with (
        patch.object(web_identity, "EXPECTED_ISSUER", ISSUER),
        patch.object(web_identity, "EXPECTED_CLIENT_ID", CLIENT),
    ):
        assert set(web_identity.WEB_ROUTES) | set(ROUTES) == EXPECTED_ROUTES

        for route in sorted(EXPECTED_ROUTES):
            check(route, make_event(route), 200)

        check(
            "unknown_route",
            make_event("GET /unknown"),
            404,
        )

        check(
            "legacy_iam_route_blocked",
            make_event("POST /jobs"),
            404,
        )

        event = make_event()
        event.pop("routeKey")
        check("missing_route", event, 400)

        event = make_event()
        event["version"] = "1.0"
        check("unsupported_event_version", event, 400)

        check("invalid_event", [], 400)

        event = make_event()
        event["requestContext"]["http"]["method"] = "DELETE"
        check("method_mismatch", event, 400)

        event = make_event()
        event["requestContext"]["routeKey"] = "GET /unknown"
        check("route_context_mismatch", event, 400)

        event = make_event()
        event["requestContext"].pop("authorizer")
        check("missing_authorizer", event, 403)

        event = make_event()
        event["requestContext"]["authorizer"] = []
        check("malformed_authorizer", event, 403)

        for field, value in [
            ("iss", "https://other.example.invalid"),
            ("client_id", "other-client"),
            ("token_use", "id"),
            ("scope", ""),
        ]:
            event = copy.deepcopy(make_event())

            event["requestContext"]["authorizer"]["jwt"]["claims"][field] = value

            check(f"invalid_{field}", event, 403)

        with patch.object(
            web_identity,
            "EXPECTED_ISSUER",
            "",
        ):
            check(
                "unconfigured_identity_provider",
                make_event(),
                503,
            )

    return results


def test_entrypoint_security():
    results = run_tests()

    assert len(results) == 23
    assert all(results.values()), results


if __name__ == "__main__":
    results = run_tests()

    passed = sum(results.values())

    print(f"\nTOTAL: {passed}/{len(results)}")

    assert passed == len(results) == 23

    print("E1 ENTRYPOINT SECURITY: PASS")
