import argparse
import json
import logging
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from config import (
    BASE_DIR,
    env_int,
    env_path,
    load_dotenv,
    pre_parse_env_file,
    sanitize_filename,
)

_ENV_FILE = pre_parse_env_file(sys.argv[1:])
load_dotenv(_ENV_FILE)

from playwright.sync_api import sync_playwright

import browser
import cart_checkout
import db
from address_enrichment import ensure_company_address, missing_address_fields
from address_entry import (
    DEFAULT_SUGGESTION_SELECTORS,
    AddressEntryError,
    AddressScenarioOptions,
    country_display_name,
    run_address_scenario,
    scroll_into_view,
)
from company_status import CompanyStatus
from video_client import UploadVideo


DEFAULT_EXTENSION_DIR = BASE_DIR / "extensions" / "qwfv-integration-chrome-extension-1.0.0"
DEFAULT_PROFILE_DIR = BASE_DIR / ".chrome-profile"
DEFAULT_VIDEO_DIR = BASE_DIR / "videos"
DEFAULT_SERVER = "http://127.0.0.1:8001"
DEFAULT_OUTPUT = BASE_DIR / "results.json"


def positive_int(value):
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def parse_selectors(value):
    if not value:
        return list(DEFAULT_SUGGESTION_SELECTORS)
    selectors = [part.strip() for part in value.split(",")]
    return [selector for selector in selectors if selector] or list(
        DEFAULT_SUGGESTION_SELECTORS
    )


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Record the QWFV postal-address entry on Magento checkout for "
            "companies without a video."
        )
    )
    parser.add_argument("--company", help="process only this company_name")
    parser.add_argument("--limit", type=positive_int, help="process at most N companies")
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="also process companies whose previous status is not ok",
    )
    parser.add_argument(
        "--replace-video",
        action="store_true",
        help="with --company, re-record and replace an existing video",
    )
    parser.add_argument(
        "--extension-dir",
        default=str(env_path("QWFV_EXTENSION_DIR", DEFAULT_EXTENSION_DIR)),
        help="unpacked QWFV extension folder containing manifest.json",
    )
    parser.add_argument(
        "--profile-dir",
        default=str(env_path("QWFV_PROFILE_DIR", DEFAULT_PROFILE_DIR)),
        help="persistent Chromium profile directory",
    )
    parser.add_argument(
        "--server",
        default=os.environ.get("QWFV_SERVER_URL", DEFAULT_SERVER),
        help="upload web-service base URL (POST /upload)",
    )
    parser.add_argument(
        "--video-dir",
        default=str(env_path("QWFV_VIDEO_DIR", DEFAULT_VIDEO_DIR)),
        help="directory for recordings",
    )
    parser.add_argument(
        "--output",
        default=str(env_path("QWFV_OUTPUT", DEFAULT_OUTPUT)),
        help="per-company results JSON path",
    )
    parser.add_argument(
        "--env-file",
        default=str(_ENV_FILE),
        help="dotenv file (loaded before Impressum settings are read)",
    )
    parser.add_argument(
        "--width",
        type=positive_int,
        default=env_int("QWFV_WIDTH", 1280),
        help="screencast width",
    )
    parser.add_argument(
        "--height",
        type=positive_int,
        default=env_int("QWFV_HEIGHT", 720),
        help="screencast height",
    )
    parser.add_argument("--stop-on-first", action="store_true", help="stop after one success")
    parser.add_argument(
        "--clean-profile",
        action="store_true",
        help="delete the persistent profile before launching Chromium",
    )
    parser.add_argument(
        "--navigation-timeout",
        type=positive_int,
        default=env_int("QWFV_NAVIGATION_TIMEOUT", 45),
        help="navigation timeout in seconds",
    )
    parser.add_argument(
        "--form-timeout",
        type=positive_int,
        default=env_int("QWFV_FORM_TIMEOUT", 45),
        help="checkout address form timeout in seconds",
    )
    parser.add_argument(
        "--cart-timeout",
        type=positive_int,
        default=env_int("QWFV_CART_TIMEOUT", 8),
        help="add-to-cart confirmation timeout in seconds",
    )
    parser.add_argument(
        "--suggestion-selectors",
        default=os.environ.get("QWFV_SUGGESTION_SELECTORS", ""),
        help="comma-separated extra suggestion-list selectors",
    )
    parser.add_argument(
        "--log-level",
        default=os.environ.get("QWFV_LOG_LEVEL", "INFO"),
        help="DEBUG, INFO, WARNING, ERROR",
    )
    args = parser.parse_args(argv)
    if args.replace_video and not args.company:
        parser.error("--replace-video requires --company")
    return args


