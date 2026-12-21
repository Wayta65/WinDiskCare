import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import windiskcare.core as core
from windiskcare.core import (
    ScanResult, delete_files, export_csv, list_quarantined, quarantine_files,
    restore_file, scan_directory,
)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicate_empty_large_and_reclaimable(self):
        (self.root / "a.txt").write_text("same")
        (self.root / "b.txt").write_text("same")
        (self.root / "zero").write_bytes(b"")
        (self.root / "big").write_bytes(b"x" * 20)
        (self.root / "emptydir").mkdir()
        result = scan_directory(self.root, 0.00001)
        self.assertEqual(len(result.duplicate_groups), 1)
        self.assertEqual(result.reclaimable_bytes, 4)
        self.assertEqual(len(result.empty_files), 1)
        self.assertTrue(any(Path(item).name == "big" for item in result.large_files))
        self.assertTrue(any(Path(item).name == "emptydir" for item in result.empty_dirs))

    def test_same_size_different_content_not_duplicate(self):
        (self.root / "a").write_text("abcd")
        (self.root / "b").write_text("wxyz")
        self.assertEqual(scan_directory(self.root).duplicate_groups, [])

    def test_negative_threshold_rejected(self):
        with self.assertRaises(ValueError):
            scan_directory(self.root, -1)

    def test_missing_directory_rejected(self):
        with self.assertRaises(NotADirectoryError):
            scan_directory(self.root / "missing")

    def test_quarantine_restore_and_conflict_protection(self):
        source = self.root / "a.txt"
        source.write_text("payload")
        qroot = self.root / "q"
        token = quarantine_files([source], qroot)[0]
        self.assertFalse(source.exists())
        self.assertEqual(len(list_quarantined(qroot)), 1)
        source.write_text("keep")
        with self.assertRaises(FileExistsError):
            restore_file(token, qroot)
        source.unlink()
        restored = Path(restore_file(token, qroot))
        self.assertEqual(restored.read_text(), "payload")
        self.assertEqual(list_quarantined(qroot), [])

    def test_quarantine_batch_rolls_back_on_missing_second_file(self):
        first = self.root / "first.txt"
        first.write_text("safe")
        with self.assertRaises(FileNotFoundError):
            quarantine_files([first, self.root / "missing.txt"], self.root / "q")
        self.assertEqual(first.read_text(), "safe")
        self.assertEqual(list_quarantined(self.root / "q"), [])

    def test_quarantine_rolls_back_when_manifest_write_fails(self):
        source = self.root / "rollback.txt"
        source.write_text("keep me")
        qroot = self.root / "q"
        with patch.object(core, "_save_manifest", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                quarantine_files([source], qroot)
        self.assertTrue(source.exists())
        self.assertEqual(source.read_text(), "keep me")
        self.assertEqual(list_quarantined(qroot), [])

    def test_restore_rolls_back_when_manifest_write_fails(self):
        source = self.root / "restore.txt"
        source.write_text("payload")
        qroot = self.root / "q"
        token = quarantine_files([source], qroot)[0]
        with patch.object(core, "_save_manifest", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                restore_file(token, qroot)
        self.assertFalse(source.exists())
        self.assertEqual(len(list_quarantined(qroot)), 1)
        item = list_quarantined(qroot)[0]
        self.assertTrue(Path(item["quarantine_path"]).exists())

    def test_symlink_is_not_quarantined(self):
        source = self.root / "real.txt"
        source.write_text("data")
        link = self.root / "link.txt"
        try:
            link.symlink_to(source)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        with self.assertRaises(ValueError):
            quarantine_files([link], self.root / "q")
        self.assertTrue(source.exists())

    def test_corrupt_manifest_rejected(self):
        qroot = self.root / "q"
        qroot.mkdir()
        (qroot / "manifest.json").write_text("{bad json", encoding="utf-8")
        with self.assertRaises(ValueError):
            list_quarantined(qroot)

    def test_restore_rejects_manifest_path_escape(self):
        qroot = self.root / "q"
        qroot.mkdir()
        outside = self.root / "outside.txt"
        outside.write_text("do not move")
        item = {
            "id": "abc", "original_path": str(self.root / "target.txt"),
            "quarantine_path": str(outside), "time": "now",
        }
        (qroot / "manifest.json").write_text(json.dumps([item]), encoding="utf-8")
        with self.assertRaises(ValueError):
            restore_file("abc", qroot)
        self.assertTrue(outside.exists())


    def test_delete_moves_file_to_recycle_bin(self):
        source = self.root / "delete-me.txt"
        source.write_text("recoverable")
        with patch.object(core, "send2trash") as recycle:
            deleted = delete_files([source])
        self.assertEqual(deleted, [str(source.resolve())])
        recycle.assert_called_once_with(str(source.resolve()))
        self.assertTrue(source.exists())

    def test_delete_deduplicates_paths(self):
        source = self.root / "once.txt"
        source.write_text("recoverable")
        with patch.object(core, "send2trash") as recycle:
            deleted = delete_files([source, source])
        self.assertEqual(len(deleted), 1)
        recycle.assert_called_once()

    def test_delete_rejects_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            delete_files([self.root / "missing.txt"])

    def test_delete_rejects_symlink(self):
        source = self.root / "real.txt"
        source.write_text("safe")
        link = self.root / "link.txt"
        try:
            link.symlink_to(source)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        with patch.object(core, "send2trash") as recycle:
            with self.assertRaises(ValueError):
                delete_files([link])
        recycle.assert_not_called()
        self.assertTrue(source.exists())

    def test_csv_includes_errors(self):
        result = ScanResult(root=str(self.root), errors=["permission denied"])
        dest = self.root / "out.csv"
        export_csv(result, dest)
        with dest.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(rows[0]["category"], "error")
        self.assertEqual(rows[0]["note"], "permission denied")

    def test_csv_duplicate_export(self):
        (self.root / "a").write_text("x")
        (self.root / "b").write_text("x")
        result = scan_directory(self.root)
        dest = self.root / "out.csv"
        export_csv(result, dest)
        self.assertIn("duplicate", dest.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
