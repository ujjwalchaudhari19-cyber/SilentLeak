<p align="center">
  <img src="frontend/public/silentleak-logo.jpg" alt="SilentLeak logo" width="220" />
</p>

# SilentLeak

**Catch hidden payment revenue leaks early — without storing raw customer data.**

Built for **Goa Buildathon 2026–27**.

SilentLeak monitors aggregate payment performance (`date`, `payment_method`, `device`, `state`, `app_version`, `attempts`, `successes`, `attempted_amount_inr`), detects statistically significant revenue leaks within a 3-day confirmation window, pinpoints the root-cause slice, estimates daily and projected loss, drafts grounded bug tickets, and verifies post-fix recovery — all with **zero raw transaction data retained**.

---

## The Problem

Topline revenue can look completely healthy while one specific payment segment silently fails. In our flagship scenario, storewide sales stay within the normal `₹10L ± ₹50k` daily swing, while **UPI × iPhone × Maharashtra** drops from `91%` to `47%` success after an app update (`App v4.2`), losing **~₹40,000/day** undetected.

---

## Architecture

```mermaid
flowchart LR
  subgraph Sources["Data Sources (Aggregate Only)"]
    CSV["CSV Upload / Demo Dataset"]
    PG["Customer PostgreSQL<br/>(Read-Only TLS Query)"]
  end

  subgraph Backend["FastAPI Backend (backend/ujjwal)"]
    API["REST API + RBAC<br/>(Firebase Auth / Guest JWT)"]
    Val["Schema & Zero-PII Validator"]
    Scan["Scan Service"]
    Rank["scikit-learn Reranker<br/>(Feedback Learning)"]
    Ticket["Ticket & Ask Service<br/>(Groq + Python Fallback)"]
    Store[("SQLite Metadata Store<br/>users · alerts · feedback · masks")]
    Obs["Observability<br/>(JSON Logs · Optional Sentry)"]
  end

  subgraph Engine["Detection Engine (backend/shreeyash/engine)"]
    Base["Adaptive Baseline<br/>(4-wk Same-Weekday Median + MAD/EWMA)"]
    Detect["3-Day Scanner + 1% BH FDR<br/>(≥30 attempts/day floor)"]
    Adt["Adtributor Pruning<br/>(≥80% loss explanation rule)"]
    Intel["Intelligence Layer<br/>Confidence · Forecast · Seasonality<br/>Grouping · Correlation · Recovery"]
  end

  subgraph Automation["Continuous Monitoring & Delivery"]
    Worker["Scheduled Worker<br/>(hourly / daily / weekly)<br/>Retries · Watermark · DB Health"]
    Notify["Approved Delivery<br/>Slack · Email · GitHub · Jira"]
  end

  subgraph Client["React + Vite Dashboard (frontend)"]
    UI["Overview KPI Strip · 5-Q Incident Brief<br/>Charts · Day 1–21 Replay · Account Popup"]
  end

  CSV --> API
  PG --> API
  PG --> Worker
  Worker --> API

  API --> Val --> Scan
  Scan --> Base --> Detect --> Adt --> Intel
  Intel --> Rank --> Store
  Store --> API
  Store --> Ticket --> Notify
  API --> Obs
  API <--> UI
```

---

## Key Capabilities

### Detection & Intelligence Engine (`backend/shreeyash/engine/`)
- **Adaptive baselines:** 4-week same-weekday median with promo/leak date masking, plus per-slice MAD dispersion and EWMA volatility bands.
- **Statistical rigor:** 3-day confirmation window, 30+ attempts/day volume floor, and 1% Benjamini-Hochberg false-discovery-rate control.
- **Adtributor root-cause pruning:** Suppresses parent groups when a child slice explains `≥ 80%` of loss.
- **Phase 2 intelligence layer (`intelligence.py`):**
  - Deterministic `0–100` **confidence scoring** (`high` / `medium` / `low` with 4-component breakdown).
  - **Seasonality detection** (weekend volume/SR ratios, weekly cycle strength, MAD spike/festival candidates).
  - **Revenue forecasting** (`7d` / `14d` / `30d` projections, uncertainty band, trend).
  - **Intelligent alert grouping** (clusters overlapping windows sharing a tag or release hint).
  - **Root-cause correlation** across sibling `payment_method`, `device`, `state`, and `app_version`.
  - **Automatic recovery detection** across 3 consecutive post-fix days.

