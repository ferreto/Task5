import os
import time
from dataclasses import dataclass
from typing import Any, Optional

import db
from company_status import CompanyStatus
from impressum import (
    MAX_TEXT_CHARS,
    DeepSeekError,
    call_deepseek,
    extract_visible_text,
    fetch_html,
    find_impressum_url,
    flatten_address,
    normalize_url,
    optimize_text,
    strip_boilerplate_lines,
)

ADDRESS_FIELDS = ("postcode", "city", "street", "house_no")
REQUEST_DELAY = float(os.environ.get("QWFV_REQUEST_DELAY", "1.0"))


class AddressExtractionError(RuntimeError):
    pass


@dataclass
class AddressResult:
    complete: bool
    source: str
    address: dict[str, str]
    status: Optional[int]
    country: str = "Germany"
    impressum_url: Optional[str] = None
    postal_address: Optional[str] = None
    raw_json: Any = None
    error: Optional[str] = None


@dataclass
class ExtractionResult:
    data: dict[str, Any]
    raw_json: Any
    impressum_url: str
    postal_address: str


def _clean(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def missing_address_fields(row) -> list[str]:
    return [name for name in ADDRESS_FIELDS if not _clean(row.get(name))]


def merge_extracted_address(existing, extracted) -> dict[str, str]:
    merged = {}
    for name in ADDRESS_FIELDS:
        current = _clean(existing.get(name))
        candidate = _clean(extracted.get(name)) if isinstance(extracted, dict) else ""
        merged[name] = current or candidate
    return merged


def extract_company_address(web, company_name, api_key, model, logger):
    if not api_key:
        raise AddressExtractionError(
            "DEEPSEEK_API_KEY is not set; cannot run the Impressum fallback"
        )

    url = normalize_url(web)
    if not url:
        raise AddressExtractionError("company has no website")

    try:
        final_url, home_html = fetch_html(url)
    except Exception as exc:
        raise AddressExtractionError(f"home page fetch failed: {exc}") from exc

    impressum_url = find_impressum_url(home_html, final_url)
    if not impressum_url:
        raise AddressExtractionError(f"no Impressum link found on {final_url}")

    logger.info("%s: Impressum URL %s", company_name, impressum_url)
    time.sleep(REQUEST_DELAY)

    try:
        _, impressum_html = fetch_html(impressum_url)
    except Exception as exc:
        raise AddressExtractionError(
            f"Impressum fetch failed for {impressum_url}: {exc}"
        ) from exc

    visible_text = extract_visible_text(impressum_html)
    cleaned_text = strip_boilerplate_lines(visible_text)
    optimized_text, stats = optimize_text(
        cleaned_text, MAX_TEXT_CHARS, original_text=visible_text
    )
    logger.info(
        "%s: text optimization method=%s chars %d->%d tokens ~%d->~%d",
        company_name,
        stats["method"],
        stats["original_chars"],
        stats["optimized_chars"],
        stats["original_tokens"],
        stats["optimized_tokens"],
    )

    if not optimized_text.strip():
        raise AddressExtractionError(f"no text extracted from {impressum_url}")

    try:
        data, raw_json = call_deepseek(
            optimized_text, api_key, model, with_raw=True
        )
    except DeepSeekError as exc:
        raise AddressExtractionError(f"DeepSeek extraction failed: {exc}") from exc

    return ExtractionResult(
        data=data,
        raw_json=raw_json,
        impressum_url=impressum_url,
        postal_address=flatten_address(data),
    )


def ensure_company_address(conn, row, api_key, model, logger) -> AddressResult:
    current = {name: _clean(row.get(name)) for name in ADDRESS_FIELDS}
    country = _clean(row.get("country")) or "Germany"
    missing = missing_address_fields(row)
    if not missing:
        return AddressResult(
            complete=True,
            source="db",
            address=current,
            status=row.get("status"),
            country=country,
        )

    company_name = row.get("company_name") or f"company#{row.get('id')}"
    logger.info(
        "%s: missing address fields %s; running Impressum fallback",
        company_name,
        ", ".join(missing),
    )

    try:
        extraction = extract_company_address(
            row.get("web"), company_name, api_key, model, logger
        )
    except AddressExtractionError as exc:
        logger.warning("%s: address extraction failed: %s", company_name, exc)
        db.set_status(conn, row["id"], CompanyStatus.ADDRESS_INCOMPLETE)
        return AddressResult(
            complete=False,
            source="none",
            address=current,
            status=int(CompanyStatus.ADDRESS_INCOMPLETE),
            country=country,
            error=str(exc),
        )

    extracted_address = extraction.data.get("postal_address") or {}
    merged = merge_extracted_address(row, extracted_address)
    complete = all(merged.get(name) for name in ADDRESS_FIELDS)
    status = (
        CompanyStatus.OK if complete else CompanyStatus.ADDRESS_INCOMPLETE
    )

    db.update_extracted_address(
        conn,
        row["id"],
        merged,
        status,
        impressum_url=extraction.impressum_url,
        postal_address=extraction.postal_address,
        raw_json=extraction.raw_json,
    )

    for name in ADDRESS_FIELDS:
        row[name] = merged[name]
    row["status"] = int(status)

    logger.info(
        "%s: Impressum address postcode=%r city=%r street=%r house_no=%r status=%s",
        company_name,
        merged["postcode"],
        merged["city"],
        merged["street"],
        merged["house_no"],
        int(status),
    )

    return AddressResult(
        complete=complete,
        source="impressum",
        address=merged,
        status=int(status),
        country=country,
        impressum_url=extraction.impressum_url,
        postal_address=extraction.postal_address,
        raw_json=extraction.raw_json,
        error=None if complete else "address still incomplete after Impressum extraction",
    )

