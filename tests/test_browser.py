import tempfile
import unittest
from pathlib import Path

from browser import _extension_id_from_url, validate_extension_dir


class BrowserHelperTests(unittest.TestCase):
    def test_extension_id_from_url(self):
        self.assertEqual(
            _extension_id_from_url("chrome-extension://abcdef/background.js"), "abcdef"
        )
        self.assertEqual(
            _extension_id_from_url("chrome-extension://abcdef/"), "abcdef"
        )

    def test_extension_id_from_non_extension_url(self):
        self.assertIsNone(_extension_id_from_url("https://example.com/"))
        self.assertIsNone(_extension_id_from_url(""))

    def test_validate_extension_dir_requires_manifest(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(FileNotFoundError):
                validate_extension_dir(temp_dir)
            Path(temp_dir, "manifest.json").write_text("{}", encoding="utf-8")
            self.assertEqual(
                validate_extension_dir(temp_dir), Path(temp_dir).resolve()
            )


if __name__ == "__main__":
    unittest.main()
