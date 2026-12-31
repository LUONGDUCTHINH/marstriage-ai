"""Build a static CloudFront page. Leave the loopback bundle untouched."""

import base64
import hashlib
import re

from build import FRONT, build
from candidate import configuration

ORIGIN = "https://d26odsqopteic0.cloudfront.net"


def production():
    config = configuration()
    config.pop("approvedJob")
    config.update(frontendOrigin=ORIGIN, runtime="ON_DEMAND")
    if set(config) != {
        "runtime",
        "frontendOrigin",
        "clientId",
        "issuerOrigin",
        "apiOrigin",
        "bucketOrigin",
    }:
        raise ValueError("Unexpected public settings")
    page = build(config, window=True, demand=True)
    page = page.replace(
        '<p><a href="/" style="color:var(--orange)">← Trở về Local</a></p>',
        "<p>Chọn ảnh PNG hoặc JPEG. Cần tài khoản được cấp quyền để phân tích.</p>",
    )
    (script,) = re.findall(r"<script>(.*?)</script>", page, re.S)
    check = "frontendOrigin==='http://localhost:5173'"
    if script.count(check) != 1:
        raise ValueError("Unexpected origin guard")
    pinned = script.replace(check, f"frontendOrigin==='{ORIGIN}'")

    def digest(js):
        return base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()

    page = page.replace(script, pinned).replace(digest(script), digest(pinned))
    if (
        "sha256-" + digest(pinned) not in page
        or "localhost" in page
        or "Trở về Local" in page
    ):
        raise ValueError("Invalid production page")
    return page


if __name__ == "__main__":
    dest = FRONT.parents[1] / "artifacts/e1_74/index.html"
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(production(), encoding="utf-8")
