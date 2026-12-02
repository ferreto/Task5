import tempfile
import unittest
from pathlib import Path

from browser import _extension_id_from_url, start_screencast, validate_extension_dir


class FakeScreencast:
    def __init__(self):
        self.show_actions_kwargs = None
        self.start_kwargs = None

    def show_actions(self, **kwargs):
        self.show_actions_kwargs = kwargs

    def start(self, **kwargs):
        self.start_kwargs = kwargs


class FakePage:
    def __init__(self):
        self.screencast = FakeScreencast()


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

    def test_start_screencast_enables_click_highlighting(self):
        page = FakePage()
        with tempfile.TemporaryDirectory() as temp_dir:
            video = Path(temp_dir) / "video.webm"
            result = start_screencast(page, video, 1280, 720)

        self.assertEqual(result, video.resolve())
        style = page.screencast.show_actions_kwargs["style"]
        self.assertEqual(style["title"], "display: none")
        self.assertTrue(style["highlight"])
        self.assertTrue(style["point"])
        self.assertEqual(page.screencast.show_actions_kwargs["cursor"], "pointer")
        self.assertEqual(
            page.screencast.start_kwargs["size"], {"width": 1280, "height": 720}
        )


if __name__ == "__main__":
    unittest.main()
