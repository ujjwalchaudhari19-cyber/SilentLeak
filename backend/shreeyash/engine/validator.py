"""Validation, PII stripping/rejection, deduplication, and memory cleanup."""

from __future__ import annotations

import gc
from typing import Any

import pandas as pd

ALLOWED_COLUMNS: list[str] = [
    "date",
    "payment_method",
    "device",
    "state",
    "app_version",
    "attempts",
    "successes",
    "attempted_amount_inr",
]

PII_COLUMN_NAMES: set[str] = {
    "customer_name",
    "customer_email",
    "email",
    "phone",
    "phone_number",
    "mobile",
    "mobile_number",
    "order_id",
    "transaction_id",
    "txn_id",
    "user_id",
    "customer_id",
    "name",
    "address",
    "street",
    "ip_address",
    "ip",
    "card_number",
    "pan",
    "upi_id",
    "vpa",
    "account_number",
}

DEDUP_KEY_COLUMNS: list[str] = [
    "date",
    "payment_method",
    "device",
    "state",
    "app_version",
]


def cleanup_memory(*objs: Any) -> None:
    """Explicitly drop references to working objects and trigger garbage collection."""
    for obj in objs:
        del obj
    gc.collect()


def validate_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate aggregate payment DataFrame, strip forbidden/PII columns, and deduplicate.

    Returns:
        (cleaned_df, validation_report) where validation_report has keys:
        valid, row_count, pii_detected, stripped_columns, errors.
    """
    errors: list[str] = []
    stripped_columns: list[str] = []
    pii_detected = False

    if df is None or df.empty:
        return pd.DataFrame(columns=ALLOWED_COLUMNS), {
            "valid": False,
            "row_count": 0,
            "pii_detected": False,
            "stripped_columns": [],
            "errors": ["Dataset is empty."],
        }

    working = df.copy()
    working.columns = [str(c).strip() for c in working.columns]

    # Detect and strip any columns outside the 8 allowed aggregate columns.
    extra_cols = [c for c in working.columns if c not in ALLOWED_COLUMNS]
    if extra_cols:
        stripped_columns = list(extra_cols)
        pii_detected = any(
            c.lower() in PII_COLUMN_NAMES
            or any(token in c.lower() for token in ("email", "phone", "mobile", "customer", "order_id", "txn", "user_id", "address", "card", "upi_id"))
            for c in extra_cols
        )
        # Treat any unexpected column as potential PII/raw data leakage in zero-PII mode.
        if not pii_detected:
            pii_detected = True
        working = working.drop(columns=extra_cols)

    missing_cols = [c for c in ALLOWED_COLUMNS if c not in working.columns]
    if missing_cols:
        errors.append(f"Missing required columns: {', '.join(missing_cols)}")
        return pd.DataFrame(columns=ALLOWED_COLUMNS), {
            "valid": False,
            "row_count": 0,
            "pii_detected": pii_detected,
            "stripped_columns": stripped_columns,
            "errors": errors,
        }

    working = working[ALLOWED_COLUMNS].copy()

    # Validate and normalize date column (YYYY-MM-DD).
    parsed_dates = pd.to_datetime(working["date"], format="%Y-%m-%d", errors="coerce")
    bad_dates = int(parsed_dates.isna().sum())
    if bad_dates > 0:
        errors.append(f"Found {bad_dates} row(s) with invalid date format (expected YYYY-MM-DD).")
    working = working.loc[parsed_dates.notna()].copy()
    working["date"] = parsed_dates.loc[parsed_dates.notna()].dt.strftime("%Y-%m-%d")

    # The baseline and three day detector require a complete daily timeline.
    if not working.empty:
        observed = pd.DatetimeIndex(pd.to_datetime(working["date"].unique())).sort_values()
        expected = pd.date_range(observed[0], observed[-1], freq="D")
        missing = expected.difference(observed)
        if len(missing):
            errors.append(f"Date history has {len(missing)} missing calendar day(s).")

    # Normalize string dimension columns.
    for col in ("payment_method", "device", "state", "app_version"):
        working[col] = working[col].astype(str).str.strip()
        if (working[col] == "").any() or (working[col].str.lower() == "nan").any():
            errors.append(f"Column '{col}' contains empty or null values.")
    if not working.empty and working["state"].str.len().le(2).any():
        errors.append("Column 'state' must contain full state names.")

    # Coerce and validate numeric columns.
    for col in ("attempts", "successes"):
        working[col] = pd.to_numeric(working[col], errors="coerce")
    working["attempted_amount_inr"] = pd.to_numeric(working["attempted_amount_inr"], errors="coerce")

    null_num = int(working[["attempts", "successes", "attempted_amount_inr"]].isna().any(axis=1).sum())
    if null_num > 0:
        errors.append(f"Found {null_num} row(s) with non-numeric attempts, successes, or attempted_amount_inr.")
        working = working.dropna(subset=["attempts", "successes", "attempted_amount_inr"]).copy()

    if not working.empty:
        working["attempts"] = working["attempts"].astype(int)
        working["successes"] = working["successes"].astype(int)
        working["attempted_amount_inr"] = working["attempted_amount_inr"].astype(float)

        if (working["attempts"] < 0).any():
            errors.append("Column 'attempts' contains negative values.")
        if (working["successes"] < 0).any():
            errors.append("Column 'successes' contains negative values.")
        if (working["successes"] > working["attempts"]).any():
            errors.append("Column 'successes' exceeds 'attempts' in one or more rows.")
        if (working["attempted_amount_inr"] < 0).any():
            errors.append("Column 'attempted_amount_inr' contains negative values.")

    # Drop duplicate aggregate buckets and sort chronologically.
    working = working.drop_duplicates(subset=DEDUP_KEY_COLUMNS, keep="first")
    working = working.sort_values("date", kind="mergesort").reset_index(drop=True)

    valid = len(errors) == 0 and not working.empty
    report: dict[str, Any] = {
        "valid": valid,
        "row_count": int(len(working)),
        "pii_detected": pii_detected,
        "stripped_columns": stripped_columns,
        "errors": errors,
    }
    return working, report
