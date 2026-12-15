# Task 5 — QWFV Address-Entry Video Capture

Standalone Python + Playwright tool that records the postal-address entry on
Magento checkout forms for companies without a video. Task 5 supports Magento
shops only: a shop detected as another platform (Shopware, Shopify,
WooCommerce) is skipped with its own status `7` (`UNSUPPORTED_PLATFORM`), see
[Non-Magento shops](#non-magento-shops).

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
2. opens the company shop and checks the platform (a non-Magento shop is
   skipped here, before anything is added to the cart), then adds a product to
   the cart and reaches the checkout address form,
3. starts a screencast at the moment the address form becomes visible, with a
   visible mouse pointer and click highlighting,
4. uses the company's country (Deutschland by default, or selects the
   configured country when the checkout exposes a control), enters the
   postcode, verifies city autofill, types city/street letter by letter and
   selects only QWFV suggestions with the mouse, then appends the house number,
5. stops the recording and uploads it through the local `POST /upload` endpoint
   only when the QWFV city/street confirmation succeeded; otherwise it records
   status `6` (`QWFV_NOT_CONFIRMED`) and keeps the video local for diagnosis.

The order is never placed and unrelated fields are left untouched.

## Requirements

- Windows, macOS or Linux (commands below are PowerShell on Windows).
- Python 3.9+ (verified with 3.12).
- Docker Desktop for the bundled PostgreSQL container (optional if you point
  `DB_*` at another PostgreSQL 12+ server).
- The QWFV extension unpacked so that `manifest.json` is directly inside
  `extensions/qwfv-integration-chrome-extension-1.0.0/`. The tracked zip has
  its files at the archive root, so extract it into that folder (see below).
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
| `companies_batch.csv` | Task 5 batch input used for the 10-company run |
| `scripts/patch_qwfv_extension.py` | Applies the QWFV site-config patch to the unpacked extension |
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

### 2. Unpack the QWFV extension

`extensions/` is git-ignored, so a clean checkout must create the unpacked
folder once. The zip contents are already at the archive root; extract them
directly into the extension directory:

```powershell
New-Item -ItemType Directory -Force extensions\qwfv-integration-chrome-extension-1.0.0 | Out-Null
Expand-Archive -LiteralPath qwfv-integration-chrome-extension-1.0.0.zip `
  -DestinationPath extensions\qwfv-integration-chrome-extension-1.0.0 -Force
Test-Path extensions\qwfv-integration-chrome-extension-1.0.0\manifest.json
```

The last command must print `True`.

Apply the QWFV site-config patch to the unpacked extension:

```powershell
python scripts\patch_qwfv_extension.py
```

The script keeps the original bundle as `content.bundle.js.orig` and is safe to
re-run. It adds the field mappings used by the Magento 1/custom checkouts. Use
`--extension-dir PATH` if the extension was unpacked elsewhere.

### 3. Configuration

Create `.env` from the template (this working copy already has a local,
git-ignored `.env`):

```powershell
Copy-Item .env.example .env
```

Set a non-placeholder `DB_PASSWORD` in `.env` before starting Compose; both the
container and `db.py` consume it and neither has a fallback password. Values in
`.env` never override variables that already exist in the process environment.

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST` | `127.0.0.1` | PostgreSQL host |
| `DB_PORT` | `55433` | PostgreSQL host port published by Compose |
| `DB_NAME` | `videos` | Database name (created automatically) |
| `DB_USER` | `video_user` | Database role |
| `DB_PASSWORD` | required | Database password (no default; set it in `.env`) |
| `DEEPSEEK_API_KEY` | — | Used only by the Impressum fallback |
| `DEEPSEEK_MODEL` | `deepseek-chat` | DeepSeek model |
| `MAX_TEXT_CHARS` | `8000` | Maximum extracted Impressum text length |
| `REQUEST_TIMEOUT` | `20` | Impressum HTTP request timeout in seconds |
| `QWFV_LOG_LEVEL` | `INFO` | Default capture log level |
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
`QWFV_AUTOFILL_TIMEOUT`, `QWFV_SUGGESTION_TIMEOUT`,
`QWFV_LETTER_PROBE_TIMEOUT`, `QWFV_TYPE_DELAY_MS`) are documented in
`.env.example`.

