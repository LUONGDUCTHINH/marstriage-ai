"""Only a synthetic fixture and local SQLite are reachable from these workers."""

import os
import sys
import time
from pathlib import Path


def audit(event, args):
    if event.startswith(
        (
            "socket.",
            "subprocess.",
            "os.system",
            "os.exec",
            "os.spawn",
            "os.fork",
            "os.posix_spawn",
        )
    ):
        raise PermissionError("Offline worker")
    if event == "open" and isinstance(args[0], str) and ".aws" in Path(args[0]).parts:
        raise PermissionError("No credentials")


def main():
    sys.addaudithook(audit)
    if not sys.flags.isolated or not Path.cwd().name.startswith("mock-a01-"):
        raise SystemExit(2)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import model

    os.umask(0o077)
    if sys.argv[1:] == ["watch"]:
        while True:
            model.observe()
            time.sleep(0.015)
    elif sys.argv[1:] == ["fallback"]:
        model.fallback()
    elif sys.argv[1:] == ["guard"]:
        for event in ("socket.connect", "subprocess.Popen", "open"):
            try:
                sys.audit(event, ".aws/config")
            except PermissionError:
                continue
            raise SystemExit(3)
    elif sys.argv[1] == "run":
        try:
            print(model.attempt(fault=sys.argv[2]), flush=True)
        except model.Stop:
            print("STOPPED", flush=True)
    else:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
