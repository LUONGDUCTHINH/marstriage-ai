"""Single-user SQLite adapter for the E1 review service. No cloud transport."""

import base64
import io
import json
from contextlib import closing

from PIL import Image
from review_backend import (
    MODEL_SHA,
    MODEL_VERSION,
    Principal,
    ReviewService,
    authorize,
    digest,
    now,
    require,
    validate_mask,
)
from review_backend import (
    ReviewError as ReviewError,
)
from review_store import SQLiteStore, encode

USER = Principal("local", "local", True)


def prepare(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("Expected a local database file")
    with closing(SQLiteStore(path).db) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS predictions(
            job_id TEXT PRIMARY KEY REFERENCES reviews(job_id),
            bundle BLOB NOT NULL)""")


def register(db, data, input_hash):
    # Only called after the predictor verified all 13 files.
    pack = json.loads(data)
    job = pack["job_id"]
    authorize(USER, job)
    report = json.loads(base64.b64decode(pack["assets"]["result.json"]))
    require(
        report["image_sha256"] == input_hash
        and report["model_sha256"] == MODEL_SHA
        and report["model_version"] == MODEL_VERSION,
        409,
        "Prediction mismatch",
    )
    source = dict(
        bundle_sha256=digest(data),
        image_sha256=input_hash,
        model_sha256=MODEL_SHA,
        model_version=MODEL_VERSION,
        mask_sha256=pack["files"]["mask_ids.png"]["sha256"],
        review_required=report["review_required"],
    )
    thumbnail = io.BytesIO()
    with Image.open(
        io.BytesIO(base64.b64decode(pack["assets"]["input_resized.png"]))
    ) as im:
        im.thumbnail((80, 80))
        im.convert("RGB").save(thumbnail, format="JPEG", quality=82)
    state = dict(
        preview=base64.b64encode(thumbnail.getvalue()).decode(),
        job_id=job,
        owner=USER.owner,
        revision=0,
        source=source,
        status="PENDING" if source["review_required"] else "NOT_FLAGGED",
        created_at=now(),
    )
    db.execute("PRAGMA foreign_keys=ON")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO reviews VALUES(?,?,?)", (job, 0, encode(state)))
        db.execute("INSERT INTO predictions VALUES(?,?)", (job, data))


def read_result(db, job):
    authorize(USER, job)
    row = db.execute(
        """SELECT payload, bundle FROM reviews JOIN predictions USING(job_id)
                        WHERE job_id=?""",
        (job,),
    ).fetchone()
    require(row, 404, "Unknown prediction")
    state = json.loads(row[0])
    require(
        state["job_id"] == job
        and state["owner"] == USER.owner
        and digest(row[1]) == state["source"]["bundle_sha256"],
        409,
        "Damaged prediction",
    )
    return state, json.loads(row[1])


class InlineMask:
    # SQLiteStore.commit writes this value inside the event. No sidecar file
    # can survive a failed compare-and-swap or a rolled back transaction.
    def put(self, job_id, request_id, mask):
        return dict(sha256=digest(mask), png=base64.b64encode(mask).decode())


class LocalReview(ReviewService):
    def __init__(self, store):
        super().__init__(store, InlineMask(), None, None, None)

    def get_or_register(self, principal, job_id):
        require(principal == USER, 403, "Local reviewer only")
        return read_result(self.repo.db, job_id)[0]


def public_event(event):
    item = {
        k: event[k]
        for k in (
            "job_id",
            "request_id",
            "decision",
            "revision",
            "comment",
            "created_at",
        )
    }
    correction = event["correction"]
    item["correction_available"] = correction is not None
    if correction:
        raw = base64.b64decode(correction["png"], validate=True)
        require(digest(raw) == correction["sha256"], 409, "Damaged correction")
        validate_mask(raw, status=409)
    return dict(event=item, correction=correction)


def request(store, route, body):
    db = store.db
    require(type(body) is dict, 400, "Object required")
    if route == "/history":
        require(
            set(body) == {"offset"}
            and type(body["offset"]) is int
            and 0 <= body["offset"] <= 2**31,
            400,
            "Invalid page",
        )
        rows = db.execute(
            """SELECT payload FROM reviews ORDER BY rowid DESC
                             LIMIT 21 OFFSET ?""",
            (body["offset"],),
        ).fetchall()
        items = []
        for row in rows[:20]:
            state = json.loads(row[0])
            items.append(
                {k: state.get(k) for k in ("job_id", "created_at", "status", "preview")}
            )
        return dict(items=items, more=len(rows) > 20)
    job = body.get("job_id")
    if route == "/open":
        db.execute("BEGIN")
    state, pack = read_result(db, job)
    if route == "/open":
        require(set(body) == {"job_id"}, 400, "Invalid fields")
        # A concurrent submission must not split the event and state reads.
        events = store.history(job)
        db.commit()
        require(
            len(events) == state["revision"]
            and all(
                e["source"] == state["source"] and e["job_id"] == job for e in events
            ),
            409,
            "Inconsistent review",
        )
        return dict(
            pack=pack,
            source=state["source"],
            review=public_event(events[0]) if events else None,
        )
    fields = {
        "job_id",
        "request_id",
        "expected_revision",
        "decision",
        "comment",
        "mask",
    }
    require(route == "/review" and set(body) == fields, 400, "Invalid review fields")
    mask = body["mask"]
    if mask is not None:
        require(isinstance(mask, str), 400, "Invalid mask")
        mask = base64.b64decode(mask, validate=True)
        validate_mask(mask)
        original = base64.b64decode(pack["assets"]["mask_ids.png"])
        with Image.open(io.BytesIO(original)) as a, Image.open(io.BytesIO(mask)) as b:
            require(a.tobytes() != b.tobytes(), 400, "No pixels changed")
    return public_event(
        LocalReview(store).submit(
            USER,
            job,
            body["request_id"],
            body["expected_revision"],
            body["decision"],
            body["comment"],
            mask,
        )
    )
