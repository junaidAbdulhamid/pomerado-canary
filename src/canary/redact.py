"""Strip identifiers Pomerado says to keep private on keyless runs."""

from __future__ import annotations

import re
from typing import Any

_JOB_ID = re.compile(r"job_[0-9a-f]{32}")
_REQ_ID = re.compile(r"req_[0-9a-f]{32}")
_URL_WITH_JOB = re.compile(r"https?://[^\s\"']*job_[0-9a-f]{32}[^\s\"']*")


def redact_text(value: str) -> str:
    value = _URL_WITH_JOB.sub("[redacted-url]", value)
    value = _JOB_ID.sub("job_redacted", value)
    value = _REQ_ID.sub("req_redacted", value)
    return value


def redact(value: Any) -> Any:
    """Return a copy safe to commit. Job ids let anyone read a keyless run."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if key in {"watch_url", "answer_url", "download_url"}:
                cleaned[key] = None
                continue
            if key == "id" and isinstance(item, str) and item.startswith("job_"):
                cleaned[key] = "job_redacted"
                continue
            cleaned[key] = redact(item)
        return cleaned
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
