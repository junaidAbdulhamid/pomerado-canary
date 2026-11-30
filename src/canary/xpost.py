"""Draft the X thread from measured summary fields only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from canary.metrics import format_pass, format_repair

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_URL = "https://junaidabdulhamid.github.io/pomerado-canary/"
REPO_URL = "https://github.com/junaidAbdulhamid/pomerado-canary"


def posts_from(summary: dict[str, Any], catalog: dict[str, Any], sim: dict[str, Any]) -> list[str]:
    live = summary.get("by_source", {}).get("live", {})
    blocked = live.get("access_blocked", 0)
    if live.get("runs", 0) == 0 or live.get("pass_rate") is None:
        outcome = "No pass rate. No repair time."
    else:
        outcome = f"Pass {format_pass(live)}. Median repair {format_repair(live)}."
    latency = live.get("latency_ms") or {}
    if latency.get("min") is None:
        span = "latency not recorded"
    else:
        span = f"{latency['min']}–{latency['max']} ms"
    posts = [
        (
            "@pomeradoai self-heals broken site tools. How often do they break, and how fast do they recover? "
            "I built Pomerado Canary: scheduled read-only runs, golden-output checks, public dashboard. "
            f"{DASHBOARD_URL}"
        ),
        (
            "Measured 2026-11-30, not a week of traffic. "
            f"Keyless {catalog['request']} returned {catalog['tools_returned']} tools, "
            f"all read-only, {catalog['login_required']} needing login. "
            f"{blocked} run attempts came back sign_in_required before any job "
            f"({span}). {outcome}"
        ),
        (
            "The schedule also runs a local simulator, labeled as such, not Pomerado. "
            f"{sim['runs']} sim runs: golden pass {format_pass(sim)}, "
            f"{sim['silent_failure']} silent failures, {sim['error']} hard errors, "
            f"median repair {format_repair(sim)}. "
            f"Repo: {REPO_URL}"
        ),
    ]
    too_long = [len(post) for post in posts if len(post) > 280]
    if too_long:
        raise RuntimeError(f"post exceeds 280 characters: {too_long}")
    return posts


def render_markdown(posts: list[str]) -> str:
    lines = [
        "# X post",
        "",
        "Junaid can publish this himself. It is a thread. Each post is at most 280 characters.",
        "Live Pomerado pass rate is not stated because no tool run completed.",
        "Simulator figures are from `data/summary.json` and are not Pomerado's.",
        "",
    ]
    for index, post in enumerate(posts, start=1):
        lines.append(f"## Post {index} ({len(post)} characters)")
        lines.append("")
        lines.append(post)
        lines.append("")
    return "\n".join(lines)


def write(path: Path | None = None) -> Path:
    root = ROOT
    summary = json.loads((root / "data" / "summary.json").read_text(encoding="utf-8"))
    catalog = json.loads((root / "data" / "catalog.json").read_text(encoding="utf-8"))
    sim = summary["by_source"]["sim"]
    target = path or root / "X_POST.md"
    target.write_text(render_markdown(posts_from(summary, catalog, sim)), encoding="utf-8")
    return target
