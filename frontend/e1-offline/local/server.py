"""Local-only CPU inference. No AWS clients, weight downloads or file serving."""

import base64
import hashlib
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT / "services/research_v1/inference"
BUNDLE = ROOT / "artifacts/docker-build-e1-rc5/bundle"
EXAMPLE = (
    ROOT
    / "artifacts/aws_e1/runtime_testing/e1_10_1/20261228T031156Z_qh2tfqvz/fixtures/assets/input_resized.png"
)
EXAMPLE_SHA = "f26475e8731ee6825bc9faa4a522770c85ad9096a37d7facdab8a4ca97f003ce"
LOCK = threading.Lock()
TOKEN = secrets.token_hex(32)
HOST = "127.0.0.1"
model = None


def guard(event, args):
    if event == "socket.bind" and args[1][0] == HOST:
        return
    if (
        event == "subprocess.Popen"
        and args[0] == "/usr/bin/open"
        and args[1] == ["/usr/bin/open", origin]
    ):
        return
    if event in {
        "socket.bind",
        "socket.connect",
        "socket.sendto",
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "socket.gethostbyaddr",
        "socket.getnameinfo",
        "os.system",
        "os.exec",
        "os.posix_spawn",
        "subprocess.Popen",
    } or (
        event == "open" and isinstance(args[0], str) and ".aws" in Path(args[0]).parts
    ):
        raise PermissionError("Offline process")


def seal():
    os.umask(0o077)
    for k in tuple(os.environ):
        if k.startswith(("AWS_", "BOTO_", "HF_")):
            del os.environ[k]
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        AWS_EC2_METADATA_DISABLED="true",
        HF_HUB_DISABLE_TELEMETRY="1",
        OMP_NUM_THREADS="2",
    )
    socket.has_ipv6 = False
    sys.addaudithook(guard)
    sys.path[:0] = [
        str(HERE),
        str(SOURCE.parent / "api"),
        str(SOURCE),
        str(SOURCE / "bundle"),
    ]


class InvalidImage(Exception):
    pass


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def infer(raw):
    global model
    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
            if (
                image.width != image.height
                or image.width > 4096
                or getattr(image, "n_frames", 1) != 1
            ):
                raise InvalidImage
            image.verify()
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise InvalidImage from exc
    import aws_job
    from predict import Predictor

    if model is None:
        if (
            aws_job.digest(BUNDLE / "pipeline.json") != aws_job.PIPELINE_SHA
            or aws_job.digest(SOURCE / "bundle/pipeline.json") != aws_job.PIPELINE_SHA
        ):
            raise ValueError("Pipeline mismatch")
        model = Predictor(BUNDLE, threads=2)
    with tempfile.TemporaryDirectory(prefix="e1-local-") as tmp:
        path = Path(tmp) / "image"
        path.write_bytes(raw)
        out = Path(tmp) / "result"
        model.run_file(path, out)
        aws_job.verify_outputs(out, sha(raw), model.config)
        assets = {}
        files = {}
        for name in sorted(aws_job.FILES):
            data = (out / name).read_bytes()
            assets[name] = base64.b64encode(data).decode()
            files[name] = dict(
                size_bytes=len(data),
                sha256=sha(data),
                content_type=aws_job.content_type(name),
            )
        return json.dumps(
            dict(
                assets=assets,
                files=files,
                model_version=aws_job.VERSION,
                job_id=secrets.token_hex(16),
                status="SUCCEEDED",
            )
        ).encode()


