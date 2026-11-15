"""Photo folder configuration (LABEL_PHOTO_DIRS). Temporary folders only.

Run from the repository root:  python -m unittest scripts.test_photo_dirs
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import photo_dirs as PD  # noqa: E402


class Config(unittest.TestCase):
    def setUp(self):
        self.saved = os.environ.pop("LABEL_PHOTO_DIRS", None)

    def tearDown(self):
        os.environ.pop("LABEL_PHOTO_DIRS", None)
        if self.saved is not None:
            os.environ["LABEL_PHOTO_DIRS"] = self.saved

    def test_default_folder_when_unset(self):
        self.assertEqual(PD.photo_dirs(), [PD.DEFAULT_DIR])

    def test_comma_separated_list_relative_to_repo(self):
        os.environ["LABEL_PHOTO_DIRS"] = "data/a, tests/b ,"
        self.assertEqual(PD.photo_dirs(), [PD.REPO / "data/a", PD.REPO / "tests/b"])

    def test_absolute_path_is_kept(self):
        absolute = Path(tempfile.gettempdir()) / "x"  # an absolute path on every OS
        os.environ["LABEL_PHOTO_DIRS"] = str(absolute)
        self.assertEqual(PD.photo_dirs(), [absolute])


class Files(unittest.TestCase):
    def test_files_from_several_folders_sorted_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir(); b.mkdir()
            (a / "label_SM-1001.jpg").write_bytes(b"x")
            (b / "label_SM-9001.jpg").write_bytes(b"y")
            names = [p.name for p in PD.photo_files([a, b])]
            self.assertEqual(names, ["label_SM-1001.jpg", "label_SM-9001.jpg"])

    def test_same_name_in_two_folders_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir(); b.mkdir()
            (a / "label_SM-1001.jpg").write_bytes(b"x")
            (b / "label_SM-1001.jpg").write_bytes(b"y")
            with self.assertRaises(ValueError):
                PD.photo_files([a, b])



class FileNames(unittest.TestCase):
    def test_default_pattern_reads_the_sku(self):
        self.assertTrue(PD.is_label_photo("label_SM-1004.jpg"))
        self.assertEqual(PD.sku_from_name("label_SMX-971.jpg"), "SMX-971")

    def test_other_names_are_not_label_photos(self):
        self.assertFalse(PD.is_label_photo("IMG_0001.jpg"))
        self.assertIsNone(PD.sku_from_name("notes.jpg"))

    def test_pattern_comes_from_settings(self):
        import importlib
        saved = os.environ.get("LABEL_FILE_PATTERN")
        try:
            os.environ["LABEL_FILE_PATTERN"] = r"^item_(?P<sku>[A-Z]{2}\d{4})\.jpg$"
            importlib.reload(PD)
            self.assertTrue(PD.is_label_photo("item_AB1234.jpg"))
            self.assertEqual(PD.sku_from_name("item_AB1234.jpg"), "AB1234")
            self.assertFalse(PD.is_label_photo("label_SM-1004.jpg"))
        finally:
            if saved is None:
                os.environ.pop("LABEL_FILE_PATTERN", None)
            else:
                os.environ["LABEL_FILE_PATTERN"] = saved
            importlib.reload(PD)

if __name__ == "__main__":
    unittest.main()
