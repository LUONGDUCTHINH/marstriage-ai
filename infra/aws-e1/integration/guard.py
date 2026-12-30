"""ECS entrypoint for the pinned RC8 image. Fail before loading any SDK."""

import ctypes
import os
import sys
import tempfile
from pathlib import Path


def require(ok, message):
    if not ok:
        raise SystemExit("RC8 guard: " + message)


def main():
    require(sys.argv == ["-c", "rc8-worker"], "unexpected command")
    require(
        not any(
            os.environ.get(name)
            for name in ("PYTHONPATH", "PYTHONHOME", "LD_PRELOAD", "LD_LIBRARY_PATH")
        ),
        "unexpected runtime environment",
    )
    require(
        os.getresuid() == (10001,) * 3
        and 0 not in os.getgroups()
        and os.getresgid() == (10001,) * 3,
        "unexpected identity",
    )
    require(os.statvfs("/").f_flag & os.ST_RDONLY, "writable root")
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    # PR_SET_NO_NEW_PRIVS and PR_GET_NO_NEW_PRIVS, inherited across exec.
    require(
        prctl(38, 1, 0, 0, 0) == 0 and prctl(39, 0, 0, 0, 0) == 1,
        "cannot enforce no-new-privileges",
    )
    status = dict(
        line.split(":", 1)
        for line in Path("/proc/self/status").read_text().splitlines()
    )
    require(status["NoNewPrivs"].strip() == "1", "NoNewPrivs not confirmed")
    for field in ("CapEff", "CapPrm", "CapInh", "CapBnd", "CapAmb"):
        require(int(status[field], 16) == 0, "unexpected " + field)
    require(os.environ.get("MAX_MESSAGES") == "1", "one message only")
    os.umask(0o077)
    scratch = os.statvfs("/dev/shm")
    require(
        scratch.f_bavail * scratch.f_frsize >= 32 * 1024 * 1024, "insufficient scratch"
    )
    home = tempfile.mkdtemp(dir="/dev/shm", prefix="e1-")
    os.environ.update(HOME=home, TMPDIR=home, TMP=home, TEMP=home)
    print(
        "RC8 guard passed: uid=10001 NoNewPrivs=1 caps=0 root=ro",
        flush=True,
        file=sys.stderr,
    )
    os.execv("/usr/local/bin/python", ["python", "-sB", "/app/queue_worker.py"])


if __name__ == "__main__":
    main()
