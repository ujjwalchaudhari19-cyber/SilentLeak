# SilentLeak

**Catch hidden payment revenue leaks early, without storing raw customer data.**

Built for Goa Buildathon 2026–27.

> **Status:** This README describes the planned design. Update it as features are built and tested.

## The problem

Total sales can look normal while one group of payments is failing. In our example scenario, storewide daily sales move from ₹10 lakh to ₹9.6 lakh, within the normal ±₹50,000 swing. Meanwhile, UPI success on iPhones in Maharashtra falls from 91% to 47%, losing about ₹40,000 a day.

## How it works

1. The store's database returns grouped totals through a read-only query (the demo also accepts a summary CSV).
2. The engine compares each slice with a four-week, same-weekday median.
3. It scans 1–3 tag slices with a minimum volume of 30 attempts.
4. Adtributor-style pruning reports the smaller group when it explains at least 80% of the parent's loss.
5. The dashboard shows the estimated rupee loss and drafts a bug ticket.
6. "Real leak" or "False alarm" feedback updates future baselines and ranking.

Python calculates every figure. Groq only formats the ticket, and a local template is the fallback.

## Tech stack

| Layer | Tools |
|---|---|
| Detection engine | Python, Pandas, NumPy, LightGBM (optional) |
| API | FastAPI, JWT |
| Storage | SQLite (metadata only), PostgreSQL (read-only source) |
| Ranking and tickets | scikit-learn, Groq API |
| Frontend | React, Tailwind CSS or CSS Modules, Recharts or Chart.js |

## Planned structure

```
backend/
  engine/          # detection and data pipeline
  routes/          # API endpoints
  main.py
frontend/src/
  api/
  components/      # app UI, charts, replay
  mocks/
```

## Setup

To be added once the code and dependency files are in place.

## Benchmark (synthetic data)

Figures from our presentation, using 50 held-out synthetic datasets. Re-run and confirm them against the final code.

| Measure | Result |
|---|---|
| Slow-Sunday decoys ignored | 50 of 50 |
| Eligible leaks detected | 18 of 19 (94.7%) |
| All planted leaks detected | 18 of 150 (12%) |
| Unrelated group alerts per dataset | 0.42 |

The volume requirement excludes 131 of the 150 planted leaks. These results do not show real-world performance.

## Privacy and limits

- Customer names, contact details and raw orders stay in the store's systems.
- SQLite holds local accounts and alert metadata, not order rows.
- Live Groq tickets need an internet connection.
- Low volume, unmarked promotions or missing columns limit what can be detected.

## Team

| Member | Area |
|---|---|
| Shreeyash Kulkarni | Detection engine and data pipeline |
| Ujjwal Chaudhari | API, database, ranking and tickets |
| Ankit Chaudhari | App shell, upload, alerts and ticket UI |
| Bhavesh Baviskar | Charts, replay and demo integration |

## Contributing

- Work on a feature branch and open a pull request into `main`.
- Never commit API keys or `.env` files.
- Discuss changes to shared schemas or API formats before making them.
