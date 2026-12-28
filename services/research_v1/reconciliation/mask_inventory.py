"""Classify a complete correction snapshot. No I/O or removal authority."""

import re
from dataclasses import dataclass

from review_backend import MAX_MASK, digest

KEY = re.compile(r"reviews/([0-9a-f]{32})/([0-9a-f]{32})/([0-9a-f]{64})\.png")


@dataclass(frozen=True)
class Version:
    bucket: str
    key: str
    version: str


@dataclass(frozen=True)
class Finding:
    ref: Version
    status: str
    attempts: tuple[str, ...]


def inventory(bucket, objects, events, attempts, *, complete=False):
    """Pure dry run. A partial or inconsistent reference set blocks quarantine."""
    protected = set()
    valid = complete is True and isinstance(bucket, str) and bool(bucket)
    for event in events:
        if not isinstance(event, dict):
            valid = False
            continue
        correction = event.get("correction")
        if (
            event.get("decision") in ("APPROVE", "REJECT")
            and "correction" in event
            and correction is None
        ):
            continue
        if (
            event.get("decision") != "CORRECT"
            or not isinstance(correction, dict)
            or correction.get("bucket", bucket) != bucket
        ):
            valid = False
            continue
        key, version = correction.get("key"), correction.get("version_id")
        match = KEY.fullmatch(key) if isinstance(key, str) else None
        if (
            not match
            or match.groups()
            != (event.get("job_id"), event.get("request_id"), correction.get("sha256"))
            or not isinstance(version, str)
            or not version.strip()
            or version == "null"
        ):
            valid = False
            continue
        ref = Version(bucket, key, version)
        protected.add(ref)
        if (
            ref not in objects
            or type(objects[ref]) is not bytes
            or len(objects[ref]) != correction.get("size_bytes")
            or digest(objects[ref]) != match[3]
        ):
            valid = False
    report = []
    for ref, body in objects.items():
        outcomes = tuple(attempts.get(ref, ()))
        match = KEY.fullmatch(ref.key) if isinstance(ref.key, str) else None
        if ref in protected:
            status = "REFERENCED"
        elif not valid:
            status = "HOLD_INCOMPLETE"
        elif (
            ref.bucket != bucket
            or not match
            or not isinstance(ref.version, str)
            or not ref.version.strip()
            or ref.version == "null"
            or type(body) is not bytes
            or not 0 < len(body) <= MAX_MASK
            or digest(body) != match[3]
        ):
            status = "HOLD_INTEGRITY"
        elif not outcomes or any(s not in ("C29", "C32") for s in outcomes):
            status = "HOLD_UNRESOLVED"
        else:
            status = "CANDIDATE"
        report.append(Finding(ref, status, outcomes))
    return report
