# SilentLeak — Shared Contract

**Event:** Goa Buildathon 2026–27  
**Status:** Single Source of Truth for schemas, APIs, detection rules, and component contracts.  
**Change Policy:** Changes to any section of this contract require agreement from everyone affected.

---

## 1. Repository Ownership

| Owner | Owned Paths | Scope |
| :--- | :--- | :--- |
| **Shreeyash Kulkarni** | `backend/engine/` | Ingestion, validation, baseline, scanner, Adtributor, loss estimator, replay builder, benchmark |
| **Ujjwal Chaudhari** | Rest of `backend/` (including `requirements.txt`) | FastAPI app, auth, SQLite metadata store, `scikit-learn` reranker, Groq + fallback ticket generator, routes |
| **Ankit Chaudhari** | `frontend/src/App.jsx`, `frontend/src/api/client.js` (including `VITE_USE_MOCK`), `frontend/src/components/` (non-chart/replay), `frontend/package.json` | App shell, auth/upload flow, alerts feed, feedback bar, ticket preview, API client |
| **Bhavesh Baviskar** | `frontend/src/components/charts/`, `frontend/src/components/replay/`, `frontend/src/mocks/` | Proof charts, Adtributor tree visual, Day 1–21 replay slider, mock JSON fixtures |

---

## 2. Data Schema & Privacy Rules

### 2.1 Allowed CSV / SQL Columns
Every input dataset (uploaded CSV or read-only PostgreSQL `SELECT ... GROUP BY` output) MUST contain **only** these 8 aggregate columns:

| Column | Type | Description |
| :--- | :--- | :--- |
| `date` | `string` (`YYYY-MM-DD`) | Calendar date of the aggregate bucket |
| `payment_method` | `string` | Payment instrument (e.g., `"UPI"`, `"Card"`, `"NetBanking"`) |
| `device` | `string` | Device / OS category (e.g., `"iPhone"`, `"Android"`, `"Desktop"`) |
| `state` | `string` | **Full state name** (e.g., `"Maharashtra"`, `"Karnataka"`). Abbreviations like `"MH"` are display-only in the UI and never stored in data. |
| `app_version` | `string` | App version string (e.g., `"4.1"`, `"4.2"`) |
| `attempts` | `integer` | Total payment attempts in the bucket (`>= 0`) |
| `successes` | `integer` | Successful payment attempts in the bucket (`0 <= successes <= attempts`) |
| `attempted_amount_inr` | `number` | Total attempted order value in INR (`>= 0`) |

### 2.2 Zero-PII & Memory Cleanup
- **No PII or raw order IDs:** Columns such as `customer_name`, `customer_email`, `email`, `phone`, `order_id`, or any raw transaction/customer identifier are forbidden. `validate_and_load(file_bytes)` must detect and reject/strip PII columns with an explicit validation status flag.
- **Zero raw rows retained:** `backend/engine/` runs purely in memory and clears working DataFrames (`del` / `gc.collect()`) when a scan exits. SQLite (`backend/db.py`) stores **only** metadata (`users`, `alerts`, `feedback_weights`, `leak_date_masks`).

### 2.3 Demo CSV Specification
- **History:** At least **28 days** of history, ending on **leak day 3 (calendar day 11)** of the incident timeline.
- **Demo scenario:** Storewide ~₹10,00,000/day (`±₹50,000` normal swing); silent leak in `UPI × iPhone × Maharashtra` at ~₹40,000/day (`142` attempts/day, `₹640` AOV, success rate dropping from `91%` to `47%` starting on `App v4.2`).
- **Load Demo Dataset flow:** Clicking **"Load Demo Dataset"** in the UI sends the bundled demo CSV file to `POST /api/scan` (when `VITE_USE_MOCK=false`), exercising the exact same scan pipeline as a user-uploaded CSV.

---

## 3. Detection, Baseline & Attribution Rules

All detection rules apply **identically** in both the live demo and the 50-dataset benchmark:

