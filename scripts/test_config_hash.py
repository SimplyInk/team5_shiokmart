"""Config hash and temperature for the VLM step. No API calls: the client is a fake.

Run from the repository root:  python -m unittest scripts.test_config_hash
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stage1"))
import flatfiles  # noqa: E402
import ingest  # noqa: E402
import label_store  # noqa: E402
import vlm_one  # noqa: E402


class FakeClient:
    """Stands in for OpenAI(): records each request and returns a fixed, valid label row."""

    def __init__(self):
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        content = json.dumps({"sku": "SM-1001", "best_before": "04/2027", "allergens_contains": "egg",
                              "product_name": "Test"})
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)],
                               usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))


class ConfigHash(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.photos = self.tmp / "photos"
        self.photos.mkdir()
        self.photo = self.photos / "label_SM-1001.jpg"
        self.photo.write_bytes(b"not really a jpeg, but stable bytes")
        self.root = self.tmp / "stage1"
        # The spend log and budget are not part of these tests.
        self.patches = [
            mock.patch.object(vlm_one.spend_log, "check_budget", lambda *a, **k: None),
            mock.patch.object(vlm_one.spend_log, "record", lambda *a, **k: None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_temperature_zero_is_sent(self):
        client = FakeClient()
        vlm_one.produce(client, self.photo, self.root)
        self.assertEqual(client.calls[0]["temperature"], 0)
        self.assertEqual(client.calls[0]["response_format"], {"type": "json_object"})

    def test_result_records_config_and_is_skipped_next_time(self):
        client = FakeClient()
        self.assertEqual(vlm_one.produce(client, self.photo, self.root), "ok")
        self.assertEqual(vlm_one.produce(client, self.photo, self.root), "skipped")
        self.assertEqual(len(client.calls), 1)
        stored = flatfiles.read_result("vlm", flatfiles.sha256_of(self.photo), vlm_one.config_root(self.root))
        self.assertEqual(stored["config_hash"], vlm_one.CONFIG_HASH)
        self.assertEqual(stored["temperature"], 0)

    def test_changed_config_reads_the_photo_again_and_keeps_the_old_reading(self):
        client = FakeClient()
        vlm_one.produce(client, self.photo, self.root)
        old_folder = vlm_one.config_root(self.root)
        with mock.patch.object(vlm_one, "CONFIG_HASH", "a" * 64):
            self.assertNotEqual(vlm_one.config_root(self.root), old_folder)
            self.assertEqual(vlm_one.produce(client, self.photo, self.root), "ok")
        self.assertEqual(len(client.calls), 2)
        digest = flatfiles.sha256_of(self.photo)
        self.assertIsNotNone(flatfiles.read_result("vlm", digest, old_folder))

    def test_legacy_result_without_config_hash_is_read_again(self):
        digest = flatfiles.sha256_of(self.photo)
        flatfiles.write_result("vlm", digest, {"filename": self.photo.name, "status": "ok",
                                               "model": vlm_one.MODEL, "row": {"sku": "SM-1001"},
                                               "config_hash": None, "legacy": True},
                               vlm_one.config_root(self.root))
        client = FakeClient()
        self.assertEqual(vlm_one.produce(client, self.photo, self.root), "ok")
        self.assertEqual(len(client.calls), 1)

    def test_ingest_stores_config_hash_and_temperature(self):
        client = FakeClient()
        vlm_one.produce(client, self.photo, self.root)
        conn = label_store.connect(self.tmp / "store.db")
        try:
            ingest.ingest(conn, self.photos, self.root)
            row = conn.execute("SELECT config_hash, temperature, status FROM vlm_scans").fetchone()
            self.assertEqual(row, (vlm_one.CONFIG_HASH, 0.0, "ok"))
            # A second ingest of the same reading adds nothing.
            ingest.ingest(conn, self.photos, self.root)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM vlm_scans").fetchone()[0], 1)
        finally:
            conn.close()

    def test_config_hash_is_stable_and_covers_the_prompt(self):
        import hashlib
        expected = hashlib.sha256(json.dumps(vlm_one.CONFIG, sort_keys=True,
                                             ensure_ascii=False).encode("utf-8")).hexdigest()
        self.assertEqual(vlm_one.CONFIG_HASH, expected)
        self.assertIn("prompt", vlm_one.CONFIG)
        self.assertEqual(Decimal(str(vlm_one.TEMPERATURE)), Decimal("0"))


if __name__ == "__main__":
    unittest.main()