### 4. Start the database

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

### 5. Load companies

The sample `companies.csv` contains two companies with complete postal
addresses. `nutrimmun GmbH` is the Magento sample. `Barolo & Champagne GbR`
runs on Shopware and is kept deliberately as a non-Magento example: the tool
skips it with status `7` (`unsupported_platform`) and it is absent from
`results.sample.json`.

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

### 6. Start the web service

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

### 7. Run the capture tool

```powershell
.venv\Scripts\python.exe capture_address_video.py --company "nutrimmun GmbH" --stop-on-first
```

Batch examples:

```powershell
.venv\Scripts\python.exe capture_address_video.py --limit 3
.venv\Scripts\python.exe capture_address_video.py --limit 10 --stop-on-first
.venv\Scripts\python.exe capture_address_video.py --company "nutrimmun GmbH" --clean-profile --log-level DEBUG
.venv\Scripts\python.exe capture_address_video.py --company "nutrimmun GmbH" --clean-profile --replace-video --retry-failed --stop-on-first
```

A headed Chromium window opens and is driven automatically. Do not resize or
interact with the window while a recording is running.

## CLI reference

| Option | Description |
|---|---|
| `--company NAME` | Process exactly one `company_name` |
| `--limit N` | Process at most N companies |
| `--retry-failed` | Also select companies whose current status is not `0` |
| `--replace-video` | With `--company`, re-record and replace that company's existing video |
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
| `--suggestion-selectors LIST` | Extra selectors for the country autocomplete only |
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
WHERE (v.company_name IS NULL OR BTRIM(COALESCE(v.video_url, '')) = '')
  AND COALESCE(c.status, 0) = 0