1. **Confirmation Window:** **3 consecutive days** of degradation.
2. **Volume Floor:** **30+ attempts per group on every test day and every comparison day** used in the baseline.
3. **Statistical Cutoff:** **1% Benjamini-Hochberg (BH)** false-discovery-rate cutoff.
4. **Adtributor Attribution Rule:** Suppress parent groups whenever a child group explains **at least 80% (`>= 80%`)** of the parent's loss.
5. **Baseline Estimation:**
   - **4-week same-weekday median:** Median of the 4 previous same-weekday observations (`Wk -4`, `Wk -3`, `Wk -2`, `Wk -1`), skipping any dates present in `promo_dates` or `skip_dates` (confirmed leak dates).
   - **Mask scope:** `promo_dates` and `skip_dates` masks apply **only to historical comparison dates**, never to the 3-day window currently being tested.
   - **LightGBM:** Stays in the engine **only if it beats the 4-week same-weekday median on the benchmark**.
6. **Deriving `releases` from `app_version`:**
   - `releases` is derived from the `app_version` column by taking the **first calendar date (`min(date)`)** on which each `app_version` appears in `df` (excluding the initial baseline version present from the start of the dataset).
   - Format passed to `run_scan`: `list[dict]`, e.g., `[{"app_version": "4.2", "release_date": "2026-12-09"}]`.
   - When a leak's first date (`leak_dates[0]`) matches or immediately follows a version's `release_date`, `trigger` and `release_hint` are populated (e.g., `"App v4.2"`).

---

## 4. Python Engine Contract (`backend/engine/__init__.py`)

Exported functions (owned by **Shreeyash**, consumed by **Ujjwal**):

| Function | Signature | Returns |
| :--- | :--- | :--- |
| `validate_and_load` | `validate_and_load(file_bytes: bytes)` | `(df: pd.DataFrame, validation_report: dict)` — `validation_report` includes `{valid: bool, row_count: int, pii_detected: bool, stripped_columns: list[str], errors: list[str]}` |
| `run_scan` | `run_scan(df: pd.DataFrame, skip_dates: list[str], promo_dates: list[str], releases: list[dict])` | `list[dict]` — List of alert objects conforming to Section 4.1, ranked by `rank` |
| `build_replay_frames` | `build_replay_frames(df: pd.DataFrame, alert_id: str)` | `dict` — Day 1–21 replay payload conforming to `GET /api/replay/{alert_id}` (Section 5.7) |

> **Removed:** `get_replay_timeline()` is removed; use `build_replay_frames(df, alert_id)` exclusively.

### 4.1 Standard Alert Object Schema

```json
{
  "alert_id": "alt_upi_iphone_maharashtra",
  "rank": 1,
  "status": "open",
  "severity": "P1",
  "slice": "UPI × iPhone × Maharashtra",
  "tags": ["UPI", "iPhone", "Maharashtra"],
  "attempts": 142,
  "success_rate_before": 91.0,
  "success_rate_after": 47.0,
  "drop_pts": -44.0,
  "drop_pct": -48.0,
  "daily_loss_inr": 40000,
  "est_loss_min_inr": 100000,
  "est_loss_max_inr": 140000,
  "trigger": "App v4.2",
  "release_hint": "App v4.2",
  "leak_start_day": 9,
  "detected_day": 11,
  "leak_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
  "adtributor_tree": [
    { "group": "All UPI", "drop_pct": -4.0, "status": "suppressed" },
    { "group": "UPI × iPhone", "drop_pct": -18.0, "status": "suppressed" },
    { "group": "UPI × iPhone × Maharashtra", "drop_pct": -48.0, "explains_pct": 88.0, "status": "root_cause" }
  ],
  "baseline_series": {
    "wk_minus_4": 81400,
    "wk_minus_3": 84100,
    "wk_minus_2": 82000,
    "wk_minus_1": 83300,
    "median": 82700,
    "actual": 42700
  },
  "storewide_daily_series": [
    { "date": "2026-12-01", "sales_inr": 1000000, "normal_min_inr": 950000, "normal_max_inr": 1050000 }
  ],
  "slice_daily_series": [
    { "date": "2026-12-01", "success_rate": 91.0, "attempts": 142, "successes": 129 }
  ]
}
```

