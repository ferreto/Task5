import random
import re
import time
from dataclasses import dataclass, field
from typing import Optional, Sequence, Union

from playwright.sync_api import ElementHandle, Frame, Locator, Page


Scope = Union[Page, Frame]

COUNTRY_SELECTORS = (
    'select[name="country_id"]',
    'select[name*="country" i]',
    'select[id*="country" i]',
    'select[autocomplete="country"]',
    'select[data-role="country"]',
    'select[name*="land" i]',
    'input[name*="country" i]',
    'input[id*="country" i]',
    'input[autocomplete="country"]',
    '[role="combobox"][name*="country" i]',
)

POSTCODE_SELECTORS = (
    'input[name="postcode"]',
    'input[name*="postcode" i]',
    'input[id*="postcode" i]',
    'input[autocomplete="postal-code"]',
    'input[name*="zip" i]',
    'input[id*="zip" i]',
    'input[name*="plz" i]',
    'input[id*="plz" i]',
    'input[placeholder*="PLZ" i]',
    'input[placeholder*="Postleitzahl" i]',
    'input[aria-label*="PLZ" i]',
    'textarea[name*="postcode" i]',
)

CITY_SELECTORS = (
    'input[name="city"]',
    'input[name*="city" i]',
    'input[id*="city" i]',
    'input[autocomplete="address-level2"]',
    'input[name*="ort" i]',
    'input[id*="ort" i]',
    'input[name*="stadt" i]',
    'input[placeholder*="Ort" i]',
    'input[placeholder*="Stadt" i]',
    'input[aria-label*="Ort" i]',
    'textarea[name*="city" i]',
)

STREET_SELECTORS = (
    'input[name="street[0]"]',
    'input[name*="street" i]',
    'input[id*="street" i]',
    'input[autocomplete="address-line1"]',
    'input[name*="strasse" i]',
    'input[name*="straße" i]',
    'input[name*="adresse" i]',
    'input[placeholder*="Straße" i]',
    'input[placeholder*="Strasse" i]',
    'input[aria-label*="Straße" i]',
    'textarea[name*="street" i]',
)

HOUSE_NO_SELECTORS = (
    'input[name*="house" i]',
    'input[id*="house" i]',
    'input[name*="hausnummer" i]',
    'input[id*="hausnummer" i]',
    'input[name*="street_number" i]',
    'input[name*="street-number" i]',
    'input[name*="streetnumber" i]',
    'input[name*="house_no" i]',
    'input[placeholder*="Hausnummer" i]',
    'input[aria-label*="Hausnummer" i]',
)

HOUSE_NO_LABELS = (
    "hausnummer",
    "haus-nr",
    "haus nr",
    "hausnr",
    "house number",
    "house no",
    "street number",
    "street no",
)

LABEL_MATCH_JS = r"""
(input, {exclude, phrases}) => {
  if (!input || !input.isConnected) return false;
  if (exclude && input === exclude) return false;

  const norm = (value) => String(value == null ? '' : value)
    .replace(/\u00a0/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();

  const texts = [];
  try {
    if (input.labels) {
      Array.from(input.labels).forEach((label) => texts.push(label.innerText || label.textContent || ''));
    }
  } catch (error) {}
  const aria = input.getAttribute('aria-label');
  if (aria) texts.push(aria);
  const placeholder = input.getAttribute('placeholder');
  if (placeholder) texts.push(placeholder);
  try {
    if (input.id) {
      const escaped = window.CSS && CSS.escape ? CSS.escape(input.id) : input.id;
      const label = document.querySelector('label[for="' + escaped + '"]');
      if (label) texts.push(label.innerText || label.textContent || '');
    }
  } catch (error) {}

  const text = norm(texts.join(' '));
  if (!text) return false;
  return phrases.some((phrase) => text.includes(norm(phrase)));
}
"""

