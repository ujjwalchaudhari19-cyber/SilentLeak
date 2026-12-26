# SilentLeak API

Run these PowerShell commands inside `backend/ujjwal` on the backend branch. Use Python 3.13.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m uvicorn backend.ujjwal.main:app --app-dir ../.. --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs to start a guest session and authorize with the returned bearer token. Both demo and uploaded CSVs use `POST /api/scan` with a `text/csv` file and optional JSON array in `promo_dates`. The multipart request limit is 10 MiB.

The API uses [Shreeyash’s engine](../shreeyash/engine/__init__.py) on the backend branch. It calls `validate_and_load`, `run_scan` and `build_replay_frames`. The validation count represents unique aggregate buckets. Replay uses the same historical exclusions as detection, while the three incident days stay visible. Only the derived alerts and replay frames survive the scan.

The original layout can use `backend.engine`. Set `SILENTLEAK_ENGINE` to override the module path. Missing engine functions return 503.

## Local settings

- Keep the SQLite database and secret key together in the ignored `.local` directory. Place the Firebase Admin key in `.local/firebase-service-account.json` or set `SILENTLEAK_FIREBASE_CREDENTIALS`. Firebase UIDs map to stable local owner IDs. Local password login is for development. Guest JWTs expire after eight hours.
- Each guest or registered account has its own latest scan. Failed uploads preserve the previous results. Successful scans replace the feed, including when there are no alerts. The app stores alert summaries and derived replay frames. Feedback and confirmed dates survive new scans.
- The privacy endpoint checks the SQLite schema and validates stored payloads. A failed check returns 503. The API rejects unknown CSV columns, invalid counts and obvious contact details in labels. Only send grouped inputs. Free-text checks cannot identify every personal name or identifier.
- Ranking starts with daily rupee loss. `SILENTLEAK_MIN_LABELS` defaults to five distinct incidents per verdict per owner before logistic regression reranks alerts. This is a demo setting.
- Set `GROQ_API_KEY` in the server environment to enable Groq. The default model is `openai/gpt-oss-20b`. Override it with `GROQ_MODEL`. Without a key, or if the provider fails or returns unusable text, Python drafts tickets locally. Lookup and provider work share a 2.3 second budget. Python formats all figures and Groq receives only the slice, severity and release hint.
- `SILENTLEAK_ORIGINS` accepts comma-separated frontend origins. Defaults allow localhost and 127.0.0.1 on port 5173.

## Tests

Run `.\.venv\Scripts\python.exe -B -m pytest -q --basetemp=test-publish-tmp` from this folder. The API tests use a temporary database and simulated provider responses. The integration tests in `tests/test_demo.py` require the shared engine and exercise both demo CSVs, duplicate rows, historical exclusions and feedback.

Use [demo_payments.csv](tests/fixtures/demo_payments.csv) with the same multipart scan route as any other upload. It has 28 comparison days plus December 9–11, 2026. At 142 attempts per day and ₹640 per attempt, the drop from 129 to 67 successful payments implies about ₹39,680 lost per day. The replay projects savings after day three. A confirmed incident excludes its dates from future baseline comparisons. Correcting the verdict removes only that incident's exclusions.

To exercise the full integration, authorize in the docs and upload the [engine demo CSV](../shreeyash/engine/demo_data.csv). Expect one P1 alert for UPI × iPhone × Maharashtra, ID `alt_upi_iphone_maharashtra`, with App v4.2 as a release hint. The daily estimate of ₹39,680 gives ₹7,14,240 in projected savings over 18 days if fixed on day three. Use the alert ID for replay, ticket drafting and feedback. Check the updated feed and privacy status.

## Live Groq verification

From the repository root, run `.\backend\ujjwal\.venv\Scripts\python.exe -B -m backend.ujjwal.tests.verify_groq`. The check uses the configured API key or asks for it through a hidden terminal prompt. It checks model access and requests one live draft for a synthetic alert in a temporary database. A pass requires `source=groq`, the expected figures and a response within three seconds. A prompted key applies only to this check.

