import os

import psycopg2
import psycopg2.extras
from psycopg2 import sql

from config import BASE_DIR

ADDRESS_FIELDS = ("postcode", "city", "street", "house_no")

REQUIRED_COMPANY_COLUMNS = {
    "id",
    "company_name",
    "web",
    "status",
    "postcode",
    "city",
    "street",
    "house_no",
    "updated_at",
}
REQUIRED_VIDEO_COLUMNS = {"company_name", "video_url"}

SCHEMA_PATH = BASE_DIR / "schema.sql"


def db_config(dbname=None):
    password = os.environ.get("DB_PASSWORD")
    if not password:
        raise RuntimeError("DB_PASSWORD must be set in the environment or .env file")
    return {
        "host": os.environ.get("DB_HOST", "127.0.0.1"),
        "port": os.environ.get("DB_PORT", "55433"),
        "dbname": dbname or os.environ.get("DB_NAME", "videos"),
        "user": os.environ.get("DB_USER", "video_user"),
        "password": password,
    }


def _is_missing_database(exc):
    if getattr(exc, "pgcode", None) == "3D000":
        return True
    message = str(exc).lower()
    return "does not exist" in message and "database" in message


def ensure_database():
    """Create the configured database when it does not exist.

    Requires the configured role to have CREATEDB (the bundled Compose
    PostgreSQL role is a superuser). If the database already exists this only
    opens and closes one connection.
    """
    target = db_config()
    try:
        connection = psycopg2.connect(**target)
    except psycopg2.OperationalError as exc:
        if not _is_missing_database(exc):
            raise
    else:
        connection.close()
        return False

    admin = db_config(dbname="postgres")
    connection = psycopg2.connect(**admin)
    try:
        connection.autocommit = True
        with connection.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (target["dbname"],),
            )
            exists = cur.fetchone() is not None
            if not exists:
                cur.execute(
                    sql.SQL("CREATE DATABASE {}").format(
                        sql.Identifier(target["dbname"])
                    )
                )
        return not exists
    finally:
        connection.close()


def ensure_schema(conn):
    """Apply schema.sql idempotently."""
    statements = SCHEMA_PATH.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(statements)
    conn.commit()


def connect(auto_create=False):
    if auto_create:
        ensure_database()
    conn = psycopg2.connect(**db_config())
    conn.cursor_factory = psycopg2.extras.DictCursor
    return conn


def _table_columns(conn, table):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            """,
            (table,),
        )
        return {row[0] for row in cur.fetchall()}


def validate_schema(conn):
    companies = _table_columns(conn, "companies")
    if not companies:
        raise RuntimeError(
            "Table 'companies' was not found. Run ensure_schema() or apply "
            "schema.sql to create the Task 5 database structure."
        )
    missing = REQUIRED_COMPANY_COLUMNS - companies
    if missing:
        raise RuntimeError(
            "Table 'companies' is missing required columns: "
            + ", ".join(sorted(missing))
            + ". Apply schema.sql to upgrade the structure."
        )

    videos = _table_columns(conn, "videos")
    if not videos:
        raise RuntimeError(
            "Table 'videos' was not found. Apply schema.sql to create the "
            "Task 5 database structure."
        )
    missing = REQUIRED_VIDEO_COLUMNS - videos
    if missing:
        raise RuntimeError(
            "Table 'videos' is missing required columns: "
            + ", ".join(sorted(missing))
            + ". Apply schema.sql to upgrade the structure."
        )


def select_companies_without_video(
    conn, company=None, limit=None, retry_failed=False, replace_video=False
):
    if replace_video and not company:
        raise ValueError("replace_video requires a company name")
    conditions = []
    params = []
    if not replace_video:
        conditions.append(
            "(v.company_name IS NULL OR BTRIM(COALESCE(v.video_url, '')) = '')"
        )
    if not retry_failed:
        conditions.append("COALESCE(c.status, 0) = 0")
    if company:
        conditions.append("c.company_name = %s")
        params.append(company)
    query = """
        SELECT c.*
        FROM companies c
        LEFT JOIN videos v ON v.company_name = c.company_name
    """
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY c.id"
    if limit:
        query += " LIMIT %s"
        params.append(limit)

    with conn.cursor() as cur:
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]


def update_extracted_address(
    conn,
    company_id,
    address,
    status,
    impressum_url=None,
    postal_address=None,
    raw_json=None,
):
    raw_value = psycopg2.extras.Json(raw_json) if raw_json is not None else None
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE companies SET
                status = %s,
                postcode = CASE
                    WHEN postcode IS NULL OR BTRIM(postcode) = '' THEN NULLIF(%s, '')
                    ELSE postcode
                END,
                city = CASE
                    WHEN city IS NULL OR BTRIM(city) = '' THEN NULLIF(%s, '')
                    ELSE city
                END,
                street = CASE
                    WHEN street IS NULL OR BTRIM(street) = '' THEN NULLIF(%s, '')
                    ELSE street
                END,
                house_no = CASE
                    WHEN house_no IS NULL OR BTRIM(house_no) = '' THEN NULLIF(%s, '')
                    ELSE house_no
                END,
                impressum_url = COALESCE(%s, impressum_url),
                postal_address = COALESCE(NULLIF(%s, ''), postal_address),
                raw_json = COALESCE(%s, raw_json),
                updated_at = NOW()
            WHERE id = %s
            """,
            (
                int(status),
                address.get("postcode"),
                address.get("city"),
                address.get("street"),
                address.get("house_no"),
                impressum_url,
                postal_address,
                raw_value,
                company_id,
            ),
        )
    conn.commit()


def set_status(conn, company_id, status):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE companies SET status = %s, updated_at = NOW() WHERE id = %s",
            (int(status), company_id),
        )
    conn.commit()