DEFAULT_SUGGESTION_SELECTORS = (
    '.q-autocomplete-suggestions .q-autocomplete-suggestion',
    '.q-autocomplete-suggestion',
    '[role="option"]',
    '[role="listbox"] li',
    '[role="listbox"] [role="option"]',
    'ul[role="listbox"] li',
    '.autocomplete li',
    '.autocomplete-suggestions li',
    '.autocomplete-suggestion',
    '.ui-autocomplete li',
    '[class*="autocomplete"] li',
    '[class*="suggestion"] li',
    '[class*="suggestions"] li',
    '[class*="typeahead"] li',
    '[class*="dropdown"] li',
    '[class*="options"] li',
)

QWFV_SUGGESTION_SELECTOR = ".q-autocomplete-suggestions .q-autocomplete-suggestion"

MAX_MATCHES_PER_SELECTOR = 50

SUGGESTION_JS = r"""
([input, selectors, target, allowAffixes]) => {
  if (!input || !input.isConnected) return null;

  const norm = (value) => String(value == null ? '' : value)
    .replace(/\u00a0/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();

  const targetNorm = norm(target);
  if (!targetNorm) return null;

  const isVisible = (el) => {
    if (!el || !el.isConnected || el.nodeType !== 1) return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 1 && rect.height > 1;
  };

  const textOf = (el) => norm(el.innerText || el.textContent || el.getAttribute('aria-label') || '');

  const candidates = new Map();
  const add = (el, score) => {
    if (!el || el.nodeType !== 1) return;
    const previous = candidates.has(el) ? candidates.get(el) : -Infinity;
    if (score > previous) candidates.set(el, score);
  };

  const nearSelector = '[role="option"], li, [role="listbox"] > *, .q-autocomplete-suggestion, [class*="option"], [class*="suggest"], [class*="autocomplete"] li, [class*="dropdown"] li, button';

  let node = input;
  for (let depth = 0; depth < 6 && node; depth += 1) {
    const parent = node.parentElement;
    if (!parent) break;
    try {
      parent.querySelectorAll(nearSelector).forEach((el) => add(el, 120 - depth * 10));
    } catch (error) {}
    let sibling = node.nextElementSibling;
    for (let index = 0; index < 3 && sibling; index += 1) {
      try {
        sibling.querySelectorAll(nearSelector).forEach((el) => add(el, 95 - index * 10));
        if (sibling.matches('[role="listbox"], [class*="suggest"], [class*="autocomplete"], [class*="dropdown"]')) {
          add(sibling, 90);
        }
      } catch (error) {}
      sibling = sibling.nextElementSibling;
    }
    node = parent;
  }

  for (const selector of selectors) {
    try {
      document.querySelectorAll(selector).forEach((el) => add(el, 50));
    } catch (error) {}
  }

  const scoreText = (text) => {
    if (!text) return 0;
    if (text === targetNorm) return 120;
    const parts = text
      .split(/[,|;()\[\]\n\t\/–—-]+/)
      .map((part) => norm(part))
      .filter(Boolean);
    if (parts.includes(targetNorm)) return 100;
    if (allowAffixes) {
      if (text.startsWith(targetNorm + ' ')) return 80;
      if (text.endsWith(' ' + targetNorm)) return 75;
      if (text.includes(targetNorm)) return 55;
    }
    return 0;
  };

  const matches = [];
  for (const [el, proximity] of candidates) {
    if (!isVisible(el)) continue;
    if (el === input || el.contains(input) || input.contains(el)) continue;
    const text = textOf(el);
    const textScore = scoreText(text);
    if (!textScore) continue;
    const rect = el.getBoundingClientRect();
    matches.push({
      el,
      text,
      score: proximity + textScore,
      area: rect.width * rect.height
    });
  }

  if (!matches.length) return null;
  matches.sort((a, b) => b.score - a.score || a.area - b.area);
  const matched = matches[0].el;
  const clickable = matched.closest('[role="option"], li, button, [role="menuitem"], a, [role="listitem"]');
  return clickable && isVisible(clickable) ? clickable : matched;
}
"""


