"""Offline E1.12 SQLite snapshots. Never replace an existing database or backup."""

import argparse
import base64
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVICE = HERE.parents[2] / "services/research_v1"
sys.path[:0] = [str(HERE), str(SERVICE / "api"), str(SERVICE / "inference")]

import aws_job  # noqa: E402
import history  # noqa: E402
from PIL import Image  # noqa: E402
from review_backend import HEX, SHA, canonical, digest, validate_mask  # noqa: E402

NAME = "reviews.sqlite3"
DEFAULT = Path.home() / "Library/Application Support/MARSTRIAGE-AI" / NAME
FORMAT = "marstriage-e1-sqlite-v1"


class BackupError(ValueError):
    """Safe diagnostic without profile contents."""


def check(condition, reason):
    if not condition:
        raise BackupError(reason)


def regular(path):
    check(not path.is_symlink() and path.is_file(), "Expected a regular file")


def decode(value):
    return base64.b64decode(value, validate=True)


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def timestamp(value):
    stamp = datetime.fromisoformat(value)
    check(stamp.tzinfo == UTC, "Expected a UTC timestamp")


def prediction(state, raw, job, folder, pipeline):
    source = state["source"]
    check(
        state["owner"] == "local" and state["job_id"] == job and HEX.fullmatch(job),
        "Invalid job",
    )
    timestamp(state["created_at"])
    check(isinstance(raw, bytes), "Missing or invalid prediction bundle")
    check(digest(raw) == source["bundle_sha256"], "Prediction checksum mismatch")
    pack = json.loads(raw)
    check(
        pack["job_id"] == job
        and pack["model_version"] == aws_job.VERSION
        and pack["status"] == "SUCCEEDED"
        and set(pack["files"]) == set(pack["assets"]) == aws_job.FILES,
        "Invalid prediction inventory",
    )
    for name in aws_job.FILES:
        data = decode(pack["assets"][name])
        check(
            pack["files"][name]
            == dict(
                sha256=digest(data),
                size_bytes=len(data),
                content_type=aws_job.content_type(name),
            ),
            "Damaged asset",
        )
        (folder / name).write_bytes(data)
    check(SHA.fullmatch(source["image_sha256"]), "Invalid input digest")
    report = aws_job.verify_outputs(folder, source["image_sha256"], pipeline)
    check(
        source["model_sha256"] == report["model_sha256"]
        and source["model_version"] == report["model_version"]
        and source["mask_sha256"] == pack["files"]["mask_ids.png"]["sha256"]
        and source["review_required"] is report["review_required"],
        "Invalid prediction provenance",
    )
    with Image.open(io.BytesIO(decode(state["preview"])), formats=["JPEG"]) as image:
        check(max(image.size) <= 80, "Invalid thumbnail")
        image.load()
    validate_mask((folder / "mask_ids.png").read_bytes())


def review(state, revision, events, folder):
    check(
        type(state["revision"]) is int
        and revision == state["revision"] == len(events)
        and revision in (0, 1),
        "Inconsistent revision",
    )
    if not revision:
        expected = "PENDING" if state["source"]["review_required"] else "NOT_FLAGGED"
        check(
            state["status"] == expected
            and "last_request_id" not in state
            and "updated_at" not in state,
            "Unexpected initial state",
        )
        return 0
    request, payload = events[0]
    event = json.loads(payload)
    decision = event["decision"]
    status = {"CORRECT": "CORRECTED", "APPROVE": "APPROVED", "REJECT": "REJECTED"}[
        decision
    ]
    timestamp(event["created_at"])
    check(
        HEX.fullmatch(request)
        and request == event["request_id"] == state["last_request_id"]
        and event["job_id"] == state["job_id"]
        and event["owner"] == event["reviewer"] == "local"
        and event["source"] == state["source"]
        and type(event["revision"]) is int
        and event["revision"] == revision
        and event["created_at"] == state["updated_at"]
        and state["status"] == status,
        "Invalid review link",
    )
    comment = event["comment"]
    check(
        isinstance(comment, str)
        and len(comment) <= 2000
        and (decision == "APPROVE" or comment.strip()),
        "Invalid comment",
    )
    correction = event["correction"]
    check((correction is not None) == (decision == "CORRECT"), "Invalid correction")
    history.public_event(event)
    mask_sha = None
    if decision == "CORRECT":
        mask_sha = correction["sha256"]
        with (
            Image.open(folder / "mask_ids.png") as original,
            Image.open(io.BytesIO(decode(correction["png"]))) as edited,
        ):
            check(original.tobytes() != edited.tobytes(), "Unchanged correction")
    expected = digest(
        canonical(
            dict(
                reviewer="local",
                revision=revision - 1,
                decision=decision,
                comment=comment,
                mask_sha=mask_sha,
            )
        )
    )
    check(expected == event["request_sha256"], "Review checksum mismatch")
    return int(decision == "CORRECT")


def schema(db):
    return db.execute(
        "SELECT type,name,sql FROM sqlite_schema ORDER BY name"
    ).fetchall()


