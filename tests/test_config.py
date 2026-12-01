import os
import tempfile
import unittest
from pathlib import Path

from config import env_int, load_dotenv, sanitize_filename


class ConfigTests(unittest.TestCase):
    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename("ACME GmbH / Test"), "ACME GmbH _ Test")
        self.assertEqual(sanitize_filename(""), "video")

    def test_load_dotenv_does_not_override_existing(self):
        key = "QWFV_TEST_DOTENV_VALUE"
        os.environ.pop(key, None)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir, ".env")
            path.write_text(f"{key}=from-file\n", encoding="utf-8")
            load_dotenv(path)
            self.assertEqual(os.environ.get(key), "from-file")
            os.environ[key] = "from-env"
            load_dotenv(path)
            self.assertEqual(os.environ.get(key), "from-env")
        os.environ.pop(key, None)

    def test_env_int_reads_environment(self):
        os.environ["QWFV_TEST_INT"] = "17"
        try:
            self.assertEqual(env_int("QWFV_TEST_INT", 3), 17)
        finally:
            os.environ.pop("QWFV_TEST_INT", None)


if __name__ == "__main__":
    unittest.main()