class AddressEntryError(RuntimeError):
    pass


@dataclass
class AddressForm:
    scope: Scope
    postcode: Locator
    city: Locator
    street: Locator
    country: Optional[Locator] = None
    house_no: Optional[Locator] = None


@dataclass
class AddressScenarioOptions:
    city_pause_min_ms: int = 500
    city_pause_max_ms: int = 700
    street_pause_min_ms: int = 500
    street_pause_max_ms: int = 700
    autofill_timeout_ms: int = 6000
    suggestion_timeout_ms: int = 5000
    letter_probe_timeout_ms: int = 300
    suggestion_selectors: Sequence[str] = field(
        default_factory=lambda: DEFAULT_SUGGESTION_SELECTORS
    )
    type_delay_ms: int = 90
    form_timeout_ms: int = 45000


def normalize_text(value) -> str:
    return " ".join(str(value or "").replace("\u00a0", " ").split()).strip().casefold()


COUNTRY_PROFILES = (
    {
        "display": "Deutschland",
        "names": {"deutschland", "germany", "de", "deu"},
        "values": {"de", "deu"},
        "labels": ("Deutschland", "Germany", "DE"),
    },
    {
        "display": "Italien",
        "names": {"italien", "italy", "it", "ita"},
        "values": {"it", "ita"},
        "labels": ("Italien", "Italy", "IT"),
    },
)


def country_profile(country) -> dict:
    key = normalize_text(country)
    for profile in COUNTRY_PROFILES:
        if key in profile["names"]:
            return profile
    display = str(country or "Deutschland").strip()
    return {
        "display": display,
        "names": {key},
        "values": {key},
        "labels": (display,),
    }


def country_display_name(country) -> str:
    return country_profile(country)["display"]


def normalize_address_text(value) -> str:
    text = normalize_text(value).replace("ß", "ss")
    text = text.replace("straße", "strasse")
    text = text.replace("str.", "strasse")
    text = re.sub(r"str\b", "strasse", text)
    text = re.sub(r"[.\-]", " ", text)
    return " ".join(text.split())


def address_text_matches(value, target) -> bool:
    value_norm = normalize_address_text(value)
    target_norm = normalize_address_text(target)
    if not value_norm or not target_norm:
        return False
    if value_norm == target_norm:
        return True
    if value_norm.startswith(target_norm + " ") or target_norm.startswith(value_norm + " "):
        return True
    return target_norm in value_norm


def score_option_text(option_text, target, allow_affixes=True) -> int:
    text = normalize_address_text(option_text)
    target_norm = normalize_address_text(target)
    if not text or not target_norm:
        return 0
    if text == target_norm:
        return 120
    parts = [
        normalize_address_text(part)
        for part in re.split(r"[,|;()\[\]\n\t/–—-]+", text)
        if normalize_address_text(part)
    ]
    if target_norm in parts:
        return 100
    if allow_affixes:
        if text.startswith(target_norm + " "):
            return 80
        if text.endswith(" " + target_norm):
            return 75
        if target_norm in text:
            return 55
    return 0


def _is_visible(loc: Locator) -> bool:
    try:
        if not loc.is_visible():
            return False
        if not loc.is_enabled():
            return False
        box = loc.bounding_box()
        return bool(box and box["width"] > 1 and box["height"] > 1)
    except Exception:
        return False


def _scopes(page: Page) -> list[Scope]:
    scopes: list[Scope] = [page]
    try:
        main_frame = page.main_frame
        for frame in page.frames:
            if frame != main_frame:
                scopes.append(frame)
    except Exception:
        pass
    return scopes


