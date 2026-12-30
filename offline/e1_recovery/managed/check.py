"""Isolated harness for the virtual recovery window."""

import sys
import unittest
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
        raise PermissionError("Offline tests only")


sys.addaudithook(deny)
here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent / "design")]
from workflow import Faults, simulate  # noqa: E402


class TestWindow(unittest.TestCase):
    def hold(self, **kwargs):
        run = simulate(Faults(**kwargs))
        self.assertEqual(run.result, "INCIDENT_HOLD", kwargs)
        self.assertLessEqual(run.world.requests, 1)
        self.assertTrue(run.incident)
        self.assertFalse(run.monitor.receiver.final)
        self.assertIn("ESCALATE", [x for _, x in run.env.trace])
        self.assertFalse(
            any(
                x == "MOCK_SENT"
                and t >= next(i for i, a in run.env.trace if a == "ESCALATE")
                for t, x in run.env.trace
            )
        )
        return run

    def test_normal(self):
        r = simulate()
        self.assertEqual(
            (r.result, r.monitor.samples, r.monitor.receiver.sequence),
            ("CLOSED_MOCK", 41, 11),
        )
        self.assertEqual(
            (r.world.requests, r.world.gate.phase, r.env.capacity, r.env.schedule),
            (1, 3, 0, "disabled"),
        )
        self.assertIn((75, "CLOSED_OBSERVED"), r.env.trace)
        self.assertIn((90, "MOCK_RESTORE"), r.env.trace)

    def test_every_second(self):
        for key in ("mac_off", "observer_off", "partition", "receiver_off"):
            for t in range(601):
                r = self.hold(**{key: t})
                self.assertEqual(r.env.capacity, 0, (key, t))
                if t <= 45:
                    self.assertEqual(r.world.requests, 0)

    def test_each_poll(self):
        for t in range(0, 601, 15):
            for key in ("missed_polls", "unreadable", "stale"):
                r = self.hold(**{key: t if key == "stale" else frozenset([t])})
                self.assertEqual(r.env.capacity, 0)
        for t in range(0, 601, 60):
            self.hold(missing_beats=frozenset([t]))

    def test_lost_ack(self):
        for name in ("open", "send", "zero", "restore"):
            r = self.hold(**{f"lost_{name}_ack": True})
            self.assertEqual(r.env.capacity, 0)
            if name == "send":
                self.assertEqual(
                    (r.response, r.world.requests, r.world.gate.phase),
                    ("UNKNOWN", 1, 3),
                )
            if name != "restore":
                self.assertEqual(r.env.schedule, "armed-zero")

    def test_failed_recovery(self):
        r = self.hold(mac_off=31, denied_until=600)
        self.assertEqual(r.env.capacity, 1)
        self.assertIn((300, "FALLBACK"), r.env.trace)
        r = self.hold(mac_off=31, denied_until=74, no_fallback=True)
        self.assertIn((75, "ZERO_ACK"), r.env.trace)
        self.assertEqual(r.env.capacity, 0)

    def test_drift_and_uncertainty(self):
        for t in (0, 45, 90, 105, 600):
            self.hold(drift=t)
        self.assertEqual(self.hold(pending=True).world.gate.phase, 0)
        self.assertEqual(self.hold(no_receipt=True).env.schedule, "armed-zero")

    def test_late(self):
        r = self.hold(mac_off=31, late=(301, 316, 599))
        for t in (315, 330, 600):
            self.assertIn((t, "ZERO_ACK"), r.env.trace)
        self.assertEqual(r.env.capacity, 0)
        self.hold(late=(301,))

    def test_no_observer(self):
        r = self.hold(observer_off=0)
        self.assertIn((15, "WATCHDOG"), r.env.trace)
        r = self.hold(observer_off=31)
        self.assertIn((46, "ZERO_ACK"), r.env.trace)

    def test_receipt_loss_and_replay(self):
        for t in range(0, 601, 15):
            r = self.hold(lost_poll_receipts=frozenset([t]))
            self.assertEqual(r.env.capacity, 0)
        with self.assertRaises(RuntimeError):
            simulate().execute()

    def test_last_tick_rescue(self):
        r = self.hold(observer_off=600, late=(600,))
        self.assertIn((600, "ZERO_ACK"), r.env.trace)

    def test_negative_controls(self):
        r = simulate(Faults(observer_off=31, receiver_off=31, late=(301,)))
        self.assertIn((300, "FALLBACK"), r.env.trace)
        self.assertEqual((r.result, r.env.capacity), ("UNOBSERVED_HOLD", 1))
        r = simulate()
        r.env.now = 601
        r.env.late_effect()
        self.assertEqual((r.result, r.env.capacity), ("CLOSED_MOCK", 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
