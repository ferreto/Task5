import json
import re
import time
from dataclasses import dataclass
from typing import Optional, Sequence
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Locator, Page

import address_entry
from address_entry import AddressForm


CHECKOUT_RE = re.compile(r"(checkout|onepage|kasse|cassa)", re.IGNORECASE)
CHECKOUT_CART_RE = re.compile(r"/checkout/cart(?:/|$)", re.IGNORECASE)
CART_URL_RE = re.compile(r"(cart|warenkorb|basket)", re.IGNORECASE)

PRODUCT_DISCOVERY_TIMEOUT_MS = 10000
ADD_BUTTON_TIMEOUT_MS = 10000

START_URL_OVERRIDES = {
    "abo.haz.de": "https://abo.haz.de/vorsorgeordner",
    "50-ml.de": "https://50-ml.de/st-barth-tonico-al-melone",
}

COOKIE_TEXTS = (
    "alle cookie akzeptieren",
    "alle cookies akzeptieren",
    "alle akzeptieren",
    "alle zulassen",
    "akzeptieren",
    "zustimmen",
    "einverstanden",
    "verstanden",
    "accept all cookies",
    "accept all",
    "accept",
    "i agree",
    "agree",
    "got it",
    "ok",
    "close",
    "schließen",
    "schliessen",
)

ADD_TO_CART_SELECTORS = (
    "form#product_addtocart_form #product-addtocart-button",
    "form#product_addtocart_form button.tocart",
    "form#product_addtocart_form .action.tocart",
    "form#product_addtocart_form button[type='submit']",
    "#product-addtocart-button",
    "button.tocart",
    ".action.tocart",
    "#order_btn",
    "input#order_btn_mobile",
    "button[name='add']",
    "input[name='add']",
    "[data-action='add-to-cart']",
    "button[data-action='add-to-cart']",
    "button[title*='Warenkorb' i]",
    "button[title*='Add to Cart' i]",
    "button[aria-label*='Warenkorb' i]",
    "button[aria-label*='Add to Cart' i]",
    "button[data-testid*='add-to-cart' i]",
)

ADD_TO_CART_TEXTS = (
    "in den warenkorb",
    "in den korb",
    "add to cart",
    "add to basket",
    "jetzt kaufen",
    "kaufen",
    "buy now",
    "jetzt bestellen",
    "bestellen",
)

SHOP_LISTING_SELECTORS = (
    "a[href*='/produkte']",
    "a[href*='/products']",
    "a[href*='/shop']",
    "a[href*='/kategorie']",
    "a[href*='/kategorien']",
    "a[href*='/collections']",
    "a[href*='/produktart']",
    "a[href*='/abos/']",
    "a[href*='/sortiment']",
    "a[href*='/kollektion']",
    "a[href*='/alle-']",
)

SHOP_LISTING_TEXTS = (
    "alle produkte",
    "produkte",
    "products",
    "shop",
    "kategorie",
    "kategorien",
    "angebote entdecken",
    "alle angebote",
    "abos",
    "abonnements",
    "sortiment",
    "kollektion",
    "alle artikel",
    "artikel",
)

PRODUCT_LINK_SELECTORS = (
    "a.product-item-link",
    ".product-item a.product",
    ".product-item-info a",
    ".product-item-photo",
    "li.product a",
    ".product-name a",
    ".product-shop a",
    "a.product-image",
    "a[class*='product-image']",
    "a.product-item",
    "a[class*='product-item']",
    "a.product-image-link",
    "a.action.todetails",
    "a[class*='todetails']",
    ".product-card a",
    "[class*='product-card'] a",
    "[class*='product-box'] a",
    "[class*='product-item'] a",
    "[data-testid*='product'] a",
    "main a[href*='/product']",
    "a[href*='/p/']",
    "a[href*='/artikel/']",
)

PRODUCT_LINK_TEXTS = (
    "zum angebot",
    "angebot ansehen",
    "details ansehen",
    "produkt ansehen",
    "mehr erfahren",
)

CART_LINK_SELECTORS = (
    "a.action.showcart",
    "a.showcart",
    "[data-block='minicart'] a",
    "a[href*='/checkout/cart']",
    "a[href$='/cart']",
    "a[href*='/cart/']",
    "a[href*='/warenkorb']",
)

CART_LINK_TEXTS = ("warenkorb", "shopping cart", "cart")

CHECKOUT_BUTTON_SELECTORS = (
    "button[data-role='proceed-to-checkout']",
    ".checkout-methods-items .action.primary",
    "button.checkout",
    "a.checkout",
    "[data-testid='proceed-to-checkout']",
    "button[name='checkout']",
    ".begin-checkout-btn",
    "a[href*='/checkout/confirm']",
)

CHECKOUT_BUTTON_TEXTS = (
    "zur kasse",
    "weiter zur kasse",
    "proceed to checkout",
    "go to checkout",
    "checkout",
    "kasse",
)

GUEST_TEXTS = (
    "als gast fortfahren",
    "als gast bestellen",
    "continue as guest",
    "guest checkout",
    "weiter als gast",
)

AGE_GATE_TEXTS = (
    "bestätigen",
    "bestatigen",
    "ja, ich bin 18",
    "ich bin mindestens 18",
    "i am 18",
    "i am over 18",
    "yes, i am 18",
)

AGE_GATE_SELECTORS = (
    "#awm-modal--age-verification",
    "[id*='age-verification' i]",
    "[id*='ageverification' i]",
    "[class*='age-verification' i]",
)

CONTINUE_TEXTS = (
    "weiter zur versandadresse",
    "continue to shipping",
    "weiter",
    "continue",
    "next",
)

SKIP_LINK_RE = re.compile(
    r"(cart|checkout|kasse|login|anmelden|account|konto|wishlist|merkliste|"
    r"compare|vergleich|search|suche|newsletter|datenschutz|privacy|agb|terms|"
    r"impressum|kontakt|contact|mailto:|tel:|javascript:)",
    re.IGNORECASE,
)

