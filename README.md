# Task 5 — QWFV Address-Entry Video Capture

Standalone Python + Playwright tool that records the postal-address entry on
Magento and Shopware checkout forms for companies without a video.

Everything needed by Task 5 lives in this folder:

- its own PostgreSQL schema (`schema.sql` + automatic initialization),
- its own upload/media web service (`web_service.py`),
- its own company importer and sample data (`import_companies.py`,
  `companies.csv`),
- the capture tool itself (`capture_address_video.py`).

No files, database, or service from other task folders are required.

For every selected company the tool:

1. ensures `postcode`, `city`, `street`, and `house_no` are present (running
   the built-in Impressum/DeepSeek extraction as a fallback),
2. opens the company shop, adds a product to the cart and reaches the checkout
   address form,
3. starts a screencast at the moment the address form becomes visible, with a
   visible mouse pointer and click highlighting,
4. sets the country to Deutschland, enters the postcode, verifies city
   autofill, types city/street letter by letter and selects suggestions from
   the QWFV list with the mouse, then appends the house number,
5. stops the recording, uploads it through the local `POST /upload` endpoint
   and updates the `companies` row.

The order is never placed and unrelated fields are left untouched.

## Requirements

- Windows, macOS or Linux (commands below are PowerShell on Windows).
- Python 3.9+ (verified with 3.12).
- Docker Desktop for the bundled PostgreSQL container (optional if you point
  `DB_*` at another PostgreSQL 12+ server).
- The QWFV extension unpacked so that `manifest.json` is directly inside the
  folder (already present at
  `extensions/qwfv-integration-chrome-extension-1.0.0/`).
- A DeepSeek API key only when the Impressum fallback has to run.

The browser is the Chromium bundled with Playwright. Do **not** use Google
Chrome or Microsoft Edge: current versions refuse to side-load unpacked
extensions. The browser is always headed.

## Project layout

| Path | Purpose |
|---|---|
| `capture_address_video.py` | Main CLI: selection, fallback, checkout, recording, upload, DB update, results JSON |
| `address_entry.py` | Address-entry scenario, field discovery, suggestion detector |
| `cart_checkout.py` | Deterministic cart → checkout flow, overlays, product selection |
| `address_enrichment.py` | Impressum fallback with non-destructive merge |
| `browser.py` | Persistent Chromium profile, extension verification, screencast |
| `db.py` | Database creation, schema initialization, PostgreSQL access |
| `schema.sql` | Idempotent `companies` and `videos` DDL |
| `web_service.py` | Standalone upload/media/API web service |
| `import_companies.py` | CSV importer/upsert for the `companies` table |
| `companies.csv` | Sample companies with complete addresses |
| `impressum.py` | Page fetching/text extraction/DeepSeek client |
| `video_client.py` | Upload/download client |
| `config.py` | `.env` loading and path helpers |
| `company_status.py` | Shared company status enum |
| `cursor_overlay.py` | SVG cursor/ripple fallback overlay (unused by the screencast path) |
| `docker-compose.yml` | Task 5's own PostgreSQL container |
| `tests/` | Unit tests and the opt-in live QWFV smoke test |

## Quick start

### 1. Python environment

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium
```

### 2. Configuration

Create `.env` from the template (this working copy already has a local,
git-ignored `.env`):

```powershell
Copy-Item .env.example .env
```

Values in `.env` never override variables that already exist in the process
environment.

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST` | `127.0.0.1` | PostgreSQL host |
| `DB_PORT` | `55433` | PostgreSQL host port published by Compose |
| `DB_NAME` | `videos` | Database name (created automatically) |
| `DB_USER` | `video_user` | Database role |
| `DB_PASSWORD` | `video_pass` | Database password |
| `DEEPSEEK_API_KEY` | — | Used only by the Impressum fallback |
| `DEEPSEEK_MODEL` | `deepseek-chat` | DeepSeek model |
| `QWFV_SERVER_URL` | `http://127.0.0.1:8001` | Upload web-service base URL |
| `QWFV_UPLOAD_HOST` / `QWFV_UPLOAD_PORT` | `127.0.0.1` / `8001` | Web-service bind address |
| `QWFV_UPLOAD_DIR` | `uploads` | Stored video files |
| `QWFV_EXTENSION_DIR` | `extensions/qwfv-integration-chrome-extension-1.0.0` | Unpacked extension folder |
| `QWFV_PROFILE_DIR` | `.chrome-profile` | Persistent Chromium profile |
| `QWFV_VIDEO_DIR` | `videos` | Local recordings |
| `QWFV_OUTPUT` | `results.json` | Per-company results JSON |
| `QWFV_WIDTH` / `QWFV_HEIGHT` | `1280` / `720` | Screencast resolution |

