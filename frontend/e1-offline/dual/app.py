"""E1.62 loopback. The command-line launcher can only serve HOLD."""

import base64
import hashlib
import io
import re
import secrets
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from threading import Lock, Thread

HERE = Path(__file__).resolve().parent
FRONT = HERE.parent
sys.path[:0] = [str(FRONT / "local"), str(FRONT / "cloud")]
import demo  # noqa: E402
import server  # noqa: E402
from build import build  # noqa: E402

ORIGIN = "http://localhost:5173"


def layout(page, cloud, state):
    current = ' aria-current="page"'
    nav = f'''<nav class="switch" aria-label="Chế độ phân tích">
    <a href="/"{"" if cloud else current}>Local</a>
    <a href="/aws"{current if cloud else ""}>AWS Cloud <em>{state}</em></a></nav>'''
    return page.replace(
        '<div class="system">', nav + '<div class="system">', 1
    ).replace("</style>", (HERE / "dual.css").read_text() + "</style>", 1)


def held(saved):
    script = (
        (FRONT / "local/preview.js").read_text() + "\n" + (HERE / "hold.js").read_text()
    )
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    base = (FRONT / "page.html").read_text().split("<main")[0]
    base = (
        base.replace("SCRIPT_HASH", digest)
        .replace("STYLE_HERE", (FRONT / "view.css").read_text())
        .replace("Ngoại tuyến", "Sydney")
    )
    evidence = ""
    if "/E1.59-results.zip" in saved:
        with zipfile.ZipFile(io.BytesIO(saved["/E1.59-results.zip"][0])) as z:
            img = base64.b64encode(z.read("overlay.png")).decode()
        evidence = f"""<aside><small>E1.59 · KẾT QUẢ ĐÃ LƯU</small>
        <h2>Ảnh mẫu trên AWS Fargate</h2><img src="data:image/png;base64,{img}" alt="Lớp phủ của ảnh tổng hợp đã xử lý tại Sydney">
        <div class="stats"><div><b>13/13</b><span>Tệp đã xác minh</span></div><div><b>31,18 s</b><span>Thời gian chạy</span></div><div><b>1</b><span>Task</span></div></div>
        <p>Phiên trước có hỗ trợ xác nhận tải ảnh từ Mac.</p>
        <a href="/E1.59.html" target="_blank" rel="noopener">Xem kết quả tương tác ↗</a></aside>"""
    body = (
        """<main class="wrap"><div class="intro"><small>AWS CLOUD　/　AP-SOUTHEAST-2</small>
    <h1>Phân tích địa hình Sao Hỏa</h1></div><section id="hold"><div>
    <small>RUNTIME HOLD</small><h2>Xem trước ảnh</h2>
    <p>Ảnh chỉ hiển thị trên máy. AWS đang khóa. Khi mở phiên mới, hãy chọn lại ảnh trước khi đăng nhập Cognito.</p>
    <input hidden id="holdImage" type="file" accept="image/png,image/jpeg">
    <button id="holdPick">Chọn ảnh xem trước</button>
    <p id="holdCaption" role="status"></p><img hidden id="holdPreview" alt="Vùng ảnh vuông trên máy">
    <a class="back" href="/">Phân tích ở Local</a><p><a href="/architecture.svg" target="_blank" rel="noopener">Sơ đồ kiến trúc ↗</a></p>
    </div>"""
        + evidence
        + f"</section></main><script>{script}</script></body></html>"
    )
    return layout(base + body, True, "HOLD").encode()


def cloud_html(cfg):
    if cfg["frontendOrigin"] != ORIGIN or not cfg.get("claimToken"):
        raise ValueError("Missing controller")
    rehearsal = cfg["runtime"] == "REHEARSAL"
    if not rehearsal and cfg["runtime"] != "ONE_JOB":
        raise ValueError("HOLD")
    page = build(cfg, window=True)
    return layout(page, True, "TEST" if rehearsal else "1 ảnh").encode()


class Receipt:
    def __init__(self, pipe, deadline, gate):
        self.pipe = pipe
        self.deadline = deadline
        self.gate = gate
        self.secret = secrets.token_hex(32)
        self.confirmed = Lock()
        self.message = b'{"status":"VERIFYING"}'

    def confirm(self, data):
        if not (
            self.gate.locked()
            and time.time() * 1000 < self.deadline
            and re.fullmatch(rb"[!-~]{0,1024}", data)
            and data != b"null"
            and self.confirmed.acquire(blocking=False)
        ):
            return False
        try:
            self.pipe.send_bytes(data)
            Thread(target=self.receive, daemon=True).start()
            return True
        except OSError:
            return False

    def receive(self):
        try:
            first = self.pipe.recv_bytes(128)
            if first != b'{"status":"UPLOADED"}':
                raise ValueError()
            self.message = first
            self.message = self.pipe.recv_bytes(24 * 1024 * 1024)
        except (OSError, EOFError, ValueError):
            self.message = b'{"status":"FAILED"}'
        finally:
            self.pipe.close()


