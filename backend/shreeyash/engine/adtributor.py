"""Adtributor hierarchical parent-child pruning (>= 80% loss explanation rule)."""

from __future__ import annotations

from typing import Any

EXPLANATION_THRESHOLD = 0.80


def _format_group_label(dim_items: tuple[tuple[str, str], ...]) -> str:
    if len(dim_items) == 1:
        return f"All {dim_items[0][1]}"
    return " × ".join(v for _, v in dim_items)


def prune_with_adtributor(
    significant_slices: list[dict[str, Any]],
    all_metrics: dict[tuple[tuple[str, str], ...], dict[str, Any]],
    threshold: float = EXPLANATION_THRESHOLD,
) -> list[dict[str, Any]]:
    """Suppress parent slices whenever a significant child explains >= 80% of parent loss.

    Also attaches `adtributor_tree` to each surviving root-cause slice.
    """
    if not significant_slices:
        return []

    sig_by_key = {s["dim_items"]: s for s in significant_slices}
    suppressed_keys: set[tuple[tuple[str, str], ...]] = set()

    # Check every significant parent against every significant descendant.
    for parent_key, parent in sig_by_key.items():
        parent_loss = parent["raw_daily_loss_inr"]
        parent_lost_successes = parent.get("raw_lost_successes", 0.0)
        if parent_loss <= 0 or parent_lost_successes <= 0:
            continue

        parent_set = set(parent_key)
        for child_key, child in sig_by_key.items():
            if len(child_key) <= len(parent_key):
                continue
            if not parent_set.issubset(set(child_key)):
                continue

            # Parent and child AOVs differ, so their raw rupee estimates are not
            # directly comparable. Reprice the child's lost successes using the
            # parent's realized loss per lost success before applying the rule.
            child_at_parent_mix = (
                child.get("raw_lost_successes", 0.0)
                * parent_loss
                / parent_lost_successes
            )
            loss_ratio = child_at_parent_mix / parent_loss
            if loss_ratio >= threshold:
                suppressed_keys.add(parent_key)
                break

    root_causes = [s for k, s in sig_by_key.items() if k not in suppressed_keys]

    # Build adtributor_tree for each surviving root cause.
    for root in root_causes:
        dim_items = root["dim_items"]
        tree: list[dict[str, Any]] = []

        # Walk prefix hierarchy from 1-tag -> 2-tag -> ... -> root.
        prev_parent_loss: float | None = None
        for depth in range(1, len(dim_items)):
            prefix = dim_items[:depth]
            parent_metric = all_metrics.get(prefix)
            if parent_metric is not None:
                tree.append(
                    {
                        "group": _format_group_label(prefix),
                        "drop_pct": parent_metric["drop_pct"],
                        "status": "suppressed",
                    }
                )
                prev_parent_loss = parent_metric["raw_daily_loss_inr"]

        explains_pct = 100.0
        if prev_parent_loss and prev_parent_loss > 0:
            explains_pct = min(
                100.0, round((root["raw_daily_loss_inr"] / prev_parent_loss) * 100.0, 1)
            )

        tree.append(
            {
                "group": root["slice"],
                "drop_pct": root["drop_pct"],
                "explains_pct": explains_pct,
                "status": "root_cause",
            }
        )
        root["adtributor_tree"] = tree

    return root_causes