def find_visible(
    page: Page,
    selectors: Sequence[str],
    timeout_ms: int = 0,
    scope: Optional[Scope] = None,
) -> Optional[Locator]:
    scopes = [scope] if scope is not None else _scopes(page)
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    first_pass = True
    while True:
        for current_scope in scopes:
            for selector in selectors:
                try:
                    locator = current_scope.locator(selector)
                    count = locator.count()
                except Exception:
                    continue
                for index in range(min(count, MAX_MATCHES_PER_SELECTOR)):
                    candidate = locator.nth(index)
                    if _is_visible(candidate):
                        return candidate
        if not first_pass and time.monotonic() >= deadline:
            return None
        if first_pass and timeout_ms <= 0:
            return None
        first_pass = False
        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(200)


def find_input_by_label(
    page: Page,
    phrases: Sequence[str],
    scope: Scope,
    exclude: Optional[Locator] = None,
) -> Optional[Locator]:
    exclude_handle = None
    if exclude is not None:
        try:
            exclude_handle = exclude.element_handle()
        except Exception:
            exclude_handle = None

    for selector in (
        'input[type="text"]',
        "input:not([type])",
        'input[type="number"]',
        "textarea",
    ):
        try:
            locator = scope.locator(selector)
            count = locator.count()
        except Exception:
            continue
        for index in range(min(count, MAX_MATCHES_PER_SELECTOR)):
            candidate = locator.nth(index)
            if not _is_visible(candidate):
                continue
            try:
                matched = candidate.evaluate(
                    LABEL_MATCH_JS,
                    {"exclude": exclude_handle, "phrases": list(phrases)},
                )
            except Exception:
                continue
            if matched:
                return candidate
    return None


def wait_for_address_form(page: Page, timeout_ms: int = 45000) -> Optional[AddressForm]:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        for scope in _scopes(page):
            postcode = find_visible(page, POSTCODE_SELECTORS, 0, scope)
            if postcode is None:
                continue
            city = find_visible(page, CITY_SELECTORS, 0, scope)
            if city is None:
                continue
            street = find_visible(page, STREET_SELECTORS, 0, scope)
            if street is None:
                continue
            country = find_visible(page, COUNTRY_SELECTORS, 0, scope)
            house_no = find_visible(page, HOUSE_NO_SELECTORS, 0, scope)
            if house_no is not None:
                try:
                    same_as_street = house_no.evaluate(
                        "(el, other) => el === other", street.element_handle()
                    )
                except Exception:
                    same_as_street = False
                if same_as_street:
                    house_no = None
            if house_no is None:
                house_no = find_input_by_label(
                    page, HOUSE_NO_LABELS, scope, exclude=street
                )
            return AddressForm(
                scope=scope,
                postcode=postcode,
                city=city,
                street=street,
                country=country,
                house_no=house_no,
            )
        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(250)


_CENTER_SCROLL_JS = (
    "el => el.scrollIntoView({block: 'center', inline: 'nearest', "
    "behavior: 'instant'})"
)


def _center_scroll(page: Page, target) -> bool:
    try:
        target.evaluate(_CENTER_SCROLL_JS)
        return True
    except Exception:
        return False
    finally:
        try:
            page.wait_for_timeout(150)
        except Exception:
            pass


def scroll_into_view(page: Page, loc: Locator) -> None:
    if not _center_scroll(page, loc):
        try:
            loc.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass


def scroll_handle_into_view(page: Page, handle: ElementHandle) -> None:
    if not _center_scroll(page, handle):
        try:
            handle.scroll_into_view_if_needed()
        except Exception:
            pass


def mouse_click_locator(page: Page, loc: Locator, logger=None) -> None:
    scroll_into_view(page, loc)
    try:
        loc.click(timeout=5000, steps=10, scroll="none")
    except Exception as exc:
        if logger is not None:
            logger.debug("centered locator click failed; retrying: %s", exc)
        try:
            loc.click(timeout=5000, steps=10)
        except Exception as retry_exc:
            if logger is not None:
                logger.debug("locator click retry failed; forcing click: %s", retry_exc)
            scroll_into_view(page, loc)
            loc.click(timeout=5000, steps=10, force=True)
    page.wait_for_timeout(120)


