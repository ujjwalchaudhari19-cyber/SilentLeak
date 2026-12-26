# SilentLeak — Role Blueprint: Shreeyash Kulkarni

**Track:** Backend — Core Detection Engine & Data Pipeline  
**Event:** Goa Buildathon 2026–27  
**Tech Stack:** Python, Pandas, NumPy, LightGBM (conditional), PostgreSQL (read-only query layer)  
**Primary Collaborator:** Ujjwal Chaudhari (FastAPI, SQLite, Self-Learning & Groq)  
**Shared Contract:** See [SHARED_CONTRACT.md](./SHARED_CONTRACT.md) for all schemas, detection rules, engine signatures, and open decisions.

## Mission

Own the analytical core of **SilentLeak**: ingesting anonymized order aggregates without ever persisting raw rows, computing accurate baselines, isolating the exact root-cause payment slice with **Adtributor**, and estimating rupee revenue loss accurately enough to catch hidden leaks on **Day 3**.

## Owned Directory & Files

You own `backend/engine/`. Keep all engine code decoupled from FastAPI routes so you and Ujjwal never hit Git merge conflicts:

```text
backend/
└── engine/
    ├── __init__.py       # Exports validate_and_load, run_scan, build_replay_frames
    ├── ingestion.py      # CSV demo parser + read-only Postgres SELECT/GROUP BY
    ├── validator.py      # Date checks, dedup, PII rejection, memory cleanup
    ├── baseline.py       # 4-week same-weekday median + conditional LightGBM
    ├── scanner.py        # 1–3 tag slice scanner, 3-day window, volume floor, 1% BH
    ├── adtributor.py     # Hierarchical parent-child pruning (>=80% rule)
    ├── loss_estimator.py # Rupee loss range & release-hint correlation
    └── benchmark.py      # Demo dataset + 50-dataset benchmark runner
```

## Core Responsibilities & Task Checklist

### 1. Zero-Copy Ingestion & Validation
- [ ] Build the CSV upload parser for the live demo accepting only the 8 aggregate columns defined in [SHARED_CONTRACT.md](./SHARED_CONTRACT.md#21-allowed-csv--sql-columns) (full state names such as `Maharashtra`; `"MH"` is UI display-only).
- [ ] Write the read-only PostgreSQL aggregation query (`SELECT ... GROUP BY`) so only anonymized totals leave a store's database.
- [ ] Implement strict validation in `validator.py`:
  - Reject or strip any PII or raw order ID columns (`customer_name`, `customer_email`, `phone`, `order_id`, etc.) with an explicit validation status flag.
  - Validate date continuity and drop duplicate records.
  - Enforce explicit in-memory cleanup (`del` / `gc.collect()`) when a scan exits so working memory retains zero raw data.

### 2. Baseline Estimation & Operating Limits
- [ ] Implement the **4-week same-weekday median** baseline (`Wk -4`, `Wk -3`, `Wk -2`, `Wk -1`), skipping any dates in `promo_dates` or `skip_dates`.
- [ ] Ensure `promo_dates` and `skip_dates` masks apply **only to historical comparison dates**, never to the 3-day window being tested.
- [ ] Keep **LightGBM** baseline forecasting **only if it beats the 4-week same-weekday median on the benchmark**.

### 3. Multi-Tag Scanner & Adtributor Engine
- [ ] Scan 1-tag, 2-tag, and 3-tag payment slices over a **3 consecutive day** confirmation window using a **1% Benjamini-Hochberg** cutoff.
- [ ] Enforce the **volume floor**: require **30+ attempts per group on every test day and every comparison day**.
- [ ] Implement **Adtributor hierarchical pruning**: suppress parent groups whenever a child group explains **at least 80%** of the parent's loss.
- [ ] Apply the exact same detection logic in both the live demo and the 50-dataset benchmark.

### 4. Loss Estimation, Release Hints & Replay Frames
- [ ] Derive `releases` from the `app_version` column using each version's first appearance date (`min(date)`), and pass `releases` into `run_scan(df, skip_dates, promo_dates, releases)` to populate `trigger` and `release_hint`.
- [ ] Calculate estimated rupee loss ranges, `drop_pts` (`-44.0`, percentage points), `drop_pct` (`-48.0`, relative change), `rank`, `status`, `attempts`, `leak_dates` (ISO), `storewide_daily_series`, and `slice_daily_series` per [SHARED_CONTRACT.md](./SHARED_CONTRACT.md#41-standard-alert-object-schema).
  - **OPEN (Owner: Shreeyash):** Finalize severity rules (`P1`/`P2`/`P3`) and the loss-range formula (`est_loss_min_inr` / `est_loss_max_inr`).
- [ ] Implement `build_replay_frames(df, alert_id)` returning Day 1–21 frames per [SHARED_CONTRACT.md](./SHARED_CONTRACT.md#57-get-apireplayalert_id) (`get_replay_timeline()` is removed).

### 5. Demo & 50-Dataset Benchmark Proof
- [ ] Package the flagship demo CSV with **28+ days of history, ending on leak day 3 (calendar day 11)** (`UPI × iPhone × Maharashtra`, ₹10L/day store, ₹40k/day silent leak, 142 attempts/day at ₹640 AOV, `App v4.2`).
- [ ] Verify the 50-dataset benchmark runner reproduces key proof metrics using the exact same detection logic as the demo.

## Handoff Contract (Shreeyash → Ujjwal)

Export `validate_and_load(file_bytes)`, `run_scan(df, skip_dates, promo_dates, releases)`, and `build_replay_frames(df, alert_id)` from `backend/engine/__init__.py` matching [SHARED_CONTRACT.md](./SHARED_CONTRACT.md#4-python-engine-contract-backendengine__init__py).

## Definition of Done (Pre-Demo Checklist)

- [ ] Uploading a CSV containing a PII column (e.g., `customer_email`, `phone`, `order_id`) fails fast or strips PII with a clear validation status flag.
- [ ] Running the demo CSV produces exactly **one** root-cause alert (`UPI × iPhone × Maharashtra`), suppressing parent groups.
- [ ] Passing a confirmed leak date in `skip_dates` excludes that date from historical weekday baseline comparisons without masking the active test window.
- [ ] Scan finishes in under **2 seconds** on demo data and clears working memory on exit.
