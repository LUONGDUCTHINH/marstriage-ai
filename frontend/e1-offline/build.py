"""Build one offline HTML file from the fixed E1.10.1 evidence set."""

import base64
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = (
    HERE.parents[1]
    / "artifacts/aws_e1/runtime_testing/e1_10_1/20261228T031156Z_qh2tfqvz"
)
PIN = "96a6e9f0469f856c70c2d0fedd9fbabfb5cc0e19bfc92dfd39802911e0b4e9ee"


def checked(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Fixture mismatch: {path.name}")
    return raw


def build():
    files = {}
    for line in checked(SOURCE / "SHA256SUMS.txt", PIN).decode().splitlines():
        digest, name = line.split("  ", 1)
        if name.startswith("fixtures/"):
            files[name[9:]] = checked(SOURCE / name, digest)
    assets = {
        Path(k).name: base64.b64encode(v).decode()
        for k, v in files.items()
        if k.startswith("assets/")
    }
    responses = {
        Path(k).stem: json.loads(v)
        for k, v in files.items()
        if k.startswith("responses/")
    }
    if len(assets) != 13 or len(responses) != 10:
        raise ValueError("Unexpected inventory")
    # Only include the public synthetic responses. Never embed job or marker records.
    payload = json.dumps(
        dict(assets=assets, responses=responses), separators=(",", ":")
    ).replace("<", r"\u003c")
    digest = hashlib.sha256(payload.encode()).hexdigest()
    js = (HERE / "view.js").read_text().replace("PAYLOAD_SHA", digest)
    js += "\n" + (HERE / "review.js").read_text()
    script_hash = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    return (
        (HERE / "page.html")
        .read_text()
        .replace(
            "STYLE_HERE",
            (HERE / "view.css").read_text() + (HERE / "review.css").read_text(),
        )
        .replace("REVIEW_HERE", (HERE / "review.html").read_text())
        .replace("SCRIPT_HASH", script_hash)
        .replace("JS_HERE", js)
        .replace("DATA_HERE", payload)
    )


if __name__ == "__main__":
    html = build()
    with Path(sys.argv[1]).open("x", encoding="utf-8") as output:
        output.write(html)
