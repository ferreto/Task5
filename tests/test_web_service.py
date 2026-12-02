import tempfile
import unittest
from pathlib import Path

import web_service


class WebServiceCleanupTests(unittest.TestCase):
    def setUp(self):
        self.original_upload_dir = web_service.UPLOAD_DIR
        self.temp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self.temp_dir.name) / "uploads"
        self.upload_dir.mkdir()
        web_service.UPLOAD_DIR = self.upload_dir

    def tearDown(self):
        web_service.UPLOAD_DIR = self.original_upload_dir
        self.temp_dir.cleanup()

    def test_removes_previous_file_inside_upload_dir(self):
        path = self.upload_dir / "old.webm"
        path.write_bytes(b"old")
        web_service._remove_stored_file(path)
        self.assertFalse(path.exists())

    def test_does_not_remove_file_outside_upload_dir(self):
        path = Path(self.temp_dir.name) / "outside.webm"
        path.write_bytes(b"outside")
        web_service._remove_stored_file(path)
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
