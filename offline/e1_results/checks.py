import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import aws_job
import job_results
import numpy as np
from fixtures import HERE, JOB, MAPS, NAMES, OWNER, Store, build, sha, url
from PIL import Image
from verify import BODY, SCHEMA, decode, verify


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name) / "fixture"
        build(cls.root)
        cls.assets = cls.root / "assets"
        cls.man = decode((cls.root / "completed.json").read_bytes())
        cls.job = decode((cls.root / "job.json").read_bytes())
        cls.good = Store(cls.man).response()

    def test_sources(self):
        base = HERE.parents[1] / "services/research_v1"
        self.assertEqual(Path(job_results.__file__), base / "api/job_results.py")
        self.assertEqual(Path(aws_job.__file__), base / "inference/aws_job.py")
        self.assertEqual(len(NAMES), 13)
        self.assertEqual(set(NAMES), aws_job.FILES)
        self.assertEqual(set(SCHEMA["properties"]["files"]["required"]), set(NAMES))
        self.assertEqual(job_results.E1_VERSION, aws_job.VERSION)

    def test_repeatable(self):
        other = self.root.parent / "repeat"
        build(other)

        def hashes(path):
            return {
                p.relative_to(path): sha(p.read_bytes())
                for p in path.rglob("*")
                if p.is_file()
            }

        self.assertEqual(hashes(self.root), hashes(other))
        with self.assertRaises(FileExistsError):
            build(other)

    def test_examples(self):
        cases = decode((self.root / "index.json").read_bytes())["cases"]
        self.assertEqual(len(cases), 10)
        for name, info in cases.items():
            with self.subTest(case=name):
                r = decode((self.root / "responses" / (name + ".json")).read_bytes())
                if name == "success":
                    self.assertTrue(info["render"])
                    self.assertEqual(
                        verify(r, self.assets, self.job, OWNER)["job_id"], JOB
                    )
                else:
                    self.assertFalse(info["render"])
                    with self.assertRaises(ValueError):
                        verify(r, self.assets, self.job, OWNER)

    def test_maps(self):
        for name in MAPS:
            data = np.load(self.assets / (name + ".npy"), allow_pickle=False)
            with Image.open(self.assets / (name + "_preview.png")) as preview:
                diff = np.abs(np.asarray(preview, dtype=float) - data * 255)
                self.assertLessEqual(diff.max(), 0.501)
        with Image.open(self.assets / "mask_ids.png") as mask:
            self.assertEqual(mask.mode, "L")
            self.assertEqual(set(np.unique(mask)), set(range(4)))

    def test_authorized(self):
        s = Store(self.man)
        self.assertEqual(s.response()["statusCode"], 200)
        self.assertEqual(s.reads, 1)
        self.assertEqual(s.links, NAMES)
        self.assertNotIn(OWNER, self.good["body"])
        self.assertNotIn("predictions/", self.good["body"])

    def denied(self, s, status=409, reads=1, who=OWNER):
        r = s.response(who)
        self.assertEqual(r["statusCode"], status)
        self.assertEqual(set(decode(r["body"])), {"message"})
        self.assertEqual((s.reads, s.links), (reads, []))

    def test_owner(self):
        self.denied(Store(self.man), 404, 0, "other")
        with self.assertRaisesRegex(ValueError, "owner"):
            verify(self.good, self.assets, self.job, "other")

    def test_not_ready(self):
        for field, value in [
            ("status", "RUNNING"),
            ("model_version", "E0"),
            ("result_version_id", "null"),
            ("result_bucket", "wrong"),
        ]:
            with self.subTest(field=field):
                s = Store(self.man)
                s.job[field] = value
                self.denied(s, reads=0)

    def test_pins(self):
        for fault in ("version", "digest", "oversized"):
            with self.subTest(fault=fault):
                s = Store(self.man)
                if fault == "version":
                    s.version = "other"
                if fault == "digest":
                    s.raw += b" "
                if fault == "oversized":
                    s.raw = b"x" * 65537
                self.denied(s)

    def test_binding(self):
        for field in (
            "job_id",
            "input_key",
            "input_version_id",
            "model_version",
            "status",
        ):
            self.denied(Store(dict(self.man, **{field: "wrong"})))
        s = Store(self.man)
        s.job["sha256"] = "0" * 64
        self.denied(s)

    def test_server_inventory(self):
        for key in NAMES:
            m = deepcopy(self.man)
            del m["outputs"][key]
            self.denied(Store(m))
        m = deepcopy(self.man)
        m["outputs"]["unexpected"] = {}
        self.denied(Store(m))

    def test_server_metadata_before_links(self):
        for k, v in [
            ("key", "wrong"),
            ("version_id", ""),
            ("version_id", "null"),
            ("sha256", "A" * 64),
            ("size_bytes", True),
            ("size_bytes", 0),
            ("size_bytes", 52428801),
        ]:
            with self.subTest(field=k, value=v):
                m = deepcopy(self.man)
                m["outputs"][NAMES[-1]][k] = v
                self.denied(Store(m))

    def test_schema(self):
        for k, v in [
            ("content_type", "text/plain"),
            ("size_bytes", True),
            ("size_bytes", 52428801),
            ("version_id", "null"),
            ("sha256", "a" * 63),
            ("url", "file:///local"),
        ]:
            b = json.loads(self.good["body"])
            b["files"]["result.json"][k] = v
            self.assertFalse(BODY.is_valid(b))
        for k, v in [
            ("model_version", "E0"),
            ("status", "RUNNING"),
            ("url_ttl_seconds", 301),
            ("owner", "other"),
        ]:
            self.assertFalse(
                BODY.is_valid(dict(json.loads(self.good["body"]), **{k: v}))
            )

    def test_shape_valid_but_wrong_job(self):
        b = dict(decode(self.good["body"]), job_id="f" * 32)
        self.assertTrue(BODY.is_valid(b))
        with self.assertRaisesRegex(ValueError, "job"):
            verify(dict(self.good, body=json.dumps(b)), self.assets, self.job, OWNER)

    def test_swapped_version_and_url(self):
        b = decode(self.good["body"])
        b["files"]["overlay.png"].update(
            version_id="mock-other", url=url("overlay.png", "mock-other")
        )
        with self.assertRaisesRegex(ValueError, "object version"):
            verify(dict(self.good, body=json.dumps(b)), self.assets, self.job, OWNER)

    def test_duplicate(self):
        r = dict(self.good, body='{"status":"RUNNING",' + self.good["body"][1:])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            verify(r, self.assets, self.job, OWNER)

    def test_corrupt_bytes(self):
        other = self.root.parent / "broken"
        build(other)
        folder = other / "assets"
        path = folder / "overlay.png"
        path.write_bytes(b"x" * path.stat().st_size)
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify(self.good, folder, self.job, OWNER)
        b = decode(self.good["body"])
        b["files"][path.name]["sha256"] = sha(path.read_bytes())
        with self.assertRaisesRegex(ValueError, "manifest"):
            verify(dict(self.good, body=json.dumps(b)), folder, self.job, OWNER)

    def test_error_envelopes(self):
        for name, status, message in [
            ("pending", 409, "Job results are not ready"),
            ("denied", 404, "Job not found"),
            ("bad_manifest", 409, "Result manifest checksum mismatch"),
        ]:
            with self.subTest(name=name):
                response = decode(
                    (self.root / "responses" / (name + ".json")).read_bytes()
                )
                self.assertEqual(response["statusCode"], status)
                self.assertEqual(response["headers"], self.good["headers"])
                self.assertEqual(decode(response["body"]), {"message": message})

    def test_actual_marker_and_permissions(self):
        raw = (self.root / "completed.json").read_bytes()
        self.assertEqual(sha(raw), self.job["result_sha256"])
        self.assertLessEqual(len(raw), 65536)
        self.assertEqual(self.job, Store(self.man).job)
        self.assertEqual(
            self.good, decode((self.root / "responses/success.json").read_bytes())
        )
        for name in NAMES:
            record = decode(self.good["body"])["files"][name]
            self.assertEqual(record["content_type"], aws_job.content_type(name))
            self.assertEqual(
                set(record),
                {"content_type", "url", "version_id", "size_bytes", "sha256"},
            )

    def test_tampered_success_responses(self):
        for name, stage in [
            ("extra", "schema"),
            ("missing", "schema"),
            ("wrong_version", "fixture URL"),
            ("unsafe_url", "fixture URL"),
            ("substituted", "fixture URL"),
            ("corrupt", "checksum"),
        ]:
            with self.subTest(name=name):
                response = decode(
                    (self.root / "responses" / (name + ".json")).read_bytes()
                )
                self.assertEqual(response["statusCode"], 200)
                with self.assertRaisesRegex(ValueError, stage):
                    verify(response, self.assets, self.job, OWNER)