GENERIC_LINK_RE = re.compile(
    r"(cart|checkout|kasse|login|anmelden|account|konto|wishlist|merkliste|"
    r"compare|vergleich|search|suche|newsletter|datenschutz|privacy|agb|terms|"
    r"impressum|kontakt|contact|mailto:|tel:|javascript:|versand|lieferung|"
    r"zahlung|widerruf|faq|about|ueber-uns|über-uns|blog|news|presse|"
    r"karriere|jobs|service|sitemap|cookie|home|startseite|index\.html)",
    re.IGNORECASE,
)

PLATFORM_JS = """
(() => {
  const markers = [];
  const html = (document.documentElement ? document.documentElement.innerHTML : '') || '';
  const lower = html.toLowerCase();
  const generatorNode = document.querySelector('meta[name="generator"]');
  const generator = (generatorNode && generatorNode.content ? generatorNode.content : '').toLowerCase();
  const assets = Array.from(document.querySelectorAll('script[src], link[href]'))
    .map((el) => (el.getAttribute('src') || el.getAttribute('href') || ''))
    .join(' ')
    .toLowerCase();
  const has = (value) => lower.includes(value) || generator.includes(value) || assets.includes(value);
  const add = (marker) => { if (!markers.includes(marker)) markers.push(marker); };

  let magento = 0;
  try {
    if (localStorage.getItem('mage-cache-storage') != null) { magento += 100; add('localStorage:mage-cache-storage'); }
  } catch (e) {}
  if (document.querySelector('[data-mage-init]')) { magento += 90; add('data-mage-init'); }
  if (window.checkoutConfig) { magento += 90; add('window.checkoutConfig'); }
  if (document.querySelector('script[src*="/mage/"], link[href*="/mage/"]')) { magento += 50; add('mage assets'); }
  if (has('/static/version')) { magento += 20; add('/static/version'); }
  if (has('magento_')) { magento += 10; add('magento_'); }
  if (generator.includes('magento')) { magento += 30; add('generator:magento'); }

  let shopify = 0;
  try { if (window.Shopify) { shopify += 80; add('window.Shopify'); } } catch (e) {}
  try {
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (key && key.indexOf('shopify') === 0) { shopify += 40; add('localStorage:shopify'); break; }
    }
  } catch (e) {}
  if (has('cdn.shopify.com')) { shopify += 30; add('cdn.shopify.com'); }
  if (document.querySelector('.shopify-section, [data-shopify]')) { shopify += 20; add('shopify DOM'); }
  if (generator.includes('shopify')) { shopify += 30; add('generator:shopify'); }

  let woocommerce = 0;
  if (generator.includes('woocommerce')) { woocommerce += 40; add('generator:woocommerce'); }
  if (document.querySelector('script[src*="/wp-content/plugins/woocommerce/"], link[href*="/wp-content/plugins/woocommerce/"]')) {
    woocommerce += 40; add('woocommerce assets');
  }
  if (document.body && document.body.classList.contains('woocommerce')) { woocommerce += 20; add('body.woocommerce'); }
  if (has('/wp-json/wc/')) { woocommerce += 10; add('/wp-json/wc/'); }

  let shopware = 0;
  try { if (window.shopware) { shopware += 50; add('window.shopware'); } } catch (e) {}
  try { if (window.shopwareAnalytics) { shopware += 40; add('window.shopwareAnalytics'); } } catch (e) {}
  if (generator.includes('shopware')) { shopware += 40; add('generator:shopware'); }
  if (has('/bundles/storefront/')) { shopware += 20; add('/bundles/storefront/'); }
  if (has('shopwareanalytics') || has('shopware6')) { shopware += 20; add('shopware assets'); }

  const scores = { magento, shopify, woocommerce, shopware };
  let platform = 'unknown';
  let best = 0;
  for (const [name, score] of Object.entries(scores)) {
    if (score > best) { platform = name; best = score; }
  }
  if (best < 20) platform = 'unknown';
  return { platform, markers, scores };
})()
"""

CART_STATE_JS = """
(() => {
  try {
    const raw = localStorage.getItem('mage-cache-storage');
    if (raw == null) return { found: false, count: 0 };
    const data = JSON.parse(raw);
    const cart = (data && data.cart) ? data.cart : {};
    const items = Array.isArray(cart.items) ? cart.items.length : 0;
    return {
      found: true,
      count: Number(cart.summary_count || 0),
      items: items
    };
  } catch (error) {
    return { found: false, count: 0, error: String(error) };
  }
})()
"""


class CheckoutError(RuntimeError):
    pass


SUPPORTED_PLATFORM = "magento"


def is_unsupported_platform(platform: Optional[str]) -> bool:
    """True when the shop was positively identified as a non-Magento platform.

    ``unknown`` is not treated as unsupported: a Magento shop whose home page
    carries too few markers must not be skipped by mistake. Such a shop is
    still stopped safely later if QWFV does not attach to its checkout form.
    """
    return platform not in (SUPPORTED_PLATFORM, "unknown", None, "")


class UnsupportedPlatformError(CheckoutError):
    def __init__(self, platform: str, markers: Optional[list] = None):
        super().__init__(
            f"unsupported shop platform '{platform}': Task 5 supports Magento only"
        )
        self.platform = platform
        self.markers = list(markers or [])


@dataclass
class CheckoutOptions:
    navigation_timeout_ms: int = 45000
    form_timeout_ms: int = 45000
    cart_timeout_ms: int = 8000


@dataclass
class CheckoutPreparation:
    page: Page
    form: AddressForm
    url: str
    platform: str
    platform_markers: list[str]
    cart_confirmed: bool


def normalize_url(url: str) -> str:
    return url if "://" in url else "https://" + url


def host_and_port(url: Optional[str]):
    if not url:
        return None
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().strip(".")
        port = parts.port
    except ValueError:
        return None
    if not host:
        return None
    if port in (80, 443):
        port = None
    return host, port