def page(demo_mode=False, saved=False, live=False):
    front = HERE.parent
    template = (front / "page.html").read_text()
    js = "\n".join(
        (front / name).read_text()
        for name in ["view.js", "review.js", "local/cloud.js", "local/input.js"]
    )
    style = "\n".join(
        (front / name).read_text()
        for name in ["view.css", "review.css", "local/input.css"]
    )
    panel = (HERE / "input.html").read_text()
    if demo_mode:
        import demo

        panel = demo.panel(panel, saved, live)
        if live:
            js = js.replace("AWS HOLD", "AWS · 1 lượt")
        js += (
            "\n"
            + (HERE / "preview.js").read_text()
            + "\n"
            + (HERE / "demo.js").read_text()
        )
        style += (HERE / "demo.css").read_text()
    review = (front / "review.html").read_text()
    return (
        template.replace("connect-src 'none'", "connect-src 'self'")
        .replace("STYLE_HERE", style)
        .replace("REVIEW_HERE", review)
        .replace(
            "SCRIPT_HASH",
            base64.b64encode(hashlib.sha256(js.encode()).digest()).decode(),
        )
        .replace("JS_HERE", js)
        .replace("DATA_HERE", "{}")
        .replace(
            "<!--LOCAL_INPUT-->",
            panel.replace("SESSION_TOKEN", TOKEN),
        )
    ).encode()


class Server(ThreadingHTTPServer):
    saved = {}
    cloud_page = None
    claim = None

    def server_bind(self):
        # Numeric loopback only. Avoid implicit hostname resolution.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(15)
        return conn, addr


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data=b"", mime="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get_all("Host") == [origin[7:]]

    def mock(self):
        import cloud_mock

        if not self.valid_host() or self.headers.get_all("X-E1-Session") != [TOKEN]:
            return self.reply(403)
        data = b""
        if self.command != "GET":
            if self.headers.get_all("Origin") != [origin]:
                return self.reply(403)
            lengths = self.headers.get_all("Content-Length") or []
            if (
                "Transfer-Encoding" in self.headers
                or len(lengths) != 1
                or not lengths[0].isascii()
                or not lengths[0].isdigit()
                or len(lengths[0]) > 9
            ):
                return self.reply(400)
            if self.command == "POST" and self.headers.get_all("Content-Type") != [
                "application/json"
            ]:
                return self.reply(400)
            n = int(lengths[0])
            if not 0 < n <= (10485760 if self.command == "PUT" else 1500000):
                return self.reply(413)
            data = self.rfile.read(n)
            if len(data) != n:
                return self.reply(400)
        try:
            result = cloud_mock.dispatch(
                self.command, self.path[5:], self.headers, data, infer, LOCK
            )
            if isinstance(result, tuple):
                return self.reply(*result)
            return self.reply(200, json.dumps(result).encode(), "application/json")
        except history.ReviewError as exc:
            return self.reply(exc.status)
        except (ValueError, TypeError, RecursionError):
            return self.reply(400)
        except Exception:
            return self.reply(500)

    def do_PUT(self):
        return self.mock() if self.path.startswith("/mock/") else self.reply(404)

    def do_GET(self):
        if self.path.startswith("/mock/"):
            return self.mock()
        if not self.valid_host():
            return self.reply(403)
        if self.path in self.server.saved:
            return self.reply(200, *self.server.saved[self.path])
        if self.server.cloud_page and self.path.split("?")[0] in (
            "/aws",
            "/auth/callback",
        ):
            return self.reply(200, self.server.cloud_page, "text/html; charset=utf-8")
        if self.path == "/":
            return self.reply(200, html, "text/html; charset=utf-8")
        if self.path == "/sample.png" and EXAMPLE.is_file():
            data = EXAMPLE.read_bytes()
            if sha(data) == EXAMPLE_SHA:
                return self.reply(200, data, "image/png")
        if self.path == "/favicon.ico":
            return self.reply(204)
        self.reply(404)

    def do_POST(self):
        if self.path.startswith("/mock/"):
            return self.mock()
        if (
            not self.valid_host()
            or self.headers.get_all("Origin") != [origin]
            or self.headers.get_all("X-E1-Session") != [TOKEN]
        ):
            return self.reply(403)
        if self.path == "/claim" and self.server.claim is not None:
            lengths = self.headers.get_all("Content-Length") or []
            if (
                len(lengths) != 1
                or not lengths[0].isascii()
                or not lengths[0].isdigit()
                or len(lengths[0]) > 8
                or not 0 < int(lengths[0]) <= 10485760
                or "Transfer-Encoding" in self.headers
                or self.headers.get_all("Content-Type") != ["application/octet-stream"]
            ):
                return self.reply(400)
            data = self.rfile.read(int(lengths[0]))
            if len(data) != int(lengths[0]):
                return self.reply(400)
            if not self.server.claim(data):
                return self.reply(409)
            if getattr(self.server, "relay", None):
                return self.reply(200, self.server.relay.secret.encode())
            return self.reply(204)
        if self.path not in ("/infer", "/history", "/open", "/review"):
            return self.reply(404)
        lengths = self.headers.get_all("Content-Length") or []
        if (
            len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdigit()
            or len(lengths[0]) > 9
            or "Transfer-Encoding" in self.headers
            or self.headers.get_all("Content-Type")
            != [
                "application/octet-stream"
                if self.path == "/infer"
                else "application/json"
            ]
        ):
            return self.reply(400)
        size = int(lengths[0])
        if not 0 < size <= (10485760 if self.path == "/infer" else 1500000):
            return self.reply(413)
        if self.path == "/infer" and not LOCK.acquire(blocking=False):
            return self.reply(429)
        try:
            data = self.rfile.read(size)
            if len(data) != size:
                return self.reply(400)
            store = history.SQLiteStore(database)
            with closing(store.db) as db:
                if self.path == "/infer":
                    result = infer(data)
                    history.register(db, result, sha(data))
                else:
                    try:
                        answer = history.request(
                            store, self.path, json.loads(data.decode())
                        )
                    except (ValueError, UnicodeError, RecursionError):
                        return self.reply(400)
                    result = json.dumps(answer).encode()
        except history.ReviewError as error:
            return self.reply(error.status)
        except InvalidImage:
            return self.reply(422)
        except Exception:
            print(
                "Lỗi xử lý cục bộ. Kiểm tra gói mô hình và môi trường Python.",
                flush=True,
            )
            return self.reply(500)
        finally:
            if self.path == "/infer":
                LOCK.release()
        self.reply(200, result, "application/json")


