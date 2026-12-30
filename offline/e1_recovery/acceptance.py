"""Offline acceptance. Fresh lab per test. No live approvals or remote APIs."""

import json
import os
import selectors
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model as m  # noqa: E402


def update(**changes):
    with m.transaction(m.WORLD) as db:
        db.execute(
            "UPDATE state SET " + ",".join(f"{k}=?" for k in changes),
            tuple(changes.values()),
        )


def snapshot():
    with m.transaction(m.WORLD) as db:
        return m.state(db)


def trace():
    with m.transaction(m.WORLD) as db:
        return [r[0] for r in db.execute("SELECT kind FROM trace ORDER BY rowid")]


def until(predicate):
    end = time.monotonic() + 4
    while not predicate():
        if time.monotonic() > end:
            raise AssertionError(trace())
        time.sleep(0.015)


@contextmanager
def lab():
    prev = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="mock-a01-") as folder:
        os.chdir(folder)
        try:
            m.fixture()
            yield
        finally:
            os.chdir(prev)


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.enterContext(lab())

    def child(self, *args):
        proc = subprocess.Popen(
            [sys.executable, "-IB", HERE / "worker.py", *args],
            env={"HOME": str(Path.cwd()), "PATH": "/usr/bin:/bin"},
            stdout=subprocess.PIPE,
            text=True,
        )

        def clean():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)
            proc.stdout.close()

        self.addCleanup(clean)
        return proc

    def start(self):
        watch = self.child("watch")
        until(lambda: snapshot()["ready"])
        update(t=30, observed=30)
        return watch

    def pause(self, at):
        proc = self.child("run", at)
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout, selectors.EVENT_READ)
            self.assertTrue(sel.select(timeout=4))
        self.assertEqual(proc.stdout.readline().strip(), "PAUSED")
        return proc

    def crash(self, at):
        watch = self.start()
        proc = self.pause(at)
        proc.kill()
        proc.wait(timeout=3)
        until(lambda: snapshot()["incident"])
        self.assertIsNone(watch.poll())
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertEqual(snapshot()["armed"], 1)
        self.assertNotIn("CLOSED_MOCK", trace())
        self.assertEqual(
            self.child("run", "").communicate(timeout=3)[0].strip(), "STOPPED"
        )
        self.assertEqual(trace().count("REQUEST_MOCK"), int(at in ("sent", "zero")))

    def test_kill_claimed(self):
        self.crash("claimed")

    def test_both_processes_lost(self):
        watch = self.start()
        proc = self.pause("opened")
        for child in (proc, watch):
            child.kill()
            child.wait(timeout=3)
        update(t=299)
        self.assertEqual(self.child("fallback").wait(timeout=3), 0)
        self.assertEqual(snapshot()["capacity"], 1)
        update(t=300)
        self.assertEqual(self.child("fallback").wait(timeout=3), 0)
        self.assertEqual(snapshot()["capacity"], 0)
        # Negative control: an old write arriving AFTER the one-time fallback.
        update(t=301, capacity=1)
        self.assertEqual(self.child("fallback").wait(timeout=3), 0)
        self.assertEqual(trace().count("FALLBACK_MOCK"), 1)
        self.assertEqual(snapshot()["capacity"], 1)
        self.assertTrue(snapshot()["incident"])
        self.assertNotIn("CLOSED_MOCK", trace())
        # Returning observation can mitigate, but cannot certify closure.
        m.observe()
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertTrue(snapshot()["incident"])

    def test_fallback_denied(self):
        m.observe()
        update(t=300, capacity=1, can_zero=0)
        m.fallback()
        self.assertEqual(snapshot()["capacity"], 1)
        self.assertTrue(snapshot()["incident"])
        self.assertIn("ALERT", trace())

    def test_clock_rollback(self):
        m.observe()
        update(t=41, observed=41)
        m.observe()
        update(t=35, observed=35)
        with self.assertRaises(m.Stop):
            m.attempt()
        self.assertNotIn("OPEN_MOCK", trace())

    def test_post_close_interference(self):
        self.start()
        self.assertEqual(m.attempt(), "MATCH_MOCK")
        update(capacity=1)
        until(lambda: snapshot()["incident"])
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertIn("ALERT", trace())
        with self.assertRaises(m.Stop):
            m.attempt()

    def test_no_start(self):
        self.start()
        until(lambda: snapshot()["incident"])
        self.assertNotIn("OPEN_MOCK", trace())
        self.assertIn("ALERT", trace())

    def test_dead_supervisor_before_request(self):
        watch = self.start()

        def stop_watch():
            watch.kill()
            watch.wait(timeout=3)
            time.sleep(m.LEASE / 2 + 0.03)

        self.inject("consumed", stop_watch)
        self.assertNotIn("REQUEST_MOCK", trace())
        self.assertEqual(snapshot()["capacity"], 0)
        with m.transaction(m.SLOT) as db:
            m.check_records(db, 3)

    def inject(self, stage, change):
        original = m.checkpoint

        def hook(point, fault):
            if point == stage:
                change()

        try:
            m.checkpoint = hook
            with self.assertRaises(m.Stop):
                m.attempt()
        finally:
            m.checkpoint = original

    def test_changed_intent_before_open(self):
        self.start()

        def tamper():
            with m.transaction(m.SLOT) as db:
                db.execute("UPDATE records SET binding='bad' WHERE phase=2")

        self.inject("owed", tamper)
        self.assertNotIn("OPEN_MOCK", trace())

    def test_stale_before_dispatch(self):
        self.start()
        self.inject("consumed", lambda: update(t=45))
        self.assertNotIn("REQUEST_MOCK", trace())
        self.assertEqual(snapshot()["capacity"], 0)

    def test_unknown_write_at_closure(self):
        self.start()
        self.inject("zero", lambda: update(pending=1))
        self.assertNotIn("CLOSED_MOCK", trace())
        self.assertTrue(snapshot()["incident"])
        self.assertTrue(snapshot()["armed"])

    def test_crash_before_open(self):
        self.crash("owed")

    def test_kill_open(self):
        self.crash("opened")

    def test_kill_consumed(self):
        self.crash("consumed")

    def test_kill_after_send(self):
        self.crash("sent")

    def test_kill_after_zero(self):
        self.crash("zero")

    def test_race(self):
        self.start()
        workers = [self.child("run", "") for _ in range(8)]
        results = [p.communicate(timeout=5)[0].strip() for p in workers]
        self.assertEqual(sorted(results), ["MATCH_MOCK"] + ["STOPPED"] * 7)
        self.assertEqual(
            trace(), ["READY", "OPEN_MOCK", "REQUEST_MOCK", "ZERO", "CLOSED_MOCK"]
        )
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertEqual(snapshot()["armed"], 0)
        with m.transaction(m.SLOT) as db:
            m.check_records(db, 3)

    def test_no_observer(self):
        with self.assertRaises(m.Stop):
            m.attempt()
        self.assertNotIn("OPEN_MOCK", trace())

    def test_late_start(self):
        update(t=16)
        m.observe()
        self.assertEqual(trace(), ["ALERT"])
        self.assertFalse(snapshot()["ready"])

    def test_dead_observer(self):
        watch = self.start()
        watch.kill()
        watch.wait(timeout=3)
        time.sleep(m.LEASE / 2 + 0.03)
        with self.assertRaises(m.Stop):
            m.attempt()
        self.assertNotIn("OPEN_MOCK", trace())

    def test_reopen_after_zero(self):
        self.start()
        with self.assertRaises(m.Stop):
            m.attempt(fault="lost_write")
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertEqual(snapshot()["pending"], 1)
        # Provider applies an earlier write AFTER zero. No foreground actor remains.
        update(capacity=1, pending=0)
        until(lambda: "ZERO" in trace())
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertTrue(snapshot()["incident"] and snapshot()["armed"])
        self.assertNotIn("REQUEST_MOCK", trace())
        with self.assertRaises(m.Stop):
            m.finish()

    def test_lost_response(self):
        self.start()
        with self.assertRaises(m.Stop):
            m.attempt(fault="lost_response")
        with self.assertRaises(m.Stop):
            m.attempt()
        self.assertEqual(trace().count("REQUEST_MOCK"), 1)
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertTrue(snapshot()["incident"])

    def test_locked_journal(self):
        self.start()
        proc = self.pause("opened")
        with m.transaction(m.SLOT):
            proc.kill()
            proc.wait(timeout=3)
            until(lambda: snapshot()["incident"])
            self.assertEqual(snapshot()["capacity"], 0)

    def test_denied_recovery(self):
        self.start()
        proc = self.pause("opened")
        proc.kill()
        update(can_zero=0)
        until(lambda: snapshot()["incident"])
        self.assertEqual(snapshot()["capacity"], 1)
        self.assertIn("ALERT", trace())
        update(can_zero=1)
        until(lambda: snapshot()["capacity"] == 0)
        self.assertTrue(snapshot()["incident"])

    def test_competing_write(self):
        self.start()
        update(capacity=1, writer_clear=0)
        until(lambda: snapshot()["incident"])
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertNotIn("REQUEST_MOCK", trace())

    def test_corrupt_journal_at_boundary(self):
        self.start()
        old = m.checkpoint

        def alter(point, fault):
            if point == "consumed":
                with m.transaction(m.SLOT) as db:
                    db.execute("UPDATE records SET binding='bad' WHERE phase=3")

        try:
            m.checkpoint = alter
            with self.assertRaises(m.Stop):
                m.attempt()
        finally:
            m.checkpoint = old
        self.assertEqual(snapshot()["capacity"], 0)
        self.assertNotIn("REQUEST_MOCK", trace())

    def test_missing_journal(self):
        Path(m.SLOT).rename("unavailable")
        with self.assertRaises(sqlite3.OperationalError):
            m.attempt()
        self.assertFalse(Path(m.SLOT).exists())

    def test_binding(self):
        for k in m.CASE:
            with self.subTest(k=k), self.assertRaises(m.Stop):
                m.attempt(json.dumps({**m.CASE, k: "other"}, sort_keys=True))
        self.assertEqual(trace(), [])

    def test_forward_filters(self):
        for fault in (
            dict(t=29),
            dict(t=120),
            dict(observed=19),
            dict(observed=31),
            dict(session_end=89),
            dict(readable=0),
            dict(writer_clear=0),
            dict(pending=1),
            dict(binding="other"),
            dict(armed=0),
            dict(capacity=None),
        ):
            with self.subTest(fault=fault), lab():
                m.observe()
                update(t=30, observed=30)
                update(**fault)
                with self.assertRaises(m.Stop):
                    m.attempt()
                self.assertNotIn("OPEN_MOCK", trace())

    def test_bad_response(self):
        for k in m.REPLY:
            with self.subTest(key=k), lab():
                m.observe()
                update(t=30, observed=30)
                self.assertEqual(
                    m.attempt(reply=json.dumps({**m.REPLY, k: None}, sort_keys=True)),
                    "INCOMPLETE",
                )
                self.assertEqual(snapshot()["capacity"], 0)

    def test_offline_worker(self):
        self.assertEqual(self.child("guard").wait(timeout=3), 0)


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main(verbosity=2)