def host_matches(page_url: Optional[str], current_url: Optional[str]) -> bool:
    page = host_and_port(page_url)
    current = host_and_port(current_url)
    if page is None or current is None:
        return False
    page_host, page_port = page
    current_host, current_port = current
    if page_port != current_port:
        return False
    if page_host == current_host:
        return True
    if page_host == "www." + current_host or current_host == "www." + page_host:
        return True
    if "." in page_host and "." in current_host:
        if page_host.endswith("." + current_host) or current_host.endswith("." + page_host):
            return True
    return False


def _scopes(page: Page):
    scopes = [page]
    try:
        main_frame = page.main_frame
        for frame in page.frames:
            if frame != main_frame:
                scopes.append(frame)
    except Exception:
        pass
    return scopes


def _is_visible(loc: Locator, require_enabled: bool = True) -> bool:
    try:
        if not loc.is_visible():
            return False
        if require_enabled and not loc.is_enabled():
            return False
        box = loc.bounding_box()
        return bool(box and box["width"] > 1 and box["height"] > 1)
    except Exception:
        return False


def _text_of(loc: Locator) -> str:
    parts = []
    try:
        parts.append(loc.inner_text(timeout=1000))
    except Exception:
        pass
    for attribute in ("value", "aria-label", "title", "alt"):
        try:
            value = loc.get_attribute(attribute)
            if value:
                parts.append(value)
        except Exception:
            pass
    return address_entry.normalize_text(" ".join(parts))


def _text_matches(text: str, phrases: Sequence[str]) -> bool:
    if not text:
        return False
    normalized = address_entry.normalize_text(text)
    for phrase in phrases:
        normalized_phrase = address_entry.normalize_text(phrase)
        if normalized_phrase and re.search(
            rf"(?<!\w){re.escape(normalized_phrase)}(?!\w)", normalized
        ):
            return True
    return False


def find_text_element(
    page: Page,
    phrases: Sequence[str],
    selectors: Sequence[str],
    timeout_ms: int = 0,
    require_enabled: bool = True,
) -> Optional[Locator]:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        for scope in _scopes(page):
            for selector in selectors:
                try:
                    locator = scope.locator(selector)
                    count = locator.count()
                except Exception:
                    continue
                for index in range(min(count, 50)):
                    candidate = locator.nth(index)
                    if not _is_visible(candidate, require_enabled=require_enabled):
                        continue
                    if _text_matches(_text_of(candidate), phrases):
                        return candidate
        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(200)


def click_text_element(
    page: Page,
    phrases: Sequence[str],
    selectors: Sequence[str],
    timeout_ms: int = 0,
    logger=None,
) -> bool:
    element = find_text_element(page, phrases, selectors, timeout_ms)
    if element is None:
        return False
    try:
        element.click(timeout=5000)
        page.wait_for_timeout(300)
        return True
    except Exception as exc:
        if logger is not None:
            logger.debug("click failed for %s: %s", phrases, exc)
        return False


def _dismiss_age_gate(page: Page, logger) -> bool:
    for selector in AGE_GATE_SELECTORS:
        try:
            gates = page.locator(selector)
            for index in range(min(gates.count(), 5)):
                gate = gates.nth(index)
                if not _is_visible(gate, require_enabled=False):
                    continue
                buttons = gate.locator("button, [role='button'], input[type='submit']")
                for button_index in range(min(buttons.count(), 20)):
                    button = buttons.nth(button_index)
                    if not _is_visible(button):
                        continue
                    if not _text_matches(_text_of(button), AGE_GATE_TEXTS):
                        continue
                    try:
                        button.click(timeout=5000)
                    except Exception as exc:
                        logger.debug("age gate click failed: %s", exc)
                        continue
                    page.wait_for_timeout(700)
                    logger.info("confirmed age verification")
                    return True
        except Exception:
            pass
    return False


def _remove_marketing_dialogs(page: Page) -> None:
    try:
        page.evaluate(
            """() => {
                document.querySelectorAll(
                    "[data-kl-scroll-locking-modal='true'], [data-klaviyo-form], [id^='klaviyo']"
                ).forEach(el => el.remove());
                document.querySelectorAll("[role='dialog'][aria-modal='true']").forEach(el => {
                    const text = (el.innerText || '').toLowerCase();
                    if (text.includes('newsletter') || el.querySelector("input[type='email']")) {
                        el.remove();
                    }
                });
                document.body.style.overflow = '';
                document.documentElement.style.overflow = '';
            }"""
        )
    except Exception:
        pass


def dismiss_overlays(page: Page, logger, rounds: int = 3) -> None:
    button_selectors = (
        "button",
        "a",
        "input[type='submit']",
        "input[type='button']",
        "[role='button']",
    )
    _remove_marketing_dialogs(page)
    for _ in range(rounds):
        confirmed_age = _dismiss_age_gate(page, logger)
        clicked = click_text_element(
            page, COOKIE_TEXTS, button_selectors, timeout_ms=800, logger=logger
        )
        if not confirmed_age and not clicked:
            try:
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
            except Exception:
                pass
            break
        page.wait_for_timeout(400)
    _remove_marketing_dialogs(page)


def detect_platform(page: Page) -> tuple[str, list[str]]:
    try:
        result = page.evaluate(PLATFORM_JS)
        if isinstance(result, dict):
            return str(result.get("platform") or "unknown"), list(result.get("markers") or [])
    except Exception:
        pass
    return "unknown", []


def is_blocked(page: Page) -> bool:
    try:
        title = address_entry.normalize_text(page.title())
    except Exception:
        title = ""
    if "just a moment" in title or "attention required" in title:
        return True
    try:
        for selector in (
            "#challenge-form",
            "#challenge-running",
            "#cf-challenge-running",
            ".cf-browser-verification",
            "#cf-please-wait",
        ):
            if page.locator(selector).count() > 0:
                return True
    except Exception:
        pass
    return False


