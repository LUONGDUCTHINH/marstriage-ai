"""Mac demo. Serve verified local assets, Cognito PKCE and a transport-free JWT rehearsal."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from candidate import HOST, configuration

D = Path(__file__).resolve().parent
ART = D.parents[2] / "artifacts"
SAVED = ART / "e1_37"
PIN = "34b75b5ccc9a27d25ca58ae5cde137bc31da5724beea612c71605bdf33faa5c3"


def encode(raw):
    return base64.b64encode(raw).decode()


def render_demo(local, keys=None):
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{4,5}", local):
        raise ValueError("Local app required")
    raw = (SAVED / "completed.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Marker mismatch")
    outputs = json.loads(raw)["outputs"]
    files = {}
    for name, entry in outputs.items():
        data = (SAVED / "results" / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError("Result mismatch")
        files[name] = data
    if len(files) != 13:
        raise ValueError("Missing results")

    def image(name):
        return "data:image/png;base64," + encode(files[name + ".png"])

    result = json.loads(files["result.json"])
    cfg = configuration()
    del cfg["bucketOrigin"]
    candidate = json.loads((ART / "e1_56/candidate.tfvars.json").read_text())[
        "cloud_candidate"
    ]
    pool = candidate["pool_id"]
    if (
        not re.fullmatch("ap-southeast-2_[A-Za-z0-9]+", pool)
        or cfg["clientId"] != candidate["client_id"]
    ):
        raise ValueError("Pool mismatch")
    cfg["issuer"] = "https://cognito-idp.ap-southeast-2.amazonaws.com/" + pool
    if keys is None:
        try:
            with urllib.request.urlopen(
                cfg["issuer"] + "/.well-known/jwks.json", timeout=6
            ) as response:
                keys = json.load(response)["keys"]
        except (OSError, KeyError, ValueError):
            keys = []
    cfg["keys"] = keys
    cfg["layers"] = [
        [
            "Lớp phủ",
            image("overlay"),
            "Lớp phân vùng được đặt trên ảnh gốc để đối chiếu địa hình.",
        ],
        [
            "Phân vùng",
            image("mask_color"),
            "Cát chiếm 100% điểm ảnh trong mẫu tổng hợp này.",
        ],
        [
            "Độ tin cậy",
            image("confidence_preview"),
            "Mức tin cậy dự đoán theo từng điểm ảnh.",
        ],
        [
            "Bất định",
            image("calibrated_entropy_preview"),
            "Entropy sau hiệu chỉnh cho biết mức độ phân vân của mô hình.",
        ],
        [
            "Địa hình",
            image("terrain_concern_preview"),
            "Chỉ số cần chú ý dùng cho nghiên cứu, không xác nhận an toàn di chuyển.",
        ],
    ]
    script = "const settings=" + json.dumps(cfg).replace("<", "\\u003c") + ";\n"
    script += (D / "cognito.js").read_text() + "\n"
    script += (D / "hold-probe.cjs").read_text().split("module.exports =")[0] + "\n"
    script += (
        (ART / "e1_54/check.js").read_text() + "\n" + (D / "showcase.js").read_text()
    )
    sha = encode(hashlib.sha256(script.encode()).digest())
    connect = cfg["issuerOrigin"] + "/oauth2/token" if keys else "'none'"
    policy = f"default-src 'none'; script-src 'sha256-{sha}'; img-src data:; style-src 'unsafe-inline'; connect-src {connect}; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    source = "Bản lưu trên máy"
    timestamp = "Kết quả thử nghiệm ngày 29/12/2026."
    evidence = ART / "e1_57/s3.json"
    if evidence.exists():
        record = json.loads(evidence.read_text())
        if record["marker"] == PIN and record["count"] == 13:
            from datetime import datetime

            when = datetime.fromisoformat(record["checked"])
            source = "✓ Đã đối chiếu Amazon S3"
            timestamp = (
                when.strftime("%H:%M · %d/%m/%Y")
                + " · Khớp 13 tệp theo phiên bản và SHA-256."
            )
    text = (D / "showcase.html").read_text()
    for key, val in dict(
        LOCAL=local,
        INPUT=image("input_resized"),
        SCRIPT=script,
        SOURCE=source,
        TIME=timestamp,
        CONF=("%.2f" % (100 * result["mean_calibrated_confidence"])).replace(".", ","),
        AUTH="Chưa đăng nhập" if keys else "Ngoại tuyến",
    ).items():
        text = text.replace("@@" + key + "@@", val)
    return text.encode(), policy


def handler(page):
    body, policy = page

    class Demo(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get_all("Host") != [HOST] or self.path.split("?")[
                0
            ] not in ("/", "/auth/callback"):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", policy)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    return Demo


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    child = None
    try:
        local = args.local
        if not local:
            child = subprocess.Popen(
                [sys.executable, "-I", "-B", "-u", str(D.parent / "local/server.py")],
                stdout=subprocess.PIPE,
                text=True,
            )
            local = child.stdout.readline().split()[1]
        page = render_demo(local)
        print(
            "Cognito JWKS",
            "offline" if "connect-src 'none'" in page[1] else "ready",
            flush=True,
        )
        if not args.check:
            with ThreadingHTTPServer(("127.0.0.1", 5173), handler(page)) as server:
                print("http://localhost:5173/ ·", local, flush=True)
                server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if child:
            child.terminate()
            child.wait()
