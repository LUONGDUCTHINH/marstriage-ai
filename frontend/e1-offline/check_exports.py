"""Verify offline exports and exercise two isolated RC1 failure paths."""

import io
import json
import sys
from pathlib import Path
from unittest.mock import Mock

from build import HERE, SOURCE
from PIL import Image

if not __debug__:
    raise RuntimeError("Assertions required")


def offline(event, args):
    if event.startswith(("socket.", "subprocess.", "os.system")):
        raise PermissionError("Offline only")


sys.addaudithook(offline)
sys.path.insert(0, str(HERE.parents[1] / "services/research_v1/api"))
sys.path.insert(0, str(HERE.parents[1] / "offline"))
sys.path.insert(0, str(HERE.parents[1] / "services/research_v1/reconciliation"))
import review_backend as rc  # noqa: E402
from reconciliation.masks import MemoryBucket  # noqa: E402

root = Path(sys.argv[1])
with Image.open(SOURCE / "fixtures/assets/mask_ids.png") as original:
    ids = original.tobytes()
for width in (1360, 390, 320):
    events = json.loads((root / f"history-{width}.json").read_bytes())["items"]
    event = events[-1]
    assert event["decision"] == "CORRECT" and event["correction_available"]
    data = (root / f"mask-{width}.png").read_bytes()
    rc.validate_mask(data)
    with Image.open(io.BytesIO(data)) as image:
        labels = image.tobytes()
    changed = [new for old, new in zip(ids, labels, strict=True) if old != new]
    assert changed and set(changed) == {3}
    print("PASS", width, "RC1 grayscale PNG, changed pixels", len(changed))


def exercise(fault):
    # Only the submission stage is under test. Storage has no network implementation.
    repo = MemoryBucket("local")
    writer = repo.writer(corrupt=fault == "C32")
    repo.commit = (
        Mock(return_value=False) if fault == "C29" else Mock(wraps=repo.commit)
    )
    service = rc.ReviewService(writer, rc.S3Masks(writer, "local"), None, None, "local")
    service.get_or_register = Mock(
        return_value={"revision": 0, "status": "PENDING", "source": {}}
    )
    args = (
        rc.Principal("demo", "demo", True),
        event["job_id"],
        event["request_id"],
        0,
        "CORRECT",
        event["comment"],
        data,
    )
    try:
        saved = writer.submit(service, *args)
    except rc.ReviewError as exc:
        assert fault != "normal" and exc.status == 409
        assert repo.commit.call_count == int(fault == "C29")
        (row,) = repo.reconcile()
        assert row.status == "CANDIDATE" and row.attempts == (fault,)
        assert repo.objects[row.ref] == data and not repo.events
        repo.reconcile(isolate=True)
        assert not repo.objects and repo.quarantine == {row.ref: data}
        assert not repo.reconcile(isolate=True) and repo.audit == [row]
        print("PASS", fault, "exact version quarantined once in memory, no deletion")
    else:
        assert fault == "normal"
        (row,) = repo.reconcile(isolate=True)
        assert row.status == "REFERENCED" and repo.objects[row.ref] == data
        assert not repo.quarantine
        assert service.submit(*args) == saved and repo.commit.call_count == 1
        print("PASS RC1 mocked submission and idempotent replay")


for case in ("C29", "C32", "normal"):
    exercise(case)
