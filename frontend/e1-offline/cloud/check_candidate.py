"""Test the private callback and regional presigning without AWS connectivity."""

import io
import json
import os
import sys
from unittest.mock import Mock
from urllib.parse import urlsplit

from candidate import ART, DEST, configuration, handler

cfg = configuration()
page = (DEST / "index.html").read_bytes()
assert json.dumps(cfg).encode() in page
assert b"owner_digest" not in page
for host, path, status in [
    ("localhost:5173", "/", 200),
    ("localhost:5173", "/auth/callback?code=secret", 200),
    ("localhost:5173", "/candidate.tfvars.json", 404),
    ("other", "/", 404),
]:
    sock = Mock()
    sock.makefile.return_value = io.BytesIO(
        f"GET {path} HTTP/1.0\r\nHost: {host}\r\n\r\n".encode()
    )
    handler(page)(sock, ("127.0.0.1", 0), None)
    data = b"".join(call.args[0] for call in sock.sendall.call_args_list)
    assert data.startswith(f"HTTP/1.0 {status}".encode()) and b"code=secret" not in data
    if status == 200:
        assert data.endswith(page) and b"Cache-Control: no-store" in data
os.environ.clear()
os.environ.update(
    AWS_ACCESS_KEY_ID="offline",
    AWS_SECRET_ACCESS_KEY="offline",
    AWS_DEFAULT_REGION="ap-southeast-2",
    AWS_REGION="ap-southeast-2",
    AWS_EC2_METADATA_DISABLED="true",
    JOBS_TABLE="offline",
    ARTIFACTS_BUCKET=urlsplit(cfg["bucketOrigin"]).hostname.split(".")[0],
)
sys.path.insert(0, str(ART.parent / "services/research_v1/api"))
from handler import BUCKET, S3  # noqa: E402

for method in ("get_object", "put_object"):
    url = S3.generate_presigned_url(method, Params=dict(Bucket=BUCKET, Key="sample"))
    assert url.startswith(cfg["bucketOrigin"] + "/sample?")
print("PASS callback, host, path isolation, signed regional PUT and GET")