Paths coming from `.env` (and the built-in defaults) are resolved against the
project directory; path options passed on the command line are resolved against
the current working directory. Optional timing overrides
(`QWFV_CITY_PAUSE_MIN_MS`, `QWFV_CITY_PAUSE_MAX_MS`,
`QWFV_STREET_PAUSE_MIN_MS`, `QWFV_STREET_PAUSE_MAX_MS`,
`QWFV_AUTOFILL_TIMEOUT`, `QWFV_SUGGESTION_TIMEOUT`, `QWFV_TYPE_DELAY_MS`) are
documented in `.env.example`.

### 3. Start the database

```powershell
docker compose up -d
docker compose ps
```

This starts a PostgreSQL 16 container on `127.0.0.1:55433` with the role and
database from `.env`. Data is stored in the named volume `task5_db_data`.

If you use an external PostgreSQL instead, point `DB_*` at it and skip this
step. No manual DDL is required: the tool, the importer and the web service all
call `db.connect(auto_create=True)` + `db.ensure_schema()`, which

- create the database when it does not exist (the role needs `CREATEDB`; the
  bundled Compose role is a superuser),
- apply `schema.sql` idempotently.

`schema.sql` creates:

- `companies` — `id`, unique `company_name`, `web`, `email`, `country`,
  `status`, `postcode`, `city`, `street`, `house_no`, `impressum_url`,
  `postal_address`, `raw_json`, `created_at`, `updated_at`;
- `videos` — `id`, unique `company_name`, `file_path`, `video_url`,
  `created_at`, `updated_at`.

To wipe the database and start over:

```powershell
docker compose down -v
docker compose up -d
```

### 4. Load companies

The sample `companies.csv` contains two companies with complete postal
addresses:

```powershell
.venv\Scripts\python.exe import_companies.py companies.csv
```

CSV format: semicolon or comma separated, UTF-8 (BOM allowed). Required column:
`Company Name` (aliases: `company_name`, `company`, `name`). Optional columns:
`Web`, `Email`, `Country`, `Postcode`, `City`, `Street`, `HouseNo`
(common aliases such as `PLZ`, `Ort`, `Hausnummer` are accepted).

The import is an upsert by `company_name`; empty CSV values never overwrite
existing non-empty values. `status` is left unchanged for existing rows and
defaults to `0` for new rows.

### 5. Start the web service

In a second terminal:

```powershell
.venv\Scripts\python.exe web_service.py
```

It listens on `http://127.0.0.1:8001` by default, initializes the database and
serves:

| Method | Path | Description |
|---|---|---|
| `POST` | `/upload` | Multipart `file` + `company_name`; saves the file and upserts `videos`; returns `video_url` |
| `GET` | `/videos` | All video rows |
| `GET` | `/get_video_url?company_name=...` | One video URL or `404` |
| `GET` | `/companies` | All company rows |
| `GET` | `/media/<filename>` | Stored video files |
| `GET` | `/health` | Database health check |

Options: `--host`, `--port`, `--debug`, `--env-file`. The development server is
intended for local use.

Check it:

```powershell
curl.exe http://127.0.0.1:8001/health
curl.exe http://127.0.0.1:8001/companies
```

### 6. Run the capture tool

```powershell
.venv\Scripts\python.exe capture_address_video.py --company "nutrimmun GmbH" --stop-on-first
```

Batch examples:

```powershell
.venv\Scripts\python.exe capture_address_video.py --limit 3
.venv\Scripts\python.exe capture_address_video.py --limit 10 --stop-on-first
.venv\Scripts\python.exe capture_address_video.py --company "nutrimmun GmbH" --clean-profile --log-level DEBUG
```

A headed Chromium window opens and is driven automatically. Do not resize or
interact with the window while a recording is running.

## CLI reference

