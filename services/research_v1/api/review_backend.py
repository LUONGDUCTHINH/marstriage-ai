"""Owner-scoped review service; principal must come from verified API auth."""

import hashlib
import io
import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from manifest_ref import read_pinned_manifest
from PIL import Image

MODEL_VERSION = "segformer-b0-e1-20261201"
MODEL_SHA = "fd8c0649b5ac221218245e2920170ce397a12ee365a44e5ff90285ddd1fe2e15"
POLICY_SHA = "a9a8af3d4367d3e46322ac82433cf11b326334fa919b8d24b806e3181dd445c9"
THRESHOLD = 0.5229944672944172
TEMPERATURE = 2.134896971053441
HEX = re.compile(r"[0-9a-f]{32}")
SHA = re.compile(r"[0-9a-f]{64}")
MAX_MASK = 1024 * 1024


class ReviewError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def require(ok, status, message):
    if not ok:
        raise ReviewError(status, message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def now():
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class Principal:
    owner: str
    reviewer: str
    can_review: bool


def authorize(principal, job_id):
    require(
        isinstance(principal, Principal)
        and principal.can_review is True
        and isinstance(principal.owner, str)
        and bool(principal.owner)
        and isinstance(principal.reviewer, str)
        and bool(principal.reviewer),
        403,
        "Reviewer role required",
    )
    require(isinstance(job_id, str) and HEX.fullmatch(job_id), 400, "Invalid job ID")


def read_bounded(s3, bucket, key, version=None, limit=65536):
    params = {"Bucket": bucket, "Key": key}
    if version is not None:
        params["VersionId"] = version
    obj = s3.get_object(**params)
    body = obj["Body"]
    try:
        data = body.read(limit + 1)
    finally:
        body.close()
    require(0 < len(data) <= limit, 409, "Invalid source object size")
    if version is not None:
        require(obj.get("VersionId") == version, 409, "Source object version mismatch")
    return data


def parse_json(raw):
    try:
        obj = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise ReviewError(409, "Invalid source JSON") from exc
    require(isinstance(obj, dict), 409, "Invalid source JSON")
    return obj


def source_snapshot(principal, job_id, load_job, s3, bucket):
    authorize(principal, job_id)
    # load_job must enforce the existing owner authorization before S3 access.
    job = load_job(job_id, principal.owner)
    require(
        job.get("owner") == principal.owner and job.get("job_id") == job_id,
        404,
        "Job not found",
    )
    require(
        job.get("status") == "SUCCEEDED" and job.get("model_version") == MODEL_VERSION,
        409,
        "Completed E1 job required",
    )
    key = job.get("result_key", "")
    require(
        job.get("result_bucket") == bucket
        and isinstance(key, str)
        and re.fullmatch(rf"predictions/{job_id}-[0-9a-f]{{32}}/completed\.json", key),
        409,
        "Invalid result location",
    )
    raw = read_pinned_manifest(s3, bucket, key, job, ReviewError)
    marker = parse_json(raw)
    execution = key.split("/")[1]
    require(
        marker.get("status") == "SUCCEEDED"
        and marker.get("job_id") == execution
        and marker.get("model_version") == MODEL_VERSION
        and marker.get("input_key") == job.get("input_key")
        and marker.get("input_version_id") == job.get("input_version_id")
        and marker.get("input_sha256") == job.get("sha256"),
        409,
        "Source manifest does not match job",
    )
    records = marker.get("outputs")
    require(
        isinstance(records, dict)
        and set(records)
        == {
            "input_resized.png",
            "mask_ids.png",
            "mask_color.png",
            "overlay.png",
            "entropy.npy",
            "entropy_preview.png",
            "result.json",
            "confidence.npy",
            "confidence_preview.png",
            "calibrated_entropy.npy",
            "calibrated_entropy_preview.png",
            "terrain_concern.npy",
            "terrain_concern_preview.png",
        },
        409,
        "Unexpected output inventory",
    )
    refs = {}
    for name in ("result.json", "mask_ids.png"):
        rec = records.get(name)
        require(
            isinstance(rec, dict)
            and rec.get("key") == f"predictions/{execution}/{name}"
            and isinstance(rec.get("version_id"), str)
            and rec["version_id"] not in ("", "null")
            and isinstance(rec.get("sha256"), str)
            and SHA.fullmatch(rec["sha256"])
            and type(rec.get("size_bytes")) is int
            and 0 < rec["size_bytes"] <= MAX_MASK,
            409,
            "Invalid source output reference",
        )
        data = read_bounded(s3, bucket, rec["key"], rec["version_id"], MAX_MASK)
        require(
            len(data) == rec["size_bytes"] and digest(data) == rec["sha256"],
            409,
            "Source output checksum mismatch",
        )
        refs[name] = {k: rec[k] for k in ("key", "version_id", "sha256", "size_bytes")}
        if name == "result.json":
            result = parse_json(data)
        else:
            validate_mask(data, status=409)
    score = result.get("uncertainty_top10_mean_entropy")
    require(
        type(score) in (float, int)
        and math.isfinite(score)
        and 0 <= score <= 1
        and result.get("model_version") == MODEL_VERSION
        and result.get("model_sha256") == MODEL_SHA
        and result.get("image_sha256") == job.get("sha256")
        and result.get("output_size_hw") == [256, 256]
        and result.get("output_schema_version") == "marstriage-research-v1"
        and result.get("temperature") == TEMPERATURE
        and result.get("review_threshold") == THRESHOLD
        and type(result.get("review_required")) is bool
        and result["review_required"] == (score >= THRESHOLD),
        409,
        "Unexpected frozen inference metadata",
    )
    return {
        "model_version": MODEL_VERSION,
        "model_sha256": MODEL_SHA,
        "policy_sha256": POLICY_SHA,
        "marker_key": key,
        "marker_version_id": job["result_version_id"],
        "marker_sha256": digest(raw),
        "input_sha256": job["sha256"],
        "outputs": refs,
        "review_score": float(score),
        "review_required": result["review_required"],
    }


def validate_mask(data, status=400):
    require(
        isinstance(data, bytes) and 0 < len(data) <= MAX_MASK,
        status,
        "Invalid mask size",
    )
    require(
        data.startswith(b"\x89PNG\r\n\x1a\n"),
        status,
        "Invalid PNG signature",
    )

    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
            require(
                im.format == "PNG"
                and im.mode == "L"
                and im.size == (256, 256)
                and getattr(im, "n_frames", 1) == 1,
                status,
                "Mask must be single grayscale 256x256 PNG",
            )
            im.load()
            require(
                set(im.tobytes()) <= {0, 1, 2, 3}, status, "Mask labels must be 0–3"
            )
    except ReviewError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ReviewError(status, "Invalid PNG mask") from exc


class S3Masks:
    def __init__(self, s3, bucket):
        self.s3, self.bucket = s3, bucket

    def put(self, job_id, request_id, data):
        from botocore.exceptions import ClientError

        sha = digest(data)
        key = f"reviews/{job_id}/{request_id}/{sha}.png"
        try:
            response = self.s3.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType="image/png",
                ServerSideEncryption="AES256",
                IfNoneMatch="*",
            )
            version = response.get("VersionId")
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in ("PreconditionFailed", "412"):
                raise
            version = self.s3.head_object(Bucket=self.bucket, Key=key).get("VersionId")
        require(
            isinstance(version, str) and version not in ("", "null"),
            409,
            "Versioned correction bucket required",
        )
        saved = read_bounded(self.s3, self.bucket, key, version, MAX_MASK)
        require(
            digest(saved) == sha and len(saved) == len(data),
            409,
            "Correction checksum mismatch",
        )
        return {
            "key": key,
            "version_id": version,
            "sha256": sha,
            "size_bytes": len(data),
        }


