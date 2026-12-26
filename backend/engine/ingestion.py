"""CSV ingestion, read-only PostgreSQL aggregation query, and release derivation."""

from __future__ import annotations

import io
from typing import Any

import pandas as pd

from .validator import ALLOWED_COLUMNS, cleanup_memory, validate_dataframe

# Read-only PostgreSQL query: only anonymized 8-column aggregates leave the store DB.
READ_ONLY_POSTGRES_QUERY = """
SELECT
    TO_CHAR(created_at::date, 'YYYY-MM-DD') AS date,
    payment_method,
    device,
    state,
    app_version,
    COUNT(*)::integer AS attempts,
    SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END)::integer AS successes,
    COALESCE(SUM(amount_inr), 0)::double precision AS attempted_amount_inr
FROM payment_attempts
WHERE created_at::date BETWEEN %(start_date)s AND %(end_date)s
GROUP BY
    created_at::date,
    payment_method,
    device,
    state,
    app_version
ORDER BY date ASC;
""".strip()


def validate_and_load(file_bytes: bytes) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Parse uploaded CSV bytes and validate against the 8-column zero-PII contract."""
    if not file_bytes:
        return pd.DataFrame(columns=ALLOWED_COLUMNS), {
            "valid": False,
            "row_count": 0,
            "pii_detected": False,
            "stripped_columns": [],
            "errors": ["Uploaded file is empty."],
        }

    raw_df: pd.DataFrame | None = None
    try:
        raw_df = pd.read_csv(io.BytesIO(file_bytes))
        cleaned_df, report = validate_dataframe(raw_df)
        return cleaned_df, report
    except Exception as exc:
        return pd.DataFrame(columns=ALLOWED_COLUMNS), {
            "valid": False,
            "row_count": 0,
            "pii_detected": False,
            "stripped_columns": [],
            "errors": [f"Failed to parse CSV: {exc}"],
        }
    finally:
        if raw_df is not None:
            cleanup_memory(raw_df)


def fetch_postgres_aggregates(dsn: str, start_date: str, end_date: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Execute the read-only GROUP BY query against a store PostgreSQL database."""
    try:
        import psycopg2  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "psycopg2 is required for PostgreSQL ingestion. Install psycopg2-binary."
        ) from exc

    raw_df: pd.DataFrame | None = None
    conn = psycopg2.connect(dsn)
    try:
        conn.set_session(readonly=True, autocommit=True)
        raw_df = pd.read_sql_query(
            READ_ONLY_POSTGRES_QUERY,
            conn,
            params={"start_date": start_date, "end_date": end_date},
        )
        return validate_dataframe(raw_df)
    finally:
        conn.close()
        if raw_df is not None:
            cleanup_memory(raw_df)


def derive_releases(df: pd.DataFrame) -> list[dict[str, str]]:
    """Derive app release dates from app_version using min(date), excluding baseline versions."""
    if df.empty or "app_version" not in df.columns or "date" not in df.columns:
        return []

    earliest_date = str(df["date"].min())
    baseline_versions = set(
        df.loc[df["date"] == earliest_date, "app_version"].astype(str).unique()
    )

    first_seen = (
        df.groupby("app_version", as_index=False)["date"]
        .min()
        .sort_values("date", kind="mergesort")
    )

    releases: list[dict[str, str]] = []
    for _, row in first_seen.iterrows():
        version = str(row["app_version"])
        if version in baseline_versions:
            continue
        releases.append({"app_version": version, "release_date": str(row["date"])})
    return releases