def mouse_click_handle(page: Page, handle: ElementHandle, logger=None) -> None:
    scroll_handle_into_view(page, handle)
    try:
        handle.click(timeout=5000, steps=10, scroll="none")
    except Exception as exc:
        if logger is not None:
            logger.debug("centered handle click failed; retrying: %s", exc)
        try:
            handle.click(timeout=5000, steps=10)
        except Exception as retry_exc:
            if logger is not None:
                logger.debug("handle click retry failed; forcing click: %s", retry_exc)
            scroll_handle_into_view(page, handle)
            handle.click(timeout=5000, steps=10, force=True)
    page.wait_for_timeout(120)


def read_value(loc: Locator) -> str:
    try:
        return loc.input_value()
    except Exception:
        try:
            return loc.inner_text()
        except Exception:
            return ""


def clear_input(page: Page, loc: Locator, click: bool = True) -> None:
    if click:
        mouse_click_locator(page, loc)
    else:
        try:
            loc.focus()
        except Exception:
            mouse_click_locator(page, loc)
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(100)


def _selected_country_text(loc: Locator) -> str:
    try:
        return loc.evaluate(
            """el => {
                if (el.tagName && el.tagName.toLowerCase() === 'select') {
                    const option = el.options[el.selectedIndex];
                    return option ? (option.textContent || '') : '';
                }
                return el.value || el.innerText || el.textContent || '';
            }"""
        )
    except Exception:
        return ""


def _selected_country_value(loc: Locator) -> str:
    try:
        return loc.input_value()
    except Exception:
        return ""


def _country_selected(country: Locator, profile: dict) -> bool:
    text = normalize_text(_selected_country_text(country))
    value = normalize_text(_selected_country_value(country))
    return text in profile["names"] or value in profile["values"]


def _set_native_country(page: Page, country: Locator, logger, profile: dict) -> bool:
    if _country_selected(country, profile):
        return True

    try:
        options = country.evaluate(
            """el => Array.from(el.options || []).map(o => ({
                value: o.value,
                text: (o.textContent || '').trim(),
                disabled: !!o.disabled
            }))"""
        )
    except Exception:
        options = []

    chosen = None
    for option in options:
        if option.get("disabled"):
            continue
        text_norm = normalize_text(option.get("text"))
        value_norm = normalize_text(option.get("value"))
        if text_norm in profile["names"] or value_norm in profile["values"]:
            chosen = option
            break

    if chosen is not None:
        try:
            country.select_option(value=chosen["value"])
        except Exception as exc:
            logger.warning("could not select country by value %r: %s", chosen["value"], exc)

    if chosen is None or not _country_selected(country, profile):
        for label in profile["labels"]:
            try:
                country.select_option(label=label)
                page.wait_for_timeout(200)
                if _country_selected(country, profile):
                    break
            except Exception:
                pass

    page.wait_for_timeout(300)
    return _country_selected(country, profile)


def set_country(page: Page, form: AddressForm, country_name, logger) -> bool:
    profile = country_profile(country_name)
    display = profile["display"]
    country = form.country or find_visible(page, COUNTRY_SELECTORS, 1000, form.scope)
    if country is None:
        logger.warning("country control not found; assuming the shop default is %s", display)
        return False

    try:
        tag = country.evaluate("el => (el.tagName || '').toLowerCase()")
    except Exception:
        tag = ""

    if tag == "select":
        if _set_native_country(page, country, logger, profile):
            logger.info("country set to %s", display)
            return True
        raise AddressEntryError(f"could not set country to {display}")

    mouse_click_locator(page, country, logger)
    clear_input(page, country, click=False)
    page.keyboard.type(display, delay=80)
    page.wait_for_timeout(600)

    handle = find_suggestion(page, country, display, 2500, DEFAULT_SUGGESTION_SELECTORS)
    if handle is not None:
        mouse_click_handle(page, handle, logger)
        page.wait_for_timeout(400)

    value = normalize_text(read_value(country) or _selected_country_text(country))
    if value in profile["names"] or value in profile["values"] or normalize_text(display) in value:
        logger.info("country set to %s", display)
        return True

    try:
        country.fill(display)
        page.wait_for_timeout(300)
        value = normalize_text(read_value(country) or _selected_country_text(country))
        if value in profile["names"] or value in profile["values"] or normalize_text(display) in value:
            logger.info("country set to %s", display)
            return True
    except Exception:
        pass

    raise AddressEntryError(f"could not confirm country = {display}")


