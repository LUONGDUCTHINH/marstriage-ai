"""Reconcile one complete, synthetic review bucket. No cloud or filesystem adapter."""

import io
from collections import defaultdict
from copy import deepcopy
from threading import RLock

from mask_inventory import KEY, Finding, Version, inventory
from review_backend import ReviewError, S3Masks


class MemoryBucket:
    """Mock only. All writers join the same lock before using a version."""

    def __init__(self, bucket):
        self.bucket = bucket
        self.lock = RLock()
        self.objects = {}
        self.quarantine = {}
        self.attempts = defaultdict(list)
        self.audit = []
        self.serial = 0
        self.events = {}
        self.complete = True

    def reconcile(self, *, isolate=False):
        # No cached plan can authorize a move. Re-read while new writers are excluded.
        with self.lock:
            events = list(self.events.values())
            report = inventory(
                self.bucket, self.objects, events, self.attempts, complete=self.complete
            )
            if isolate is True:
                for row in report:
                    if row.status == "CANDIDATE":
                        self.quarantine[row.ref] = self.objects.pop(row.ref)
                        self.audit.append(row)
            return report

    def restore(self, ref):
        with self.lock:
            if ref not in self.quarantine or any(
                v.key == ref.key for v in self.objects
            ):
                return False
            self.objects[ref] = self.quarantine.pop(ref)
            self.audit.append(Finding(ref, "RESTORED", tuple(self.attempts.pop(ref))))
            return True

    def get_event(self, job_id, request_id):
        with self.lock:
            return deepcopy(self.events.get((job_id, request_id)))

    def commit(self, old, new, event):
        with self.lock:
            job = event["job_id"]
            if any(k[0] == job for k in self.events):
                return False
            self.events[job, event["request_id"]] = deepcopy(event)
            return True

    def writer(self, *, corrupt=False):
        return Attempt(self, corrupt)


class Attempt:
    """One submission only. Exiting without a definite result leaves a hold."""

    def __init__(self, store, corrupt):
        self.store = store
        self.corrupt = corrupt
        self.ref = None
        self.finished = False
        self.commit_started = False
        self.rejected = False
        self.bad_read = False

    def get_event(self, job_id, request_id):
        return self.store.get_event(job_id, request_id)

    def commit(self, old, new, event):
        if self.finished or self.commit_started:
            raise RuntimeError("A single commit is permitted")
        self.commit_started = True
        result = self.store.commit(old, new, event)
        self.rejected = result is False
        return result

    def _claim(self, ref):
        if self.finished or self.ref is not None:
            raise RuntimeError("One upload per attempt")
        self.ref = ref
        log = self.store.attempts[ref]
        self.index = len(log)
        log.append("IN_FLIGHT")

    def put_object(self, Bucket, Key, Body, IfNoneMatch, **kwargs):
        from botocore.exceptions import ClientError

        with self.store.lock:
            if (
                Bucket != self.store.bucket
                or IfNoneMatch != "*"
                or not KEY.fullmatch(Key)
            ):
                raise ValueError("Invalid correction scope")
            if any(v.key == Key for v in self.store.objects):
                raise ClientError(
                    {"Error": {"Code": "PreconditionFailed"}}, "PutObject"
                )
            self.store.serial += 1
            ref = Version(Bucket, Key, f"mock-{self.store.serial}")
            self._claim(ref)
            self.store.objects[ref] = Body
            return {"VersionId": ref.version}

    def head_object(self, Bucket, Key):
        with self.store.lock:
            ref = next(
                v
                for v in reversed(self.store.objects)
                if v.bucket == Bucket and v.key == Key
            )
            if not self.store.attempts.get(ref):
                self.store.attempts[ref].append("UNKNOWN_ORIGIN")
            self._claim(ref)
            return {"VersionId": ref.version}

    def get_object(self, Bucket, Key, VersionId):
        with self.store.lock:
            if self.finished or self.ref != Version(Bucket, Key, VersionId):
                raise ValueError("Unpinned read")
            body = self.store.objects[self.ref]
            returned = b"bad" if self.corrupt else body
            self.bad_read = returned != body
            return {
                "VersionId": VersionId,
                "Body": io.BytesIO(returned),
            }

    def _finish(self, outcome):
        with self.store.lock:
            if self.finished:
                raise RuntimeError("Already finished")
            self.finished = True
            if self.ref:
                self.store.attempts[self.ref][self.index] = outcome

    def submit(self, service, *args, **kwargs):
        """Wrap the real submission stage. Only two definite failure paths qualify."""
        if (
            self.finished
            or self.ref is not None
            or service.repo is not self
            or not isinstance(service.masks, S3Masks)
            or service.masks.s3 is not self
        ):
            raise ValueError("Expected a fresh writer bound to this submission")
        outcome = "UNKNOWN"
        try:
            event = service.submit(*args, **kwargs)
            outcome = "COMMITTED"
            return event
        except ReviewError as exc:
            if exc.status == 409:
                if self.rejected and str(exc) == "Concurrent review conflict":
                    outcome = "C29"
                elif (
                    self.bad_read
                    and not self.commit_started
                    and str(exc) == "Correction checksum mismatch"
                ):
                    outcome = "C32"
            raise
        finally:
            self._finish(outcome)
