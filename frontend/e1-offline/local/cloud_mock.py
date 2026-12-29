"""Loopback E1 simulator. Session-scoped RAM only, no cloud SDK or network."""

import base64
import io
import json
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

import job_results
import review_http
from review_backend import (
    MODEL_VERSION,
    ReviewError,
    ReviewService,
    S3Masks,
    digest,
    now,
    require,
)

BUCKET = "memory"
TTL = 1800
GUARD = threading.Lock()
SESSIONS = {}
JOB = r"[0-9a-f]{32}"


class Memory:
    """Versioned objects and a one-decision review store, serialized by GUARD."""

    def __init__(self):
        self.objects = {}
        self.links = {}
        self.states = {}
        self.events = {}

    def put_object(self, Bucket, Key, Body, **kwargs):
        assert Bucket == BUCKET
        version = "mock-" + digest(Body)
        self.objects[Key, version] = Body
        return {"VersionId": version}

    def get_object(self, Bucket, Key, VersionId):
        data = self.objects[Key, VersionId]
        return dict(Body=io.BytesIO(data), VersionId=VersionId, ContentLength=len(data))

    def generate_presigned_url(self, operation, Params, ExpiresIn, **kw):
        key = (Params["Key"], Params["VersionId"])
        handle = secrets.token_hex(24)
        self.links[handle] = (
            time.monotonic() + ExpiresIn,
            key,
            Params["ResponseContentType"],
        )
        return "/mock/objects/" + handle

    def initialize(self, state):
        return self.states.setdefault(state["job_id"], state)

    def history(self, job):
        return [self.events[job]] if job in self.events else []

    def get_event(self, job, request):
        event = self.events.get(job)
        return event if event and event["request_id"] == request else None

    def commit(self, old, new, event):
        job = old["job_id"]
        if self.states[job] != old or job in self.events:
            return False
        self.events[job] = event
        self.states[job] = new
        return True