### Continuous Monitoring & Delivery (`backend/ujjwal/`)
- **Opt-in worker (`worker.py`):** `--schedule {hourly,daily,weekly}`, `--notify`, and `--check-db-health`.
- **Resilience (`monitoring.py`):** Exponential backoff retries, new-data watermark checks, read-only PostgreSQL health probe, configurable thresholds (`SL_MIN_DAILY_LOSS_INR`, `SL_MIN_CONFIDENCE_SCORE`, `SL_MIN_SEVERITY`, `SL_NOTIFY_ON_RECOVERY`), and redacted execution logs.
- **Human-approved delivery (`delivery.py`):** HMAC-revision-verified alerts and bug tickets for **GitHub**, **Jira**, **Slack**, and **Email**.
- **Team & workspace primitives (`team.py`):** RBAC permission matrix (`owner`, `analyst`, `viewer`), multi-store registry, hashed expiring team invites, incident assignments, metadata audit log, and weekly executive reports.
- **Restart-safe persistence (`state_store.py`):** Atomic JSON state persistence alongside the strict 4-table SQLite privacy store.
- **Grounded AI:** Python calculates every figure; **Groq** (`openai/gpt-oss-20b`) only formats ticket prose / optional Ask phrasing, with deterministic local fallback within 3 seconds.

### Product Experience (`frontend/`)
- **Overview KPI strip:** Revenue at risk/day (7d projected), recovered/day, active leaks & grouped investigations, average detection confidence, and latest data window.
- **5-question Incident Brief:** Immediately answers *What happened?*, *Where?*, *How much money is at risk?*, *What is the likely cause?*, and *What should the business do next?*.
- **Account picker popup:** Streamlined Google (`prompt: 'select_account'`) and email account modal over the workspace — no full-screen login wall.
- **Interactive visuals:** Topline vs. slice chart, baseline comparison bars, Adtributor tree, and Day 1–21 replay slider.

---

## Verified Benchmark & Quality Metrics

Measured against the current codebase (`83/83` automated backend + engine tests passing):

| Metric | Target | Measured Result |
| :--- | :--- | :--- |
| **Detection window** | ≤ 3 days | **3 days** (`140.8 ms` total demo pipeline, `66.7 ms` avg benchmark scan) |
| **Precision (50 synthetic datasets)** | ≥ 90% | **100.0%** (`19` TP, `0` FP, `25/25` Slow-Sunday decoys ignored) |
| **Recall (50 synthetic datasets)** | ≥ 85% | **100.0%** (`19/19` eligible leaks detected, `0.0` unrelated alerts/dataset) |
| **Edge-case suite** | Pass | **4/4 passed** (festival surge, multi-slice leaks, gradual drift, 29-attempt floor) |
| **Dashboard load (`loadEventEnd`)** | < 2 s | **`393 ms`** (`domInteractive: 64 ms`, `FCP: 628 ms`) |
| **Dropdown interaction** | < 100 ms | **`6.3 ms`** next animation frame |
| **Raw transaction retention** | Zero | **0 rows** (enforced by `db.audit_metadata()` and `/api/privacy/status`) |
| **Cross-account data leakage** | Zero | **0** (verified via workspace/Firebase isolation tests) |

> **Note:** Precision/recall results are measured on synthetic benchmarks. Validate on anonymized real merchant aggregates before making production SLA guarantees.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Detection engine** | Python 3.13, Pandas, NumPy, SciPy |
| **API & auth** | FastAPI, Firebase Authentication, JWT, Argon2 |
| **Storage** | SQLite (strict 4-table metadata store), PostgreSQL (read-only TLS source) |
| **ML & AI** | scikit-learn (`LogisticRegression`), Groq API with deterministic fallback |
| **Frontend** | React 18, Vite 6, Lucide icons, Geist & Source Serif 4 fonts |
| **Ops & CI/CD** | Docker, Docker Compose (monitoring profile), GitHub Actions, structured JSON logging, optional Sentry |