class ReviewService:
    def __init__(self, repo, masks, load_job, s3, bucket):
        self.repo, self.masks, self.load_job, self.s3, self.bucket = (
            repo,
            masks,
            load_job,
            s3,
            bucket,
        )

    def get_or_register(self, principal, job_id):
        snapshot = source_snapshot(
            principal, job_id, self.load_job, self.s3, self.bucket
        )
        state = {
            "job_id": job_id,
            "owner": principal.owner,
            "revision": 0,
            "status": "PENDING" if snapshot["review_required"] else "NOT_FLAGGED",
            "source": snapshot,
            "created_at": now(),
        }
        state = self.repo.initialize(state)
        require(state["owner"] == principal.owner, 404, "Job not found")
        require(
            state["source"] == snapshot,
            409,
            "Source prediction changed; separate review required",
        )
        return state

    def history(self, principal, job_id):
        self.get_or_register(principal, job_id)
        return self.repo.history(job_id)

    def submit(
        self,
        principal,
        job_id,
        request_id,
        expected_revision,
        decision,
        comment="",
        mask=None,
    ):
        authorize(principal, job_id)
        require(
            isinstance(request_id, str) and HEX.fullmatch(request_id),
            400,
            "Invalid request ID",
        )
        require(
            type(expected_revision) is int and expected_revision >= 0,
            400,
            "Invalid revision",
        )
        require(decision in ("APPROVE", "REJECT", "CORRECT"), 400, "Invalid decision")
        require(
            isinstance(comment, str) and len(comment) <= 2000, 400, "Invalid comment"
        )
        require(decision == "APPROVE" or bool(comment.strip()), 400, "Reason required")
        if decision == "CORRECT":
            validate_mask(mask)
        else:
            require(mask is None, 400, "Mask only allowed for CORRECT")
        state = self.get_or_register(principal, job_id)
        request_hash = digest(
            canonical(
                {
                    "reviewer": principal.reviewer,
                    "revision": expected_revision,
                    "decision": decision,
                    "comment": comment,
                    "mask_sha": digest(mask) if mask else None,
                }
            )
        )
        existing = self.repo.get_event(job_id, request_id)
        if existing:
            require(
                existing["request_sha256"] == request_hash,
                409,
                "Request ID already used",
            )
            return existing
        require(
            state["revision"] == expected_revision
            and state["status"] in ("PENDING", "NOT_FLAGGED"),
            409,
            "Review already finalized or stale revision",
        )
        correction = self.masks.put(job_id, request_id, mask) if mask else None
        event = {
            "job_id": job_id,
            "request_id": request_id,
            "owner": principal.owner,
            "reviewer": principal.reviewer,
            "decision": decision,
            "comment": comment,
            "revision": expected_revision + 1,
            "request_sha256": request_hash,
            "source": state["source"],
            "correction": correction,
            "created_at": now(),
        }
        next_state = {
            **state,
            "revision": event["revision"],
            "status": {
                "APPROVE": "APPROVED",
                "REJECT": "REJECTED",
                "CORRECT": "CORRECTED",
            }[decision],
            "last_request_id": request_id,
            "updated_at": event["created_at"],
        }
        if self.repo.commit(state, next_state, event):
            return event
        existing = self.repo.get_event(job_id, request_id)
        require(
            existing and existing["request_sha256"] == request_hash,
            409,
            "Concurrent review conflict",
        )
        return existing
