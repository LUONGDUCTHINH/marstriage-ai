"""E1.64 offline rehearsal only. Never import AWS clients or emit executable requests."""

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "artifacts"


def need(ok):
    if not ok:
        raise ValueError("HOLD: incomplete or inconsistent evidence")


def job_pair(old, new):
    need(old != new and all(re.fullmatch("[a-f0-9]{32}", x) for x in (old, new)))


def preview_rotation(old, new, rows, archived, now):
    """Compare synthetic consistent reads against immutable archive before removal."""
    job_pair(old, new)
    single, watch = rows["e1-single"], rows["e1-watch"]
    need(archived == {"e1-single": single, "e1-watch": watch})
    need(rows[old]["status"] == "SUCCEEDED" and rows[old]["job_id"] == old)
    need(new not in rows and "dispatcher" not in rows)
    for name in ("e1-single", "e1-watch"):
        need(rows[name]["name"] == name and rows[name]["job_id"] == old)
    need(single["phase"] == "SPENT" and "phase" not in watch)
    need(
        single["launch_token"]
        == hashlib.sha256(("e141-" + old).encode()).hexdigest()[:32]
    )
    need(
        single["watch_revision"] and single["watch_revision"] == watch["watch_revision"]
    )
    need(
        0
        < watch["watch_at"]
        <= single["admitted_at"]
        < single["valid_until"]
        == watch["valid_until"]
        < now
    )
    need(single["admitted_at"] + 720 == single["stop_by"] < now)
    return {k: v for k, v in rows.items() if k not in archived}


def review(live, extra, plan, sim, before, after, policies):
    old = before["single_job_hold"]["job"]
    new = after["single_job_hold"]["job"]
    job_pair(old, new)
    expected = deepcopy(before)
    expected["single_job_hold"]["job"] = new
    need(
        expected == after
        and set(after)
        == {
            "cloud_candidate",
            "gateway_phase",
            "expected_account_id",
            "single_job_hold",
        }
    )
    need(
        live["account_match"] is True and live["tasks"] == {"RUNNING": 0, "PENDING": 0}
    )
    need(len(live["queue"]) == 3 and set(live["queue"].values()) == {"0"})
    need(live["observer"]["state"] == "DISABLED" and live["observer"]["old_job"])
    for role in ("review-api", "dispatcher", "deadline"):
        f = live["lambda"][role]
        need(
            f["concurrency"] == f["mappings"] == 0
            and f["enabled"] == "false"
            and f["old_job"]
            and f["package"]
            and f["owner_ok"]
        )
    c = live["control"]
    need(
        c["job"] == "SUCCEEDED"
        and c["dispatcher"]["present"] is False
        and extra["TTL"] == "DISABLED"
    )
    for k, phase in [("e1-single", "SPENT"), ("e1-watch", None)]:
        need(
            c[k] == dict(present=True, old_job=True, phase=phase)
            and extra[k] == dict(expired=True, phase=phase)
        )
    need(
        plan["exit"] == 2
        and plan["unchanged_backend"]
        and plan["drift"] == 0
        and plan["new_job_unused"]
    )
    prefix = "module.activation.aws_"
    changes = {
        f"aws_lambda_function.{role}": ["update"] for role in ("api", "dispatcher")
    }
    for name in (
        'cloudwatch_event_target.watch["one"]',
        'lambda_function.watch["one"]',
        'iam_role_policy.dispatch["one"]',
        'iam_role_policy.watch["one"]',
        'iam_role_policy.pin["review-api"]',
        'iam_role_policy.pin["worker-task"]',
    ):
        changes[prefix + name] = ["update"]
    for route in ("complete", "results", "status"):
        changes[prefix + f'lambda_permission.job["{route}"]'] = ["delete", "create"]
    need(plan["changes"] == changes)
    need(
        sim
        == {
            key: dict(decision="implicitDeny", missing=[])
            for key in (
                "dispatcher ecs:RunTask",
                "dispatcher ecs:StopTask",
                "deadline ecs:StopTask",
            )
        }
    )
    # Compare only exact expected condition values. No widening of resources/actions.
    deny = (0, "ForAnyValue:StringNotEquals", "dynamodb:LeadingKeys")
    stop = "aws:ResourceTag/e1-job"
    run = "aws:RequestTag/e1-job"
    pins = {
        "review-api": [deny],
        "worker-task": [deny],
        "deadline": [(2, "StringEquals", stop)],
        "dispatcher": [
            (0, "StringEquals", run),
            (4, "StringEquals", stop),
            (5, "StringEquals", run),
            (9, "ForAllValues:StringEquals", "dynamodb:LeadingKeys"),
        ],
    }
    proposed = deepcopy(policies)
    need(len(policies) == 4 and new not in json.dumps(policies))
    for role, entries in pins.items():
        need(live["iam_pins"][role] is True)
        statements = proposed["marstriage-ai-e1-dev-" + role]["Statement"]
        for index, op, key in entries:
            condition = statements[index]["Condition"][op]
            need(condition[key] == ([old] if key.startswith("dynamodb") else old))
            condition[key] = [new] if key.startswith("dynamodb") else new
    need(old not in json.dumps(proposed) and json.dumps(proposed).count(new) == 7)
    return "HOLD | historical snapshots only | 2 stale locks | 8 updates + 3 replacements | 7 expected IAM pin edits | 3 implicit denies"


def snapshots():
    return [
        json.loads((ROOT / (name + ".json")).read_text())
        for name in (
            "e1_63/live",
            "e1_63/extra",
            "e1_63/next",
            "e1_63/sim-context",
            "e1_59/open.tfvars",
            "e1_63/next.hold.tfvars",
            "e1_59/policies",
        )
    ]


if __name__ == "__main__":
    print(review(*snapshots()))