---

## Project Structure

```text
SilentLeak/
├── .github/workflows/ci.yml        # Backend tests + 50-dataset benchmark + frontend build
├── compose.yaml                    # Production app + opt-in monitoring worker profile
├── Dockerfile                      # Multi-stage hardened container (UID 10001, read-only FS)
├── backend/
│   ├── shreeyash/engine/           # Detection engine (baseline, scanner, adtributor, intelligence, benchmark)
│   └── ujjwal/                     # FastAPI API, auth, db, monitoring, worker, team, observability, tests
└── frontend/
    ├── public/                     # Brand logo, icon mark, static images
    └── src/                        # React dashboard, KPI strip, 5-Q brief, charts, replay, account popup
```

---

## Local Setup & Testing

### Backend
```bash
pip install -r backend/ujjwal/requirements.txt -r backend/ujjwal/requirements-dev.txt
uvicorn backend.ujjwal.main:app --host 127.0.0.1 --port 8000
```

Run tests and the benchmark:
```bash
pytest backend/shreeyash/engine/test_engine.py backend/ujjwal/tests -q
python -c "from backend.shreeyash.engine.benchmark import run_benchmark, run_edge_case_benchmark; print(run_benchmark(50)); print(run_edge_case_benchmark())"
```

### Frontend
```bash
cd frontend
npm ci
npm run dev
```

Build for production:
```bash
cd frontend
npm run build
```

### Production (Docker Compose)
```bash
# API + built frontend on one origin
docker compose --env-file frontend/.env.local up --build -d
curl -f http://127.0.0.1:8000/healthz

# Optional: start the continuous monitoring worker alongside the API
docker compose --env-file frontend/.env.local --profile monitoring up -d
```

### Render Deployment (Docker + Firebase Auth)
1. Create a **Docker** Web Service on Render pointing to `main` with Health Check Path `/healthz`.
2. Add Environment Variables (use the bare hostname for `VITE_FIREBASE_AUTH_DOMAIN`, without `https://`):
   - `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID`, `VITE_FIREBASE_MESSAGING_SENDER_ID`
   - `GROQ_API_KEY` (optional; falls back to local Python ticket formatting if unset)
3. Add a Render Secret File named `firebase.json` (mounted at `/etc/secrets/firebase.json`) with your Firebase Admin service-account JSON matching `VITE_FIREBASE_PROJECT_ID`.
4. Add your `*.onrender.com` domain under **Firebase Console → Authentication → Settings → Authorized domains**.
5. *(Optional on paid plans)* Mount a persistent disk at `/data` so SQLite (`silentleak.db`) and `secret.key` persist across redeploys.

---

## Privacy Principles

- **Zero raw rows retained:** Only aggregate counts (`attempts`, `successes`, `attempted_amount_inr`) ever enter the engine, and working DataFrames are deleted when scans exit.
- **Strict metadata allowlist:** SQLite holds only `users`, `alerts`, `feedback_weights`, and `leak_date_masks`, continuously checked by `/api/privacy/status`.
- **No secrets in logs:** Structured JSON logging and the monitoring worker automatically redact credentials, hostnames, tokens, and emails.

---

## Team

| Member | Area |
| :--- | :--- |
| **Shreeyash Kulkarni** | Detection engine, intelligence layer, and benchmark |
| **Ujjwal Chaudhari** | FastAPI backend, auth, monitoring, team primitives, observability, and CI |
| **Ankit Chaudhari** | App shell, upload flow, alerts, feedback, and ticket UI |
| **Bhavesh Baviskar** | Proof charts, Adtributor tree, and Day 1–21 replay slider |

## Contributing

- Work on a feature branch and open a pull request into `main`.
- Never commit API keys, `.env` files, or Firebase service account credentials.
- Coordinate API or schema updates across backend and frontend owners before merging.