def open_shop(page: Page, web: str, options: CheckoutOptions, logger) -> tuple[str, str, list[str]]:
    url = normalize_url(str(web or "").strip())
    if not url:
        raise CheckoutError("company has no website")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=options.navigation_timeout_ms)
    except Exception as first_error:
        if url.startswith("https://"):
            fallback = "http://" + url[len("https://") :]
            try:
                page.goto(
                    fallback,
                    wait_until="domcontentloaded",
                    timeout=options.navigation_timeout_ms,
                )
            except Exception:
                raise CheckoutError(f"could not open {url}: {first_error}") from first_error
        else:
            raise CheckoutError(f"could not open {url}: {first_error}") from first_error

    page.wait_for_timeout(1000)
    if is_blocked(page):
        raise CheckoutError("site is blocked by a Cloudflare challenge")
    dismiss_overlays(page, logger)
    platform, markers = detect_platform(page)
    logger.info("shop opened: %s (platform=%s)", page.url, platform)
    return page.url, platform, markers


def _find_direct_add_link(page: Page) -> Optional[Locator]:
    for selector in (
        "a[href*='/checkout/cart/add']",
        "a[href*='cart/add/product']",
        "a[href*='/cart/add/']",
    ):
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 20)):
                candidate = locator.nth(index)
                if _is_visible(candidate):
                    return candidate
        except Exception:
            pass
    return None


def _find_add_button(page: Page, require_enabled: bool = True) -> Optional[Locator]:
    for selector in ADD_TO_CART_SELECTORS:
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 20)):
                candidate = locator.nth(index)
                if _is_visible(candidate, require_enabled=require_enabled):
                    return candidate
        except Exception:
            pass
    element = find_text_element(
        page,
        ADD_TO_CART_TEXTS,
        ("button", "input[type='submit']", "a", "[role='button']"),
        timeout_ms=0,
        require_enabled=require_enabled,
    )
    return element


def _looks_like_product_link(loc: Locator, page_url: str) -> bool:
    try:
        href = loc.get_attribute("href") or ""
    except Exception:
        return False
    if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
        return False
    absolute = urljoin(page_url, href)
    if not host_matches(absolute, page_url):
        return False
    path = urlsplit(absolute).path or ""
    if SKIP_LINK_RE.search(path):
        return False
    if len(path) <= 1:
        return False
    return True


def _find_product_link(page: Page) -> Optional[Locator]:
    for selector in PRODUCT_LINK_SELECTORS:
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 30)):
                candidate = locator.nth(index)
                if _is_visible(candidate) and _looks_like_product_link(candidate, page.url):
                    return candidate
        except Exception:
            pass

    try:
        locator = page.locator("a[href]")
        for index in range(min(locator.count(), 200)):
            candidate = locator.nth(index)
            if not _is_visible(candidate):
                continue
            try:
                classes = (candidate.get_attribute("class") or "").lower()
                parent_classes = candidate.evaluate(
                    "el => el.parentElement ? (el.parentElement.className || '') : ''"
                ).lower()
            except Exception:
                classes = ""
                parent_classes = ""
            if "product" not in classes and "product" not in parent_classes:
                continue
            if _looks_like_product_link(candidate, page.url):
                return candidate
    except Exception:
        pass

    try:
        locator = page.locator("a[href]")
        for index in range(min(locator.count(), 300)):
            candidate = locator.nth(index)
            if not _is_visible(candidate):
                continue
            if not _text_matches(_text_of(candidate), PRODUCT_LINK_TEXTS):
                continue
            if _looks_like_product_link(candidate, page.url):
                return candidate
    except Exception:
        pass
    return None


def _open_listing_href(page: Page, href: str, options: CheckoutOptions, logger) -> bool:
    if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
        return False
    target_url = urljoin(page.url, href)
    target = urlsplit(target_url)
    if target.scheme not in {"http", "https"} or not host_matches(target_url, page.url):
        return False
    target_url = target._replace(fragment="").geturl()
    if target_url == urlsplit(page.url)._replace(fragment="").geturl():
        return False
    try:
        page.goto(
            target_url,
            wait_until="domcontentloaded",
            timeout=options.navigation_timeout_ms,
        )
        page.wait_for_timeout(1200)
        dismiss_overlays(page, logger)
        logger.info("opened shop listing: %s", target_url)
        return True
    except Exception as exc:
        logger.debug("could not open shop listing %s: %s", target_url, exc)
        return False


def _generic_listing_candidates(page: Page) -> list[str]:
    try:
        items = page.evaluate(
            """
            () => Array.from(document.querySelectorAll('a[href]')).map((a) => {
              const norm = (s) => (s || '').replace(/\\s+/g, ' ').trim();
              const vis = !!(a.offsetWidth || a.offsetHeight || a.getClientRects().length);
              const parent = a.parentElement;
              return {
                href: a.getAttribute('href') || '',
                text: norm(a.innerText || a.textContent || ''),
                cls: a.getAttribute('class') || '',
                parent_cls: parent ? (parent.getAttribute('class') || '') : '',
                in_nav: !!(a.closest('nav, header, [role=navigation]')),
                visible: vis,
              };
            })
            """
        )
    except Exception:
        return []

    scored = []
    seen = set()
    for item in items or []:
        if not item.get("visible"):
            continue
        href = item.get("href") or ""
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absolute = urljoin(page.url, href)
        if not host_matches(absolute, page.url):
            continue
        path = urlsplit(absolute).path or ""
        if len(path) <= 1 or GENERIC_LINK_RE.search(path):
            continue
        key = absolute.split("#", 1)[0]
        if key in seen:
            continue
        seen.add(key)
        score = 0
        if item.get("in_nav"):
            score += 3
        if path.endswith(".html"):
            score += 2
        classes = (str(item.get("cls") or "") + " " + str(item.get("parent_cls") or "")).lower()
        if any(word in classes for word in ("nav", "menu", "category", "kategorie")):
            score += 2
        text = str(item.get("text") or "")
        if 0 < len(text) <= 40:
            score += 1
        if score <= 0:
            continue
        scored.append((score, absolute))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [href for _, href in scored[:5]]


