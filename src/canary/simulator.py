"""Local self-healing site-tool simulator.

This is not Pomerado. It is a small deterministic stand-in so the scheduler,
golden checks, and repair timing can be demonstrated without calling the API.
Every record it emits has source "sim".
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Any

from canary.golden import check_golden

SIM_CHECKS: list[dict[str, Any]] = [
    {
        "id": "sim-harbor-books",
        "site": "Harbor Books",
        "site_url": "https://example.invalid/harbor-books",
        "tool_name": "Search catalog",
        "category": "retail",
        "golden": {
            "require_keys": ["items"],
            "types": {"items": "array"},
            "non_empty": ["items"],
            "item_keys": {"items": ["sku", "name"]},
        },
    },
    {
        "id": "sim-northwind-auto",
        "site": "Northwind Auto",
        "site_url": "https://example.invalid/northwind-auto",
        "tool_name": "List public inventory",
        "category": "automotive",
        "golden": {
            "require_keys": ["items"],
            "types": {"items": "array"},
            "non_empty": ["items"],
            "item_keys": {"items": ["sku", "name"]},
        },
    },
    {
        "id": "sim-metro-transit",
        "site": "Metro Transit",
        "site_url": "https://example.invalid/metro-transit",
        "tool_name": "Next departures",
        "category": "transit",
        "golden": {
            "require_keys": ["items"],
            "types": {"items": "array"},
            "non_empty": ["items"],
            "item_keys": {"items": ["sku", "name"]},
        },
    },
    {
        "id": "sim-lumen-labs",
        "site": "Lumen Labs",
        "site_url": "https://example.invalid/lumen-labs",
        "tool_name": "Read public spec",
        "category": "docs",
        "golden": {
            "require_keys": ["items"],
            "types": {"items": "array"},
            "non_empty": ["items"],
            "item_keys": {"items": ["sku", "name"]},
        },
    },
]

# Rotated so a short sweep still shows a pass, a repair, a silent success, and a hard error.
_SCENARIOS = ("pass", "repair", "silent", "error")


def _healthy_result(check: dict[str, Any], nonce: int) -> dict[str, Any]:
    slug = check["id"].split("-", 1)[-1]
    return {
        "items": [
            {"sku": f"{slug[:3].upper()}-{nonce}", "name": f"{check['site']} public row {nonce}"},
            {"sku": f"{slug[:3].upper()}-{nonce + 1}", "name": f"{check['site']} public row {nonce + 1}"},
        ]
    }


class Simulator:
    def __init__(self, seed: int, clock: datetime | None = None) -> None:
        self.random = random.Random(seed)
        self.clock = clock or datetime(2026, 11, 30, 3, 40, tzinfo=timezone.utc)

    def run_rotation(self, repeats: int = 2) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        index = 0
        for _ in range(repeats):
            for check in SIM_CHECKS:
                records.append(self.run_one(check, index))
                index += 1
        return records

    def run_one(self, check: dict[str, Any], index: int) -> dict[str, Any]:
        scenario = _SCENARIOS[index % len(_SCENARIOS)]
        started = self.clock + timedelta(seconds=index * 30)
        base_ms = 280 + self.random.randint(0, 220)
        repair_ms: int | None = None
        repair_observed = False
        maintenance_status = None
        repair_message = None
        job_status = "succeeded"
        error_code = None
        error_message = None
        result: dict[str, Any] | None

        if scenario == "pass":
            result = _healthy_result(check, index + 1)
            latency_ms = base_ms
        elif scenario == "repair":
            # The published script misses a renamed node, maintenance patches it, the retry matches the golden shape.
            repair_ms = 1800 + self.random.randint(0, 900)
            repair_observed = True
            maintenance_status = "repaired"
            repair_message = (
                f"{check['site']} renamed the result node. "
                "The simulator patched the reader and reran the same read."
            )
            result = _healthy_result(check, index + 1)
            latency_ms = base_ms + repair_ms
        elif scenario == "silent":
            result = {"items": []}
            latency_ms = base_ms + 40
        else:
            result = None
            job_status = "failed"
            error_code = "selector_missing"
            error_message = f"{check['site']} changed a selector and this simulator did not repair it."
            latency_ms = base_ms + 120

        failures = check_golden(result, check["golden"]) if job_status == "succeeded" else []
        if job_status != "succeeded":
            verdict = "error"
        elif failures:
            verdict = "silent_failure"
        else:
            verdict = "pass"

        finished = started + timedelta(milliseconds=latency_ms)
        preview = None
        if isinstance(result, dict) and isinstance(result.get("items"), list):
            preview = {
                "items": len(result["items"]),
                "names": [item.get("name") for item in result["items"][:2] if isinstance(item, dict)],
            }
        return {
            "source": "sim",
            "scenario": scenario,
            "check_id": check["id"],
            "site": check["site"],
            "site_url": check["site_url"],
            "tool_name": check["tool_name"],
            "category": check["category"],
            "transport": "simulator",
            "started_at": started.isoformat(),
            "finished_at": finished.isoformat(),
            "latency_ms": latency_ms,
            "job_status": job_status,
            "maintenance_status": maintenance_status,
            "repair_observed": repair_observed,
            "repair_duration_ms": repair_ms,
            "repair_message": repair_message,
            "golden_failures": failures,
            "verdict": verdict,
            "error_code": error_code,
            "error_message": error_message,
            "preview": preview,
            "note": "Local simulator. Not a Pomerado run.",
        }