**Field Notes:**
- `status`: `"open"` | `"confirmed_leak"` | `"false_alarm"`.
- `rank`: 1-indexed integer assigned by the backend. **The frontend never re-sorts alerts.**
- `drop_pts`: Percentage-point change (e.g., `47.0 - 91.0 = -44.0`, labelled as **percentage points**).
- `drop_pct`: Relative percentage change (e.g., `-48.0`, labelled as **relative change**).
- `leak_dates`: ISO-8601 date strings (`YYYY-MM-DD`) of the 3-day leak window.
- `state` / `slice` / `tags`: Always full state names (e.g., `"Maharashtra"`); `"MH"` is UI display-only.

---

## 5. REST API Contract (Backend ↔ Frontend)

> **Removed:** `POST /api/upload` is removed. All CSV scans (including **"Load Demo Dataset"**) use `POST /api/scan`.

### 5.1 Standard Error Format
All `4xx` and `5xx` responses use this exact JSON envelope:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable error description",
    "details": {}
  }
}
```

### 5.2 Endpoint Summary

| Method & Endpoint | Purpose | Auth Required |
| :--- | :--- | :--- |
| `POST /api/auth/register` | Legacy local account registration; web UI uses Firebase email/password | No |
| `POST /api/auth/login` | Legacy local JWT login; web UI uses Firebase email/password | No |
| `POST /api/auth/guest` | Instant Guest JWT session | No |
| `GET /api/privacy/status` | Confirm zero raw order rows in SQLite | Yes (User or Guest) |
| `POST /api/scan` | Upload CSV (or bundled demo CSV) & run engine | Yes (User or Guest) |
| `GET /api/alerts` | Fetch backend-ranked alert cards | Yes (User or Guest) |
| `GET /api/replay/{alert_id}` | Fetch Day 1–21 replay frames & KPIs | Yes (User or Guest) |
| `POST /api/feedback` | Record `real_leak` / `false_alarm` & re-rank | Yes (User or Guest) |
| `POST /api/tickets/draft` | Draft Groq or Python-fallback bug ticket | Yes (User or Guest) |

### 5.3 Auth Endpoints

For configured Firebase accounts, the frontend signs in with Firebase Authentication and sends its Firebase ID token as the bearer token. The API verifies that token with Firebase Admin and maps the Firebase UID to a keyed local owner ID. SQLite stores incident metadata. Guest sessions use the API endpoint below. Production requires Firebase for registered users and returns 403 for local login and registration. Local login and registration are available for development.

**`POST /api/auth/register`**
- Request: `{ "email": "user@example.com", "password": "secret" }`
- Response (`201`): `{ "access_token": "<jwt>", "token_type": "bearer", "mode": "user", "email": "user@example.com" }`

**`POST /api/auth/login`**
- Request: `{ "email": "user@example.com", "password": "secret" }`
- Response (`200`): `{ "access_token": "<jwt>", "token_type": "bearer", "mode": "user", "email": "user@example.com" }`

**`POST /api/auth/guest`**
- Request: `{}` (empty body)
- Response (`200`): `{ "access_token": "<jwt>", "token_type": "bearer", "mode": "guest" }`

### 5.4 `GET /api/privacy/status`
- Response (`200`):
  ```json
  {
    "zero_raw_data_retained": true,
    "raw_order_rows": 0,
    "pii_columns_stored": 0,
    "stored_tables": ["users", "alerts", "feedback_weights", "leak_date_masks"]
  }
  ```

### 5.5 `POST /api/scan`
- Request: `multipart/form-data`
  - `file`: CSV file (`text/csv`)
  - `promo_dates` (optional): JSON-encoded string array of ISO dates, e.g. `'["2026-11-01", "2026-11-02"]'`
- Response (`200`):
  ```json
  {
    "scan_id": "scn_20261211_001",
    "validation": {
      "valid": true,
      "row_count": 1240,
      "pii_detected": false,
      "stripped_columns": []
    },
    "alerts": [ /* Alert objects sorted by rank ascending */ ],
    "zero_raw_data_retained": true
  }
  ```

### 5.6 `GET /api/alerts`
- Response (`200`):
  ```json
  {
    "alerts": [ /* Alert objects sorted by rank ascending */ ],
    "excluded_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
    "zero_raw_data_retained": true
  }
  ```

### 5.7 `GET /api/replay/{alert_id}`
**Replay Rules:**
- **Day 1 = first leak day.**
- **Days 1–3:** Observed confirmation window.
- **Days 4–21:** **Labelled projection** (`is_projected: true`) at `₹40,000/day` (`daily_loss_inr`), assuming a fix upon detection.
- **Formulas:**
  - `cumulative_loss_inr = day * 40000` (generalized: `day * daily_loss_inr`)
  - `saved_inr = max(0, day - 3) * 40000` (generalized: `max(0, day - silent_leak_day) * daily_loss_inr`)

- Response (`200`):
  ```json
  {
    "alert_id": "alt_upi_iphone_maharashtra",
    "silent_leak_day": 3,
    "basic_alert_day": 21,
    "daily_loss_inr": 40000,
    "saved_inr": 720000,
    "saved_pct": 86,
    "days": [
      {
        "day": 1,
        "daily_loss_inr": 40000,
        "cumulative_loss_inr": 40000,
        "saved_inr": 0,
        "is_projected": false
      },
      {
        "day": 4,
        "daily_loss_inr": 40000,
        "cumulative_loss_inr": 160000,
        "saved_inr": 40000,
        "is_projected": true
      }
      /* ... days 1 through 21 */
    ]
  }
  ```

### 5.8 `POST /api/feedback`
**Ranking & Feedback Rules:**
- Backend returns `rank`; frontend never re-sorts.
- Alerts are ranked by **rupee loss descending** until there are enough labeled examples of **both** kinds (`real_leak` and `false_alarm`) to activate the `scikit-learn` reranker.
- In the single-alert demo, feedback updates `status`, inserts `leak_dates` into `leak_date_masks` (when `verdict === "real_leak"`), and returns confirmation. Multi-alert re-ranking is verified with a separate multi-alert fixture.

- Request:
  ```json
  {
    "alert_id": "alt_upi_iphone_maharashtra",
    "verdict": "real_leak"
  }
  ```
- Response (`200`):
  ```json
  {
    "alert_id": "alt_upi_iphone_maharashtra",
    "verdict": "real_leak",
    "ranking_mode": "rupee_loss",
    "excluded_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
    "alerts": [ /* Updated alert objects sorted by rank ascending */ ]
  }
  ```
  (`ranking_mode`: `"rupee_loss"` | `"scikit_learn"`)

### 5.9 `POST /api/tickets/draft`
**Ticket Rules:**
- **Python calculates all figures; Groq receives only aggregate alert fields and never calculates figures.**
- Groq timeout + fallback must finish within **3 seconds total**.
- Frontend displays the **measured** `latency_ms` returned by the API (never a hardcoded `"0.6s"`).

- Request:
  ```json
  {
    "alert_id": "alt_upi_iphone_maharashtra"
  }
  ```
- Response (`200`):
  ```json
  {
    "alert_id": "alt_upi_iphone_maharashtra",
    "severity": "P1",
    "slice": "UPI × iPhone × Maharashtra",
    "est_loss": "₹1.0L–₹1.4L",
    "trigger": "App v4.2",
    "body": "## [P1] Silent payment leak on UPI × iPhone × Maharashtra...",
    "source": "groq",
    "latency_ms": 612
  }
  ```
  (`source`: `"groq"` | `"python_fallback"`)

---

## 6. Frontend Component Handoff Contract (Ankit ↔ Bhavesh)

`App.jsx` passes `selectedAlert` (in backend-provided `rank` order) and `replayData` into Bhavesh's components:

| Component (Owner: Bhavesh) | Props Passed by Ankit (`App.jsx`) |
| :--- | :--- |
| `<TopLineVsSliceChart />` | `storewideSeries={selectedAlert.storewide_daily_series}`, `sliceSeries={selectedAlert.slice_daily_series}`, `trigger={selectedAlert.trigger}`, `leakDates={selectedAlert.leak_dates}` |
| `<BaselineBarChart />` | `baselineSeries={selectedAlert.baseline_series}`, `dailyLossInr={selectedAlert.daily_loss_inr}` |
| `<AdtributorTree />` | `tree={selectedAlert.adtributor_tree}` |
| `<ReplaySlider />` | `alertId={selectedAlert.alert_id}`, `replayData={replayData}` |

> **Replaced:** `<ProofCharts />` is replaced by `<TopLineVsSliceChart />` and `<BaselineBarChart />`.

**Chart Labelling Rules:**
- Label `-48%` (`drop_pct`) explicitly as **relative change**.
- Label `-44` (`drop_pts`) explicitly as **percentage points**.
- Display `"MH"` only as an optional UI shorthand; underlying data uses `"Maharashtra"`.

---

## 7. Open Decisions (OPEN)

| Item | Description | Status | Owner |
| :--- | :--- | :--- | :--- |
| **Severity rules** | Exact thresholds/criteria mapping alert metrics to `P1` / `P2` / `P3` | **OPEN** | **Shreeyash Kulkarni** |
| **Loss-range formula** | Exact formula deriving `est_loss_min_inr` and `est_loss_max_inr` (e.g., `₹1.0L–₹1.4L` around `3 × ₹40k = ₹1.2L`) | **OPEN** | **Shreeyash Kulkarni** |
| **Reranker label threshold** | Minimum count of `real_leak` and `false_alarm` labels required before switching from rupee-loss ranking to `scikit-learn` | **OPEN** | **Ujjwal Chaudhari** |

## Additive incident API v1.1

Existing v1 endpoints and response bodies remain supported. The following calls require the same bearer token and enforce owner isolation.

| Method | Path | Semantics |
| --- | --- | --- |
| POST | /api/validate | Same multipart form as scan. Returns temporary coverage counts, duplicate buckets, date bounds, low-volume count and date continuity. Invalid data returns 422. Does not change the feed. |
| POST | /api/scan/database | Authenticated JSON database connection fields and a date range. Server requires an exact host allowlist, TLS, and a read-only fixed aggregate query. Credentials are never stored or returned. The resulting eight-column aggregates use the standard scan pipeline. |
| GET | /api/incidents | List of {alert, current, progress} in reverse window order. |
| POST | /api/incidents | JSON {alert_id, start, action, fixed_on?}. Actions are investigate, monitor, reopen. Monitor requires a confirmed incident and deployment date at or after the final incident day. Invalid transition returns 409. |
| GET | /api/incidents/{start}/{alert_id}/replay | Owner-scoped replay for an individual incident window. |
| POST | /api/feedback?start=YYYY-MM-DD | Optional window selector for archived feedback. Returns the latest feed as before. |
| POST | /api/demo/{scenario} | Guest-only synthetic aggregate source. Accepted scenarios are release, healthy, method, regional, multiple, low_volume, gradual, promotion, duplicate, recovery, recurrence, invalid. |

The alerts table stores derived history per owner, alert ID and start date. No CSVs, connection credentials or extra tables are retained. Latest feed replacement does not discard historical summaries. Each record has a stage (detected, investigating, confirmed, monitoring, resolved or false_alarm) and may have fixed_on, checked_on, rate and recovery. Dates use YYYY-MM-DD. Recovery compares three consecutive post-fix days with at least 30 attempts per day against the original success rate. Each day must be within two percentage points of baseline or higher. Partial, degraded, insufficient and regressed outcomes need review. These are demo thresholds. The initial release hint is correlation only. Do not sum overlapping windows.
