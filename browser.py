import logging
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from playwright.sync_api import BrowserContext, Page, Playwright

logger = logging.getLogger(__name__)

_PROBE_HTML = b"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>QWFV probe</title></head>
<body><h1>QWFV extension probe</h1></body></html>
"""

_EXTENSION_LINK_JS = """
() => {
    const links = Array.from(document.querySelectorAll('link[href^="chrome-extension://"]'));
    const match = links.find((link) => (link.href || '').includes('/css/qAutocomplete.css'));
    return match ? match.href : null;
}
"""


class _ProbeHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/index.html", "/probe"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(_PROBE_HTML)))
            self.end_headers()
            self.wfile.write(_PROBE_HTML)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        return


class ExtensionNotLoadedError(RuntimeError):
    pass


class ScreencastError(RuntimeError):
    pass


def validate_extension_dir(path) -> Path:
    extension_dir = Path(path).expanduser().resolve()
    manifest = extension_dir / "manifest.json"
    if not manifest.is_file():
        raise FileNotFoundError(
            f"Extension manifest not found: {manifest}. "
            "Download the QWFV zip and extract it so the folder contains manifest.json."
        )
    return extension_dir


def _extension_id_from_url(url: str) -> Optional[str]:
    if not url.startswith("chrome-extension://"):
        return None
    parts = url.split("/")
    if len(parts) < 3:
        return None
    return parts[2] or None


@contextmanager
def _probe_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ProbeHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        yield f"http://{host}:{port}/probe"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _detect_extension_from_content_script(
    context: BrowserContext, timeout_ms: int
) -> Optional[str]:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    try:
        with _probe_server() as probe_url:
            page = context.new_page()
            try:
                page.goto(
                    probe_url,
                    wait_until="domcontentloaded",
                    timeout=max(5000, min(15000, timeout_ms)),
                )
                while time.monotonic() < deadline:
                    try:
                        href = page.evaluate(_EXTENSION_LINK_JS)
                    except Exception:
                        href = None
                    extension_id = _extension_id_from_url(href) if href else None
                    if extension_id:
                        return extension_id
                    page.wait_for_timeout(200)
            finally:
                try:
                    page.close()
                except Exception:
                    pass
    except Exception as exc:
        logger.debug("extension content-script probe failed: %s", exc)
    return None


def _wait_for_service_worker(
    context: BrowserContext, timeout_ms: int
) -> Optional[str]:
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    while time.monotonic() < deadline:
        try:
            for worker in context.service_workers:
                extension_id = _extension_id_from_url(worker.url)
                if extension_id:
                    return extension_id
        except Exception:
            pass

        try:
            for page in context.background_pages:
                extension_id = _extension_id_from_url(page.url)
                if extension_id:
                    return extension_id
        except Exception:
            pass

        remaining = max(0.5, deadline - time.monotonic())
        try:
            worker = context.wait_for_event(
                "serviceworker", timeout=min(1500, int(remaining * 1000))
            )
            extension_id = _extension_id_from_url(worker.url)
            if extension_id:
                return extension_id
        except Exception:
            pass

    return None


def wait_for_extension(
    context: BrowserContext, timeout_ms: int = 20000, extension_dir=None
) -> str:
    extension_id = _wait_for_service_worker(
        context, timeout_ms if extension_dir is None else min(timeout_ms, 3000)
    )
    if extension_id:
        return extension_id

    if extension_dir is not None:
        remaining_ms = max(5000, int((timeout_ms - 3000)))
        extension_id = _detect_extension_from_content_script(context, remaining_ms)
        if extension_id:
            logger.warning(
                "QWFV extension has no Manifest-V3 service worker; verified its "
                "content script instead: chrome-extension://%s",
                extension_id,
            )
            return extension_id

    message = (
        "The QWFV extension did not expose a chrome-extension:// service worker "
        "and its content script did not inject the QWFV stylesheet into a probe "
        "page. Use Playwright's bundled Chromium in headed mode with "
        "launch_persistent_context and the "
        "--disable-extensions-except/--load-extension flags, and check that the "
        "unpacked extension folder contains manifest.json."
    )
    raise ExtensionNotLoadedError(message)


def launch_persistent(
    playwright: Playwright,
    profile_dir,
    extension_dir,
    viewport: dict,
    locale: str = "de-DE",
    timeout_ms: int = 20000,
) -> tuple[BrowserContext, str]:
    profile_path = Path(profile_dir).expanduser().resolve()
    profile_path.mkdir(parents=True, exist_ok=True)
    extension_path = validate_extension_dir(extension_dir)

    context = playwright.chromium.launch_persistent_context(
        str(profile_path),
        headless=False,
        viewport=viewport,
        locale=locale,
        args=[
            f"--disable-extensions-except={extension_path}",
            f"--load-extension={extension_path}",
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ],
    )
    try:
        extension_id = wait_for_extension(context, timeout_ms, extension_dir=extension_path)
    except Exception:
        context.close()
        raise
    return context, extension_id


def new_page(context: BrowserContext) -> Page:
    page = context.new_page()
    page.set_default_timeout(15000)
    page.set_default_navigation_timeout(45000)
    try:
        page.bring_to_front()
    except Exception:
        pass
    return page


def start_screencast(page: Page, video_path, width: int, height: int) -> Path:
    if not hasattr(page, "screencast"):
        raise ScreencastError(
            "page.screencast is unavailable. Playwright >= 1.59 is required."
        )
    path = Path(video_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass
    try:
        page.screencast.show_actions(
            cursor="pointer",
            duration=600,
            style={
                "title": "display: none",
                "highlight": (
                    "outline: 3px solid #ffb300; "
                    "outline-offset: 2px; "
                    "background: rgba(255, 179, 0, 0.18); "
                    "border-radius: 4px"
                ),
                "point": (
                    "width: 24px; height: 24px; "
                    "border-radius: 50%; "
                    "background: rgba(255, 179, 0, 0.35); "
                    "border: 2px solid #ff8f00"
                ),
            },
        )
        page.screencast.start(
            path=str(path),
            size={"width": int(width), "height": int(height)},
        )
    except Exception as exc:
        raise ScreencastError(f"could not start screencast: {exc}") from exc
    return path


def stop_screencast(page: Page, video_path, timeout_ms: int = 15000) -> Path:
    path = Path(video_path).expanduser().resolve()
    try:
        page.screencast.stop()
    except Exception as exc:
        raise ScreencastError(f"could not stop screencast: {exc}") from exc

    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        try:
            if path.is_file() and path.stat().st_size > 0:
                return path
        except OSError:
            pass
        time.sleep(0.25)
    raise ScreencastError(f"screencast file was not written: {path}")