def _open_shop_listing(page: Page, options: CheckoutOptions, logger) -> bool:
    for selector in SHOP_LISTING_SELECTORS:
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 30)):
                candidate = locator.nth(index)
                if not _is_visible(candidate):
                    continue
                href = candidate.get_attribute("href") or ""
                if _open_listing_href(page, href, options, logger):
                    return True
        except Exception:
            pass

    try:
        locator = page.locator("a[href]")
        for index in range(min(locator.count(), 300)):
            candidate = locator.nth(index)
            if not _is_visible(candidate):
                continue
            if not _text_matches(_text_of(candidate), SHOP_LISTING_TEXTS):
                continue
            href = candidate.get_attribute("href") or ""
            if _open_listing_href(page, href, options, logger):
                return True
    except Exception:
        pass

    for target in _generic_listing_candidates(page):
        if not _open_listing_href(page, target, options, logger):
            continue
        if wait_for_product_link(page, 3000) is not None:
            return True
    return False


def wait_for_product_link(
    page: Page, timeout_ms: int = PRODUCT_DISCOVERY_TIMEOUT_MS
) -> Optional[Locator]:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        link = _find_product_link(page)
        if link is not None:
            return link
        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(500)


def wait_for_add_button(
    page: Page, timeout_ms: int = ADD_BUTTON_TIMEOUT_MS
) -> Optional[Locator]:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        button = _find_add_button(page, require_enabled=True)
        if button is not None:
            return button
        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(400)


def _navigate_product(page: Page, link: Locator, options: CheckoutOptions, logger) -> None:
    href = link.get_attribute("href") or ""
    target = urljoin(page.url, href)
    logger.info("opening product page: %s", target)
    page.goto(target, wait_until="domcontentloaded", timeout=options.navigation_timeout_ms)
    page.wait_for_timeout(1000)
    dismiss_overlays(page, logger)


def _search_for_product(page: Page, options: CheckoutOptions, logger) -> bool:
    search_selectors = (
        "input[name='q']",
        "input[type='search']",
        "input[name='search']",
        "input[placeholder*='Suche' i]",
        "input[placeholder*='Search' i]",
    )
    search = address_entry.find_visible(page, search_selectors, 1000)
    if search is None:
        return False
    try:
        address_entry.mouse_click_locator(page, search, logger)
        address_entry.clear_input(page, search)
        page.keyboard.type("test", delay=80)
        page.keyboard.press("Enter")
        page.wait_for_load_state("domcontentloaded", timeout=options.navigation_timeout_ms)
        page.wait_for_timeout(1200)
        dismiss_overlays(page, logger)
        return _find_product_link(page) is not None
    except Exception:
        return False


def _radio_label(page: Page, radio: Locator) -> Optional[Locator]:
    radio_id = radio.get_attribute("id") or ""
    if radio_id:
        try:
            label = page.locator(f"label[for={json.dumps(radio_id)}]").first
            if label.count() and _is_visible(label):
                return label
        except Exception:
            pass
    try:
        label = radio.locator("xpath=ancestor::label[1]").first
        if label.count() and _is_visible(label):
            return label
    except Exception:
        pass
    return None


def _select_radio(page: Page, radio: Locator, logger) -> bool:
    try:
        if not radio.is_enabled():
            return False
    except Exception:
        pass
    label = _radio_label(page, radio)
    if label is not None:
        try:
            label.click(timeout=3000)
            page.wait_for_timeout(100)
            if radio.is_checked():
                return True
        except Exception as exc:
            logger.debug("radio label click failed: %s", exc)
    if _is_visible(radio):
        try:
            radio.click(timeout=3000)
            page.wait_for_timeout(100)
            if radio.is_checked():
                return True
        except Exception as exc:
            logger.debug("radio click failed: %s", exc)
    try:
        radio.check(force=True, timeout=3000)
        page.wait_for_timeout(100)
        return radio.is_checked()
    except Exception:
        return False


def choose_required_options(page: Page, logger) -> None:
    dismiss_overlays(page, logger)
    selectors = (
        "form[action*='cart'] select",
        "select[name*='super_attribute']",
        ".product-options-wrapper select",
        "select[required]",
    )
    for selector in selectors:
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 20)):
                select = locator.nth(index)
                if not _is_visible(select, require_enabled=False):
                    continue
                try:
                    options = select.evaluate(
                        "el => Array.from(el.options || []).map(o => ({value: o.value, disabled: !!o.disabled}))"
                    )
                except Exception:
                    options = []
                for option in options:
                    if option.get("disabled") or not str(option.get("value") or "").strip():
                        continue
                    try:
                        select.select_option(value=option["value"])
                        page.wait_for_timeout(200)
                    except Exception:
                        pass
                    break
        except Exception:
            pass

    try:
        radios = page.locator(
            "form[action*='cart'] input[type='radio'], .product-options-wrapper input[type='radio']"
        )
        checked_names = set()
        for index in range(min(radios.count(), 40)):
            radio = radios.nth(index)
            name = radio.get_attribute("name") or ""
            if name in checked_names:
                continue
            if radio.is_checked():
                checked_names.add(name)
                continue
            if _select_radio(page, radio, logger):
                checked_names.add(name)
                page.wait_for_timeout(150)
    except Exception:
        pass

    try:
        attributes = page.locator(".swatch-attribute")
        for index in range(min(attributes.count(), 10)):
            attribute = attributes.nth(index)
            try:
                if attribute.locator("input[type='radio']:checked").count() > 0:
                    continue
            except Exception:
                pass
            first_swatch = attribute.locator(".swatch-option").first
            if _is_visible(first_swatch, require_enabled=False):
                try:
                    is_radio_label = first_swatch.evaluate(
                        """el => !!(el.tagName === 'LABEL' && el.htmlFor &&
                            document.getElementById(el.htmlFor) &&
                            document.getElementById(el.htmlFor).type === 'radio')"""
                    )
                except Exception:
                    is_radio_label = False
                if is_radio_label:
                    continue
                try:
                    first_swatch.click()
                    page.wait_for_timeout(150)
                except Exception:
                    pass
    except Exception:
        pass

    page.wait_for_timeout(300)
    logger.info("selected required product options")


def _has_required_options(page: Page) -> bool:
    for selector in (
        "select[name*='super_attribute']",
        ".product-options-wrapper select",
        ".product-options-wrapper input[type='radio']",
        ".swatch-attribute",
    ):
        try:
            if page.locator(selector).count() > 0:
                return True
        except Exception:
            pass
    return False