def set_country_germany(page: Page, form: AddressForm, logger) -> bool:
    return set_country(page, form, "Deutschland", logger)


def wait_for_city_autofill(
    page: Page, city: Locator, timeout_ms: int = 4000
) -> tuple[str, bool]:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        value = read_value(city).strip()
        if value:
            return value, True
        if time.monotonic() >= deadline:
            return "", False
        page.wait_for_timeout(250)


def _menu_distance(input_box, option: Locator) -> Optional[float]:
    if input_box is None:
        return 0.0
    try:
        menu_box = option.evaluate(
            """el => {
                const menu = el.closest('.q-autocomplete-suggestions');
                if (!menu) return null;
                const rect = menu.getBoundingClientRect();
                return {
                    left: rect.left,
                    top: rect.top,
                    right: rect.right,
                    bottom: rect.bottom
                };
            }"""
        )
    except Exception:
        return None
    if not menu_box:
        return None
    input_left = input_box["x"]
    input_right = input_box["x"] + input_box["width"]
    input_top = input_box["y"]
    input_bottom = input_box["y"] + input_box["height"]
    dx = max(0.0, menu_box["left"] - input_right, input_left - menu_box["right"])
    dy = max(0.0, menu_box["top"] - input_bottom, input_top - menu_box["bottom"])
    if dx > 400 or dy > 500:
        return None
    return dy * 4 + dx


def find_qwfv_suggestion(
    page: Page,
    input_loc: Locator,
    target: str,
    allow_affixes: bool = True,
) -> Optional[ElementHandle]:
    try:
        options = page.locator(QWFV_SUGGESTION_SELECTOR)
        count = min(options.count(), MAX_MATCHES_PER_SELECTOR)
        input_box = input_loc.bounding_box()
    except Exception:
        return None

    best = None
    best_key = None
    for index in range(count):
        option = options.nth(index)
        if not _is_visible(option):
            continue
        try:
            text = option.inner_text()
        except Exception:
            continue
        score = score_option_text(text, target, allow_affixes=allow_affixes)
        if not score:
            continue
        distance = _menu_distance(input_box, option)
        if distance is None:
            continue
        try:
            area = option.bounding_box()
            option_area = area["width"] * area["height"] if area else 0
        except Exception:
            option_area = 0
        key = (-score, distance, option_area)
        if best_key is None or key < best_key:
            best_key = key
            best = option

    if best is None:
        return None
    try:
        return best.element_handle()
    except Exception:
        return None


def find_suggestion(
    page: Page,
    input_loc: Locator,
    target: str,
    timeout_ms: int,
    selectors: Sequence[str] = DEFAULT_SUGGESTION_SELECTORS,
    allow_affixes: bool = True,
    qwfv_only: bool = False,
) -> Optional[ElementHandle]:
    try:
        input_handle = input_loc.element_handle()
    except Exception:
        return None
    if input_handle is None:
        return None

    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        handle = find_qwfv_suggestion(
            page, input_loc, target, allow_affixes=allow_affixes
        )
        if handle is not None:
            return handle

        if not qwfv_only:
            try:
                handle = page.evaluate_handle(
                    SUGGESTION_JS,
                    [input_handle, list(selectors), target, bool(allow_affixes)],
                )
                element = handle.as_element()
            except Exception:
                element = None

            if element is not None:
                try:
                    if element.evaluate(
                        """el => {
                            if (!el || !el.isConnected) return false;
                            const style = window.getComputedStyle(el);
                            if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
                            const rect = el.getBoundingClientRect();
                            return rect.width > 1 && rect.height > 1;
                        }"""
                    ):
                        return element
                except Exception:
                    pass

        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(200)


