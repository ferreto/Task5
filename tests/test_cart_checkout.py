import unittest

from cart_checkout import _text_matches, host_and_port, host_matches, normalize_url


class CartCheckoutHelperTests(unittest.TestCase):
    def test_normalize_url_adds_https(self):
        self.assertEqual(normalize_url("example.com"), "https://example.com")
        self.assertEqual(normalize_url("http://example.com"), "http://example.com")

    def test_host_and_port_ignores_default_ports(self):
        self.assertEqual(host_and_port("https://example.com:443/a"), ("example.com", None))
        self.assertEqual(host_and_port("http://example.com:80/a"), ("example.com", None))

    def test_host_matches_www_and_subdomains(self):
        self.assertTrue(host_matches("https://example.com", "https://www.example.com/x"))
        self.assertTrue(host_matches("https://example.com", "https://shop.example.com/x"))
        self.assertFalse(host_matches("https://example.com", "https://example.org/x"))

    def test_host_matches_rejects_different_ports(self):
        self.assertFalse(host_matches("https://example.com:8443", "https://example.com"))

    def test_text_matches_uses_word_boundaries(self):
        self.assertTrue(_text_matches("weiter", ["weiter"]))
        self.assertFalse(_text_matches("weiterlesen", ["weiter"]))
        self.assertTrue(_text_matches("alle akzeptieren", ["akzeptieren"]))
        self.assertFalse(_text_matches("cookie", ["ok"]))


if __name__ == "__main__":
    unittest.main()