def cart_state(page: Page) -> dict:
    try:
        result = page.evaluate(CART_STATE_JS)
        if isinstance(result, dict):
            return result
    except Exception:
        pass
    return {"found": False, "count": 0}


def _shopware_cart_signal(page: Page) -> bool:
    for selector in (".begin-checkout-btn", ".line-item-remove-button"):
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 10)):
                if _is_visible(locator.nth(index), require_enabled=False):
                    return True
        except Exception:
            pass

    try:
        header = page.locator(".header-cart-btn").first
        if header.count() and _is_visible(header, require_enabled=False):
            match = re.search(r"(\d+(?:[.,]\d{2}))\s*€", _text_of(header))
            if match and float(match.group(1).replace(",", ".")) > 0:
                return True
    except Exception:
        pass
    return False


def _cart_link_count_signal(page: Page) -> bool:
    selectors = (
        "a[href*='/checkout/cart']",
        "a[href*='/cart']",
        "a.showcart",
        "[data-block='minicart'] a",
    )
    for selector in selectors:
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 20)):
                candidate = locator.nth(index)
                if not _is_visible(candidate, require_enabled=False):
                    continue
                text = _text_of(candidate)
                match = re.search(r"\b(\d{1,4})\b", text)
                if match and int(match.group(1)) > 0:
                    return True
        except Exception:
            pass

    for selector in (
        ".minicart-items .item",
        ".block-minicart .items .item",
        ".cart-items .item",
        "[data-cart-item]",
    ):
        try:
            if page.locator(selector).count() > 0:
                return True
        except Exception:
            pass
    return False


def _cart_dom_signal(page: Page) -> bool:
    if _shopware_cart_signal(page):
        return True
    if _cart_link_count_signal(page):
        return True

    markers = (
        ".message-success",
        ".counter-number",
        ".minicart-wrapper .counter",
        "[data-block='minicart'] .counter",
    )
    for selector in markers:
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 10)):
                candidate = locator.nth(index)
                if not _is_visible(candidate, require_enabled=False):
                    continue
                text = _text_of(candidate)
                if any(word in text for word in ("added", "hinzugefügt", "success", "erfolg")):
                    return True
                if text.isdigit() and int(text) > 0:
                    return True
        except Exception:
            pass
    return False


CART_ITEM_SELECTORS = (
    "#shopping-cart-table tbody tr",
    ".cart.item",
    ".cart-item",
    "tr.item-info",
    "[data-cart-item]",
    ".cart.table-wrapper tbody tr",
    ".block-minicart .items .item",
    ".minicart-items .item",
)


def cart_page_has_items(page: Page) -> bool:
    state = cart_state(page)
    if state.get("found") and (
        int(state.get("count") or 0) > 0 or int(state.get("items") or 0) > 0
    ):
        return True
    if _cart_dom_signal(page):
        return True
    for selector in CART_ITEM_SELECTORS:
        try:
            if page.locator(selector).count() > 0:
                return True
        except Exception:
            pass
    try:
        text = address_entry.normalize_text(page.locator("body").inner_text(timeout=2000))
    except Exception:
        text = ""
    if re.search(
        r"(warenkorb ist leer|cart is empty|ihr warenkorb ist leer)",
        text,
        re.IGNORECASE,
    ):
        return False
    return False


def wait_for_cart_update(page: Page, timeout_ms: int) -> bool:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        state = cart_state(page)
        if state.get("found") and (
            int(state.get("count") or 0) > 0 or int(state.get("items") or 0) > 0
        ):
            return True
        if _cart_dom_signal(page):
            return True
        if time.monotonic() >= deadline:
            return False
        page.wait_for_timeout(400)


def _submit_add_form(page: Page, logger) -> bool:
    for selector in (
        "form#product_addtocart_form[action*='cart/add']",
        "form[action*='cart/add']",
        "form[action*='checkout/cart/add']",
    ):
        try:
            forms = page.locator(selector)
            for index in range(min(forms.count(), 5)):
                form = forms.nth(index)
                try:
                    form.evaluate("el => el.submit()")
                except Exception:
                    continue
                page.wait_for_timeout(1500)
                logger.info("submitted product form directly")
                return True
        except Exception:
            pass
    return False


def _blocking_loader_visible(page: Page) -> bool:
    for selector in (
        ".bodyLoader",
        ".loaderBox",
        ".loading-mask",
        ".preloader",
        ".page-loader",
    ):
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 5)):
                if _is_visible(locator.nth(index), require_enabled=False):
                    return True
        except Exception:
            pass
    return False


def _at_checkout(page: Page) -> bool:
    url = page.url if isinstance(page.url, str) else ""
    return bool(CHECKOUT_RE.search(url)) and not bool(CHECKOUT_CART_RE.search(url))


def _confirm_cart(page: Page, options: CheckoutOptions, logger) -> bool:
    if wait_for_cart_update(page, options.cart_timeout_ms):
        return True
    if _at_checkout(page):
        return False
    parts = urlsplit(page.url)
    if not parts.scheme or not parts.netloc:
        return False
    cart_url = f"{parts.scheme}://{parts.netloc}/checkout/cart/"
    try:
        page.goto(
            cart_url,
            wait_until="domcontentloaded",
            timeout=options.navigation_timeout_ms,
        )
        page.wait_for_timeout(1500)
        dismiss_overlays(page, logger)
        if cart_page_has_items(page):
            logger.info("cart confirmed on the cart page")
            return True
    except Exception as exc:
        logger.debug("cart page verification failed: %s", exc)
    return False


def _on_shop_home(page: Page) -> bool:
    path = urlsplit(page.url).path.strip("/").lower()
    return path in ("", "index.php", "de", "en", "home")


def _has_product_form(page: Page) -> bool:
    return bool(
        page.query_selector(
            "form#product_addtocart_form, form[action*='cart/add'], "
            "#product-addtocart-button"
        )
    )


