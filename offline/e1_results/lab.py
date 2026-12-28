"""Offline E1 results lab. Run only from a dedicated Python process."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "services/research_v1"
BLOCKED = []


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
        BLOCKED.append(event)
        raise PermissionError("Offline fixtures only")


def seal():
    if not __debug__:
        raise RuntimeError("Assertions required")
    sys.addaudithook(deny)
    for k in tuple(os.environ):
        if k.startswith(("AWS_", "BOTO_")):
            del os.environ[k]
    os.environ.update(
        AWS_EC2_METADATA_DISABLED="true",
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        BOTO_CONFIG=os.devnull,
    )
    for p in ("api", "inference", "inference/bundle"):
        sys.path.insert(0, str(SOURCE / p))


if __name__ == "__main__":
    seal()
    import fixtures

    if sys.argv[1:] == ["check"]:
        import unittest

        import checks

        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromModule(checks)
        )
        assert (
            not BLOCKED
            and result.testsRun
            and result.wasSuccessful()
            and not result.skipped
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "build":
        fixtures.build(Path(sys.argv[2]))
        assert not BLOCKED
    else:
        raise SystemExit("lab.py check | lab.py build NEW_DIRECTORY")
