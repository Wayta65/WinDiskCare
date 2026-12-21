import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import windiskcare.core as core
from windiskcare.core import delete_files, scan_directory
from windiskcare.selection import SelectionModel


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

    def test_delete_moves_multiple_files_to_recycle_bin(self):
        first = self.root / "first.txt"
        second = self.root / "second.txt"
        first.write_text("one")
        second.write_text("two")
        with patch.object(core, "send2trash") as recycle:
            deleted = delete_files([first, second])
        self.assertEqual(deleted, [str(first.resolve()), str(second.resolve())])
        self.assertEqual(recycle.call_count, 2)
        recycle.assert_any_call(str(first.resolve()))
        recycle.assert_any_call(str(second.resolve()))

    def test_delete_deduplicates_paths(self):
        source = self.root / "once.txt"
        source.write_text("recoverable")
        with patch.object(core, "send2trash") as recycle:
            deleted = delete_files([source, source])
        self.assertEqual(len(deleted), 1)
        recycle.assert_called_once()

    def test_delete_validates_batch_before_deleting_any_file(self):
        first = self.root / "first.txt"
        first.write_text("safe")
        with patch.object(core, "send2trash") as recycle:
            with self.assertRaises(FileNotFoundError):
                delete_files([first, self.root / "missing.txt"])
        recycle.assert_not_called()
        self.assertTrue(first.exists())

    def test_delete_rejects_directory(self):
        folder = self.root / "folder"
        folder.mkdir()
        with self.assertRaises(ValueError):
            delete_files([folder])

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


class SelectionModelTests(unittest.TestCase):
    def setUp(self):
        self.model = SelectionModel()

    def test_independent_toggle(self):
        self.assertTrue(self.model.toggle("row-1"))
        self.assertTrue(self.model.contains("row-1"))
        self.assertFalse(self.model.toggle("row-1"))
        self.assertFalse(self.model.contains("row-1"))

    def test_select_all_and_clear(self):
        rows = ["row-1", "row-2", "row-3"]
        self.model.select_all(rows)
        self.assertEqual(self.model.selected(rows), rows)
        self.model.clear()
        self.assertEqual(self.model.selected(rows), [])

    def test_selected_preserves_display_order_and_ignores_unknown_rows(self):
        self.model.add("row-3")
        self.model.add("row-1")
        self.assertEqual(self.model.selected(["row-1", "row-2", "row-3"]), ["row-1", "row-3"])


if __name__ == "__main__":
    unittest.main()