def add_product_to_cart(
    page: Page, options: CheckoutOptions, logger
) -> bool:
    dismiss_overlays(page, logger)

    if _on_shop_home(page) and not _has_product_form(page):
        home_product = _find_product_link(page)
        if home_product is not None:
            logger.info("opening product page from the shop home")
            _navigate_product(page, home_product, options, logger)

    add_button = _find_add_button(page, require_enabled=True)
    if add_button is None:
        product_link = wait_for_product_link(page)
        if product_link is None and _open_shop_listing(page, options, logger):
            product_link = wait_for_product_link(page, 5000)
        if product_link is None and _search_for_product(page, options, logger):
            product_link = wait_for_product_link(page, 5000)
        if product_link is None:
            if _submit_add_form(page, logger):
                return _confirm_cart(page, options, logger)
            raise CheckoutError("no product link found on the shop page")
        _navigate_product(page, product_link, options, logger)

        add_button = wait_for_add_button(page)
        if add_button is None:
            choose_required_options(page, logger)
            add_button = wait_for_add_button(page, 5000)
        if add_button is None:
            disabled_button = _find_add_button(page, require_enabled=False)
            if disabled_button is not None:
                choose_required_options(page, logger)
                add_button = wait_for_add_button(page, 5000)
        if add_button is None:
            if _submit_add_form(page, logger):
                return _confirm_cart(page, options, logger)
            raise CheckoutError("add-to-cart button not found on the product page")

    if add_button is not None and _has_required_options(page):
        choose_required_options(page, logger)
        refreshed_add = _find_add_button(page, require_enabled=True)
        if refreshed_add is not None:
            add_button = refreshed_add

    confirmed = False
    follow_up_clicked = False
    for attempt in range(2):
        before_url = page.url
        clicked_text = _text_of(add_button) if add_button is not None else ""
        if attempt == 0:
            try:
                address_entry.mouse_click_locator(page, add_button, logger)
            except Exception:
                try:
                    add_button.click(timeout=5000, force=True)
                except Exception:
                    pass
        else:
            product_link = _find_product_link(page)
            if product_link is not None:
                logger.info("add-to-cart retry: opening a product page")
                try:
                    _navigate_product(page, product_link, options, logger)
                except Exception as exc:
                    logger.warning("could not open product page for add retry: %s", exc)
                add_button = wait_for_add_button(page)
                if add_button is None:
                    choose_required_options(page, logger)
                    add_button = wait_for_add_button(page, 5000)
                if add_button is None:
                    break
                try:
                    address_entry.mouse_click_locator(page, add_button, logger)
                except Exception:
                    try:
                        add_button.click(timeout=5000, force=True)
                    except Exception as exc:
                        logger.debug("add-to-cart retry click failed: %s", exc)
            else:
                refreshed = _find_add_button(page, require_enabled=True)
                if refreshed is None:
                    break
                add_button = refreshed
                try:
                    add_button.click(timeout=5000, force=True)
                except Exception as exc:
                    logger.debug("add-to-cart retry click failed: %s", exc)

        page.wait_for_timeout(800)
        confirmed = wait_for_cart_update(page, options.cart_timeout_ms)
        if confirmed:
            logger.info("product added to cart")
            break

        if not follow_up_clicked:
            choose_required_options(page, logger)
            follow_up = _find_direct_add_link(page)
            if follow_up is None:
                follow_up = _find_add_button(page, require_enabled=True)
            if follow_up is not None:
                follow_text = _text_of(follow_up)
                if page.url != before_url or follow_text != clicked_text:
                    logger.info("trying follow-up add button: %s", follow_text)
                    try:
                        address_entry.mouse_click_locator(page, follow_up, logger)
                    except Exception:
                        try:
                            follow_up.click(timeout=5000, force=True)
                        except Exception as exc:
                            logger.debug("follow-up add click failed: %s", exc)
                    follow_up_clicked = True
                    add_button = follow_up
                    page.wait_for_timeout(800)
                    confirmed = wait_for_cart_update(page, options.cart_timeout_ms)
                    if confirmed:
                        logger.info("product added to cart after follow-up click")
                        break

        if not confirmed and _blocking_loader_visible(page) and add_button is not None:
            try:
                add_button.evaluate("el => el.click()")
                page.wait_for_timeout(1500)
                confirmed = wait_for_cart_update(page, options.cart_timeout_ms)
                if confirmed:
                    logger.info("product added to cart via scripted click")
                    break
            except Exception as exc:
                logger.debug("scripted add click failed: %s", exc)

        logger.warning(
            "cart update was not confirmed after add attempt %d/2", attempt + 1
        )

    if not confirmed:
        confirmed = _confirm_cart(page, options, logger)

    dismiss_overlays(page, logger)
    return confirmed


def _same_shop_host(first: str, second: str) -> bool:
    def normalize(host: str) -> str:
        return host.lower().removeprefix("www.")

    return bool(first and second and normalize(first) == normalize(second))


def _shop_origin(page: Page, base_url: Optional[str] = None) -> str:
    current = urlsplit(page.url)
    if base_url:
        parts = urlsplit(base_url)
        if parts.scheme and parts.netloc:
            if _same_shop_host(current.netloc, parts.netloc):
                return f"{current.scheme}://{current.netloc}"
            return f"{parts.scheme}://{parts.netloc}"
    return f"{current.scheme}://{current.netloc}"


