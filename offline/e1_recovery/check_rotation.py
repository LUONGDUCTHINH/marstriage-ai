"""Run locally with the private E1.63 snapshots. No network."""

import hashlib
import unittest
from copy import deepcopy

from rotation import preview_rotation, review, snapshots


class Rotation(unittest.TestCase):
    def test_snapshots(self):
        args = snapshots()
        self.assertTrue(review(*args).startswith("HOLD"))
        for idx, path, value in [
            (0, ["tasks", "PENDING"], 1),
            (0, ["observer", "state"], "ENABLED"),
            (0, ["lambda", "dispatcher", "concurrency"], 1),
            (0, ["queue", "ApproximateNumberOfMessagesDelayed"], "1"),
            (1, ["e1-watch", "expired"], False),
            (2, ["drift"], 1),
            (2, ["new_job_unused"], False),
            (2, ["changes", "extra"], ["update"]),
            (5, ["single_job_hold", "owner_digest"], "wrong"),
            (
                6,
                [
                    "marstriage-ai-e1-dev-deadline",
                    "Statement",
                    2,
                    "Condition",
                    "StringEquals",
                    "aws:ResourceTag/e1-job",
                ],
                "*",
            ),
        ]:
            test = deepcopy(args)
            target = test[idx]
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.assertRaises(ValueError):
                review(*test)

    def test_locks(self):
        old, new = "1" * 32, "2" * 32
        base = dict(job_id=old, valid_until=150, watch_revision="rc8")
        token = hashlib.sha256(("e141-" + old).encode()).hexdigest()[:32]
        locks = {
            "e1-single": dict(
                base,
                name="e1-single",
                phase="SPENT",
                launch_token=token,
                admitted_at=100,
                stop_by=820,
            ),
            "e1-watch": dict(base, name="e1-watch", watch_at=90),
        }
        history = {old: dict(job_id=old, status="SUCCEEDED", outputs=13)}
        rows = {**history, **locks}
        self.assertEqual(preview_rotation(old, new, rows, locks, 900), history)
        self.assertEqual(len(rows), 3)
        for item, key, val in [
            ("e1-single", "phase", "ARMED"),
            ("e1-watch", "job_id", new),
            ("e1-watch", "valid_until", 151),
            ("e1-single", "launch_token", "wrong"),
            (old, "status", "RUNNING"),
        ]:
            changed = deepcopy(rows)
            changed[item][key] = val
            with self.assertRaises(ValueError):
                preview_rotation(old, new, changed, {k: changed[k] for k in locks}, 900)
        for change, archive, now in [
            ({new: {}}, locks, 900),
            ({"dispatcher": {}}, locks, 900),
            ({}, locks, 820),
            ({}, {}, 900),
        ]:
            with self.assertRaises(ValueError):
                preview_rotation(old, new, {**rows, **change}, archive, now)


if __name__ == "__main__":
    unittest.main()