def type_letter_by_letter_and_pick(
    page: Page,
    input_loc: Locator,
    target: str,
    field_name: str,
    options: AddressScenarioOptions,
    logger,
    allow_affixes: bool = True,
    pause_min_ms: Optional[int] = None,
    pause_max_ms: Optional[int] = None,
    focus: bool = True,
) -> bool:
    target = str(target or "").strip()
    if not target:
        return False

    pause_min = options.city_pause_min_ms if pause_min_ms is None else int(pause_min_ms)
    pause_max = options.city_pause_max_ms if pause_max_ms is None else int(pause_max_ms)
    if pause_max < pause_min:
        pause_min, pause_max = pause_max, pause_min

    if focus:
        mouse_click_locator(page, input_loc, logger)
    clear_input(page, input_loc, click=False)

    typed = ""
    for index, letter in enumerate(target):
        typed += letter
        page.keyboard.type(letter)
        page.wait_for_timeout(random.randint(pause_min, pause_max))

        current = read_value(input_loc)
        current_norm = normalize_address_text(current)
        typed_norm = normalize_address_text(typed)
        autocompleted = bool(
            current_norm
            and current_norm != typed_norm
            and not current_norm.startswith(typed_norm)
        )

        timeout_ms = (
            options.suggestion_timeout_ms
            if index == len(target) - 1
            else options.letter_probe_timeout_ms
        )
        handle = find_suggestion(
            page,
            input_loc,
            target,
            timeout_ms,
            options.suggestion_selectors,
            allow_affixes=allow_affixes,
            qwfv_only=True,
        )
        if handle is not None:
            try:
                suggestion_text = handle.evaluate(
                    "el => (el.innerText || el.textContent || '').trim()"
                )
            except Exception:
                suggestion_text = ""
            logger.info("%s: suggestion %r for %r", field_name, suggestion_text, target)
            mouse_click_handle(page, handle, logger)
            page.wait_for_timeout(450)

            value = read_value(input_loc)
            if address_text_matches(value, target):
                return True
            logger.warning(
                "%s: clicked suggestion %r but field value is %r",
                field_name,
                suggestion_text,
                value,
            )
            try:
                input_loc.focus()
            except Exception:
                mouse_click_locator(page, input_loc, logger)
            try:
                page.keyboard.press("End")
            except Exception:
                pass
            continue

        if autocompleted:
            logger.warning(
                "%s: field was auto-completed to %r without a QWFV suggestion click",
                field_name,
                current,
            )
            return False

    logger.warning("%s: no matching suggestion was selected for %r", field_name, target)
    return False


def fill_postcode(
    page: Page, form: AddressForm, postcode: str, options: AddressScenarioOptions
) -> str:
    mouse_click_locator(page, form.postcode)
    clear_input(page, form.postcode, click=False)
    page.keyboard.type(postcode, delay=options.type_delay_ms)
    page.wait_for_timeout(250)
    return read_value(form.postcode)


def append_house_number(
    page: Page, form: AddressForm, house_no: str, options: AddressScenarioOptions, logger
) -> str:
    house_no = str(house_no).strip()
    if form.house_no is not None:
        mouse_click_locator(page, form.house_no, logger)
        clear_input(page, form.house_no, click=False)
        page.keyboard.type(house_no, delay=options.type_delay_ms)
        page.wait_for_timeout(200)
        return read_value(form.house_no)

    scroll_into_view(page, form.street)
    try:
        form.street.focus()
    except Exception:
        mouse_click_locator(page, form.street, logger)
    try:
        page.keyboard.press("End")
    except Exception:
        pass
    value = read_value(form.street)
    if value.rstrip().endswith(house_no):
        return value
    suffix = house_no if value.endswith(" ") else " " + house_no
    page.keyboard.type(suffix, delay=options.type_delay_ms)
    page.wait_for_timeout(200)
    return read_value(form.street)


