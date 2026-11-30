"""Render the static dashboard from recorded runs. No network."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from canary.metrics import format_pass, format_repair, summarize
from canary.store import read_jsonl

ROOT = Path(__file__).resolve().parents[2]


def _esc(value: Any) -> str:
    if value is None:
        return "—"
    return html.escape(str(value))


def _bar(latency: int | None, scale: int) -> str:
    if not latency or scale <= 0:
        return ""
    width = max(4, min(100, round(latency / scale * 100)))
    return f'<span class="bar" style="width:{width}%"></span>'


def render(records: list[dict[str, Any]], catalog: dict[str, Any], notes: dict[str, Any]) -> str:
    summary = summarize(records)
    live = summary["by_source"].get("live") or {
        "runs": 0,
        "access_blocked": 0,
        "pass": 0,
        "silent_failure": 0,
        "error": 0,
        "timeout": 0,
        "pass_rate": None,
        "latency_ms": {"min": None, "median": None, "max": None},
        "repairs_observed": 0,
        "repairs_timed": 0,
        "median_repair_ms": None,
    }
    sim = summary["by_source"].get("sim")
    sim_latencies = [int(r["latency_ms"]) for r in records if r.get("source") == "sim" and isinstance(r.get("latency_ms"), int)]
    scale = max(sim_latencies) if sim_latencies else 1
    tool_rows = "\n".join(
        f"<li><span>{_esc(tool['site'])}</span> {_esc(tool['name'])}</li>"
        for tool in catalog.get("tools") or []
    )
    run_rows = []
    for record in records:
        verdict = record.get("verdict") or ""
        run_rows.append(
            "<tr>"
            f"<td><span class='tag { _esc(record.get('source')) }'>{_esc(record.get('source'))}</span></td>"
            f"<td>{_esc(record.get('site'))}<div class='muted'>{_esc(record.get('tool_name'))}</div></td>"
            f"<td>{_esc(record.get('transport'))}</td>"
            f"<td class='num'>{_esc(record.get('latency_ms'))}{_bar(record.get('latency_ms') if record.get('source')=='sim' else None, scale)}</td>"
            f"<td>{_esc(record.get('job_status') or record.get('error_code'))}</td>"
            f"<td>{_esc(record.get('repair_duration_ms') if record.get('repair_observed') else '—')}</td>"
            f"<td><span class='verdict { _esc(verdict) }'>{_esc(verdict)}</span></td>"
            "</tr>"
        )
    sim_block = ""
    if sim:
        sim_block = f"""
        <section class="panel sim">
          <p class="kicker">Local simulator</p>
          <h2>Not Pomerado. Same checker.</h2>
          <p class="lede">A deterministic stand-in breaks a selector, repairs it, or returns an empty success. Golden checks score that payload. These numbers are not Pomerado's reliability.</p>
          <div class="stats">
            <div><span>Runs</span><strong>{sim['runs']}</strong></div>
            <div><span>Passed golden</span><strong>{_esc(format_pass(sim))}</strong></div>
            <div><span>Silent failures</span><strong>{sim['silent_failure']}</strong></div>
            <div><span>Median latency</span><strong>{_esc(sim['latency_ms']['median'])} ms</strong></div>
            <div><span>Repairs timed</span><strong>{sim['repairs_timed']}</strong></div>
            <div><span>Median repair</span><strong>{_esc(format_repair(sim))}</strong></div>
          </div>
        </section>
        """
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Pomerado Canary</title>
  <meta name="description" content="Read-only monitor for Pomerado site tools. Pass rate, latency, repairs, and silent failures, labeled by source.">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Newsreader:opsz,wght@6..72,450;6..72,600&display=swap" rel="stylesheet">
  <style>
    :root {{
      --paper: #f3ecdf;
      --ink: #1c1915;
      --muted: #5e574c;
      --line: #d9d0c1;
      --card: #fffaf2;
      --canary: #e2a100;
      --pass: #1d6b45;
      --silent: #8a5a10;
      --bad: #8e2f2f;
      --live: #1e3a5f;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background:
        radial-gradient(1200px 400px at 10% -10%, rgba(226,161,0,.18), transparent 50%),
        var(--paper);
      color: var(--ink);
      font-family: "Newsreader", "Iowan Old Style", Palatino, Georgia, serif;
      font-size: 18px;
      line-height: 1.45;
    }}
    main {{ max-width: 1080px; margin: 0 auto; padding: 28px 20px 72px; }}
    header.top {{
      display: flex; justify-content: space-between; gap: 16px; align-items: end;
      border-bottom: 1px solid var(--ink); padding-bottom: 16px;
    }}
    .mark {{ font-family: "IBM Plex Mono", ui-monospace, monospace; letter-spacing: .14em; font-size: 12px; }}
    h1 {{ font-weight: 600; font-size: clamp(40px, 6vw, 68px); line-height: .92; margin: 8px 0 0; }}
    h1 em {{ font-style: italic; color: #8a6400; }}
    .stripe {{ height: 8px; background: linear-gradient(90deg, var(--canary), #f6d56a 40%, var(--ink)); margin: 0 0 22px; }}
    .panels {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 22px; }}
    .panel {{ background: var(--card); border: 1px solid var(--line); padding: 18px 18px 8px; box-shadow: 4px 4px 0 rgba(28,25,21,.06); }}
    .panel.live {{ border-top: 6px solid var(--live); }}
    .panel.sim {{ border-top: 6px solid var(--canary); }}
    .kicker {{ font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); margin: 0; }}
    h2 {{ margin: 4px 0 8px; font-size: 28px; }}
    .lede {{ color: var(--muted); margin-top: 0; }}
    .stats {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px 16px; margin: 14px 0 18px; }}
    .stats span {{ display: block; font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 11px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }}
    .stats strong {{ font-size: 22px; font-weight: 600; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 28px; background: var(--card); }}
    th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--line); vertical-align: top; font-size: 16px; }}
    th {{ font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }}
    .num {{ font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 14px; white-space: nowrap; }}
    .muted {{ color: var(--muted); font-size: 14px; }}
    .tag, .verdict {{ font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 11px; letter-spacing: .04em; text-transform: uppercase; padding: 2px 6px; border: 1px solid var(--line); }}
    .verdict.pass {{ color: var(--pass); border-color: var(--pass); }}
    .verdict.silent_failure {{ color: var(--silent); border-color: var(--silent); }}
    .verdict.error, .verdict.access_blocked, .verdict.timeout {{ color: var(--bad); border-color: var(--bad); }}
    .bar {{ display: block; height: 4px; margin-top: 6px; background: var(--canary); }}
    .catalog {{ margin-top: 28px; }}
    .catalog ol {{ columns: 2; padding-left: 18px; margin: 8px 0 0; }}
    .catalog li {{ break-inside: avoid; margin: 0 0 6px; }}
    .catalog li span {{ font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 12px; }}
    footer {{ margin-top: 28px; color: var(--muted); font-size: 16px; }}
    a {{ color: var(--live); }}
    @media (max-width: 800px) {{
      header.top {{ display: block; }}
      .panels, .catalog ol {{ grid-template-columns: 1fr; columns: 1; }}
      .panels {{ display: block; }}
      .panel {{ margin-bottom: 12px; }}
      table {{ display: block; overflow-x: auto; }}
    }}
  </style>
</head>
<body>
  <div class="stripe"></div>
  <main>
    <header class="top">
      <div>
        <div class="mark">READ ONLY · NO WRITES · JOB IDS OMITTED</div>
        <h1>Pomerado <em>Canary</em></h1>
      </div>
      <p class="mark">Measured runs only.<br>Sources are never blended.</p>
    </header>
    <p class="lede">A scheduled monitor for Pomerado site tools. It logs pass rate, latency, and repair time, and it flags a success whose payload fails a golden-output check. Pomerado calls below are the ones this repo actually made. The simulator is a separate clock.</p>
    <div class="panels">
      <section class="panel live">
        <p class="kicker">Pomerado, keyless</p>
        <h2>No completed tool run.</h2>
        <p class="lede">Pass rate { _esc(format_pass(live)) }. Median repair { _esc(format_repair(live)) }. Refusals before a job are not a pass rate: {live.get('access_blocked', 0)} instrumented attempts came back <code>sign_in_required</code>.</p>
        <div class="stats">
          <div><span>Completed runs</span><strong>{live['runs']}</strong></div>
          <div><span>Access refused</span><strong>{live.get('access_blocked', 0)}</strong></div>
          <div><span>Passed golden</span><strong>{_esc(format_pass(live))}</strong></div>
          <div><span>Median repair</span><strong>{_esc(format_repair(live))}</strong></div>
        </div>
      </section>
      {sim_block}
    </div>
    <table>
      <thead>
        <tr><th>Source</th><th>Check</th><th>Transport</th><th>Latency ms</th><th>Status</th><th>Repair ms</th><th>Verdict</th></tr>
      </thead>
      <tbody>
        {''.join(run_rows)}
      </tbody>
    </table>
    <section class="catalog">
      <p class="kicker">Catalog probe { _esc(catalog.get('observed_at')) }</p>
      <h2>{_esc(catalog.get('request'))} → HTTP {_esc(catalog.get('http_status'))}</h2>
      <p class="lede">{_esc(catalog.get('tools_returned'))} tools on the first page. Effect read: {_esc(catalog.get('effect_read'))}. Login required: {_esc(catalog.get('login_required'))}. Notice <code>{_esc(catalog.get('notice_code'))}</code>. A next page cursor was present. {_esc(notes.get('find_tools'))} {_esc(notes.get('untimed_attempt'))}</p>
      <ol>{tool_rows}</ol>
    </section>
    <footer>
      <p>{_esc(notes.get('hn_figures'))} A silent failure here means the host said the run succeeded and the payload missed a declared field, came back empty without the tool's own empty-reason, or broke a type. Repair time is the gap from the first <code>repairing</code> observation to the terminal state, and only when that gap was actually timed.</p>
      <p>Code and method: <a href="https://github.com/junaidAbdulhamid/pomerado-canary">github.com/junaidAbdulhamid/pomerado-canary</a>. Pomerado docs describe keyless runs; these calls were refused. Set <code>POMERADO_API_KEY</code> and run <code>python -m canary run --mode live --max-live 1</code> for one signed-in read-only run.</p>
    </footer>
  </main>
</body>
</html>
"""


def build(log_path: Path | None = None, docs_path: Path | None = None) -> Path:
    root = ROOT
    records = read_jsonl(log_path or root / "data" / "runs.jsonl")
    catalog = json.loads((root / "data" / "catalog.json").read_text(encoding="utf-8"))
    notes = json.loads((root / "data" / "notes.json").read_text(encoding="utf-8"))
    page = render(records, catalog, notes)
    target = docs_path or root / "docs" / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding="utf-8")
    summary_path = root / "data" / "summary.json"
    summary_path.write_text(json.dumps(summarize(records), indent=2) + "\n", encoding="utf-8")
    return target
