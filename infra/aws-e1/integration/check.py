"""Validate only the isolated E1.20 module, using the installed provider offline."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from contracts import check_candidate

if not __debug__:
    raise RuntimeError("Run without Python optimization")

HERE = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    env = dict(
        PATH=os.environ["PATH"],
        HOME=tmp,
        CHECKPOINT_DISABLE="1",
        AWS_EC2_METADATA_DISABLED="true",
        TF_IN_AUTOMATION="1",
    )
    (root / ".terraform").mkdir()
    (root / ".terraform/providers").symlink_to(
        HERE.parent / ".terraform/providers", target_is_directory=True
    )
    shutil.copy(HERE.parent / ".terraform.lock.hcl", root)
    for name in ("main.tf", "web.tf", "worker.tf", "handoff.tf", "guard.py"):
        shutil.copy(HERE / name, root)
    (root / "tests").mkdir()
    test = HERE / "tests/hold.tftest.hcl"
    shutil.copy(test, root / "tests")

    def terraform(*args):
        return subprocess.run(["terraform", *args], cwd=root, env=env, check=True)

    terraform("fmt", "-check", "-recursive")
    terraform("validate", "-no-color")
    result = subprocess.run(
        ["terraform", "test", "-verbose", "-json"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    plans = {}
    for line in result.stdout.splitlines():
        event = json.loads(line)
        if "test_plan" in event:
            plans[event["@testrun"]] = event["test_plan"]
        elif "diagnostic" in event:
            if result.returncode or event["diagnostic"]["severity"] == "warning":
                print(event["diagnostic"])
        else:
            print(event["@message"])
    if result.returncode:
        print(result.stderr)
    result.check_returncode()
    assert not plans["hold"].get("resource_changes")
    check_candidate(plans["candidate"])
