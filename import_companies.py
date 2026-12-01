import argparse
import csv
import sys
from pathlib import Path

from config import BASE_DIR, load_dotenv, pre_parse_env_file

_ENV_FILE = pre_parse_env_file(sys.argv[1:])
load_dotenv(_ENV_FILE)

import db

COLUMN_ALIASES = {
    "company_name": {
        "company_name",
        "company name",
        "company",
        "name",
    },
    "web": {"web", "website", "url", "site"},
    "email": {"email", "e-mail", "mail"},
    "country": {"country", "land"},
    "postcode": {"postcode", "postal_code", "postal code", "plz", "zip", "zip_code"},
    "city": {"city", "ort", "stadt", "town"},
    "street": {"street", "strasse", "straße", "address", "address_line1"},
    "house_no": {
        "house_no",
        "house no",
        "house_number",
        "house number",
        "houseno",
        "hausnummer",
    },
}

ADDRESS_COLUMNS = ("postcode", "city", "street", "house_no")


def _normalize_header(value):
    return " ".join(str(value or "").strip().lower().replace("-", "_").split())


def _column_map(fieldnames):
    mapping = {}
    for fieldname in fieldnames or []:
        normalized = _normalize_header(fieldname)
        for target, aliases in COLUMN_ALIASES.items():
            if normalized in aliases and target not in mapping:
                mapping[target] = fieldname
                break
    return mapping


def read_rows(csv_path):
    path = Path(csv_path)
    raw = path.read_text(encoding="utf-8-sig")
    first_line = raw.splitlines()[0] if raw.splitlines() else ""
    delimiter = ";" if first_line.count(";") >= first_line.count(",") else ","
    reader = csv.DictReader(raw.splitlines(), delimiter=delimiter)
    mapping = _column_map(reader.fieldnames)
    if "company_name" not in mapping:
        raise ValueError(
            "CSV must contain a company name column "
            "(company_name / Company Name / company)"
        )
    rows = []
    for source in reader:
        row = {}
        for target in ("company_name", "web", "email", "country") + ADDRESS_COLUMNS:
            source_column = mapping.get(target)
            value = source.get(source_column) if source_column else ""
            row[target] = " ".join(str(value or "").strip().split())
        if row["company_name"]:
            rows.append(row)
    return rows


def upsert_companies(conn, rows):
    inserted = 0
    updated = 0
    with conn.cursor() as cur:
        for row in rows:
            cur.execute(
                """
                INSERT INTO companies
                    (company_name, web, email, country,
                     postcode, city, street, house_no)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (company_name) DO UPDATE SET
                    web = COALESCE(NULLIF(EXCLUDED.web, ''), companies.web),
                    email = COALESCE(NULLIF(EXCLUDED.email, ''), companies.email),
                    country = COALESCE(NULLIF(EXCLUDED.country, ''), companies.country),
                    postcode = COALESCE(NULLIF(EXCLUDED.postcode, ''), companies.postcode),
                    city = COALESCE(NULLIF(EXCLUDED.city, ''), companies.city),
                    street = COALESCE(NULLIF(EXCLUDED.street, ''), companies.street),
                    house_no = COALESCE(NULLIF(EXCLUDED.house_no, ''), companies.house_no),
                    updated_at = NOW()
                RETURNING (xmax = 0) AS inserted
                """,
                (
                    row["company_name"],
                    row.get("web") or None,
                    row.get("email") or None,
                    row.get("country") or None,
                    row.get("postcode") or None,
                    row.get("city") or None,
                    row.get("street") or None,
                    row.get("house_no") or None,
                ),
            )
            if cur.fetchone()["inserted"]:
                inserted += 1
            else:
                updated += 1
    conn.commit()
    return inserted, updated


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Import/update companies from a CSV file into the Task 5 database."
    )
    parser.add_argument(
        "csv_file",
        nargs="?",
        default=str(BASE_DIR / "companies.csv"),
        help="CSV file (default: companies.csv)",
    )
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
        rows = read_rows(args.csv_file)
    except Exception as exc:
        print(f"could not read CSV: {exc}", file=sys.stderr)
        return 2

    if not rows:
        print("no companies found in the CSV", file=sys.stderr)
        return 2

    connection = None
    try:
        connection = db.connect(auto_create=True)
        db.ensure_schema(connection)
        inserted, updated = upsert_companies(connection, rows)
    except Exception as exc:
        print(f"database import failed: {exc}", file=sys.stderr)
        return 2
    finally:
        if connection is not None:
            connection.close()

    print(
        f"imported {len(rows)} companies: {inserted} inserted, {updated} updated"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