class Handler(server.Handler):
    def do_POST(self):
        if self.path not in ("/confirm", "/outcome"):
            return super().do_POST()
        relay = getattr(self.server, "relay", None)
        if relay is None:
            return self.reply(404)
        if (
            not self.valid_host()
            or self.headers.get_all("Origin") != [server.origin]
            or self.headers.get_all("X-E1-Session") != [server.TOKEN]
            or self.headers.get_all("X-E1-Receipt") != [relay.secret]
            or self.headers.get_all("Content-Type") != ["text/plain"]
            or "Transfer-Encoding" in self.headers
        ):
            return self.reply(403)
        lengths = self.headers.get_all("Content-Length") or []
        if (
            len(lengths) != 1
            or not re.fullmatch("[0-9]{1,4}", lengths[0])
            or int(lengths[0]) > 1024
        ):
            return self.reply(400)
        data = self.rfile.read(int(lengths[0]))
        if len(data) != int(lengths[0]):
            return self.reply(400)
        if self.path == "/confirm":
            return self.reply(202 if relay.confirm(data) else 409)
        if data or not relay.confirmed.locked():
            return self.reply(409)
        return self.reply(200, relay.message, "application/json")

    def do_GET(self):
        if not self.valid_host():
            return self.reply(403)
        path = self.path.split("?")[0]
        if path in ("/aws", "/auth/callback", "/"):
            opened = self.server.window_open()
            if path == "/":
                body = self.server.local_open if opened else self.server.local_hold
            elif opened:
                body = self.server.active_page
            elif path == "/aws":
                body = self.server.held_page
            else:
                return self.reply(404)
            return self.reply(200, body, "text/html; charset=utf-8")
        if path.startswith("/mock/"):
            return self.reply(404)
        return super().do_GET()

    def mock(self):
        return self.reply(404)


def serve(cfg=None, pipe=None, open_browser=False, *, demand=False):
    server.seal()
    import history

    server.history = history
    server.origin = ORIGIN
    server.database = (
        Path.home() / "Library/Application Support/MARSTRIAGE-AI/reviews.sqlite3"
    )
    history.prepare(server.database)
    with server.Server((server.HOST, 5173), Handler) as httpd:
        httpd.saved = demo.evidence()
        httpd.saved["/architecture.svg"] = (
            (FRONT / "local/architecture.svg").read_bytes(),
            "image/svg+xml",
        )
        httpd.held_page = held(httpd.saved)
        local = server.page(True, "/E1.59.html" in httpd.saved).decode()
        httpd.local_hold = layout(local, False, "HOLD").encode()
        httpd.window_open = lambda: False
        if demand:
            if cfg is not None or pipe is not None:
                raise ValueError("Conflicting modes")
            from candidate import configuration

            settings = configuration()
            settings.pop("approvedJob")
            settings["runtime"] = "ON_DEMAND"
            httpd.active_page = layout(
                build(settings, window=True, demand=True), True, "On-demand"
            ).encode()
            httpd.local_open = layout(local, False, "On-demand").encode()
            httpd.window_open = lambda: True
        elif cfg is not None:
            if (
                pipe is None
                or cfg["runtime"] != "ONE_JOB"
                or not re.fullmatch("[a-f0-9]{32}", cfg["approvedJob"])
            ):
                raise ValueError("Missing approval")
            deadline = cfg["startBefore"]
            gate = Lock()

            if cfg.get("controllerReceipt"):
                httpd.relay = Receipt(pipe, deadline, gate)

            def available():
                return not gate.locked() and 0 < deadline - time.time() * 1000 <= 300000

            def claim(data):
                if not available() or not gate.acquire(blocking=False):
                    return False
                try:
                    pipe.send_bytes(data)
                    return True
                except (BrokenPipeError, OSError):
                    return False
                finally:
                    if not cfg.get("controllerReceipt"):
                        pipe.close()

            httpd.active_page = cloud_html(dict(cfg, claimToken=server.TOKEN))
            httpd.local_open = layout(
                server.page(True, "/E1.59.html" in httpd.saved, True).decode(),
                False,
                "1 ảnh",
            ).encode()
            httpd.claim = claim
            httpd.window_open = available
        print(
            "E1.62",
            ORIGIN,
            "ON_DEMAND" if demand else "HOLD" if cfg is None else "ONE_JOB",
            flush=True,
        )
        if open_browser:
            subprocess.run(["/usr/bin/open", ORIGIN], check=False)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--open"]):
        raise SystemExit("HOLD only")
    serve(open_browser="--open" in sys.argv)
