"""Offline, disposable Terraform mock plans only."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    shutil.copy(here / "main.tf", root)
    shutil.copy(here.parents[2] / "artifacts/e1_47/observer.zip", root)
    shutil.copy(here.parent / ".terraform.lock.hcl", root)
    shutil.copyfile(here.parents[2] / "artifacts/e1_73/observer.zip", root / "e173.zip")
    test = here / "tests/hold.tftest.hcl"
    if 'mock_provider "aws"' not in test.read_text() or test.read_text().count(
        "command = plan"
    ) != test.read_text().count('run "'):
        raise RuntimeError("Expected mock plans only")
    (root / "tests").mkdir()
    shutil.copy(test, root / "tests")
    for args in [
        ["fmt", "-check", "-recursive"],
        [
            "init",
            "-input=false",
            "-backend=false",
            "-lockfile=readonly",
            "-plugin-dir=" + str(here.parent / ".terraform/providers"),
        ],
        ["validate"],
        ["test"],
    ]:
        subprocess.run(
            ["terraform", *args, "-no-color"],
            cwd=root,
            check=True,
            env=dict(
                HOME=temp,
                PATH=os.environ["PATH"],
                CHECKPOINT_DISABLE="1",
                AWS_EC2_METADATA_DISABLED="true",
            ),
        )
