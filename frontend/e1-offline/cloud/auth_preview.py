"""Private, loopback-only Cognito connection check. No application API."""

import argparse
import base64
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from candidate import HOST, configuration

HERE = Path(__file__).resolve().parent


def render(allow_login=False):
    cfg = configuration()
    public = {k: cfg[k] for k in ("frontendOrigin", "issuerOrigin", "clientId")}
    script = "document.getElementById('login').disabled=true;history.replaceState(null,'','/');"
    connect = "'none'"
    if allow_login:
        connect = public["issuerOrigin"]
        script = (
            "const settings="
            + json.dumps(public)
            + ";\n"
            + (HERE / "cognito.js").read_text()
            + "\n"
            + (HERE / "auth_preview.js").read_text()
        )
    sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = f"default-src 'none'; script-src 'sha256-{sha}'; style-src 'unsafe-inline'; connect-src {connect}; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    status = (
        "Chỉ kiểm tra đăng nhập. Không gửi ảnh hoặc tạo job."
        if allow_login
        else "Đăng nhập đang khóa. Không có kết nối đến AWS."
    )
    page = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>MARSTRIAGE AI · Kết nối Cognito</title>
    <style>body{{background:#111518;color:#f7f5ef;font:16px/1.55 system-ui;margin:0}}
    main{{max-width:38rem;margin:12vh auto;padding:2rem}}strong{{color:#ff9467;letter-spacing:.12em}}
    section{{border:1px solid #384145;border-radius:16px;background:#1a2023;padding:1.5rem}}
    button{{padding:.9rem 1.2rem;border:none;border-radius:8px;background:#ff9467;color:#15191b;font-weight:bold}}
    button:disabled{{opacity:.55}}small{{color:#8ee2c4}}p{{min-height:3em}}</style></head>
    <body><main><strong>MARSTRIAGE AI</strong><h1>Kết nối Cognito</h1>
    <section><small>SYDNEY · RUNTIME HOLD</small><p role="status" id="status">{status}</p>
    <button disabled id="login">Đăng nhập AWS Cognito</button>
    <button hidden id="logout">Đăng xuất</button></section></main><script>{script}</script></body></html>"""
    return page.encode(), policy


def callback(allow_login=False):
    body, policy = render(allow_login)

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get_all("Host") != [HOST] or self.path.partition("?")[
                0
            ] not in ("/", "/auth/callback"):
                self.send_error(404)
                return
            self.send_response(200)
            for key, value in {
                "Content-Type": "text/html; charset=utf-8",
                "Content-Security-Policy": policy,
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            }.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

    return Handler


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cognito-only", action="store_true")
    with ThreadingHTTPServer(
        ("127.0.0.1", 5173), callback(parser.parse_args().cognito_only)
    ) as server:
        server.serve_forever()