def go_to_cart(
    page: Page,
    options: CheckoutOptions,
    logger,
    platform: Optional[str] = None,
    base_url: Optional[str] = None,
) -> str:
    origin = _shop_origin(page, base_url)
    origin_host = urlsplit(origin).netloc
    cart_link = find_text_element(
        page, CART_LINK_TEXTS, CART_LINK_SELECTORS, timeout_ms=1000
    )
    cart_reached = False
    if cart_link is not None:
        try:
            cart_link.click(timeout=5000)
            page.wait_for_load_state(
                "domcontentloaded", timeout=options.navigation_timeout_ms
            )
            page.wait_for_timeout(800)
            cart_reached = bool(CART_URL_RE.search(page.url)) and (
                urlsplit(page.url).netloc == origin_host
            )
        except Exception:
            cart_reached = False

    if not cart_reached:
        if platform == "shopware":
            cart_paths = ("/checkout/cart",)
        else:
            cart_paths = ("/checkout/cart/", "/checkout/cart/index/")
        for cart_path in cart_paths:
            cart_url = f"{origin}{cart_path}"
            logger.info("opening cart directly: %s", cart_url)
            try:
                response = page.goto(
                    cart_url,
                    wait_until="domcontentloaded",
                    timeout=options.navigation_timeout_ms,
                )
                page.wait_for_timeout(1200)
                if response is not None and response.status >= 400:
                    continue
                if CART_URL_RE.search(page.url):
                    break
            except Exception as exc:
                logger.debug("direct cart navigation failed: %s", exc)

    dismiss_overlays(page, logger)
    return page.url


def go_to_checkout(
    page: Page,
    options: CheckoutOptions,
    logger,
    platform: Optional[str] = None,
    base_url: Optional[str] = None,
) -> str:
    origin = _shop_origin(page, base_url)
    origin_host = urlsplit(origin).netloc
    checkout_button = find_text_element(
        page, CHECKOUT_BUTTON_TEXTS, CHECKOUT_BUTTON_SELECTORS, timeout_ms=6000
    )
    if checkout_button is None:
        checkout_button = find_text_element(
            page,
            CHECKOUT_BUTTON_TEXTS,
            ("button", "a", "input[type='submit']"),
            timeout_ms=3000,
        )

    if checkout_button is not None:
        try:
            checkout_button.click(timeout=5000)
            try:
                page.wait_for_url(
                    lambda url: bool(CHECKOUT_RE.search(url))
                    and not bool(CHECKOUT_CART_RE.search(url)),
                    timeout=15000,
                )
            except Exception:
                pass
            page.wait_for_load_state(
                "domcontentloaded", timeout=options.navigation_timeout_ms
            )
            page.wait_for_timeout(1200)
        except Exception as exc:
            logger.warning("checkout click failed: %s", exc)

    at_checkout = (
        bool(CHECKOUT_RE.search(page.url))
        and not bool(CHECKOUT_CART_RE.search(page.url))
        and urlsplit(page.url).netloc == origin_host
    )
    if not at_checkout:
        if platform == "shopware":
            checkout_paths = ("/checkout/confirm",)
        else:
            checkout_paths = (
                "/checkout/onepage/",
                "/onestepcheckout/",
                "/checkout/",
                "/checkout/#shipping",
            )
        for checkout_path in checkout_paths:
            checkout_url = f"{origin}{checkout_path}"
            logger.info("opening checkout directly: %s", checkout_url)
            try:
                response = page.goto(
                    checkout_url,
                    wait_until="domcontentloaded",
                    timeout=options.navigation_timeout_ms,
                )
                page.wait_for_timeout(1500)
                if response is not None and response.status >= 400:
                    continue
                if CHECKOUT_RE.search(page.url) and not CHECKOUT_CART_RE.search(page.url):
                    break
            except Exception as exc:
                logger.debug("direct checkout navigation failed: %s", exc)

    dismiss_overlays(page, logger)
    return page.url


def advance_to_address_form(
    page: Page,
    company_row: dict,
    options: CheckoutOptions,
    logger,
) -> AddressForm:
    form = address_entry.wait_for_address_form(page, options.form_timeout_ms)
    if form is not None:
        return form

    for _ in range(3):
        if click_text_element(
            page,
            GUEST_TEXTS,
            ("button", "a", "input[type='submit']", "[role='button']"),
            timeout_ms=1200,
            logger=logger,
        ):
            page.wait_for_timeout(800)
            form = address_entry.wait_for_address_form(page, 8000)
            if form is not None:
                return form

        email_value = str(company_row.get("email") or "").strip()
        email_input = address_entry.find_visible(
            page,
            (
                "input[type='email']",
                "input[name*='email' i]",
                "input[id*='email' i]",
                "input[autocomplete='email']",
            ),
            timeout_ms=800,
        )
        if email_input is not None and email_value and not address_entry.read_value(email_input):
            try:
                address_entry.mouse_click_locator(page, email_input, logger)
                page.keyboard.type(email_value, delay=60)
            except Exception:
                pass

        if click_text_element(
            page,
            CONTINUE_TEXTS,
            ("button", "input[type='submit']", "a", "[role='button']"),
            timeout_ms=1200,
            logger=logger,
        ):
            page.wait_for_timeout(1200)
            form = address_entry.wait_for_address_form(page, 12000)
            if form is not None:
                return form
        else:
            break

    form = address_entry.wait_for_address_form(page, 5000)
    if form is None:
        raise CheckoutError("checkout address form was not found")
    return form


def reach_checkout(
    page: Page,
    company_row: dict,
    options: CheckoutOptions,
    logger,
) -> CheckoutPreparation:
    company_name = (company_row.get("company_name") or "").lower()
    shop_web = START_URL_OVERRIDES.get(company_name) or company_row.get("web") or ""
    base_url = normalize_url(shop_web) if shop_web else None
    _, platform, markers = open_shop(page, shop_web, options, logger)
    if is_unsupported_platform(platform):
        logger.warning("shop platform is %s, not Magento; skipping", platform)
        raise UnsupportedPlatformError(platform, markers)
    cart_confirmed = add_product_to_cart(page, options, logger)
    if not _at_checkout(page):
        go_to_cart(page, options, logger, platform=platform, base_url=base_url)
    go_to_checkout(page, options, logger, platform=platform, base_url=base_url)
    form = advance_to_address_form(page, company_row, options, logger)

    address_entry.scroll_into_view(page, form.postcode)
    page.wait_for_timeout(500)

    if is_blocked(page):
        raise CheckoutError("site is blocked by a Cloudflare challenge")

    return CheckoutPreparation(
        page=page,
        form=form,
        url=page.url,
        platform=platform,
        platform_markers=markers,
        cart_confirmed=cart_confirmed,
    )
