"""Launch an isolated E1 simulator with disposable SQLite and private test evidence."""

import sqlite3
import tempfile
from pathlib import Path

if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_local import ROOT, exercise

    evidence = ROOT / "artifacts/e1_19"
    evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="e1-mock-", dir=evidence) as temp:
        home = Path(temp)
        output = Path(tempfile.mkdtemp(prefix="ui-", dir=evidence))
        print(output, flush=True)
        (home / "shots").symlink_to(output, target_is_directory=True)
        exercise(home, "cloud-test.cjs")
        database = home / "Library/Application Support/MARSTRIAGE-AI/reviews.sqlite3"
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
            for table in ("predictions", "reviews", "events"):
                assert db.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0
        print("PASS no mock rows in Local SQLite")