| Option | Description |
|---|---|
| `--company NAME` | Process exactly one `company_name` |
| `--limit N` | Process at most N companies |
| `--extension-dir PATH` | Unpacked extension directory (env: `QWFV_EXTENSION_DIR`) |
| `--profile-dir PATH` | Persistent Chromium profile (env: `QWFV_PROFILE_DIR`) |
| `--server URL` | Web-service base URL (env: `QWFV_SERVER_URL`) |
| `--video-dir PATH` | Recording output directory (env: `QWFV_VIDEO_DIR`) |
| `--output PATH` | Results JSON path (env: `QWFV_OUTPUT`) |
| `--env-file PATH` | Dotenv file, loaded before other modules read it |
| `--width N` / `--height N` | Screencast resolution (env: `QWFV_WIDTH`, `QWFV_HEIGHT`) |
| `--stop-on-first` | Stop after the first successful company |
| `--clean-profile` | Delete the persistent profile before launching Chromium |
| `--navigation-timeout S` | Page navigation timeout in seconds (default 45) |
| `--form-timeout S` | Checkout address-form timeout in seconds (default 45) |
| `--cart-timeout S` | Add-to-cart confirmation timeout in seconds (default 8) |
| `--suggestion-selectors LIST` | Extra comma-separated suggestion selectors |
| `--log-level LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

Exit code `0` means the batch finished (even if individual companies failed or
there was nothing to process). Exit code `2` means a fatal precondition:
database initialization/schema failure, missing DeepSeek key when the fallback
is required, extension not loaded, or an unexpected top-level error.

## Processing rules

Company selection uses:

```sql
SELECT c.*
FROM companies c
LEFT JOIN videos v ON v.company_name = c.company_name
WHERE v.company_name IS NULL OR BTRIM(COALESCE(v.video_url, '')) = ''
ORDER BY c.id;
```

A company is skipped when a `videos` row already has a non-empty `video_url`,
so re-running is idempotent.

Address handling:

- If all four address fields are non-empty, the DB values are used as-is.
- If any field is missing, the built-in Impressum extraction runs and only the
  missing columns are filled. Existing non-empty values are never overwritten.
- The `postal_address` and `raw_json` columns are updated when extraction
  succeeds.
- If the address is still incomplete, status `3` (`ADDRESS_INCOMPLETE`) is
  stored and the company is skipped.
- A company without a website gets status `5` (`NO_WEBSITE`) and is skipped.
- After a successful recording and upload, status `0` (`OK`) is stored and
  `updated_at = NOW()`.
- Any other processing failure sets status `4` (`ERROR`).

Status enum: `0 OK`, `1 NO_IMPRESSUM_LINK_FOUND`, `2 PARSING_FAILED`,
`3 ADDRESS_INCOMPLETE`, `4 ERROR`, `5 NO_WEBSITE`.

### Recorded scenario

1. Set country to Deutschland and confirm the selected value.
2. Click the postcode field and type the postcode.
3. Poll the city field for autofill. If it stays empty, type the city letter
   by letter with a 500–700 ms pause after each letter, looking for a QWFV
   suggestion after every keystroke, and click the matching option.
4. Click the street field and type the street letter by letter the same way,
   selecting the matching suggestion with a mouse click.
5. Append `" " + house_no` to the selected street, or fill a separate
   house-number field when the checkout provides one. Separate fields are
   detected by their `Hausnummer`/`Haus-Nr`/`house number` label, which covers
   Magento's relabelled `street[1]` input (e.g. nutrimmun's checkout). Shopware
   uses a combined `billingAddress[street]` field, so the house number is
   appended there.

Shopware age-verification modals and cookie banners are dismissed before the
cart and checkout interactions. Shopware products without a usable quick-add
button are opened on their product page for the add-to-cart step.

The suggestion detector combines extension-specific classes
(`.q-autocomplete-suggestion`), role-based selectors (`[role="option"]`,
`[role="listbox"] li`), a proximity search around the input, and exact/affix
text matching with German street normalization (`Straße` / `Strasse` /
`Str.`). If a shop renders the list differently, inspect its DOM and pass extra
selectors via `QWFV_SUGGESTION_SELECTORS` or `--suggestion-selectors`.

### Recording

The tool uses the per-page Screencast API (Playwright >= 1.59):

```python
page.screencast.show_actions(
    cursor="pointer",
    duration=600,
    style={"title": "display: none"},
)
page.screencast.start(path=str(video_path), size={"width": 1280, "height": 720})
# ... address scenario ...
page.screencast.stop()
```

The action-title overlay is hidden so technical labels such as
`Select option locator("select[name="country_id"]").first` do not appear in
recordings; the animated mouse pointer and click highlights are unaffected.

Recording begins only after the checkout address form is visible. Do not
combine it with context-level `record_video_dir`; both use the same underlying
capture. The screencast writes `videos/<company name>.webm`.

## Results

`results.json` is rewritten after each company, so partial progress survives an
interruption:

```json
{
  "task": "internship-task-5",
  "started_at": "…",
  "finished_at": "…",
  "server": "http://127.0.0.1:8001",
  "extension_id": "…",
  "summary": {"total": 1, "success": 1, "address_incomplete": 0, "no_website": 0, "failed": 0},
  "results": [
    {
      "company_id": 1,
      "company_name": "nutrimmun GmbH",
      "status": "success",
      "video_path": "…/videos/nutrimmun GmbH.webm",
      "video_url": "http://127.0.0.1:8001/media/…",
      "address_source": "db",
      "postcode": "48155",
      "city": "Münster",
      "street": "Am Mittelhafen",
      "house_no": "56",
      "country": "Deutschland",
      "city_autofilled": false,
      "city_suggested": true,
      "street_suggested": true,
      "cart_confirmed": true,
      "checkout_url": "https://shop.example/checkout/#shipping",
      "platform": "magento",
      "extension_id": "…",
      "db_status": 0,
      "stage": "upload",
      "duration_seconds": 42.1,
      "error": null
    }
  ]
}
```

Per-company `status` values: `success`, `address_incomplete`, `no_website`,
`checkout_failed`, `address_entry_failed`, `recording_failed`, `error`.
`stage` indicates where a failed company stopped: `checkout`, `recording`,
`address_entry`, `stop_recording`, `upload`.

The upload uses the local web service:

```http
POST /upload
Content-Type: multipart/form-data
fields: file, company_name
```

The service returns `{"company_name": …, "video_url": …}` and upserts the
`videos` table, which makes the company ineligible for the next run.

## Tests

Unit tests (no browser, no database):

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite covers text/street normalization, suggestion scoring, address merge
rules, config loading, URL host matching, extension path validation and CSV
import parsing.

Live extension smoke test (opens a headed Chromium, uses a temporary profile
and a local form; takes about 40 seconds):

```powershell
$env:QWFV_RUN_BROWSER_TESTS = "1"
.venv\Scripts\python.exe -m unittest tests.test_qwfv_smoke -v
Remove-Item Env:QWFV_RUN_BROWSER_TESTS
```

The smoke test exercises the real extension and verifies that the city and
street are selected from suggestions and the house number is appended.

Static check (optional; install it once with
`.venv\Scripts\python.exe -m pip install pyflakes`):

```powershell
$files = @(Get-ChildItem *.py | ForEach-Object FullName) + @(Get-ChildItem tests\*.py | ForEach-Object FullName)
.venv\Scripts\python.exe -m pyflakes $files
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ExtensionNotLoadedError` | Check that `manifest.json` is directly in the extension folder, start headed (no headless), use Playwright's Chromium (no `--channel chrome/msedge`), and close any Chromium instance holding the profile |
| `page.screencast is unavailable` | Upgrade Playwright: `.venv\Scripts\python.exe -m pip install -U "playwright>=1.59"` |
| Browser fails to start / profile lock | Close leftover Chromium windows or rerun with `--clean-profile` |
| Database connection fails | Run `docker compose ps`; confirm `DB_PORT` is `55433` and matches the published port. The tool creates the DB/schema itself if the role has `CREATEDB` |
| Missing DeepSeek key | Set `DEEPSEEK_API_KEY` in `.env`, or import companies whose address is already complete (`companies.csv` includes complete addresses) |
| Checkout form not found | Some shops show a guest step or overlays first; run with `--log-level DEBUG`, open the shop manually to inspect it, and extend the selectors in `cart_checkout.py` |
| Suggestion list not detected | Inspect the extension's DOM in DevTools and set `QWFV_SUGGESTION_SELECTORS` / `--suggestion-selectors` |
| City is not autofilled | Expected for postcodes shared by several villages; the letter-by-letter suggestion path handles it |
| Upload fails | Verify `curl.exe http://127.0.0.1:8001/health` and that `QWFV_SERVER_URL` points to the running web service |
| Port already in use | Change `DB_PORT` / `QWFV_UPLOAD_PORT` in `.env` (and restart Compose/the web service) |

## Security notes

- `.env` contains the database password and the DeepSeek key. It is git-ignored;
  never commit it, paste it into logs, or include it in screenshots.
- `.env.example` contains placeholders only.
- The Compose database port is bound to `127.0.0.1`; the web service binds to
  `127.0.0.1` by default.
- Task 5 only reads company data and writes address/status fields plus the
  uploaded video record; it never places an order.

## Notes and limitations

- The supplied QWFV extension is Manifest V3 with content scripts but no
  service worker. The launcher first looks for `chrome-extension://<id>/`
  workers and, when none appears, verifies the injected QWFV content script on
  a local probe page and logs:
  `QWFV extension has no Manifest-V3 service worker; verified its content script instead: chrome-extension://<id>`
- Chromium must be headed; extensions do not load in classically headless
  contexts.
- Only one capture mechanism can be active at a time, so the tool uses the
  per-page screencast and not `record_video_dir`.
- Reusing `.chrome-profile` preserves cookies and the extension between runs.
  The first run on a new shop may still face cookie banners or Cloudflare
  challenges; the tool dismisses common overlays and aborts cleanly on
  Cloudflare interstitials.
