"""Fault injection on disposable SQLite profiles. Requires the local CPU bundle."""

import base64
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402


def setUpModule():
    global b
    server.seal()
    import backup as b


class BackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = server.EXAMPLE.read_bytes()
        cls.bundle = server.infer(data)
        pack = json.loads(cls.bundle)
        cls.job = pack["job_id"]
        cls.image_sha = b.digest(data)
        with Image.open(io.BytesIO(b.decode(pack["assets"]["mask_ids.png"]))) as mask:
            mask.putpixel((0, 0), (mask.getpixel((0, 0)) + 1) % 4)
            output = io.BytesIO()
            mask.save(output, format="PNG")
            cls.png = base64.b64encode(output.getvalue()).decode()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / b.NAME
        self.zip = self.root / "backup.zip"
        self.profile = self.root / "profile"
        b.history.prepare(self.source)
        store = b.history.SQLiteStore(self.source)
        with closing(store.db) as db:
            b.history.register(db, self.bundle, self.image_sha)
            b.history.request(
                store,
                "/review",
                dict(
                    job_id=self.job,
                    request_id="a" * 32,
                    expected_revision=0,
                    decision="CORRECT",
                    comment="Kiểm tra đá lớn",
                    mask=self.png,
                ),
            )

    def rows(self, path):
        with closing(sqlite3.connect(path)) as db:
            return [
                db.execute("SELECT rowid,* FROM " + name).fetchall()
                for name in ("reviews", "predictions", "events")
            ]

    def test_round_trip(self):
        initial = b.checksum(self.source)
        info = b.backup(self.source, self.zip)
        self.assertEqual(info, b.restore(self.zip, self.profile))
        recovered = self.profile / b.NAME
        self.assertEqual(self.rows(self.source), self.rows(recovered))
        self.assertEqual(initial, b.checksum(self.source))
        self.assertEqual(info["sha256"], b.checksum(recovered))
        self.assertEqual(recovered.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.zip.stat().st_mode & 0o777, 0o600)

    def test_wal_and_uncommitted(self):
        with closing(sqlite3.connect(self.source)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            pack = json.loads(self.bundle)
            pack["job_id"] = "b" * 32
            b.history.register(db, json.dumps(pack).encode(), self.image_sha)
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM events")
            info = b.backup(self.source, self.zip)
            self.assertEqual(info["counts"], {"jobs": 2, "events": 1, "corrections": 1})
            db.rollback()
        b.restore(self.zip, self.profile)
        self.assertEqual(self.rows(self.source), self.rows(self.profile / b.NAME))

    def test_empty(self):
        blank = self.root / "empty.db"
        b.history.prepare(blank)
        self.assertEqual(b.backup(blank, self.zip)["counts"]["jobs"], 0)

    def test_schema(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE unexpected(x)")
        with self.assertRaises(ValueError):
            b.backup(self.source, self.zip)
        self.assertFalse(self.zip.exists())

    def test_refuse_overwrite(self):
        b.backup(self.source, self.zip)
        sha = b.checksum(self.zip)
        with self.assertRaises(ValueError):
            b.backup(self.source, self.zip)
        self.assertEqual(sha, b.checksum(self.zip))
        with self.assertRaises(ValueError):
            b.restore(self.zip, self.root)
        self.profile.symlink_to(self.root)
        with self.assertRaises(ValueError):
            b.restore(self.zip, self.profile)
        link = self.root / "linked"
        link.symlink_to(self.source)
        with self.assertRaises(ValueError):
            b.backup(link, self.root / "new.zip")

    def test_truncated(self):
        b.backup(self.source, self.zip)
        self.zip.write_bytes(self.zip.read_bytes()[:-64])
        with self.assertRaises(zipfile.BadZipFile):
            b.restore(self.zip, self.profile)
        self.assertFalse(self.profile.exists())

    def test_unexpected_member(self):
        b.backup(self.source, self.zip)
        with zipfile.ZipFile(self.zip, "a") as z:
            z.writestr("../escaped", "bad")
        with self.assertRaises(ValueError):
            b.restore(self.zip, self.profile)
        self.assertFalse(self.profile.exists())
        self.assertFalse((self.root / "escaped").exists())

    def test_corruption(self):
        for statement in [
            "DELETE FROM events",
            "DELETE FROM predictions",
            "DELETE FROM reviews",
            "UPDATE reviews SET revision=0",
            "UPDATE events SET request_id='bad'",
            "UPDATE events SET payload=json_set(payload,'$.comment','lost')",
            "UPDATE events SET payload=json_set(payload,'$.correction.png','AAAA')",
            "UPDATE events SET payload=json_set(payload,'$.source.image_sha256','wrong')",
            "UPDATE reviews SET payload=json_set(payload,'$.status','APPROVED')",
            "UPDATE predictions SET bundle=x'1234'",
        ]:
            with self.subTest(statement=statement):
                copy = self.root / "mutated.db"
                shutil.copyfile(self.source, copy)
                with closing(sqlite3.connect(copy)) as db:
                    db.execute(statement)
                    db.commit()
                with self.assertRaises((ValueError, b.history.ReviewError)):
                    b.backup(copy, self.zip)
                self.assertFalse(self.zip.exists())

    def test_false_manifest(self):
        info = b.backup(self.source, self.zip)
        with zipfile.ZipFile(self.zip) as z:
            data = z.read(b.NAME)
        for change in (dict(sha256="0" * 64), dict(counts={}), dict(format="legacy")):
            with self.subTest(change=change):
                with zipfile.ZipFile(self.zip, "w") as z:
                    z.writestr(b.NAME, data)
                    z.writestr("manifest.json", json.dumps(info | change))
                with self.assertRaises(ValueError):
                    b.restore(self.zip, self.profile)
                self.assertFalse(self.profile.exists())

    def test_corrupt_asset_even_with_new_bundle_digest(self):
        with closing(sqlite3.connect(self.source)) as db:
            pack = json.loads(self.bundle)
            pack["assets"]["overlay.png"] = "AAAA"
            raw = json.dumps(pack).encode()
            db.execute("UPDATE predictions SET bundle=?", (raw,))
            db.execute(
                "UPDATE reviews SET payload=json_set(payload,'$.source.bundle_sha256',?)",
                (b.digest(raw),),
            )
            db.commit()
        with self.assertRaisesRegex(b.BackupError, "Damaged asset"):
            b.backup(self.source, self.zip)
        self.assertFalse(self.zip.exists())

    def test_restore_write_failure(self):
        b.backup(self.source, self.zip)
        with (
            patch.object(b.os, "fsync", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            b.restore(self.zip, self.profile)
        self.assertFalse(self.profile.exists())
        b.restore(self.zip, self.profile)
        self.assertEqual(self.rows(self.source), self.rows(self.profile / b.NAME))

    def test_interrupted(self):
        digest = b.checksum(self.source)
        with (
            patch.object(b.os, "fsync", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            b.backup(self.source, self.zip)
        self.assertFalse(self.zip.exists())
        self.assertEqual(digest, b.checksum(self.source))


if __name__ == "__main__":
    unittest.main(verbosity=2)