def validate(path):
    regular(path)
    # Only a standalone snapshot is safe for immutable SQLite reads.
    check(
        not any(
            os.path.lexists(str(path) + suffix)
            for suffix in ("-wal", "-shm", "-journal")
        ),
        "Unexpected database sidecar",
    )
    config = SERVICE / "inference/bundle/pipeline.json"
    check(checksum(config) == aws_job.PIPELINE_SHA, "Pipeline mismatch")
    pipeline = json.loads(config.read_bytes())
    jobs = events = corrections = 0
    with (
        tempfile.TemporaryDirectory() as tmp,
        closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db,
    ):
        db.execute("PRAGMA trusted_schema=OFF")
        reference = Path(tmp) / "reference.db"
        history.prepare(reference)
        with closing(sqlite3.connect(reference)) as ref:
            check(schema(db) == schema(ref), "Unsupported review schema")
        check(
            db.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
            "SQLite integrity failure",
        )
        check(
            db.execute("PRAGMA foreign_key_check").fetchone() is None,
            "Broken foreign key",
        )
        folder = Path(tmp) / "assets"
        folder.mkdir()
        for job, rev, payload, raw in db.execute(
            "SELECT reviews.job_id,revision,payload,bundle FROM reviews LEFT JOIN predictions USING(job_id)"
        ):
            state = json.loads(payload)
            prediction(state, raw, job, folder, pipeline)
            rows = db.execute(
                "SELECT request_id,payload FROM events WHERE job_id=?", (job,)
            ).fetchall()
            corrections += review(state, rev, rows, folder)
            events += len(rows)
            jobs += 1
        check(
            events == db.execute("SELECT count(*) FROM events").fetchone()[0],
            "Orphan event",
        )
        check(
            jobs == db.execute("SELECT count(*) FROM predictions").fetchone()[0],
            "Orphan prediction",
        )
    return dict(jobs=jobs, events=events, corrections=corrections)


def snapshot(source, target):
    regular(source)
    deadline = time.monotonic() + 120

    def progress(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("Snapshot timeout")

    with (
        closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db,
        closing(sqlite3.connect(target)) as out,
    ):
        db.execute("PRAGMA trusted_schema=OFF")
        db.backup(out, pages=256, progress=progress)
        check(
            out.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",),
            "Snapshot not standalone",
        )


def unpack(archive, target):
    regular(archive)
    with zipfile.ZipFile(archive) as z:
        check(
            sorted(z.namelist()) == ["manifest.json", NAME]
            and all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist()),
            "Unexpected archive",
        )
        check(z.getinfo("manifest.json").file_size <= 4096, "Oversized manifest")
        info = json.loads(z.read("manifest.json"))
        timestamp(info["created"])
        check(
            info["format"] == FORMAT and info["bytes"] == z.getinfo(NAME).file_size,
            "Wrong backup format",
        )
        with z.open(NAME) as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
            dst.flush()
            os.fsync(dst.fileno())
    check(checksum(target) == info["sha256"], "Database checksum mismatch")
    check(validate(target) == info["counts"], "Inventory mismatch")
    return info


def backup(source, archive):
    check(archive.suffix.lower() == ".zip", "Use a .zip filename")
    check(not os.path.lexists(archive), "Backup already exists")
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        db = Path(tmp) / NAME
        snapshot(source, db)
        info = dict(
            format=FORMAT,
            created=datetime.now(UTC).isoformat(),
            bytes=db.stat().st_size,
            sha256=checksum(db),
            counts=validate(db),
        )
        staged = Path(tmp) / "snapshot.zip"
        with zipfile.ZipFile(staged, "x") as z:
            z.write(db, NAME)
            z.writestr("manifest.json", canonical(info))
        staged.chmod(0o600)
        with staged.open("rb") as f:
            os.fsync(f.fileno())
        check(
            unpack(staged, Path(tmp) / "check.db") == info,
            "Archive round trip mismatch",
        )
        os.link(staged, archive)
    return info


def restore(archive, directory):
    check(not os.path.lexists(directory), "Choose a new profile directory")
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        staged = Path(tmp) / NAME
        info = unpack(archive, staged)
        staged.chmod(0o600)
        directory.mkdir(mode=0o700)
        os.link(staged, directory / NAME)
    return info


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    save = commands.add_parser("backup")
    save.add_argument("archive", type=Path)
    save.add_argument("--database", type=Path, default=DEFAULT)
    commands.add_parser("verify").add_argument("archive", type=Path)
    load = commands.add_parser("restore")
    load.add_argument("archive", type=Path)
    load.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            info = backup(args.database, args.archive)
        elif args.action == "restore":
            info = restore(args.archive, args.directory)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                info = unpack(args.archive, Path(tmp) / NAME)
    except BackupError as exc:
        parser.exit(1, f"{args.action} failed. {exc}\n")
    except Exception as exc:
        parser.exit(
            1,
            f"{args.action} failed ({type(exc).__name__}). Check paths, space and data integrity.\n",
        )
    print(json.dumps(info, sort_keys=True))


if __name__ == "__main__":
    main()
