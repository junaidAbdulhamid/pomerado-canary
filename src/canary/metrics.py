"""Aggregate run records. Every rate is computed from the records passed in."""

from __future__ import annotations

import statistics
from typing import Any


def _median_ms(values: list[int]) -> int | None:
    if not values:
        return None
    return int(round(statistics.median(values)))


def summarize_source(records: list[dict[str, Any]]) -> dict[str, Any]:
    blocked = [record for record in records if record.get("verdict") == "access_blocked"]
    counted = [record for record in records if record.get("verdict") != "access_blocked"]
    runs = len(counted)
    passed = sum(1 for record in counted if record.get("verdict") == "pass")
    silent = sum(1 for record in counted if record.get("verdict") == "silent_failure")
    errors = sum(1 for record in counted if record.get("verdict") == "error")
    timeouts = sum(1 for record in counted if record.get("verdict") == "timeout")
    other = runs - passed - silent - errors - timeouts
    latencies = [
        int(record["latency_ms"])
        for record in records
        if isinstance(record.get("latency_ms"), (int, float))
    ]
    repair_durations = [
        int(record["repair_duration_ms"])
        for record in records
        if isinstance(record.get("repair_duration_ms"), (int, float))
    ]
    repairs_flagged = sum(1 for record in records if record.get("repair_observed"))
    return {
        "runs": runs,
        "access_blocked": len(blocked),
        "pass": passed,
        "silent_failure": silent,
        "error": errors,
        "timeout": timeouts,
        "other": other,
        "pass_rate": (passed / runs) if runs else None,
        "latency_ms": {
            "min": min(latencies) if latencies else None,
            "median": _median_ms(latencies),
            "max": max(latencies) if latencies else None,
        },
        "repairs_observed": repairs_flagged,
        "repairs_timed": len(repair_durations),
        "median_repair_ms": _median_ms(repair_durations),
    }


def format_pass(summary: dict[str, Any]) -> str:
    if summary["runs"] == 0 or summary["pass_rate"] is None:
        return "not measured"
    percent = round(summary["pass_rate"] * 100)
    return f"{summary['pass']} of {summary['runs']} ({percent}%)"


def format_repair(summary: dict[str, Any]) -> str:
    if summary["repairs_timed"] == 0 or summary["median_repair_ms"] is None:
        return "not observed"
    return f"{summary['median_repair_ms']} ms"


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_source: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        by_source.setdefault(str(record.get("source") or "unknown"), []).append(record)
    return {
        "runs": len(records),
        "by_source": {source: summarize_source(rows) for source, rows in sorted(by_source.items())},
    }
