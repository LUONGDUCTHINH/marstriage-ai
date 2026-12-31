"""Build only the offline browser target. No credentials or live configuration."""

import base64
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONT = HERE.parent
OUT = FRONT.parents[1] / "artifacts/e1_40"
CONFIG = {
    "approvedJob": "3" * 32,
    "frontendOrigin": "http://localhost:5173",
    "issuerOrigin": "https://login.invalid",
    "clientId": "offline",
    "apiOrigin": "https://api.invalid",
    "bucketOrigin": "https://objects.invalid",
}


def build(config=None, *, window=False, demand=False):
    config = CONFIG if config is None else config
    script = "\n".join(
        (FRONT / file).read_text()
        for file in (
            "view.js",
            "local/aws_bridge.js",
            "cloud/cognito.js",
            "local/preview.js",
            *(("cloud/draft.js",) if window else ()),
            "cloud/demand.js"
            if demand
            else "cloud/window.js"
            if window
            else "cloud/client.js",
        )
    )
    hosts = " ".join(config[k] for k in ("issuerOrigin", "apiOrigin", "bucketOrigin"))
    if config.get("claimToken"):
        hosts = "'self' " + hosts
    panel = """<section id="localInput">
    <div class="row"><div><small>COGNITO · PKCE</small><h2>Phiên thử nghiệm</h2></div>
    <button id="login">Đăng nhập mô phỏng</button>
    <button id="logout" hidden>Đăng xuất</button></div>
    <input hidden id="image" type="file" accept="image/png,image/jpeg">
    <div class="row"><button id="selectImage" hidden>Chọn ảnh</button>
    <span id="fileName"></span><button id="submitJob" disabled>Phân tích</button></div>
    <code id="jobId"></code></section>"""
    if window:
        panel = panel.replace(
            '<code id="jobId">',
            '<img hidden id="preview" width="240" alt="Vùng ảnh gửi tới AWS"><code id="jobId">',
        )
        panel = panel.replace("Phiên thử nghiệm", "Phân tích một ảnh").replace(
            ">Phân tích</button>", ">Phân tích AI</button>"
        )
        panel = panel.replace(
            "</section>",
            '<p><a href="/" style="color:var(--orange)">← Trở về Local</a></p></section>',
        )
    if config.get("runtime") == "HOLD":
        panel = panel.replace('id="login"', 'id="login" disabled').replace(
            "Đăng nhập mô phỏng", "Đăng nhập đang khóa"
        )
    style = (
        (FRONT / "view.css").read_text()
        + """
    #localInput .row{flex-wrap:wrap;margin:8px 0}
    #fileName,#jobId{overflow-wrap:anywhere}
    #login,#submitJob:enabled{background:var(--orange);color:#171b1e;font-weight:700}
    #localInput button:disabled{opacity:.5}"""
    )
    return (
        (FRONT / "page.html")
        .read_text()
        .replace("<head>", '<head><meta name="referrer" content="no-referrer">')
        .replace("connect-src 'none'", "connect-src " + hosts)
        .replace("STYLE_HERE", style)
        .replace("<!--LOCAL_INPUT-->", panel)
        .replace("REVIEW_HERE", "")
        .replace(
            "SCRIPT_HASH",
            base64.b64encode(hashlib.sha256(script.encode()).digest()).decode(),
        )
        .replace("JS_HERE", script)
        .replace("DATA_HERE", json.dumps(config))
    )


if __name__ == "__main__":
    OUT.mkdir(mode=0o700, exist_ok=True)
    (OUT / "index.html").write_text(build())