def serve(demo_mode, open_browser=False, cloud_page=None, claim=None):
    """Only a trusted controller can supply a time-limited Cognito page."""
    global html, origin
    with Server((HOST, 5173 if demo_mode else 0), Handler) as httpd:
        if demo_mode:
            import demo

            httpd.saved = demo.evidence()
            httpd.saved["/architecture.svg"] = (
                (HERE / "architecture.svg").read_bytes(),
                "image/svg+xml",
            )
            httpd.cloud_page = cloud_page
            httpd.claim = claim
        html = page(demo_mode, "/E1.59.html" in httpd.saved, bool(httpd.cloud_page))
        origin = (
            "http://localhost:5173"
            if demo_mode
            else f"http://{HOST}:{httpd.server_address[1]}"
        )
        print(f"Mở {origin} trên máy này. Nhấn Ctrl+C để dừng.", flush=True)
        if open_browser:
            subprocess.run(["/usr/bin/open", origin], check=False)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main(cloud_page=None, claim=None):
    global origin, history, database
    origin = ""
    seal()
    import argparse

    import history

    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--open", action="store_true")
    parser.add_argument(
        "--profile", type=Path, help="Existing restored profile directory"
    )
    args = parser.parse_args()
    database = Path.home() / "Library/Application Support/MARSTRIAGE-AI/reviews.sqlite3"
    if args.profile is not None:
        database = args.profile / "reviews.sqlite3"
        if args.profile.is_symlink() or database.is_symlink() or not database.is_file():
            parser.error("Expected an existing restored profile")
        import backup

        try:
            backup.validate(database)
        except Exception:
            parser.error(
                "Profile failed validation. Close other sessions and verify the backup."
            )
    else:
        history.prepare(database)
    serve(args.demo or bool(cloud_page), args.open, cloud_page, claim)


if __name__ == "__main__":
    main()