## Incident extension v1.1

The running backend entry point is backend.ujjwal.main:app. The active engine is backend.shreeyash.engine. Empty scaffold modules at the root are not service entry points. Use the backend branch for both services. Keep the frontend branch in a separate worktree.

SQLite upgrades the original alerts primary key at startup in one transaction. Back up the local database and paired secret before upgrading an existing installation. Older binaries cannot read the upgraded database. Current and historical alerts contain derived metadata only. History is keyed by owner, segment ID and window start, not scan ID. Re-scanning the same window refreshes it. Separate windows can overlap. The current feed excludes archived rows.

### Optional operator worker

From repository root run python -m backend.ujjwal.worker --demo --port 8011 for a single guest scan of the synthetic fixture. For a real source, provision a dedicated read-only PostgreSQL user and set SILENTLEAK_STORE_DSN, SILENTLEAK_SCAN_EMAIL and SILENTLEAK_SCAN_PASSWORD in the worker environment. The account must already exist on the local API. The worker uses the engine's payment_attempts query and requires 63 calendar days ending yesterday, using local calendar dates. Check database timezone alignment before using it. Run python -m backend.ujjwal.worker --port 8011 --hours 24 for an immediate run followed by daily scans while running. The default API port is 8000. No task is installed or enabled by default. This replaces the account's latest feed. Use a dedicated account per store. Connection failures retry twice. A validation failure leaves the previous results intact.

### Read-only PostgreSQL scans

The upload panel offers CSV or PostgreSQL. Before using PostgreSQL, add the exact DNS hostname to SILENTLEAK_DATABASE_HOSTS in the backend environment, separated by commas, then restart the API. Allow only trusted store database hosts. The connector enforces PostgreSQL TLS, an eight-second connection timeout and the fixed aggregate query in backend/shreeyash/engine/ingestion.py. That query reads payment_attempts grouped by day, payment method, device, state and app version. It never accepts SQL text from the browser.

Create a dedicated role with CONNECT and SELECT on payment_attempts only. Choose a date range ending yesterday and supply all calendar dates. The engine applies its volume and baseline rules after validation. Use HTTPS outside localhost because connection credentials are submitted to the API. The password exists only in request memory and is not included in logs, scan metadata or responses. The browser clears the password field after a successful scan. A hostname absent from the exact allowlist is rejected before connecting.

### Workspace sharing and incident answers

Create the store owner's account first. Obtain its random user ID from an authenticated GET /api/workspaces response. Add a server-side SILENTLEAK_TEAMS JSON mapping from that user ID to the invited user's ID and a display name. Assign viewer or analyst. Viewers can read only. Analysts can also record feedback, update incident status and draft tickets. Owners send delivery messages. Never map access by email or put the JSON configuration in frontend code.

GET /api/workspaces lists the caller's personal workspace and granted stores. Select a store in the dashboard. Ask SilentLeak matches a question to a fixed category and computes the answer from that owner's incident record. It sends no free text to an AI provider.

### Delivery setup

The reviewed delivery panel appears on a current incident. The preview shows the destination and exact summary. The sending endpoint requires owner credentials, an unchanged signed preview revision and approved=true. Configure one named account owner using SL_DELIVERY_OWNER. GitHub uses SL_GITHUB_REPO and SL_GITHUB_TOKEN. Jira uses SL_JIRA_SITE, SL_JIRA_PROJECT, SL_JIRA_EMAIL and SL_JIRA_TOKEN. Slack uses SL_SLACK_CHANNEL and SL_SLACK_WEBHOOK. Email uses SL_SMTP_HOST, SL_SMTP_USER, SL_SMTP_PASSWORD and SL_EMAIL_TO. Preview without configuration is read-only. Sending occurs only when an owner explicitly selects a destination and approves the displayed summary. Provider calls are tested with mocks only.

Use a local protected .env file for development, exclude it from Git, and use a managed secret store in deployment. Limit tokens to the target repository, project, webhook or mailbox.
