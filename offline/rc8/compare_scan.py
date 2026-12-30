"""Account for each package finding without suppressing unresolved advisories."""

import json
import sys
from collections import Counter
from pathlib import Path


def read(path, expected):
    report = json.loads(path.read_bytes())
    if report["Metadata"]["ImageID"] != expected:
        raise ValueError("Wrong image scanned")
    rows = [v for r in report["Results"] for v in r.get("Vulnerabilities", [])]
    high = {
        (v["VulnerabilityID"], v["PkgName"]) for v in rows if v["Severity"] == "HIGH"
    }
    totals = Counter(v["Severity"] for v in rows)
    totals["SECRET"] = sum(len(r.get("Secrets", [])) for r in report["Results"])
    return high, totals


def main(out):
    before, old = read(
        Path("artifacts/e1_24/rc7.json"),
        "sha256:55d43dc0cb3eae1a776f93c9a412fda6751058fb3a705534017176902d25d356",
    )
    after, new = read(out / "trivy.json", (out / "image-id.txt").read_text().strip())
    summary = dict(
        rc7=old,
        rc8=new,
        removed=sorted(before - after),
        added=sorted(after - before),
        remaining=sorted(before & after),
    )
    (out / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(old, new, summary["removed"], summary["added"])
    if (
        new["SECRET"]
        or new["CRITICAL"]
        or after - before
        or any(
            k in {"passwd", "login.defs", "setuptools", "transformers"}
            for _, k in after
        )
    ):
        raise SystemExit("Security regression or unresolved target. HOLD.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
