"""Run with the project Python. Exercise a backup and a restored profile in a disposable HOME."""

import hashlib
import json
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
# When run by the packaged interpreter, keep the test driver outside the install.
RUNTIME = Path(sys.executable).parents[1]
if RUNTIME.name == "runtime" and (RUNTIME.parent / "integrity.json").is_file():
    ROOT = RUNTIME.parent
    TARGET = ROOT / "frontend/e1-offline/local"
else:
    ROOT = HERE.parents[2]
    TARGET = HERE
SAMPLE = (
    ROOT
    / "artifacts/aws_e1/runtime_testing/e1_10_1/20261228T031156Z_qh2tfqvz/fixtures/assets/input_resized.png"
)


def exercise(home, script, *options):
    env = dict(HOME=str(home), PATH="/bin:/usr/bin", TMPDIR=str(home))
    command = (
        [ROOT / "Start-E1.command", "--no-browser"]
        if TARGET != HERE
        else [sys.executable, "-IB", HERE / "server.py"]
    )
    proc = subprocess.Popen(
        [*command, *options],
        stdout=subprocess.PIPE,
        env=env,
    )
    try:
        url = re.search(rb"http://127\.0\.0\.1:[0-9]+", proc.stdout.readline())
        if not url:
            raise RuntimeError("Local server failed to start")
        subprocess.run(
            ["node", HERE / script, url[0].decode(), home, SAMPLE],
            check=True,
            timeout=150,
        )
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
        if proc.wait(timeout=20):
            raise RuntimeError("Server did not exit cleanly")


def run(home):
    with Image.open(SAMPLE) as image:
        image.convert("RGB").save(home / "input.jpg")
        image.crop((0, 0, 200, 128)).save(home / "wide.png")
    exercise(home, "test.cjs")

    def cli(*args):
        command = (
            [ROOT / "Backup.command"]
            if TARGET != HERE
            else [sys.executable, "-IB", HERE / "backup.py"]
        )
        result = subprocess.run(
            [*command, *args],
            env=dict(HOME=str(home), PATH="/bin:/usr/bin", TMPDIR=str(home)),
            check=True,
            stdout=subprocess.PIPE,
            timeout=120,
        )
        return json.loads(result.stdout)

    profile = home / "restored"
    archive = home / "history.zip"
    original = home / "Library/Application Support/MARSTRIAGE-AI/reviews.sqlite3"
    initial = hashlib.sha256(original.read_bytes()).digest()
    # The deliberately damaged browser response follows a valid fourth server commit.
    before = cli("backup", archive)
    assert before["counts"] == {"jobs": 4, "events": 1, "corrections": 1}
    verified = cli("verify", archive)
    restored = cli("restore", archive, profile)
    assert before == verified == restored
    exercise(home, "history-test.cjs", "--profile", profile)
    final = cli("backup", home / "final.zip", "--database", profile / "reviews.sqlite3")
    assert final["counts"] == {"jobs": 4, "events": 3, "corrections": 1}
    assert hashlib.sha256(original.read_bytes()).digest() == initial
    print(
        "PASS restored profile writable, original unchanged, all three decisions validated"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="e1-test-") as root:
        run(Path(root))