def run_address_scenario(
    page: Page,
    address: dict,
    options: AddressScenarioOptions,
    logger,
    form: Optional[AddressForm] = None,
    country: Optional[str] = None,
) -> dict:
    if form is None:
        form = wait_for_address_form(page, options.form_timeout_ms)
    if form is None:
        raise AddressEntryError("checkout address form not found")

    target_country = country or address.get("country") or "Deutschland"
    country_confirmed = set_country(page, form, target_country, logger)

    refreshed = wait_for_address_form(page, 15000)
    if refreshed is not None:
        form = refreshed

    if read_value(form.city).strip():
        try:
            form.city.focus()
        except Exception:
            pass
        clear_input(page, form.city, click=False)

    scroll_into_view(page, form.postcode)
    postcode_value = fill_postcode(page, form, address["postcode"], options)

    city_value, city_autofilled = wait_for_city_autofill(
        page, form.city, options.autofill_timeout_ms
    )
    city_focused = False
    if city_autofilled and not address_text_matches(city_value, address["city"]):
        logger.warning(
            "city: autofill returned %r instead of %r; using QWFV suggestions",
            city_value,
            address["city"],
        )
        try:
            form.city.focus()
        except Exception:
            pass
        clear_input(page, form.city, click=False)
        city_focused = True
        city_value = ""
        city_autofilled = False

    city_suggested = False
    if not city_autofilled:
        if not city_focused:
            mouse_click_locator(page, form.city, logger)
            city_focused = True
        page.wait_for_timeout(450)
        city_value = read_value(form.city).strip()
        if city_value and address_text_matches(city_value, address["city"]):
            city_autofilled = True
        elif city_value:
            logger.warning(
                "city: autofill returned %r instead of %r; using QWFV suggestions",
                city_value,
                address["city"],
            )
            clear_input(page, form.city, click=False)
            city_value = ""

        if not city_autofilled:
            city_suggested = type_letter_by_letter_and_pick(
                page,
                form.city,
                address["city"],
                "city",
                options,
                logger,
                allow_affixes=True,
                pause_min_ms=options.city_pause_min_ms,
                pause_max_ms=options.city_pause_max_ms,
                focus=not city_focused,
            )
            city_value = read_value(form.city).strip()

    if not (city_autofilled or city_suggested):
        logger.warning(
            "city: QWFV suggestion not confirmed; leaving the field without direct fill"
        )

    street_suggested = type_letter_by_letter_and_pick(
        page,
        form.street,
        address["street"],
        "street",
        options,
        logger,
        allow_affixes=True,
        pause_min_ms=options.street_pause_min_ms,
        pause_max_ms=options.street_pause_max_ms,
    )
    street_value = read_value(form.street).strip()
    if not street_suggested:
        logger.warning(
            "street: QWFV suggestion not confirmed; leaving the field without direct fill"
        )

    house_value = append_house_number(
        page, form, address["house_no"], options, logger
    )

    compliance_errors = []
    if not (city_autofilled or city_suggested):
        compliance_errors.append("city QWFV suggestion not confirmed")
    if not street_suggested:
        compliance_errors.append("street QWFV suggestion not confirmed")

    return {
        "country": country_display_name(target_country),
        "country_confirmed": country_confirmed,
        "country_source": "control" if country_confirmed else "assumed",
        "postcode_value": postcode_value,
        "city_value": city_value,
        "street_value": street_value,
        "house_no_value": house_value,
        "city_autofilled": city_autofilled,
        "city_suggested": city_suggested,
        "street_suggested": street_suggested,
        "city_fallback_fill": False,
        "street_fallback_fill": False,
        "compliant": not compliance_errors,
        "compliance_errors": compliance_errors,
    }
