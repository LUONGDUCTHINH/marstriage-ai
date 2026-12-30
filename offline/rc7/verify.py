"""Verify container results against source API readers, offline."""

import base64
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "services/research_v1"
sys.path[:0] = [str(SERVICE / p) for p in ("api", "inference", "tests")]


def verify(out):
    from aws_job import FILES, verify_outputs
    from job_results import E1_FILE_TYPES, get_results
    from review_backend import Principal, ReviewError, source_snapshot
    from test_manifest_pipeline import VersionedS3

    packet = json.loads((out / "transport.json").read_bytes())
    job = packet["job"]
    objects = packet["objects"]
    assert (
        set(objects) == FILES | {"completed.json"}
        and set(E1_FILE_TYPES) == FILES
        and len(FILES) == 13
    )
    assert job["status"] == "SUCCEEDED"
    assert (
        job["sha256"]
        == hashlib.sha256((out / "lab/sample.png").read_bytes()).hexdigest()
    )
    bucket = job["result_bucket"]
    key = job["result_key"]
    marker = base64.b64decode(objects["completed.json"], validate=True)
    assert hashlib.sha256(marker).hexdigest() == job["result_sha256"]
    outputs = json.loads(marker)["outputs"]
    assert set(outputs) == FILES
    s3 = VersionedS3()
    s3.objects[(bucket, key)] = {job["result_version_id"]: marker, "newer": b"{}"}
    saved = out / "results"
    saved.mkdir()
    for name in sorted(FILES):
        b = base64.b64decode(objects[name], validate=True)
        record = outputs[name]
        assert record["version_id"] == "v1-" + name
        assert (
            record["size_bytes"] == len(b)
            and record["sha256"] == hashlib.sha256(b).hexdigest()
        )
        s3.objects[(bucket, record["key"])] = {record["version_id"]: b}
        (saved / name).write_bytes(b)
    pipeline = json.loads((SERVICE / "inference/bundle/pipeline.json").read_text())
    report = verify_outputs(saved, job["sha256"], pipeline)

    def load(job_id, owner):
        assert (job_id, owner) == (job["job_id"], job["owner"])
        return job

    def results():
        return get_results(
            job["job_id"],
            job["owner"],
            load,
            s3,
            bucket,
            lambda status, body: (status, body),
            ReviewError,
        )

    def review():
        return source_snapshot(
            Principal(job["owner"], job["owner"], True), job["job_id"], load, s3, bucket
        )

    status, response = results()
    assert status == 200 and set(response["files"]) == FILES and len(s3.links) == 13
    for name, ref in response["files"].items():
        assert all(
            ref[k] == outputs[name][k] for k in ("sha256", "size_bytes", "version_id")
        )
    snap = review()
    assert (
        snap["marker_sha256"] == job["result_sha256"]
        and snap["review_required"] == report["review_required"]
    )
    for field, bad in (("result_sha256", "0" * 64), ("result_version_id", "newer")):
        original = job[field]
        job[field] = bad
        for call in (results, review):
            try:
                call()
            except ReviewError as exc:
                assert exc.status == 409
            else:
                raise AssertionError(f"Accepted tampered {field}")
        job[field] = original
    assert len(s3.links) == 13
    (out / "completed.json").write_bytes(marker)
    summary = dict(
        image=(out / "image-id.txt").read_text().strip(),
        model=report["model_version"],
        input_sha256=job["sha256"],
        outputs=sorted(FILES),
        marker_sha256=job["result_sha256"],
        output_count=len(outputs),
        results_api=status,
        review_required=snap["review_required"],
        score=snap["review_score"],
        tamper_rejections=4,
        aws="offline doubles",
        runtime="HOLD",
    )
    (out / "verified.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("PASS 13 outputs, version-pinned results API + review, 4 tamper rejections")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    verify(Path(sys.argv[1]))
