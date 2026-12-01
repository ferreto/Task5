-- Task 5 standalone schema (PostgreSQL 12+).
-- Applied idempotently by db.ensure_schema() from the tool, importer and web service.

CREATE TABLE IF NOT EXISTS companies (
    id              SERIAL PRIMARY KEY,
    company_name    TEXT NOT NULL UNIQUE,
    web             TEXT,
    email           TEXT,
    country         TEXT DEFAULT 'Germany',
    status          INTEGER NOT NULL DEFAULT 0,
    postcode        TEXT,
    city            TEXT,
    street          TEXT,
    house_no        TEXT,
    impressum_url   TEXT,
    postal_address  TEXT,
    raw_json        JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_companies_status ON companies (status);

CREATE TABLE IF NOT EXISTS videos (
    id              SERIAL PRIMARY KEY,
    company_name    TEXT NOT NULL UNIQUE,
    file_path       TEXT,
    video_url       TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
