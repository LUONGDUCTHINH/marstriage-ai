"""Offline evidence for E1.13.5. No cloud entrypoint or runtime approval."""

import json
import os
import sys
import unittest
from pathlib import Path


def offline(event, args):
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
        raise PermissionError("Local evidence only")


sys.addaudithook(offline)
os.environ.clear()
lab = Path(__file__).resolve().parents[1]
root = lab.parents[1]
sys.path[:0] = [
    str(root / "services/research_v1/api"),
    str(lab / "design"),
    str(lab / "managed"),
]
from entrypoint_guard import create_guarded_handler  # noqa: E402
from workflow import Faults, simulate  # noqa: E402


class Decision(unittest.TestCase):
    def test_source_guard_only(self):
        def forbidden(*args):
            self.fail("Unexpected downstream execution")

        result = create_guarded_handler(forbidden, ())([], None)
        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            json.loads(result["body"]), {"message": "Invalid request event"}
        )
        self.assertEqual(
            result["headers"],
            {"content-type": "application/json", "cache-control": "no-store"},
        )
        self.assertTrue(
            {"boto3", "botocore", "review_lambda", "handler"}.isdisjoint(sys.modules)
        )

    def test_loss_of_both_paths(self):
        for second in range(301, 601):
            with self.subTest(second=second):
                r = simulate(
                    Faults(mac_off=31, observer_off=31, receiver_off=31, late=(second,))
                )
                self.assertIn((300, "ZERO_ACK"), r.env.trace)
                self.assertEqual((r.result, r.env.capacity), ("UNOBSERVED_HOLD", 1))

    def test_same_fault_with_surviving_observer(self):
        for second in range(301, 601):
            with self.subTest(second=second):
                r = simulate(Faults(mac_off=31, late=(second,)))
                self.assertIn((((second + 14) // 15) * 15, "ZERO_ACK"), r.env.trace)
                self.assertEqual((r.result, r.env.capacity), ("INCIDENT_HOLD", 0))

    def test_finite_observation_is_insufficient(self):
        for second in (601, 901, 3601, 86401):
            r = simulate()
            self.assertEqual((r.result, r.env.capacity), ("CLOSED_MOCK", 0))
            r.env.now = second
            r.env.late_effect()
            self.assertEqual(r.env.capacity, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
