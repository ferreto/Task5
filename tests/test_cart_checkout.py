import unittest

import logging
from unittest.mock import Mock, patch

import cart_checkout
from cart_checkout import (
    UnsupportedPlatformError,
    _text_matches,
    host_and_port,
    host_matches,
    is_unsupported_platform,
    normalize_url,
)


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


class PlatformGateTests(unittest.TestCase):
    def test_only_positively_detected_non_magento_is_unsupported(self):
        for platform in ("shopware", "shopify", "woocommerce"):
            self.assertTrue(is_unsupported_platform(platform), platform)
        for platform in ("magento", "unknown", None, ""):
            self.assertFalse(is_unsupported_platform(platform), repr(platform))

    def test_reach_checkout_stops_before_cart_for_non_magento(self):
        logger = logging.getLogger("test-platform-gate")
        with patch.object(
            cart_checkout, "open_shop",
            return_value=("https://shop.example", "shopware", ["shopware assets"]),
        ), patch.object(cart_checkout, "add_product_to_cart") as add_to_cart:
            with self.assertRaises(UnsupportedPlatformError) as caught:
                cart_checkout.reach_checkout(
                    Mock(), {"web": "https://shop.example"}, Mock(), logger
                )
        self.assertEqual(caught.exception.platform, "shopware")
        self.assertEqual(caught.exception.markers, ["shopware assets"])
        add_to_cart.assert_not_called()

    def test_reach_checkout_continues_for_magento_and_unknown(self):
        logger = logging.getLogger("test-platform-gate")
        for platform in ("magento", "unknown"):
            form = Mock()
            with patch.object(
                cart_checkout, "open_shop", return_value=("https://s", platform, [])
            ), patch.object(
                cart_checkout, "add_product_to_cart", return_value=True
            ) as add_to_cart, patch.object(
                cart_checkout, "go_to_cart"
            ), patch.object(
                cart_checkout, "go_to_checkout"
            ), patch.object(
                cart_checkout, "advance_to_address_form", return_value=form
            ), patch.object(
                cart_checkout.address_entry, "scroll_into_view"
            ), patch.object(
                cart_checkout, "is_blocked", return_value=False
            ):
                page = Mock()
                prep = cart_checkout.reach_checkout(page, {"web": "https://s"}, Mock(), logger)
            add_to_cart.assert_called_once()
            self.assertEqual(prep.platform, platform)


if __name__ == "__main__":
    unittest.main()
