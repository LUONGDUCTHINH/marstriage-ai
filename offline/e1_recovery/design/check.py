"""Run with python -IB check.py. All scenarios use synthetic objects and virtual time."""

import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path


def deny(event, args):
    if event.startswith(
        (
            "socket.",
            "subprocess.",
            "os.system",
            "os.spawn",
            "os.exec",
            "os.fork",
            "os.posix_spawn",
        )
    ) or (
        event == "open" and isinstance(args[0], str) and ".aws" in Path(args[0]).parts
    ):
        raise PermissionError("Offline design only")


sys.addaudithook(deny)
sys.path.insert(0, str(Path(__file__).resolve().parent))


from admission import FIXED, Gate, World, cas, explore, step  # noqa: E402
from recovery import Environment, Receiver, Supervisor, guarded_step  # noqa: E402


def begin(passive=False):
    env = Environment(schedule="disabled" if passive else "armed-zero")
    s = Supervisor(passive=passive)
    s.receiver.receive(0, 0, 1)
    for t in (0, 15, 30):
        s.sample(env, t)
    return env, s


def beat(s, t):
    if t % 60 == 0:
        s.receiver.receive(t, t, t // 60 + 1, final=t == 600)


def cost(seconds):
    # Historical E1.9.8G/H observer only, including modeled email delivery.
    if seconds not in (5, 10, 15):
        raise ValueError
    rounds = 600 // seconds
    messages = 11
    visits = 5 + 5 * rounds + 9
    gross = Decimal("0.000025") * visits + Decimal("0.0000205") * messages
    return dict(
        interval=seconds,
        reads=2 * (rounds + 1),
        visits=visits,
        messages=messages,
        partial_usd=str(gross),
        normal_admission_updates=3,
    )


class Checks(unittest.TestCase):
    def test_interleavings(self):
        result = explore()
        self.assertEqual(result["requests_after_consumption"], [0, 1])
        print(json.dumps(result))

    def test_lost_ack_each_stage(self):
        for stage in range(3):
            w = World()
            for _ in range(stage):
                w = step(w, 0, "ok")
            w = step(w, 0, "lost_ack")
            self.assertEqual(w.gate.phase, stage + 1)
            for host in (0, 1):
                w = step(w, host, "restart")
                for _ in range(5):
                    w = step(w, host, "ok")
            self.assertEqual(w.requests, 0)

    def test_binding(self):
        for field in FIXED._fields:
            self.assertIsNone(cas(Gate(), 0, 0, FIXED._replace(**{field: None})))
        self.assertIsNone(cas(Gate(), 0, 0, FIXED._replace(attempts=True)))
        self.assertIsNone(cas(Gate(), True, 0))
        self.assertIsNone(cas(Gate(), 0, False))

    def test_stale_replica_and_partition(self):
        winner = cas(Gate(), 0, 0)
        self.assertIsNone(cas(winner, 1, 0))
        self.assertIsNone(cas(winner, 1, 1))
        self.assertEqual(step(World(), 1, "partition").pc[1], -1)

    def test_negative_control_split_brain(self):
        # Duplicate authorities both accepting a claim violate the invariant.
        copies = [World(), World()]
        for host in (0, 1):
            for _ in range(4):
                copies[host] = step(copies[host], host, "ok")
        self.assertEqual(sum(w.requests for w in copies), 2)

    def test_nominal(self):
        env, s = begin()
        w = guarded_step(World(), 0, "ok", s, env, 30)
        w = guarded_step(w, 0, "ok", s, env, 30)
        self.assertTrue(s.may_proceed(env, 30))
        self.assertEqual(w.gate.phase, 2)
        env.capacity = 1
        s.sample(env, 31, authorized_open=True)
        w = guarded_step(w, 0, "ok", s, env, 31)
        self.assertTrue(s.dispatch_allowed(env, 31))
        w = guarded_step(w, 0, "lost_ack", s, env, 31)
        self.assertEqual(w.requests, 1)
        env.capacity = 0
        s.sample(env, 32)
        self.assertFalse(s.may_proceed(env, 32))
        env.schedule = "disabled"
        s.sample(env, 33, receipt=True)
        for t in range(45, 601, 15):
            beat(s, t)
            s.sample(env, t)
        self.assertTrue(s.restored)
        self.assertFalse(s.incident)
        self.assertFalse(s.may_proceed(env, 600))
        # Operator response loss still means an inconclusive application result.
        self.assertEqual(w.pc[0], -1)

    def test_stale_after_consumption(self):
        env, s = begin()
        env.capacity = 1
        s.sample(env, 31, authorized_open=True)
        w = World()
        for _ in range(3):
            w = step(w, 0, "ok")
        self.assertFalse(s.dispatch_allowed(env, 42))
        w = step(w, 0, "stop")
        self.assertEqual(step(w, 0, "ok").requests, 0)

    def test_preflight(self):
        env, s = begin()
        self.assertTrue(s.may_proceed(env, 40))
        for t in (29, 41, 120, 230, 300):
            self.assertFalse(s.may_proceed(env, t))
        self.assertFalse(s.may_proceed(env, 30, 89))

    def test_receiver(self):
        for kwargs in (
            dict(issued=0, now=11, sequence=1),
            dict(issued=2, now=1, sequence=1),
            dict(issued=1, now=1, sequence=2),
            dict(issued=1, now=1, sequence=1, authentic=False),
            dict(issued=1, now=1, sequence=1, binding=FIXED._replace(epoch=1)),
        ):
            r = Receiver()
            r.receive(**kwargs)
            self.assertTrue(r.alarm)
        r = Receiver()
        r.receive(1, 1, 1)
        r.receive(2, 2, 1)
        self.assertTrue(r.alarm)

    def test_missing_start_and_heartbeat(self):
        receiver = Receiver()
        receiver.tick(16)
        self.assertTrue(receiver.alarm)
        env, s = begin()
        s.receiver.tick(101)
        self.assertTrue(s.receiver.alarm)
        self.assertFalse(s.may_proceed(env, 101))

    def test_passive(self):
        env, s = begin(True)
        self.assertFalse(s.incident)
        self.assertFalse(s.may_proceed(env, 30))
        env.capacity = 1
        s.sample(env, 45)
        self.assertTrue(s.incident)
        self.assertEqual(env.writes, 0)

    def test_premature_disarm(self):
        env, s = begin()
        env.schedule = "disabled"
        s.sample(env, 45)
        self.assertTrue(s.incident)
        self.assertFalse(s.restored)

    def test_rearm(self):
        env, s = begin()
        s.sample(env, 35, receipt=True)
        env.schedule = "disabled"
        s.sample(env, 36, receipt=True)
        self.assertTrue(s.restored)
        env.schedule = "armed-zero"
        s.sample(env, 37)
        self.assertTrue(s.incident)

    def test_late_restore(self):
        env, s = begin()
        for t in range(45, 210, 15):
            beat(s, t)
            s.sample(env, t, receipt=True)
        env.schedule = "disabled"
        s.sample(env, 211, receipt=True)
        self.assertTrue(s.incident)
        self.assertFalse(s.restored)

    def test_unavailable_or_untrusted(self):
        for key, value in (
            ("writer_clear", False),
            ("readable", False),
            ("independent_response", False),
            ("can_zero", False),
            ("schedule", "other"),
            ("capacity", None),
            ("capacity", False),
        ):
            env, s = begin()
            setattr(env, key, value)
            s.sample(env, 45)
            self.assertTrue(s.incident)
            self.assertFalse(s.may_proceed(env, 45))

    def test_slow_observation(self):
        env, s = begin()
        s.sample(env, 45, pair_span=7)
        self.assertTrue(s.incident)

    def test_dead_controller(self):
        env, s = begin()
        env.capacity = 1
        for t in range(45, 121, 15):
            beat(s, t)
            s.sample(env, t, authorized_open=True)
        self.assertTrue(s.incident)
        self.assertEqual(env.capacity, 0)

    def test_pending_and_301(self):
        env, s = begin()
        env.outstanding = True
        for t in range(45, 301, 15):
            beat(s, t)
            s.sample(env, t)
        self.assertTrue(s.incident)
        self.assertFalse(s.restored)
        # Mock one-time recovery reads zero at 300. Delayed effect at 301.
        env.late_effect()
        self.assertEqual(env.capacity, 1)
        s.sample(env, 315)
        self.assertEqual(env.capacity, 0)
        self.assertTrue(s.incident)
        self.assertFalse(s.restored)
        self.assertEqual(env.writes, 1)

    def test_recovery_denied(self):
        env, s = begin()
        env.capacity = 1
        env.can_zero = False
        s.sample(env, 45)
        self.assertEqual(env.capacity, 1)
        self.assertTrue(s.incident)

    def test_negative_control_blind_interval(self):
        env, s = begin()
        env.capacity = 1
        env.capacity = 0
        s.sample(env, 45)
        self.assertFalse(s.incident)
        self.assertFalse(s.one_seen)

    def test_negative_control_after_monitor(self):
        env, s = begin()
        env.outstanding = True
        for t in range(45, 601, 15):
            beat(s, t)
            s.sample(env, t)
        env.late_effect()
        self.assertTrue(s.incident)
        self.assertEqual(env.capacity, 1)

    def test_cost_basis(self):
        self.assertEqual(cost(15)["partial_usd"], "0.0055755")
        print(json.dumps([cost(t) for t in (15, 10, 5)]))

    def test_joint_stop_after_consume(self):
        for key, value in (
            ("outstanding", True),
            ("schedule", "disabled"),
            ("writer_clear", False),
            ("capacity", 0),
        ):
            env, s = begin()
            w = World()
            for _ in range(2):
                w = guarded_step(w, 0, "ok", s, env, 30)
            env.capacity = 1
            s.sample(env, 31, authorized_open=True)
            w = guarded_step(w, 0, "ok", s, env, 31)
            self.assertEqual(w.gate.phase, 3)
            setattr(env, key, value)
            w = guarded_step(w, 0, "ok", s, env, 32)
            self.assertTrue(w.gate.stopped)
            self.assertEqual(w.requests, 0)

    def test_terminal_repeat_then_reopen(self):
        env, s = begin()
        s.sample(env, 31, receipt=True)
        env.schedule = "disabled"
        s.sample(env, 32, receipt=True)
        s.sample(env, 33)
        self.assertTrue(s.restored)
        self.assertFalse(s.incident)
        env.late_effect()
        s.sample(env, 34)
        self.assertTrue(s.incident)
        self.assertEqual(env.capacity, 0)

    def test_admission_no_receiver(self):
        env = Environment()
        s = Supervisor()
        s.sample(env, 0)
        w = guarded_step(World(), 0, "ok", s, env, 30)
        self.assertTrue(w.gate.stopped)
        self.assertEqual(w.gate.phase, 0)

    def test_dispatch_requires_open_observation(self):
        env, s = begin()
        env.capacity = 1
        self.assertFalse(s.dispatch_allowed(env, 31))
        s.sample(env, 31, authorized_open=True)
        self.assertTrue(s.dispatch_allowed(env, 31))

    def test_missing_summary(self):
        r = Receiver()
        for t in range(0, 600, 60):
            r.receive(t, t, t // 60 + 1)
        r.tick(611)
        self.assertTrue(r.alarm)

    def test_summary_deadline(self):
        r = Receiver()
        for t in range(0, 600, 60):
            r.receive(t, t, t // 60 + 1)
        r.receive(610, 600, 11, final=True)
        r.tick(900)
        self.assertTrue(r.final)
        self.assertFalse(r.alarm)

    def test_clock_reversal(self):
        r = Receiver()
        r.receive(0, 0, 1)
        r.tick(50)
        r.tick(48)
        self.assertTrue(r.alarm)

    def test_offline(self):
        for event in ("socket.connect", "subprocess.Popen", "open"):
            with self.assertRaises(PermissionError):
                sys.audit(event, ".aws/config")


if __name__ == "__main__":
    unittest.main(verbosity=2)
