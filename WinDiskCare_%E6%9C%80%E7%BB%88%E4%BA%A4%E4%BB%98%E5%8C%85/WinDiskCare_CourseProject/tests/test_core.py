import tempfile
import unittest
from pathlib import Path

from windiskcare.core import scan_directory, quarantine_files, restore_file, export_csv, list_quarantined

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_duplicate_and_empty_and_large(self):
        (self.root/'a.txt').write_text('same'); (self.root/'b.txt').write_text('same')
        (self.root/'zero').write_bytes(b''); (self.root/'big').write_bytes(b'x'*20)
        (self.root/'emptydir').mkdir()
        result = scan_directory(self.root, 0.00001)
        self.assertEqual(len(result.duplicate_groups),1)
        self.assertEqual(len(result.empty_files),1)
        self.assertIn(str(self.root/'big'),result.large_files)
        self.assertEqual(len(result.empty_dirs),1)
    def test_same_size_different_content_not_duplicate(self):
        (self.root/'a').write_text('abcd'); (self.root/'b').write_text('wxyz')
        self.assertEqual(scan_directory(self.root).duplicate_groups, [])
    def test_quarantine_restore_and_conflict_protection(self):
        source = self.root/'a.txt'; source.write_text('payload')
        qroot = self.root/'q'
        token = quarantine_files([source], qroot)[0]
        self.assertFalse(source.exists()); self.assertEqual(len(list_quarantined(qroot)),1)
        source.write_text('keep')
        with self.assertRaises(FileExistsError): restore_file(token,qroot)
        source.unlink(); restored = Path(restore_file(token,qroot))
        self.assertEqual(restored.read_text(),'payload')
    def test_csv_export(self):
        (self.root/'a').write_text('x'); (self.root/'b').write_text('x')
        result = scan_directory(self.root)
        dest = self.root/'out.csv'; export_csv(result,dest)
        self.assertIn('duplicate',dest.read_text(encoding='utf-8-sig'))

if __name__ == '__main__': unittest.main()
