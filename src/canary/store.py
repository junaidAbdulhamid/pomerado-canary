"""Append-only JSONL log of canary records."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            records.append(json.loads(line))
    return records


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(record, sort_keys=True) + "\n" for record in records)
    path.write_text(body, encoding="utf-8")


def replace_source(path: Path, source: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept = [record for record in read_jsonl(path) if record.get("source") != source]
    merged = kept + records
    write_jsonl(path, merged)
    return merged
