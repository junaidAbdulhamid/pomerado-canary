"""Run a rotation against Pomerado, a recorded replay, or the local simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from canary.client import PomeradoClient, judge, preview_result
from canary.simulator import Simulator
from canary.store import replace_source

ROOT = Path(__file__).resolve().parents[2]


def load_checks(path: Path | None = None) -> list[dict[str, Any]]:
    payload = json.loads((path or ROOT / "checks" / "rotation.json").read_text(encoding="utf-8"))
    return list(payload["checks"])


def replay_recorded(path: Path | None = None, checks: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Turn the saved access attempts into records. Does not call the network."""
    payload = json.loads((path or ROOT / "fixtures" / "recorded" / "attempts.json").read_text(encoding="utf-8"))
    by_id = {check["id"]: check for check in (checks or load_checks())}
    records: list[dict[str, Any]] = []
    for attempt in payload["attempts"]:
        check = by_id[attempt["check_id"]]
        body = attempt["body"]
        error = body.get("error") if isinstance(body, dict) else {}
        code = error.get("code") if isinstance(error, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        verdict, failures = judge(None, None, check.get("golden"), code, attempt["http_status"])
        records.append(
            {
                "source": "live",
                "check_id": check["id"],
                "site": check.get("site"),
                "site_url": check.get("site_url"),
                "tool_id": check.get("tool_id"),
                "tool_name": check.get("tool_name"),
                "transport": attempt["transport"],
                "latency_ms": attempt["latency_ms"],
                "http_status": attempt["http_status"],
                "job_status": None,
                "polls": 0,
                "maintenance_status": None,
                "repair_observed": False,
                "repair_duration_ms": None,
                "repair_message": None,
                "golden_failures": failures,
                "verdict": verdict,
                "error_code": code,
                "error_message": message,
                "preview": preview_result(None),
                "observed_on": payload.get("observed_on"),
                "note": "Refused before a job was created. Excluded from the pass rate.",
            }
        )
    return records


def run_live(max_live: int, client: PomeradoClient | None = None, max_wait_s: float = 180) -> list[dict[str, Any]]:
    if max_live < 1 or max_live > 3:
        raise ValueError("max_live must be from 1 to 3 so a demo cannot hammer the API")
    client = client or PomeradoClient()
    records = []
    for check in load_checks()[:max_live]:
        record = client.run_check(check, max_wait_s=max_wait_s)
        records.append(record)
        if record.get("verdict") == "access_blocked" or record.get("error_code") in {"try_limit_reached", "quota_exceeded"}:
            break
    return records


def run_sim(seed: int, repeats: int = 2) -> list[dict[str, Any]]:
    return Simulator(seed).run_rotation(repeats=repeats)


def execute(mode: str, log_path: Path, seed: int = 7, max_live: int = 1, repeats: int = 2) -> list[dict[str, Any]]:
    if mode == "recorded":
        fresh = replay_recorded()
        source = "live"
    elif mode == "sim":
        fresh = run_sim(seed, repeats=repeats)
        source = "sim"
    elif mode == "live":
        fresh = run_live(max_live)
        source = "live"
    else:
        raise ValueError(f"unknown mode {mode}")
    replace_source(log_path, source, fresh)
    return fresh
