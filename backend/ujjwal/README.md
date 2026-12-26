# SilentLeak API

Run these PowerShell commands inside `backend/ujjwal` on the backend branch. Use Python 3.13.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m uvicorn backend.ujjwal.main:app --app-dir ../.. --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs to start a guest session and authorize with the returned bearer token. Both demo and uploaded CSVs use `POST /api/scan` with a `text/csv` file and optional JSON array in `promo_dates`. The multipart request limit is 10 MiB.

The API uses `backend.shreeyash.engine` on the backend branch and falls back to `backend.engine` in the original layout. Scans return 503 until the package exports `validate_and_load`, `run_scan` and `build_replay_frames`. Override the module path with `SILENTLEAK_ENGINE` if needed. Test fixtures are isolated from the running app.

## Local settings

- The ignored `.local` directory holds the SQLite database and secret key. Keep them together. Account lookup uses a keyed email digest, and session tokens expire after eight hours.
- Each guest or registered account has its own latest scan. Failed uploads preserve the previous results. Successful scans replace the feed, including when there are no alerts. The app stores alert summaries and derived replay frames. Feedback and confirmed dates survive new scans.
- The privacy endpoint checks the SQLite schema and validates stored payloads. A failed check returns 503. The API rejects unknown CSV columns, invalid counts and obvious contact details in labels. Only send grouped inputs. Free-text checks cannot identify every personal name or identifier.
- Ranking starts with daily rupee loss. `SILENTLEAK_MIN_LABELS` defaults to five distinct incidents per verdict per owner before logistic regression reranks alerts. This is a demo setting.
- Set `GROQ_API_KEY` in the server environment to enable Groq. The default model is `openai/gpt-oss-20b`. Override it with `GROQ_MODEL`. Without a key, or if the provider fails or returns unusable text, Python drafts tickets locally. Lookup and provider work share a 2.3 second budget. Python formats all figures and Groq receives only the slice, severity and release hint.
- `SILENTLEAK_ORIGINS` accepts comma-separated frontend origins. Defaults allow localhost and 127.0.0.1 on port 5173.

## Tests

Run `.\.venv\Scripts\python.exe -B -m pytest -q --basetemp=test-publish-tmp` from this folder. The API tests use a temporary database and simulated provider responses. The separate test in `tests/test_demo.py` runs the real engine when its exports become available.

Use [demo_payments.csv](tests/fixtures/demo_payments.csv) with the same multipart scan route as any other upload. It has 28 comparison days plus December 9–11, 2026. At 142 attempts per day and ₹640 per attempt, the drop from 129 to 67 successful payments implies about ₹39,680 lost per day. The replay projects savings after day three. A confirmed incident excludes its dates from future baseline comparisons. Correcting the verdict removes only that incident's exclusions.

To exercise the API manually, authorize in the docs, upload the file, and use the returned alert ID for replay, ticket drafting and feedback. Check the updated feed and privacy status. The engine owns eligibility, severity, attribution and loss ranges.

## Live Groq verification

From the repository root, run `.\backend\ujjwal\.venv\Scripts\python.exe -B -m backend.ujjwal.tests.verify_groq`. The check uses the configured API key or asks for it through a hidden terminal prompt. It checks model access and requests one live draft for a synthetic alert in a temporary database. A pass requires `source=groq`, the expected figures and a response within three seconds. A prompted key applies only to this check.
