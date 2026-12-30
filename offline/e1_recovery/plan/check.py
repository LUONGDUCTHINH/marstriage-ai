"""Offline contract checks for this snapshot only. No AWS clients."""

import json
import sys
from decimal import Decimal as D
from pathlib import Path

root = Path(__file__).resolve().parent
account = "0" * 12
fn = "marstriage-ai-e1-dev-batch-a-isolated"
arn = f"arn:aws:lambda:ap-southeast-2:{account}:function:{fn}"
schedule = f"arn:aws:scheduler:ap-southeast-2:{account}:schedule/{fn}-group/{fn}-relock"
topic = f"arn:aws:sns:ap-southeast-2:{account}:marstriage-ai-e1-dev-a01-passive"


def render(file):
    raw = (
        (root / file)
        .read_text()
        .replace("${account}", account)
        .replace("${topic}", topic)
    )
    assert "${" not in raw
    return json.loads(raw)


if not __debug__:
    raise RuntimeError("Assertions required")
policy = render("observer.json.tftpl")["Statement"]
allows = {
    "lambda:GetFunctionConcurrency": arn,
    "scheduler:GetSchedule": schedule,
    "sns:Publish": topic,
}
assert len(policy) == 4
for action, resource in allows.items():
    assert dict(Effect="Allow", Action=action, Resource=resource) in policy
assert dict(Effect="Deny", NotAction=list(allows), Resource="*") in policy
flow = render("snapshot.asl.json.tftpl")
states = flow["States"]
assert flow["TimeoutSeconds"] == 45
assert set(states) == {
    "ReadLimit",
    "Locked",
    "ReadSchedule",
    "Baseline",
    "Observed",
    "Alert",
    "Incident",
    "NoReceipt",
}
tasks = {k: v["Resource"] for k, v in states.items() if v["Type"] == "Task"}
assert tasks == {
    "ReadLimit": "arn:aws:states:::aws-sdk:lambda:getFunctionConcurrency",
    "ReadSchedule": "arn:aws:states:::aws-sdk:scheduler:getSchedule",
    "Alert": "arn:aws:states:::sns:publish",
}
assert states["ReadLimit"]["Parameters"] == {"FunctionName": arn}
assert states["ReadSchedule"]["Parameters"] == dict(
    Name=fn + "-relock", GroupName=fn + "-group"
)
assert states["Alert"]["Parameters"] == dict(
    TopicArn=topic, Message="A01 HOLD - snapshot mismatch or read failure. Investigate."
)
for k in tasks:
    task = states[k]
    assert set(task) == {
        "Type",
        "Resource",
        "Parameters",
        "Next",
        "TimeoutSeconds",
        "Catch",
    }
    assert task["TimeoutSeconds"] == 10
    assert task["Catch"][0]["ErrorEquals"] == ["States.ALL"]


def matches(rule, obj):
    for field in rule["Variable"].split(".")[1:]:
        if not isinstance(obj, dict) or field not in obj:
            return False
        obj = obj[field]
    if "IsPresent" in rule:
        return rule["IsPresent"]
    if "NumericEquals" in rule:
        return type(obj) in (float, int) and obj == rule["NumericEquals"]
    return obj == rule["StringEquals"]


def simulate(limit, sched, errors=()):
    data = None
    name = flow["StartAt"]
    for step in range(1, 7):
        s = states[name]
        if s["Type"] == "Task":
            data = {"ReadLimit": limit, "ReadSchedule": sched, "Alert": {}}[name]
            name = s["Catch"][0]["Next"] if name in errors else s["Next"]
        elif s["Type"] == "Choice":
            (rule,) = s["Choices"]
            name = (
                rule["Next"]
                if all(matches(r, data) for r in rule["And"])
                else s["Default"]
            )
        else:
            assert s["Type"] == ("Pass" if name == "Observed" else "Fail")
            return name, step
    raise AssertionError("Unexpected path length")


target = dict(
    Arn="arn:aws:scheduler:::aws-sdk:lambda:putFunctionConcurrency",
    Input=json.dumps(
        dict(FunctionName=arn, ReservedConcurrentExecutions=0), separators=(",", ":")
    ),
    RoleArn=f"arn:aws:iam::{account}:role/{fn}-scheduler",
    RetryPolicy=dict(MaximumEventAgeInSeconds=60, MaximumRetryAttempts=0),
)
ok = dict(State="DISABLED", Target=target)
zero = dict(ReservedConcurrentExecutions=0)
assert simulate(zero, ok) == ("Observed", 5)
for bad in [{}, *[dict(ReservedConcurrentExecutions=v) for v in (1, False, None, "0")]]:
    assert simulate(bad, ok) == ("Incident", 4)
for bad in [
    {},
    dict(ok, State="ENABLED"),
    dict(State="DISABLED"),
    *[dict(ok, Target=dict(target, **{k: "unexpected"})) for k in target],
    *[
        dict(
            ok,
            Target=dict(
                target,
                RetryPolicy={
                    k: 1,
                    **{j: v for j, v in target["RetryPolicy"].items() if j != k},
                },
            ),
        )
        for k in target["RetryPolicy"]
    ],
]:
    assert simulate(zero, bad) == ("Incident", 6)
    assert simulate(zero, bad, ["Alert"]) == ("NoReceipt", 6)
for action, length in [("ReadLimit", 3), ("ReadSchedule", 5)]:
    assert simulate(zero, ok, [action]) == ("Incident", length)
    assert simulate(zero, ok, [action, "Alert"]) == ("NoReceipt", length)
print(
    "PASS policy, tasks, baseline, 5 bad limits, 9 bad schedules x 2, 4 read failures"
)

rates = {
    "StateTransition": D("0.000025"),
    "Requests-Tier1": D("0.0000005"),
    "DeliveryAttempts-SMTP": D("0.000020"),
    "WriteRequestUnits": D("0.00000071"),
    "ReadRequestUnits": D("0.0000001425"),
    "TimedStorage-ByteHrs": D("0.285"),
}
if len(sys.argv) == 2:
    for i, keys in enumerate([list(rates)[3:], list(rates)[:1], list(rates)[1:3]]):
        price = json.loads((Path(sys.argv[1]) / f"{i}.json").read_text())
        for key in keys:
            paid = [
                D(dim["pricePerUnit"]["USD"])
                for sku, p in price["products"].items()
                if p["attributes"]["usagetype"] == "APS2-" + key
                for term in price["terms"]["OnDemand"][sku].values()
                for dim in term["priceDimensions"].values()
            ]
            assert max(paid) == rates[key]
    print("PASS Sydney price snapshots")
step, publish, mail, write, read, storage = rates.values()
window = 214 * step + 11 * (publish + mail) + 3 * write + 2 * read
print(
    "USD snapshot",
    5 * step,
    "alert",
    6 * step + publish,
    "with email",
    6 * step + publish + mail,
)
print("USD hypothetical windows 1/10/100", window, window * 10, window * 100)
print("USD 1 MiB/month", storage / 1024)
