"""A01 process-failure lab. All effects are SQLite rows in a disposable fixture."""

import json
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

# These are synthetic seconds, not deadlines for a real run.
CASE = {
    "case": "A01",
    "run": "mock-131",
    "session": "mock-operator",
    "target": "offline://isolated",
    "version": "$LATEST",
    "package": "8353366396f587fe076a154707d6fd35e43dcafd7851f9a93679e041d964ee51",
    "payload": "[]",
    "attempts": 1,
    "expires": 230,
    "fallback": 300,
}
PIN = json.dumps(CASE, sort_keys=True)
REPLY = {
    "api": 200,
    "version": "$LATEST",
    "status": 400,
    "headers": {"cache-control": "no-store", "content-type": "application/json"},
    "body": {"message": "Invalid request event"},
    "downstream": False,
}
EXPECTED = json.dumps(REPLY, sort_keys=True)
SLOT = "slot.db"
WORLD = "simulation.db"
LEASE = 1.0  # wall-clock watchdog for process-death tests only


class Stop(Exception):
    """No forward progress is permitted."""


def require(ok):
    if not ok:
        raise Stop()


@contextmanager
def transaction(file):
    # Existing files only. Never recreate a missing admission store on retry.
    require(Path.cwd().name.startswith("mock-a01-"))
    require(file in (SLOT, WORLD) and not Path(file).is_symlink())
    with closing(sqlite3.connect(f"file:{file}?mode=rw", uri=True, timeout=0.25)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def fixture():
    """Called only by the test harness in a new, empty temporary directory."""
    for file in (SLOT, WORLD):
        Path(file).touch(mode=0o600, exist_ok=False)
    with transaction(SLOT) as db:
        db.execute(
            "CREATE TABLE permit(id INTEGER PRIMARY KEY CHECK(id=1), binding TEXT)"
        )
        db.execute("INSERT INTO permit VALUES(1,?)", (PIN,))
        db.execute("""CREATE TABLE records(
            phase INTEGER PRIMARY KEY CHECK(phase BETWEEN 1 AND 3),
            kind TEXT UNIQUE NOT NULL, binding TEXT NOT NULL)""")
    with transaction(WORLD) as db:
        db.execute("""CREATE TABLE state(
            id INTEGER PRIMARY KEY CHECK(id=1), binding TEXT, t INTEGER DEFAULT 0,
            observed INTEGER DEFAULT 0, session_end INTEGER DEFAULT 600,
            beat REAL DEFAULT 0, due REAL, start_by REAL, last_t INTEGER DEFAULT 0,
            fired INTEGER DEFAULT 0, ready INTEGER DEFAULT 0,
            armed INTEGER DEFAULT 0, capacity INTEGER DEFAULT 0,
            writer_clear INTEGER DEFAULT 1, pending INTEGER DEFAULT 0,
            readable INTEGER DEFAULT 1, can_zero INTEGER DEFAULT 1,
            stopped INTEGER DEFAULT 0, incident INTEGER DEFAULT 0,
            sent INTEGER DEFAULT 0, done INTEGER DEFAULT 0,
            CHECK(sent IN (0,1)))""")
        db.execute("INSERT INTO state(id,binding) VALUES(1,?)", (PIN,))
        db.execute("CREATE TABLE trace(kind TEXT, t INTEGER)")


def state(db):
    return dict(db.execute("SELECT * FROM state WHERE id=1").fetchone())


def log(db, kind):
    db.execute("INSERT INTO trace SELECT ?, t FROM state", (kind,))


STEPS = ("CLAIMED", "ZERO_OWED", "CONSUMED")


def check_records(db, count):
    permit = db.execute("SELECT binding FROM permit WHERE id=1").fetchone()
    require(permit and permit[0] == PIN)
    actual = [tuple(r) for r in db.execute("SELECT * FROM records ORDER BY phase")]
    require(actual == [(i + 1, k, PIN) for i, k in enumerate(STEPS[:count])])


def record(phase):
    with transaction(SLOT) as db:
        check_records(db, phase - 1)
        db.execute("INSERT INTO records VALUES(?,?,?)", (phase, STEPS[phase - 1], PIN))


def forward(db, capacity):
    s = state(db)
    require(s["binding"] == PIN and s["ready"] == s["armed"] == 1)
    require(s["writer_clear"] == s["readable"] == s["can_zero"] == 1)
    require(
        s["capacity"] == capacity
        and all(
            s[k] == 0
            for k in ("incident", "stopped", "pending", "sent", "done", "fired")
        )
    )
    now = time.monotonic()
    require(0 <= now - s["beat"] < LEASE / 2 and (s["due"] is None or now < s["due"]))
    require(now < s["start_by"] if capacity == 0 else s["due"] is not None)
    t = s["t"]
    require(t >= s["last_t"] and type(s["session_end"]) is int)
    db.execute("UPDATE state SET last_t=?", (t,))
    require(type(t) is int and 30 <= t < 120 and 0 <= t - s["observed"] <= 10)
    require(300 - t >= 90 and min(285, s["session_end"]) - t >= 60)


def recover(db, incident):
    """Independent zero-only responder. No access to the operator's journal."""
    s = state(db)
    if incident and not s["incident"]:
        log(db, "ALERT")
    db.execute("UPDATE state SET stopped=1, incident=max(incident,?)", (int(incident),))
    if s["can_zero"] == 1 and s["capacity"] != 0:
        db.execute("UPDATE state SET capacity=0")
        log(db, "ZERO")
    if s["can_zero"] != 1 or s["readable"] != 1:
        if not incident:
            log(db, "ALERT")
        db.execute("UPDATE state SET incident=1")


def observe():
    """One supervisor round. A locally observed zero never clears an incident."""
    with transaction(WORLD) as db:
        s = state(db)
        now = time.monotonic()
        valid = (
            s["binding"] == PIN
            and s["writer_clear"] == 1
            and s["readable"] == 1
            and s["can_zero"] == 1
            and s["capacity"] in (0, 1)
            and type(s["t"]) is int
            and s["t"] >= s["last_t"]
        )
        if s["done"]:
            if not valid or s["capacity"] or s["pending"] or s["armed"]:
                recover(db, True)
            return
        if not s["ready"]:
            if (
                not valid
                or s["t"] > 15
                or s["armed"]
                or s["capacity"]
                or s["pending"]
                or s["stopped"]
            ):
                recover(db, True)
                return
            db.execute(
                "UPDATE state SET armed=1,ready=1,start_by=?", (now + 2 * LEASE,)
            )
            log(db, "READY")
        elif (
            not valid
            or not s["armed"]
            or s["incident"]
            or s["pending"]
            or (s["due"] is None and now >= s["start_by"])
            or (s["due"] is not None and now >= s["due"])
            or (s["capacity"] and (s["due"] is None or s["stopped"] or s["t"] < 30))
            or s["t"] >= 120
            or now - s["beat"] >= LEASE
        ):
            recover(db, True)
        db.execute("UPDATE state SET beat=?,last_t=max(last_t,t)", (now,))


def fallback():
    """Separate single-delivery simulation. It is not a durable writer fence."""
    with transaction(WORLD) as db:
        s = state(db)
        if s["armed"] != 1 or s["fired"] or s["t"] < 300:
            return
        db.execute("UPDATE state SET fired=1")
        log(db, "FALLBACK_MOCK")
        recover(db, True)


def finish():
    # Only a positively reconciled, uncontested simulation may stand down.
    with transaction(SLOT) as journal:
        check_records(journal, 3)
        with transaction(WORLD) as db:
            s = state(db)
            require(s["sent"] == s["stopped"] == s["armed"] == 1)
            require(s["done"] == s["fired"] == s["incident"] == 0)
            require(s["last_t"] <= s["t"] < s["session_end"])
            require(s["binding"] == PIN and s["capacity"] == 0 and s["pending"] == 0)
            require(s["readable"] == s["can_zero"] == s["writer_clear"] == 1)
            require(
                not s["incident"] and 30 <= s["t"] < 120 and time.monotonic() < s["due"]
            )
            require(0 <= time.monotonic() - s["beat"] < LEASE / 2)
            db.execute("UPDATE state SET done=1,armed=0")
            log(db, "CLOSED_MOCK")


def checkpoint(point, fault):
    if point == fault:
        # Parent kills this process here, bypassing all finally blocks.
        print("PAUSED", flush=True)
        time.sleep(30)


def attempt(binding=PIN, fault="", reply=EXPECTED):
    require(binding == PIN)
    record(1)
    try:
        checkpoint("claimed", fault)
        record(2)
        checkpoint("owed", fault)
        with transaction(SLOT) as journal:
            check_records(journal, 2)
            with transaction(WORLD) as db:
                forward(db, 0)
                db.execute("UPDATE state SET due=?", (time.monotonic() + LEASE,))
                if fault == "lost_write":
                    db.execute("UPDATE state SET pending=1")
                    log(db, "UNKNOWN_WRITE")
                else:
                    db.execute("UPDATE state SET capacity=1")
                    log(db, "OPEN_MOCK")
        require(fault != "lost_write")
        checkpoint("opened", fault)
        record(3)
        checkpoint("consumed", fault)
        with transaction(SLOT) as journal:
            check_records(journal, 3)
            with transaction(WORLD) as db:
                forward(db, 1)
                db.execute("UPDATE state SET sent=1")
                log(db, "REQUEST_MOCK")
        checkpoint("sent", fault)
        require(fault != "lost_response")
    except BaseException:
        with transaction(WORLD) as db:
            recover(db, True)
        raise
    else:
        with transaction(WORLD) as db:
            recover(db, False)
        checkpoint("zero", fault)
        try:
            finish()
        except BaseException:
            with transaction(WORLD) as db:
                recover(db, True)
            raise
        # Response acceptance cannot delay recovery.
        return "MATCH_MOCK" if reply == EXPECTED else "INCOMPLETE"