ORDER BY c.id;
```

A company is skipped when a `videos` row already has a non-empty `video_url`.
By default, companies whose status is not `0` are also skipped; pass
`--retry-failed` to include them. Re-running an unchanged successful batch is
therefore idempotent.

`--replace-video` is the explicit exception: it requires `--company`, bypasses
the no-video filter for that one company, and lets `POST /upload` upsert the
existing `videos` row. Add `--retry-failed` when the previous status is not `0`.

Address handling:

- If all four address fields are non-empty, the DB values are used as-is.
- If any field is missing, the built-in Impressum extraction runs and only the
  missing columns are filled. Existing non-empty values are never overwritten.
- The `postal_address` and `raw_json` columns are updated when extraction
  succeeds.
- If the address is still incomplete, status `3` (`ADDRESS_INCOMPLETE`) is
  stored and the company is skipped.
- A company without a website gets status `5` (`NO_WEBSITE`) and is skipped.
- After a compliant recording and successful upload, status `0` (`OK`) is
  stored and `updated_at = NOW()`.
- If QWFV does not confirm the city/street selection, status `6`
  (`QWFV_NOT_CONFIRMED`) is stored, the video stays in `videos/`, and no
  upload happens.
- If the shop is detected as a non-Magento platform, status `7`
  (`UNSUPPORTED_PLATFORM`) is stored and the company is skipped.
- Any other processing failure sets status `4` (`ERROR`).

Status enum: `0 OK`, `1 NO_IMPRESSUM_LINK_FOUND`, `2 PARSING_FAILED`,
`3 ADDRESS_INCOMPLETE`, `4 ERROR`, `5 NO_WEBSITE`,
`6 QWFV_NOT_CONFIRMED`, `7 UNSUPPORTED_PLATFORM`.

### Non-Magento shops

The QWFV extension is built for the Magento checkout, so only Magento shops are
recorded. Right after the shop's home page opens, the tool detects the platform
(Magento, Shopware, Shopify, WooCommerce) from page markers:

- A shop positively detected as **Shopware, Shopify or WooCommerce** is skipped
  immediately: no product is added to the cart, no checkout is opened and no
  recording starts. The result has `"status": "unsupported_platform"`, `"stage":
  "checkout"`, the detected `platform` and its `platform_markers`, and status
  `7` is written to the database. Nothing is uploaded.
- A shop detected as **Magento** runs the full scenario.
- A shop whose platform is **`unknown`** (too few markers on the home page) is
  not skipped, so a real Magento shop with a sparse home page is not lost. If it
  turns out not to be Magento, it ends safely at a later step: `checkout_failed`,
  `address_entry_failed` (QWFV did not attach to the form) or
  `qwfv_not_confirmed`. None of these uploads a video.

Companies with status `7` are not selected by default. `--retry-failed` selects
them again; they are re-checked and skipped again unless the shop has moved to
Magento. A skipped company does not stop `--stop-on-first`, which stops only
after a successful recording.

### Recorded scenario

1. Use the country from the company record (Deutschland by default). If a
   country control exists, select and confirm it; if it does not exist,
   continue with that country assumed and record
   `"country_source": "assumed"`.
2. Click the postcode field and type the postcode.
3. Poll the city field for autofill. Accept it only when the value matches the
   target city. Otherwise type the city letter by letter with a 500-700 ms
   pause after each letter, probing briefly after intermediate letters and
   waiting the full timeout after the last letter, then click the matching
   QWFV option.
4. Click the street field and type the street letter by letter the same way,
   selecting the matching QWFV option with a mouse click. There is no direct
   `fill()` fallback: if no QWFV option is clicked, the company is not
   compliant.
5. Append `" " + house_no` to the selected street, or fill a separate
   house-number field when the checkout provides one. Separate fields are
   detected by their `Hausnummer`/`Haus-Nr`/`house number` label, which covers
   Magento's relabelled `street[1]` input (e.g. nutrimmun's checkout).

Before typing, each target field is cleared in place (focus, select all,
Backspace) so values restored by the shop or browser are not mistaken for
QWFV selections.

A recording is uploaded only when `(city_autofilled or city_suggested)` and
`street_suggested` are true. The result then contains `"compliant": true` and
`"compliance_errors": []`. Otherwise the result contains
`"compliant": false`, the failure details, `"status": "qwfv_not_confirmed"`,
and status `6` is written to the database.

City/street suggestions are restricted to the QWFV classes
`.q-autocomplete-suggestions .q-autocomplete-suggestion`; candidates are also
ranked by proximity to the active input so another field's menu cannot win.
The generic role/class selectors are used only for the country autocomplete.
`QWFV_SUGGESTION_SELECTORS` / `--suggestion-selectors` therefore affect the
country control, not the strict city/street path.

### Recording

The tool uses the per-page Screencast API (Playwright >= 1.59):

```python
page.screencast.show_actions(
    cursor="pointer",
    duration=600,
    style={
        "title": "display: none",
        "highlight": "outline: 3px solid #ffb300; outline-offset: 2px; ...",
        "point": "width: 24px; height: 24px; border-radius: 50%; ...",
    },
)
page.screencast.start(path=str(video_path), size={"width": 1280, "height": 720})
# ... address scenario ...
page.screencast.stop()
```

Playwright renders the element box only when `style.highlight` is non-empty.
Address interactions therefore use `locator.click()` / `ElementHandle.click()`
(not raw `page.mouse.click()`) so the click target has a box, and fields are
centered with `scrollIntoView({block: "center"})` before clicking so sticky
headers cannot cover them. The action-title overlay stays hidden so technical
labels such as `Select option locator("select[name="country_id"]").first` do
not appear in recordings. Field clearing uses the focused locator plus
`page.keyboard.press(...)`, not `locator.press(...)`: the screencast annotates
every input action, and locator-targeted key presses would add two extra
highlight boxes before the actual typing.

Recording begins only after the checkout address form is visible and the QWFV
content script has attached to its postcode, city and street fields. If the
attachment is missing, the checkout page is reloaded while the form is still
empty (up to two attempts) before recording starts. Do not combine the tool
with context-level `record_video_dir`; both use the same underlying capture.
The screencast writes
`videos/<sanitized company name>__<company_id>.webm` so names cannot collide.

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
  "summary": {"total": 1, "success": 1, "address_incomplete": 0, "no_website": 0, "qwfv_not_confirmed": 0, "unsupported_platform": 0, "failed": 0},
  "results": [
    {
      "company_id": 1,
      "company_name": "nutrimmun GmbH",
      "status": "success",
      "video_path": "videos/nutrimmun GmbH__1.webm",
      "video_url": "http://127.0.0.1:8001/media/…",
      "address_source": "db",
      "postcode": "48155",
      "city": "Münster",
      "street": "Am Mittelhafen",
      "house_no": "56",
      "country": "Deutschland",
      "country_confirmed": true,
      "country_source": "control",
      "city_autofilled": true,
      "city_suggested": false,
      "street_suggested": true,
      "city_fallback_fill": false,
      "street_fallback_fill": false,
      "compliant": true,
      "compliance_errors": [],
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

`profile_dir`, `env_file` and `video_path` are stored relative to the project
when possible. See `results.sample.json` for a complete sample containing only
the `nutrimmun GmbH` run.

Per-company `status` values: `success`, `address_incomplete`, `no_website`,
`qwfv_not_confirmed`, `unsupported_platform`, `checkout_failed`,
`address_entry_failed`, `recording_failed`, `error`. `stage` indicates where a failed company stopped:
`checkout`, `qwfv_ready`, `recording`, `address_entry`, `stop_recording`,
`upload`.

The upload uses the local web service:

```http
POST /upload
Content-Type: multipart/form-data
fields: file, company_name
```

The service returns `{"company_name": …, "video_url": …, "file_path": …}` and
upserts the `videos` table, which makes the company ineligible for the next run.

## Tests

Unit tests (no browser, no database):

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite covers text/street normalization, suggestion scoring, address merge
rules, config loading, URL host matching, extension path validation, CSV import
parsing, bounded text matching, address-field clearing (one click, keyboard
presses for clearing), database selection/retry behavior, status labels, result
summarization and upload-file cleanup safety.

Live extension smoke test (opens a headed Chromium, uses a temporary profile
and a local form; takes about 20-40 seconds):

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
| `UNSUPPORTED_PLATFORM` | The shop is not Magento (see [Non-Magento shops](#non-magento-shops)). This is expected and not an error; no video is recorded. Check `platform` and `platform_markers` in `results.json` if you think the shop is Magento |
| `QWFV_NOT_CONFIRMED` | The city/street value was not confirmed by a QWFV suggestion. Verify the extension is loaded, inspect `.q-autocomplete-suggestions`, and retry with `--retry-failed` |
| City is not autofilled | Expected for postcodes shared by several villages; the letter-by-letter QWFV suggestion path handles it. If it cannot, status `6` is recorded and no video is uploaded |
| Upload fails | Verify `curl.exe http://127.0.0.1:8001/health` and that `QWFV_SERVER_URL` points to the running web service |
| Port already in use | Change `DB_PORT` / `QWFV_UPLOAD_PORT` in `.env` (and restart Compose/the web service) |

## Security notes

- `.env` contains the database password and the DeepSeek key. It is git-ignored;
  never commit it, paste it into logs, or include it in screenshots.
- `.env.example` contains placeholders only. Both `db.py` and Compose require
  `DB_PASSWORD` to be set; there is no built-in fallback password.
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
  It can also restore the previous checkout address, so the recording starts
  with old values that the scenario clears before typing; use `--clean-profile`
  when the video must start with empty fields. The first run on a new shop may
  still face cookie banners or Cloudflare challenges; the tool dismisses common
  overlays and aborts cleanly on Cloudflare interstitials.
