"""Descriptive summaries with explicit denominators and matched-coverage comparisons."""

from collections import Counter, defaultdict
import math
from statistics import mean, median


def percentile(values: list[float], quantile: float = 0.95) -> float | None:
    """Linear interpolation at (n - 1) * q (Hyndman–Fan type 7)."""
    if not 0 <= quantile <= 1:
        raise ValueError("quantile must be between zero and one")
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def describe(values: list[float]) -> dict:
    return {"n": len(values), "mean": mean(values) if values else None,
            "median": median(values) if values else None, "p95": percentile(values),
            "min": min(values) if values else None, "max": max(values) if values else None}


def summarise(rows: list[dict], planned_cases: int | None = None) -> dict:
    groups = defaultdict(list)
    pairs = defaultdict(dict)
    for row in rows:
        if row["algorithm"].startswith("initial"):
            continue
        groups[row["size"], row["regime"], row["algorithm"]].append(row)
        pairs[row["case_id"], row["repeat"]][row["algorithm"]] = row
    summaries = []
    for (size, regime, algorithm), items in sorted(groups.items()):
        completed = [r for r in items if r["outcome"] == "completed"]
        valid = [r for r in completed if r.get("validation_valid") is True]
        proof_items = [r for r in completed if r.get("coverage_proven_optimal") is not None]
        summaries.append({
            "size": size, "regime": regime, "algorithm": algorithm, "attempts": len(items),
            "completed": len(completed), "incomplete": len(items) - len(completed), "valid_schedules": len(valid),
            "validation_failures": sum(r.get("validation_valid") is False for r in items),
            "unknown_count": sum(r.get("status") == "unknown" for r in completed),
            "unknown_rate": sum(r.get("status") == "unknown" for r in completed) / len(completed) if completed else None,
            "external_timeout_count": sum(r["outcome"] == "wall_timeout" for r in items),
            "external_timeout_rate": sum(r["outcome"] == "wall_timeout" for r in items) / len(items),
            "budget_exhausted_unproven_count": sum(r.get("budget_exhausted_unproven", False) for r in completed),
            "coverage_proof_rate": sum(r["coverage_proven_optimal"] for r in proof_items) / len(proof_items) if proof_items else None,
            "retention_proof_rate": (sum(r.get("retention_proven_optimal") is True for r in completed) / len(completed)
                                     if algorithm == "recovery" and completed else None),
            "algorithm_seconds": describe([r["algorithm_seconds"] for r in completed]),
            "solve_seconds": describe([r["solve_seconds"] for r in completed if r.get("solve_seconds") is not None]),
            "coverage_fraction": describe([r["coverage_fraction"] for r in valid]),
            "retention_fraction": describe([r["retention_fraction"] for r in valid]),
            "peak_rss_mib": describe([r["peak_rss_mib"] for r in completed]),
            "statuses": dict(Counter(r.get("status") for r in completed)),
        })
    comparisons = []
    for (case_id, repeat), algorithms in sorted(pairs.items()):
        recovery = algorithms.get("recovery", {})
        for baseline in ("fresh", "greedy"):
            other = algorithms.get(baseline, {})
            valid = recovery.get("validation_valid") is True and other.get("validation_valid") is True
            equal = valid and recovery["filled"] == other["filled"]
            comparisons.append({"case_id": case_id, "repeat": repeat, "size": recovery.get("size", other.get("size")),
                "regime": recovery.get("regime", other.get("regime")), "mode": recovery.get("mode", other.get("mode")),
                "baseline": baseline, "both_valid": valid, "equal_coverage": equal,
                "coverage_delta": recovery["filled"] - other["filled"] if valid else None,
                "retained_delta_at_equal_coverage": recovery["retained"] - other["retained"] if equal else None,
                "recovery_retention_at_equal_coverage": recovery["retention_fraction"] if equal else None,
                "baseline_retention_at_equal_coverage": other["retention_fraction"] if equal else None})
    completed_cases = sum(len(a) == 3 and all(r["outcome"] == "completed" for r in a.values()) for a in pairs.values())
    planned = len(pairs) if planned_cases is None else planned_cases
    return {"percentile_method": "linear interpolation at (n-1)*q, type 7", "groups": summaries,
            "comparisons": comparisons,
            "cases": {"planned": planned, "recorded": len(pairs), "completed": completed_cases,
                      "incomplete": planned - completed_cases, "unstarted": planned - len(pairs),
                      "with_three_valid_schedules": sum(len(a) == 3 and all(r.get("validation_valid") is True for r in a.values()) for a in pairs.values())}}
