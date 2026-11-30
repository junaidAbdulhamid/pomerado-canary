"""Golden-output checks.

A silent failure is a run the host marked succeeded whose payload breaks an
invariant a correct read of that page would satisfy. The check never invents
a business value. It only enforces shape, type, echo, and emptiness rules
declared on the check.
"""

from __future__ import annotations

from typing import Any


def _type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "number"
    if value is None:
        return "null"
    return type(value).__name__


def check_golden(result: Any, spec: dict[str, Any] | None) -> list[str]:
    """Return human-readable failures. An empty list means the payload passed."""
    if not spec:
        return ["no golden spec configured"]
    failures: list[str] = []
    if not isinstance(result, dict):
        return [f"result is {_type_name(result)}, expected object"]

    for key in spec.get("require_keys") or []:
        if key not in result:
            failures.append(f"missing {key}")

    for key, expected in (spec.get("types") or {}).items():
        if key not in result:
            continue
        actual = _type_name(result[key])
        if actual != expected:
            failures.append(f"{key} is {actual}, expected {expected}")

    for key in spec.get("non_empty_strings") or []:
        value = result.get(key)
        if not isinstance(value, str) or not value.strip():
            failures.append(f"{key} is empty")

    unless = spec.get("non_empty_unless_reason") or {}
    field = unless.get("field")
    reason_field = unless.get("reason_field")
    if field:
        value = result.get(field)
        reason = result.get(reason_field) if reason_field else None
        honest_empty = isinstance(reason, str) and reason.strip() != ""
        if isinstance(value, list) and len(value) == 0 and not honest_empty:
            failures.append(
                f"{field} is empty and {reason_field or 'a reason'} does not explain it"
            )
        elif not isinstance(value, list):
            failures.append(f"{field} is {_type_name(value)}, expected array")

    for key in spec.get("non_empty") or []:
        value = result.get(key)
        if isinstance(value, list) and len(value) == 0:
            failures.append(f"{key} is empty")
        elif not isinstance(value, list):
            failures.append(f"{key} is {_type_name(value)}, expected a non-empty array")

    for key, item_keys in (spec.get("item_keys") or {}).items():
        value = result.get(key)
        if not isinstance(value, list):
            continue
        for index, item in enumerate(value):
            if not isinstance(item, dict):
                failures.append(f"{key}[{index}] is {_type_name(item)}, expected object")
                continue
            for item_key in item_keys:
                item_value = item.get(item_key)
                if item_value is None or item_value == "" or item_value == []:
                    failures.append(f"{key}[{index}] missing {item_key}")
    return failures
