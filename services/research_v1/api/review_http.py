"""API Gateway HTTP API v2 adapter. Deploy only behind a verified JWT authorizer."""

import base64
import binascii
import json
import logging
import re

from review_backend import (
    HEX,
    MAX_MASK,
    SHA,
    Principal,
    ReviewError,
    digest,
    read_bounded,
)

ROUTES = {
    "GET /web/jobs/{job_id}/review",
    "POST /web/jobs/{job_id}/review",
    "GET /web/jobs/{job_id}/review/history",
    "GET /web/jobs/{job_id}/review/correction",
    "GET /web/reviews",
}
MAX_BODY = 1_500_000


def response(status, data):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(data, allow_nan=False),
    }


def reject(status, message):
    raise ReviewError(status, message)


def parse_body(event):
    raw = event.get("body")
    if not isinstance(raw, str) or len(raw) > MAX_BODY:
        reject(413 if isinstance(raw, str) else 400, "Invalid request body size")
    try:
        data = (
            base64.b64decode(raw, validate=True)
            if event.get("isBase64Encoded")
            else raw.encode()
        )
        if len(data) > MAX_BODY:
            reject(413, "Request too large")

        def unique(pairs):
            obj = {}
            for k, v in pairs:
                if k in obj:
                    raise ValueError("duplicate key")
                obj[k] = v
            return obj

        obj = json.loads(data, object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ReviewError(400, "Invalid JSON body") from exc
    if (
        not isinstance(obj, dict)
        or not {"request_id", "expected_revision", "decision"} <= obj.keys()
        or set(obj)
        - {"request_id", "expected_revision", "decision", "comment", "mask_base64"}
    ):
        reject(400, "Unexpected or missing fields")
    mask = None
    if "mask_base64" in obj:
        value = obj["mask_base64"]
        if not isinstance(value, str) or len(value) > 4 * ((MAX_MASK + 2) // 3):
            reject(400, "Invalid mask encoding")
        try:
            mask = base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ReviewError(400, "Invalid mask encoding") from exc
        if len(mask) > MAX_MASK:
            reject(400, "Mask too large")
    return obj, mask


def public_state(state):
    return {
        **{k: state[k] for k in ("job_id", "revision", "status", "created_at")},
        "model_version": state["source"]["model_version"],
        "review_required": state["source"]["review_required"],
        "review_score": state["source"]["review_score"],
        "updated_at": state.get("updated_at"),
    }


def public_event(event):
    return {
        **{
            k: event[k]
            for k in (
                "job_id",
                "request_id",
                "revision",
                "decision",
                "comment",
                "created_at",
            )
        },
        "correction_available": event.get("correction") is not None,
    }


def create_handler(service, owner_resolver, entitled, list_states, legacy_handler):
    def handler(event, context=None):
        route = event.get("routeKey")
        if route not in ROUTES:
            return legacy_handler(event, context)
        try:
            # owner_resolver must consume trusted Gateway authorizer context only.
            owner = owner_resolver(event, ReviewError)
            if not entitled(owner):
                reject(403, "Reviewer role required")
            p = Principal(owner, owner, True)
            if route == "GET /web/reviews":
                q = event.get("queryStringParameters") or {}
                if set(q) - {"limit", "cursor"}:
                    reject(400, "Unexpected query parameter")
                limit = q.get("limit", "20")
                cursor = q.get("cursor")
                if (
                    not isinstance(limit, str)
                    or not re.fullmatch(r"[0-9]{1,2}", limit)
                    or not 1 <= int(limit) <= 50
                ):
                    reject(400, "Invalid limit")
                if cursor is not None and (
                    not isinstance(cursor, str) or not HEX.fullmatch(cursor)
                ):
                    reject(400, "Invalid cursor")
                states, next_cursor = list_states(owner, int(limit), cursor)
                rows = []
                for state in states:
                    if state.get("owner") != owner:
                        reject(409, "Invalid queue record")
                    # Confirm current ownership and source before exposing registered state.
                    current = service.get_or_register(p, state["job_id"])
                    rows.append(public_state(current))
                return response(
                    200,
                    {
                        "items": rows,
                        "next_cursor": next_cursor,
                        "scope": "owner_registered_only",
                    },
                )
            job = (event.get("pathParameters") or {}).get("job_id", "")
            if route == "GET /web/jobs/{job_id}/review":
                return response(200, public_state(service.get_or_register(p, job)))
            if route == "GET /web/jobs/{job_id}/review/history":
                return response(
                    200, {"items": [public_event(e) for e in service.history(p, job)]}
                )
            if route == "POST /web/jobs/{job_id}/review":
                obj, mask = parse_body(event)
                e = service.submit(
                    p,
                    job,
                    obj["request_id"],
                    obj["expected_revision"],
                    obj["decision"],
                    obj.get("comment", ""),
                    mask,
                )
                return response(200, public_event(e))
            state = service.get_or_register(p, job)
            if state["status"] != "CORRECTED":
                reject(404, "Correction not found")
            e = service.repo.get_event(job, state["last_request_id"])
            rec = e.get("correction") if e else None
            if not isinstance(rec, dict):
                reject(409, "Missing correction reference")
            sha, version = rec.get("sha256"), rec.get("version_id")
            if (
                not isinstance(sha, str)
                or not SHA.fullmatch(sha)
                or not isinstance(version, str)
                or version in ("", "null")
                or rec.get("key")
                != f"reviews/{job}/{state['last_request_id']}/{sha}.png"
            ):
                reject(409, "Invalid correction reference")
            data = read_bounded(
                service.s3, service.bucket, rec["key"], version, MAX_MASK
            )
            if digest(data) != sha or len(data) != rec.get("size_bytes"):
                reject(409, "Correction integrity mismatch")
            url = service.s3.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": service.bucket,
                    "Key": rec["key"],
                    "VersionId": version,
                    "ResponseContentType": "image/png",
                    "ResponseCacheControl": "no-store",
                    "ResponseContentDisposition": 'attachment; filename="corrected_mask.png"',
                },
                ExpiresIn=300,
                HttpMethod="GET",
            )
            return response(
                200,
                {
                    "url": url,
                    "sha256": sha,
                    "size_bytes": len(data),
                    "url_ttl_seconds": 300,
                },
            )
        except ReviewError as exc:
            return response(exc.status, {"message": str(exc)})
        except Exception as exc:
            # Existing owner-scoped loader raises ApiError; only known HTTP status is exposed.
            status = getattr(exc, "status", None)
            if status in (400, 403, 404, 409):
                return response(status, {"message": "Request rejected"})
            logging.getLogger(__name__).exception("Review request failed")
            return response(500, {"message": "Internal server error"})

    return handler