class Session:
    def __init__(self):
        self.expires = time.monotonic() + TTL
        self.owner = "mock-" + secrets.token_hex(12)
        self.jobs = {}
        self.pending = {}
        self.store = Memory()
        self.service = ReviewService(
            self.store, S3Masks(self.store, BUCKET), self.load, self.store, BUCKET
        )
        self.reviews = review_http.create_handler(
            self.service,
            lambda event, error: self.owner,
            lambda owner: owner == self.owner,
            self.list_states,
            None,
        )

    def list_states(self, owner, limit, cursor):
        ids = list(reversed(self.store.states))
        require(cursor is None or cursor in ids, 400, "Invalid cursor")
        start = ids.index(cursor) + 1 if cursor else 0
        page = ids[start : start + limit]
        return [self.store.states[j] for j in page], page[-1] if start + limit < len(
            ids
        ) else None

    def load(self, job, owner):
        require(owner == self.owner and job in self.jobs, 404, "Unknown job")
        return dict(self.jobs[job], owner=self.owner)

    def create(self, body):
        data = json.loads(body)
        require(
            type(data) is dict
            and set(data) == {"request_id", "content_type", "size_bytes", "sha256"},
            400,
            "Invalid fields",
        )
        job = data.pop("request_id")
        require(
            isinstance(job, str)
            and re.fullmatch(JOB, job)
            and data["content_type"] in ("image/png", "image/jpeg")
            and type(data["size_bytes"]) is int
            and 0 < data["size_bytes"] <= 10485760
            and isinstance(data["sha256"], str)
            and re.fullmatch("[0-9a-f]{64}", data["sha256"]),
            400,
            "Bad upload",
        )
        if job in self.jobs:
            item = self.jobs[job]
            require(all(item[k] == v for k, v in data.items()), 409, "Request conflict")
            if item["status"] != "UPLOAD_PENDING":
                return dict(job_id=job, status=item["status"])
        else:
            require(len(self.jobs) < 8, 429, "Session full")
            ext = "png" if data["content_type"] == "image/png" else "jpg"
            self.jobs[job] = dict(
                **data,
                job_id=job,
                status="UPLOAD_PENDING",
                created_at=now(),
                input_key=f"inputs/jobs/{job}/image.{ext}",
            )
        headers = {
            "Content-Type": data["content_type"],
            "Content-Length": str(data["size_bytes"]),
            "x-amz-checksum-sha256": base64.b64encode(
                bytes.fromhex(data["sha256"])
            ).decode(),
            "x-amz-server-side-encryption": "AES256",
            "If-None-Match": "*",
        }
        self.pending.setdefault(job, {})
        self.pending[job].update(headers=headers, expires=time.monotonic() + 600)
        return dict(
            job_id=job,
            status="UPLOAD_PENDING",
            upload=dict(
                url="/mock/upload/" + job,
                method="PUT",
                expires_in_seconds=600,
                headers=headers,
            ),
        )

    def process(self, job, raw, infer, lock):
        item = self.jobs[job]
        try:
            with GUARD:
                item["status"] = "RUNNING"
            pack = json.loads(infer(raw))
            with GUARD:
                execution = job + "-" + secrets.token_hex(16)
                prefix = "predictions/" + execution + "/"
                outputs = {}
                for name, encoded in pack["assets"].items():
                    data = base64.b64decode(encoded, validate=True)
                    key = prefix + name
                    version = self.store.put_object(BUCKET, key, data)["VersionId"]
                    outputs[name] = dict(
                        key=key,
                        version_id=version,
                        size_bytes=len(data),
                        sha256=digest(data),
                    )
                marker = json.dumps(
                    dict(
                        job_id=execution,
                        status="SUCCEEDED",
                        model_version=MODEL_VERSION,
                        input_key=item["input_key"],
                        input_version_id=item["input_version_id"],
                        input_sha256=item["sha256"],
                        outputs=outputs,
                    )
                ).encode()
                key = prefix + "completed.json"
                version = self.store.put_object(BUCKET, key, marker)["VersionId"]
                item.update(
                    status="SUCCEEDED",
                    model_version=MODEL_VERSION,
                    result_bucket=BUCKET,
                    result_key=key,
                    result_version_id=version,
                    result_sha256=digest(marker),
                )
        except Exception:
            with GUARD:
                item["status"] = "FAILED"
        finally:
            lock.release()

    def route(self, method, path, headers, body, infer, lock):
        url = urlsplit(path)
        route = url.path
        if method == "POST" and route == "/web/jobs":
            return self.create(body)
        if method == "PUT" and route.startswith("/upload/"):
            job = route.split("/")[-1]
            pending = self.pending.get(job)
            require(pending and time.monotonic() < pending["expires"], 403, "Expired")
            require("data" not in pending, 412, "Already uploaded")
            require(
                all(headers.get_all(k) == [v] for k, v in pending["headers"].items())
                and digest(body) == self.jobs[job]["sha256"],
                400,
                "Bad checksum or headers",
            )
            magic = (
                b"\x89PNG\r\n\x1a\n"
                if self.jobs[job]["content_type"] == "image/png"
                else b"\xff\xd8"
            )
            require(body.startswith(magic), 422, "Bad image")
            pending["data"] = body
            return {}
        if method == "GET" and route.startswith("/objects/"):
            link = self.store.links.get(route.split("/")[-1])
            require(link and time.monotonic() < link[0], 403, "Expired")
            return 200, self.store.objects[link[1]], link[2]
        if route == "/web/reviews" and method == "GET":
            job = None
            pattern = route
        else:
            match = re.fullmatch(f"/web/jobs/({JOB})(/.*)?", route)
            require(match, 404, "Unknown route")
            job = match[1]
            pattern = "/web/jobs/{job_id}" + (match[2] or "")
            require(job in self.jobs, 404, "Unknown job")
            item = self.jobs[job]
            if method == "POST" and match[2] == "/complete-upload":
                if item["status"] == "UPLOAD_PENDING":
                    require("data" in self.pending[job], 409, "Missing input")
                    require(lock.acquire(False), 429, "Busy")
                    raw = self.pending.pop(job)["data"]
                    item.update(
                        input_version_id="mock-" + item["sha256"], status="QUEUED"
                    )
                    try:
                        threading.Thread(
                            target=self.process,
                            args=(job, raw, infer, lock),
                            daemon=True,
                        ).start()
                    except Exception:
                        lock.release()
                        item["status"] = "FAILED"
                        raise
                    return dict(
                        job_id=job,
                        status="UPLOADED",
                        input_version_id=item["input_version_id"],
                    )
                return dict(job_id=job, status=item["status"])
            if method == "GET" and match[2] is None:
                return item.copy()
            if method == "GET" and match[2] == "/results":
                return job_results.get_results(
                    job,
                    self.owner,
                    self.load,
                    self.store,
                    BUCKET,
                    lambda status, data: data,
                    ReviewError,
                )
        key = method + " " + pattern
        require(key in review_http.ROUTES, 404, "Unknown route")
        result = self.reviews(
            dict(
                routeKey=key,
                pathParameters=dict(job_id=job),
                queryStringParameters={k: v[0] for k, v in parse_qs(url.query).items()},
                body=body.decode(),
            )
        )
        return result["statusCode"], result["body"].encode(), "application/json"


def dispatch(method, path, headers, body, infer, lock):
    with GUARD:
        current = time.monotonic()
        for k, s in list(SESSIONS.items()):
            if s.expires <= current:
                del SESSIONS[k]
        if (method, path) == ("POST", "/login"):
            require(len(SESSIONS) < 6, 429, "Session limit")
            token = secrets.token_hex(32)
            SESSIONS[token] = Session()
            return dict(
                access_token=token,
                token_type="Bearer",
                expires_in=TTL,
                scope="marstriage-api/jobs.access",
            )
        auth = headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ")
        require(
            auth.startswith("Bearer ") and token in SESSIONS, 401, "Session required"
        )
        if (method, path) == ("POST", "/logout"):
            del SESSIONS[token]
            return {}
        session = SESSIONS[token]
        session.store.links = {
            k: v for k, v in session.store.links.items() if v[0] > current
        }
        return session.route(method, path, headers, body, infer, lock)