def configure_logging(level):
    logging.basicConfig(
        level=getattr(logging, str(level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_results(path, payload):
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary, path)


def display_path(value):
    if not value:
        return value
    path = Path(value).expanduser().resolve()
    try:
        return path.relative_to(BASE_DIR).as_posix()
    except ValueError:
        return str(path)


def clean_profile_dir(value, logger):
    path = Path(value).expanduser().resolve()
    if not path.exists():
        return
    for attempt in range(3):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        logger.warning("profile directory is still present after cleanup attempt %d", attempt + 1)
        time.sleep(1)
    raise RuntimeError(f"could not remove profile directory: {path}")


def empty_result(row, address, extension_id=None):
    address_values = address.address if address is not None else {}
    return {
        "company_id": row.get("id"),
        "company_name": row.get("company_name"),
        "status": "error",
        "video_path": None,
        "video_url": None,
        "address_source": address.source if address is not None else None,
        "postcode": address_values.get("postcode"),
        "city": address_values.get("city"),
        "street": address_values.get("street"),
        "house_no": address_values.get("house_no"),
        "country": country_display_name(address.country if address is not None else "Deutschland"),
        "country_confirmed": None,
        "country_source": None,
        "city_autofilled": None,
        "city_suggested": None,
        "street_suggested": None,
        "city_fallback_fill": None,
        "street_fallback_fill": None,
        "compliant": None,
        "compliance_errors": None,
        "cart_confirmed": None,
        "checkout_url": None,
        "platform": None,
        "platform_markers": None,
        "extension_id": extension_id,
        "db_status": row.get("status"),
        "stage": None,
        "duration_seconds": None,
        "error": None,
    }


def mark_db_status(conn, company_id, status, logger):
    try:
        db.set_status(conn, company_id, status)
        return int(status)
    except Exception as exc:
        logger.error("could not update DB status for company id=%s: %s", company_id, exc)
        try:
            conn.rollback()
        except Exception:
            pass
        return None


def prepare_company(conn, row, api_key, model, extension_id, logger):
    address = ensure_company_address(conn, row, api_key, model, logger)
    result = empty_result(row, address, extension_id)
    result["address_source"] = address.source
    result["db_status"] = address.status

    if not address.complete:
        result["status"] = "address_incomplete"
        result["error"] = address.error or "address is incomplete"
        return row, address, result

    if not str(row.get("web") or "").strip():
        result["status"] = "no_website"
        result["error"] = "company has no website"
        result["db_status"] = mark_db_status(
            conn, row["id"], CompanyStatus.NO_WEBSITE, logger
        )
        return row, address, result

    return row, address, None


def qwfv_attached(form) -> bool:
    for locator in (form.postcode, form.city, form.street):
        try:
            if not locator.get_attribute("qautocomplete"):
                return False
        except Exception:
            return False
    return True


def wait_for_qwfv_attachment(page, form, timeout_ms=3000) -> bool:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while True:
        if qwfv_attached(form):
            return True
        if time.monotonic() >= deadline:
            return False
        page.wait_for_timeout(250)


def ensure_qwfv_attachment(
    page,
    form,
    company_row,
    checkout_options,
    logger,
    attempts=2,
):
    if wait_for_qwfv_attachment(page, form):
        return form

    for attempt in range(1, attempts + 1):
        logger.warning(
            "QWFV did not initialize on the checkout form; reloading "
            "(attempt %d/%d)",
            attempt,
            attempts,
        )
        page.reload(
            wait_until="domcontentloaded",
            timeout=checkout_options.navigation_timeout_ms,
        )
        form = cart_checkout.advance_to_address_form(
            page, company_row, checkout_options, logger
        )
        if wait_for_qwfv_attachment(page, form, timeout_ms=5000):
            logger.info("QWFV initialized after checkout reload")
            return form

    raise AddressEntryError("QWFV did not initialize on the checkout form")


def process_company(
    context,
    conn,
    row,
    address,
    args,
    scenario_options,
    checkout_options,
    extension_id,
    logger,
):
    company_name = row.get("company_name") or f"company#{row.get('id')}"
    started = time.monotonic()
    result = empty_result(row, address, extension_id)
    video_dir = Path(args.video_dir).expanduser().resolve()
    video_dir.mkdir(parents=True, exist_ok=True)
    video_path = video_dir / (
        f"{sanitize_filename(company_name)}__{row.get('id') or 'new'}.webm"
    )

    page = None
    recording = False
    stage = "checkout"

    try:
        logger.info("%s: opening shop and reaching checkout", company_name)
        page = browser.new_page(context)
        preparation = cart_checkout.reach_checkout(
            page, row, checkout_options, logger
        )
        result["checkout_url"] = preparation.url
        result["platform"] = preparation.platform
        result["platform_markers"] = preparation.platform_markers
        result["cart_confirmed"] = preparation.cart_confirmed

        stage = "qwfv_ready"
        form = ensure_qwfv_attachment(
            page,
            preparation.form,
            row,
            checkout_options,
            logger,
        )
        result["checkout_url"] = page.url

        scroll_into_view(page, form.postcode)
        page.wait_for_timeout(300)

        stage = "recording"
        logger.info("%s: address form visible; starting recording", company_name)
        video_path = browser.start_screencast(
            page, video_path, args.width, args.height
        )
        recording = True
        result["video_path"] = display_path(video_path)

        stage = "address_entry"
        logger.info("%s: entering postal address", company_name)
        scenario = run_address_scenario(
            page,
            address.address,
            scenario_options,
            logger,
            form=form,
            country=address.country,
        )
        for key in (
            "country",
            "country_confirmed",
            "country_source",
            "postcode_value",
            "city_value",
            "street_value",
            "house_no_value",
            "city_autofilled",
            "city_suggested",
            "street_suggested",
            "city_fallback_fill",
            "street_fallback_fill",
            "compliant",
            "compliance_errors",
        ):
            result[key] = scenario.get(key)

        stage = "stop_recording"
        logger.info("%s: stopping recording", company_name)
        video_path = browser.stop_screencast(page, video_path)
        recording = False

        if not scenario.get("compliant"):
            details = "; ".join(scenario.get("compliance_errors") or [])
            result["status"] = "qwfv_not_confirmed"
            result["error"] = details or "QWFV address confirmation was not confirmed"
            result["db_status"] = mark_db_status(
                conn, row["id"], CompanyStatus.QWFV_NOT_CONFIRMED, logger
            )
            logger.error("%s: QWFV not confirmed: %s", company_name, result["error"])
            return result

        stage = "upload"
        logger.info("%s: uploading video to %s", company_name, args.server)
        video_url = UploadVideo(args.server, str(video_path), company_name)
        result["video_url"] = video_url

        db_status = mark_db_status(conn, row["id"], CompanyStatus.OK, logger)
        result["db_status"] = db_status
        result["status"] = "success"
        logger.info("%s: done: %s", company_name, video_url)

    except cart_checkout.UnsupportedPlatformError as exc:
        result["platform"] = exc.platform
        result["platform_markers"] = exc.markers
        result["status"] = "unsupported_platform"
        result["error"] = str(exc)
        result["db_status"] = mark_db_status(
            conn, row["id"], CompanyStatus.UNSUPPORTED_PLATFORM, logger
        )
        logger.warning("%s: skipped: %s", company_name, exc)
    except cart_checkout.CheckoutError as exc:
        result["status"] = "checkout_failed"
        result["error"] = str(exc)
        logger.error("%s: checkout failed: %s", company_name, exc)
    except AddressEntryError as exc:
        result["status"] = "address_entry_failed"
        result["error"] = str(exc)
        logger.error("%s: address entry failed: %s", company_name, exc)
    except browser.ScreencastError as exc:
        result["status"] = "recording_failed"
        result["error"] = str(exc)
        logger.error("%s: recording failed: %s", company_name, exc)
    except Exception as exc:
        result["status"] = "error"
        result["error"] = f"{type(exc).__name__}: {exc}"
        logger.exception("%s: unexpected error", company_name)
    finally:
        if recording and page is not None:
            try:
                browser.stop_screencast(page, video_path)
            except Exception as exc:
                logger.error("%s: could not stop screencast in cleanup: %s", company_name, exc)
                if result["status"] != "success":
                    result["status"] = "recording_failed"
                    result["error"] = result.get("error") or str(exc)
        if page is not None:
            try:
                page.close()
            except Exception:
                pass
        result["stage"] = stage
        result["duration_seconds"] = round(time.monotonic() - started, 2)

    if result["status"] not in ("success", "address_incomplete", "unsupported_platform"):
        result["db_status"] = mark_db_status(
            conn, row["id"], CompanyStatus.ERROR, logger
        )
    return result


def summarize(results):
    summary = {
        "total": len(results),
        "success": 0,
        "address_incomplete": 0,
        "no_website": 0,
        "qwfv_not_confirmed": 0,
        "unsupported_platform": 0,
        "failed": 0,
    }
    for result in results:
        status = result.get("status")
        if status == "success":
            summary["success"] += 1
        elif status == "address_incomplete":
            summary["address_incomplete"] += 1
        elif status == "no_website":
            summary["no_website"] += 1
        elif status == "qwfv_not_confirmed":
            summary["qwfv_not_confirmed"] += 1
        elif status == "unsupported_platform":
            summary["unsupported_platform"] += 1
        else:
            summary["failed"] += 1
    return summary


def build_payload(results, args, extension_id, started_at, finished_at, fatal_error=None):
    results = sorted(
        results, key=lambda item: (item.get("company_id") is None, item.get("company_id") or 0)
    )
    return {
        "task": "internship-task-5",
        "generated_at": finished_at,
        "started_at": started_at,
        "finished_at": finished_at,
        "server": args.server,
        "extension_id": extension_id,
        "profile_dir": display_path(args.profile_dir),
        "env_file": display_path(args.env_file),
        "fatal_error": fatal_error,
        "summary": summarize(results),
        "results": results,
    }


def main(argv=None):
    args = parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    configure_logging(args.log_level)
    logger = logging.getLogger("capture_address_video")

    started_at = utc_now()
    results = []
    extension_id = None
    fatal_error = None

    ctx = None
    try:
        ctx = db.connect(auto_create=True)
        db.ensure_schema(ctx)
    except Exception as exc:
        logger.error("could not initialize PostgreSQL: %s", exc)
        if ctx is not None:
            try:
                ctx.close()
            except Exception:
                pass
        return 2

    try:
        db.validate_schema(ctx)
        rows = db.select_companies_without_video(
            ctx,
            company=args.company,
            limit=args.limit,
            retry_failed=args.retry_failed,
            replace_video=args.replace_video,
        )
        if args.replace_video:
            logger.info("selected %d companies for video replacement", len(rows))
        else:
            logger.info("selected %d companies without a video", len(rows))
        if not rows:
            payload = build_payload(
                results, args, None, started_at, utc_now()
            )
            write_results(args.output, payload)
            logger.info("nothing to process; results written to %s", args.output)
            return 0

        api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
        needs_fallback = any(
            missing_address_fields(row) and str(row.get("web") or "").strip()
            for row in rows
        )
        if needs_fallback and not api_key:
            logger.error(
                "DEEPSEEK_API_KEY is required because at least one selected company "
                "is missing address fields."
            )
            return 2

        scenario_options = AddressScenarioOptions(
            city_pause_min_ms=env_int("QWFV_CITY_PAUSE_MIN_MS", 500),
            city_pause_max_ms=env_int("QWFV_CITY_PAUSE_MAX_MS", 700),
            street_pause_min_ms=env_int("QWFV_STREET_PAUSE_MIN_MS", 500),
            street_pause_max_ms=env_int("QWFV_STREET_PAUSE_MAX_MS", 700),
            autofill_timeout_ms=env_int("QWFV_AUTOFILL_TIMEOUT", 6000),
            suggestion_timeout_ms=env_int("QWFV_SUGGESTION_TIMEOUT", 5000),
            letter_probe_timeout_ms=env_int("QWFV_LETTER_PROBE_TIMEOUT", 300),
            suggestion_selectors=parse_selectors(args.suggestion_selectors),
            type_delay_ms=env_int("QWFV_TYPE_DELAY_MS", 90),
            form_timeout_ms=args.form_timeout * 1000,
        )
        checkout_options = cart_checkout.CheckoutOptions(
            navigation_timeout_ms=args.navigation_timeout * 1000,
            form_timeout_ms=args.form_timeout * 1000,
            cart_timeout_ms=args.cart_timeout * 1000,
        )

        playwright = None
        context = None
        try:
            playwright = sync_playwright().start()
            for index, row in enumerate(rows, 1):
                logger.info(
                    "[%d/%d] preparing %s", index, len(rows), row.get("company_name")
                )
                try:
                    prepared_row, address, skip_result = prepare_company(
                        ctx, row, api_key, model, extension_id, logger
                    )
                except Exception as exc:
                    logger.exception("%s: preparation failed", row.get("company_name"))
                    prepared_row = row
                    address = None
                    skip_result = empty_result(row, None, extension_id)
                    skip_result["status"] = "error"
                    skip_result["error"] = f"{type(exc).__name__}: {exc}"
                    skip_result["db_status"] = mark_db_status(
                        ctx, row["id"], CompanyStatus.ERROR, logger
                    )

                if skip_result is not None:
                    if context is not None:
                        skip_result["extension_id"] = extension_id
                    results.append(skip_result)
                    write_results(
                        args.output,
                        build_payload(
                            results, args, extension_id, started_at, utc_now()
                        ),
                    )
                    continue

                if context is None:
                    if args.clean_profile:
                        clean_profile_dir(args.profile_dir, logger)
                    logger.info("launching persistent Chromium with the QWFV extension")
                    context, extension_id = browser.launch_persistent(
                        playwright,
                        args.profile_dir,
                        args.extension_dir,
                        {"width": args.width, "height": args.height},
                    )
                    logger.info(
                        "QWFV extension loaded: chrome-extension://%s", extension_id
                    )
                    for previous in results:
                        previous["extension_id"] = extension_id

                result = process_company(
                    context,
                    ctx,
                    prepared_row,
                    address,
                    args,
                    scenario_options,
                    checkout_options,
                    extension_id,
                    logger,
                )
                results.append(result)
                write_results(
                    args.output,
                    build_payload(results, args, extension_id, started_at, utc_now()),
                )
                if result["status"] == "success" and args.stop_on_first:
                    break
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if playwright is not None:
                try:
                    playwright.stop()
                except Exception:
                    pass
        payload = build_payload(
            results, args, extension_id, started_at, utc_now()
        )
        write_results(args.output, payload)
        summary = payload["summary"]
        logger.info(
            "finished: total=%d success=%d address_incomplete=%d no_website=%d "
            "qwfv_not_confirmed=%d unsupported_platform=%d failed=%d",
            summary["total"],
            summary["success"],
            summary["address_incomplete"],
            summary["no_website"],
            summary["qwfv_not_confirmed"],
            summary["unsupported_platform"],
            summary["failed"],
        )
        logger.info("results written to %s", args.output)
        return 0

    except browser.ExtensionNotLoadedError as exc:
        fatal_error = f"ExtensionNotLoadedError: {exc}"
        logger.error("%s", fatal_error)
    except FileNotFoundError as exc:
        fatal_error = f"FileNotFoundError: {exc}"
        logger.error("%s", fatal_error)
    except Exception as exc:
        fatal_error = f"{type(exc).__name__}: {exc}"
        logger.exception("fatal error")
    finally:
        if ctx is not None:
            try:
                ctx.close()
            except Exception:
                pass

    payload = build_payload(
        results, args, extension_id, started_at, utc_now(), fatal_error=fatal_error
    )
    write_results(args.output, payload)
    return 2


if __name__ == "__main__":
    sys.exit(main())
