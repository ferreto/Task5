import argparse
import os
import sys
import time
from pathlib import Path
from urllib.parse import quote

from config import BASE_DIR, load_dotenv, pre_parse_env_file, sanitize_filename

_ENV_FILE = pre_parse_env_file(sys.argv[1:])
load_dotenv(_ENV_FILE)

from flask import Flask, jsonify, request, send_from_directory

import db

DEFAULT_HOST = os.environ.get("QWFV_UPLOAD_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("QWFV_UPLOAD_PORT", "8001"))

_upload_value = os.environ.get("QWFV_UPLOAD_DIR", "uploads")
_upload_path = Path(_upload_value).expanduser()
UPLOAD_DIR = _upload_path if _upload_path.is_absolute() else BASE_DIR / _upload_path

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024 * 1024


def _connect():
    return db.connect()


def initialize_database():
    last_error = None
    for _ in range(10):
        try:
            connection = db.connect(auto_create=True)
        except Exception as exc:
            last_error = exc
            time.sleep(1)
            continue
        try:
            db.ensure_schema(connection)
            return
        finally:
            connection.close()
    raise last_error


def _serialize(row):
    result = dict(row)
    for key in ("created_at", "updated_at"):
        value = result.get(key)
        if value is not None and hasattr(value, "isoformat"):
            result[key] = value.isoformat()
    return result


def _safe_suffix(filename):
    suffix = Path(filename).suffix.lower()
    if not suffix or len(suffix) > 10 or not all(
        char.isalnum() or char == "." for char in suffix
    ):
        return ".webm"
    return suffix


def _store_upload(file_storage):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    original = Path(file_storage.filename or "video.webm").name
    stem = sanitize_filename(Path(original).stem) or "video"
    stored_name = f"{int(time.time() * 1000)}_{stem}{_safe_suffix(original)}"
    destination = UPLOAD_DIR / stored_name
    file_storage.save(destination)
    return destination, stored_name


def _remove_stored_file(file_path):
    if not file_path:
        return
    try:
        path = Path(file_path).resolve()
        upload_root = UPLOAD_DIR.resolve()
        path.relative_to(upload_root)
    except (OSError, ValueError):
        return
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        app.logger.warning("could not remove previous upload %s: %s", path, exc)


@app.get("/health")
def health():
    try:
        connection = _connect()
        try:
            with connection.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        finally:
            connection.close()
    except Exception as exc:
        return jsonify({"status": "error", "error": str(exc)}), 503
    return jsonify({"status": "ok"})


@app.post("/upload")
def upload():
    company_name = (request.form.get("company_name") or "").strip()
    file_storage = request.files.get("file")
    if not company_name:
        return jsonify({"error": "company_name is required"}), 400
    if file_storage is None or not file_storage.filename:
        return jsonify({"error": "file is required"}), 400

    connection = None
    destination = None
    previous_path = None
    try:
        connection = _connect()
        with connection.cursor() as cur:
            cur.execute(
                "SELECT file_path FROM videos WHERE company_name = %s",
                (company_name,),
            )
            row = cur.fetchone()
            previous_path = row["file_path"] if row is not None else None

        destination, stored_name = _store_upload(file_storage)
        video_url = f"{request.host_url.rstrip('/')}/media/{quote(stored_name)}"

        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO videos (company_name, file_path, video_url)
                VALUES (%s, %s, %s)
                ON CONFLICT (company_name) DO UPDATE SET
                    file_path = EXCLUDED.file_path,
                    video_url = EXCLUDED.video_url,
                    updated_at = NOW()
                """,
                (company_name, str(destination), video_url),
            )
        connection.commit()
    except Exception as exc:
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                pass
        if destination is not None:
            try:
                destination.unlink()
            except OSError:
                pass
        return jsonify({"error": f"could not store video: {exc}"}), 500
    finally:
        if connection is not None:
            connection.close()

    _remove_stored_file(previous_path)
    return jsonify(
        {
            "company_name": company_name,
            "video_url": video_url,
            "file_path": str(destination),
        }
    )


@app.get("/videos")
def list_videos():
    connection = _connect()
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, company_name, file_path, video_url, created_at, updated_at
                FROM videos
                ORDER BY updated_at DESC, id DESC
                """
            )
            rows = [_serialize(row) for row in cur.fetchall()]
    finally:
        connection.close()
    return jsonify(rows)


@app.get("/get_video_url")
def get_video_url():
    company_name = (request.args.get("company_name") or "").strip()
    if not company_name:
        return jsonify({"error": "company_name is required"}), 400
    connection = _connect()
    try:
        with connection.cursor() as cur:
            cur.execute(
                "SELECT video_url FROM videos WHERE company_name = %s",
                (company_name,),
            )
            row = cur.fetchone()
    finally:
        connection.close()
    if row is None:
        return jsonify({"error": "video not found"}), 404
    return jsonify({"company_name": company_name, "video_url": row["video_url"]})


@app.get("/companies")
def list_companies():
    connection = _connect()
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, company_name, web, email, country, status,
                       postcode, city, street, house_no,
                       impressum_url, postal_address, created_at, updated_at
                FROM companies
                ORDER BY id
                """
            )
            rows = [_serialize(row) for row in cur.fetchall()]
    finally:
        connection.close()
    return jsonify(rows)


@app.get("/media/<path:filename>")
def media(filename):
    return send_from_directory(UPLOAD_DIR, filename)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Task 5 standalone video upload/media web service."
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="bind address (env: QWFV_UPLOAD_HOST, default 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="HTTP port (env: QWFV_UPLOAD_PORT, default 8001)",
    )
    parser.add_argument("--debug", action="store_true", help="Flask debug mode")
    parser.add_argument(
        "--env-file",
        default=str(_ENV_FILE),
        help="dotenv file",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    load_dotenv(args.env_file)
    try:
        initialize_database()
    except Exception as exc:
        print(f"database initialization failed: {exc}", file=sys.stderr)
        return 2

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Task 5 web service on http://{args.host}:{args.port}")
    print(f"Upload directory: {UPLOAD_DIR}")
    app.run(
        host=args.host,
        port=args.port,
        debug=args.debug,
        threaded=True,
        use_reloader=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
