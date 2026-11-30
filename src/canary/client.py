"""Pomerado API client for read-only calls.

Keyless GET /v1/tools works. Creating a run needs either an API key
(REST POST /v1/runs/read-only) or the keyless MCP at /mcp/keyless.
This client never calls a write, build, cancel, login, or answer route.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from canary.golden import check_golden
from canary.redact import redact

READ_ONLY_REST_PATHS = ("/v1/tools", "/v1/runs/read-only", "/v1/jobs/")
USER_AGENT = "pomerado-canary/0.1 (read-only monitor)"


class PomeradoError(RuntimeError):
    def __init__(self, code: str, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass
class HttpResult:
    status: int
    headers: dict[str, str]
    body: bytes


class UrllibTransport:
    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResult:
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return HttpResult(response.status, dict(response.headers), response.read())
        except urllib.error.HTTPError as exc:
            return HttpResult(exc.code, dict(exc.headers), exc.read())


def parse_mcp_body(raw: bytes, content_type: str) -> list[dict[str, Any]]:
    text = raw.decode("utf-8", "replace")
    if not text.strip():
        return []
    if "text/event-stream" in content_type or text.startswith("event:"):
        messages: list[dict[str, Any]] = []
        for block in text.split("\n\n"):
            data_lines = [line[5:].lstrip() for line in block.splitlines() if line.startswith("data:")]
            if not data_lines:
                continue
            blob = "\n".join(data_lines)
            try:
                parsed = json.loads(blob)
            except json.JSONDecodeError:
                parsed = {"_unparsed": blob[:500]}
            if isinstance(parsed, dict):
                messages.append(parsed)
        return messages
    parsed = json.loads(text or "null")
    return [parsed] if isinstance(parsed, dict) else []


def mcp_tool_payload(messages: list[dict[str, Any]]) -> Any:
    for message in messages:
        if "error" in message and "result" not in message:
            error = message["error"]
            if isinstance(error, dict):
                raise PomeradoError(str(error.get("code") or "mcp_error"), str(error.get("message") or error))
            raise PomeradoError("mcp_error", str(error))
        result = message.get("result")
        if not isinstance(result, dict):
            continue
        content = result.get("content")
        if isinstance(content, list):
            texts = [
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            text = "\n".join(texts).strip()
            if text.startswith("{") or text.startswith("["):
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return {"_text": text}
            if text:
                return {"_text": text}
        if result.get("isError"):
            return {"error": {"code": "mcp_tool_error", "message": "tool returned an error with no JSON body"}}
    return None


def _error_code(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if isinstance(error, dict):
        inner = error.get("error") if isinstance(error.get("error"), dict) else error
        if isinstance(inner, dict) and inner.get("code"):
            return str(inner["code"])
    return None


def _error_message(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if isinstance(error, dict):
        inner = error.get("error") if isinstance(error.get("error"), dict) else error
        if isinstance(inner, dict) and inner.get("message"):
            return str(inner["message"])
    return None


def judge(job_status: str | None, result: Any, golden: dict[str, Any] | None, error_code: str | None, http_status: int | None) -> tuple[str, list[str]]:
    if http_status in {401, 403} or error_code in {"sign_in_required", "unauthorized", "forbidden"}:
        return "access_blocked", []
    if job_status in {None, "queued", "running"}:
        return "timeout", []
    if job_status == "succeeded":
        failures = check_golden(result, golden)
        return ("silent_failure" if failures else "pass"), failures
    return "error", []


def preview_result(result: Any) -> dict[str, Any] | None:
    if not isinstance(result, dict):
        return None
    preview: dict[str, Any] = {"keys": sorted(result.keys())}
    for key in ("offerings", "products", "flights", "items", "results"):
        value = result.get(key)
        if isinstance(value, list):
            preview[key] = len(value)
            names = []
            for item in value[:3]:
                if not isinstance(item, dict):
                    continue
                label = (
                    item.get("company_name")
                    or item.get("product_name")
                    or item.get("name")
                    or item.get("airline")
                )
                part = item.get("part_number") or item.get("flight_number")
                if label or part:
                    names.append({"label": label, "part": part})
            if names:
                preview["samples"] = names
    if isinstance(result.get("applied_query"), str):
        preview["applied_query"] = result["applied_query"]
    return preview


class PomeradoClient:
    def __init__(
        self,
        api_key: str | None = None,
        transport: Any = None,
        base_url: str = "https://api.pomerado.ai",
        mcp_url: str = "https://mcp.pomerado.ai/mcp/keyless",
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("POMERADO_API_KEY") or None
        self.transport = transport or UrllibTransport()
        self.base_url = base_url.rstrip("/")
        self.mcp_url = mcp_url
        self.sleep = sleep
        self.now = now
        self._mcp_session: str | None = None
        self._mcp_ready = False

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if extra:
            headers.update(extra)
        return headers

    def _json(self, method: str, path: str, body: dict[str, Any] | None = None, extra_headers: dict[str, str] | None = None, timeout: float = 60) -> tuple[int, dict[str, str], Any]:
        if path.startswith("/v1/runs") and path != "/v1/runs/read-only":
            raise PomeradoError("refused_path", f"refusing non-read run path {path}")
        if any(token in path for token in ("/answers", "/cancel", "/login", "/builds", "/changes")):
            raise PomeradoError("refused_path", f"refusing mutating path {path}")
        payload = None if body is None else json.dumps(body).encode()
        headers = self._headers(extra_headers)
        if payload is not None:
            headers["Content-Type"] = "application/json"
        result = self.transport.request(method, self.base_url + path, headers, payload, timeout)
        try:
            parsed = json.loads(result.body.decode() or "null")
        except json.JSONDecodeError:
            parsed = {"_raw": result.body.decode("utf-8", "replace")[:500]}
        return result.status, {k.lower(): v for k, v in result.headers.items()}, parsed

    def get_tool(self, tool_id: str) -> tuple[int, Any]:
        status, _headers, payload = self._json("GET", f"/v1/tools/{tool_id}")
        return status, payload

    def assert_read_only(self, tool: dict[str, Any]) -> None:
        if tool.get("effect") != "read":
            raise PomeradoError("tool_not_read_only", "tool effect is not read")
        if tool.get("login") not in (None, {}):
            raise PomeradoError("login_required", "tool asks for a website login")

    def run_check(self, check: dict[str, Any], max_wait_s: float = 180) -> dict[str, Any]:
        started = self.now()
        tool_status, tool = self.get_tool(check["tool_id"])
        if tool_status != 200 or not isinstance(tool, dict) or "id" not in tool:
            code = _error_code(tool) or f"http_{tool_status}"
            verdict, failures = judge(None, None, check.get("golden"), code, tool_status)
            return self._record(check, started, verdict, failures, http_status=tool_status, error_code=code, error_message=_error_message(tool), transport="rest-catalog")
        try:
            self.assert_read_only(tool)
        except PomeradoError as exc:
            return self._record(
                check,
                started,
                "error",
                [],
                http_status=tool_status,
                error_code=exc.code,
                error_message=str(exc),
                transport="rest-catalog",
                tool_name=tool.get("name"),
            )
        if self.api_key:
            return self._run_rest(check, tool, started, max_wait_s)
        return self._run_mcp(check, tool, started, max_wait_s)

    def _run_rest(self, check: dict[str, Any], tool: dict[str, Any], started: float, max_wait_s: float) -> dict[str, Any]:
        status, headers, job = self._json(
            "POST",
            "/v1/runs/read-only",
            {"tool_id": check["tool_id"], "input": check.get("input") or {}},
            {"Idempotency-Key": "canary" + uuid.uuid4().hex[:20]},
        )
        polls = 0
        seen_repair: float | None = None
        while (
            status in {200, 202}
            and isinstance(job, dict)
            and job.get("status") in {"queued", "running"}
            and self.now() - started < max_wait_s
            and polls < 12
        ):
            maintenance = job.get("maintenance") or {}
            if isinstance(maintenance, dict) and maintenance.get("status") == "repairing" and seen_repair is None:
                seen_repair = self.now()
            retry = headers.get("retry-after") or "5"
            try:
                delay = max(3.0, min(20.0, float(retry)))
            except ValueError:
                delay = 5.0
            self.sleep(delay)
            status, headers, job = self._json("GET", f"/v1/jobs/{job['id']}")
            polls += 1
        return self._from_job(check, tool, started, status, job, seen_repair, "rest", polls)

    def _mcp_post(self, message: dict[str, Any], timeout: float) -> tuple[int, dict[str, str], list[dict[str, Any]]]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": USER_AGENT,
            "MCP-Protocol-Version": "2025-06-18",
        }
        if self._mcp_session:
            headers["Mcp-Session-Id"] = self._mcp_session
        result = self.transport.request("POST", self.mcp_url, headers, json.dumps(message).encode(), timeout)
        session = result.headers.get("Mcp-Session-Id") or result.headers.get("mcp-session-id")
        if session:
            self._mcp_session = session
        content_type = result.headers.get("Content-Type") or result.headers.get("content-type") or ""
        return result.status, {k.lower(): v for k, v in result.headers.items()}, parse_mcp_body(result.body, content_type)

    def _ensure_mcp(self) -> None:
        if self._mcp_ready:
            return
        status, _headers, messages = self._mcp_post(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "pomerado-canary", "version": "0.1.0"},
                },
            },
            timeout=30,
        )
        if status >= 400:
            raise PomeradoError("mcp_initialize_failed", f"MCP initialize returned HTTP {status}", status)
        self._mcp_post({"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout=20)
        self._mcp_ready = True
        _ = messages

    def _run_mcp(self, check: dict[str, Any], tool: dict[str, Any], started: float, max_wait_s: float) -> dict[str, Any]:
        try:
            self._ensure_mcp()
        except PomeradoError as exc:
            return self._record(check, started, "error", [], error_code=exc.code, error_message=str(exc), transport="mcp-keyless", tool_name=tool.get("name"))
        status, _headers, messages = self._mcp_post(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "run_read_only_website_tool",
                    "arguments": {
                        "tool_id": check["tool_id"],
                        "input": json.dumps(check.get("input") or {}),
                        "idempotency_key": "canary" + uuid.uuid4().hex[:20],
                        "intent": check.get("intent") or "Read a public page to check this site tool still returns the fields its schema promises.",
                    },
                },
            },
            timeout=min(150, max_wait_s),
        )
        try:
            payload = mcp_tool_payload(messages)
        except PomeradoError as exc:
            return self._record(check, started, "error", [], http_status=status, error_code=exc.code, error_message=str(exc), transport="mcp-keyless", tool_name=tool.get("name"))
        polls = 0
        seen_repair: float | None = None
        while (
            isinstance(payload, dict)
            and payload.get("status") in {"queued", "running"}
            and isinstance(payload.get("id"), str)
            and self.now() - started < max_wait_s
            and polls < 6
        ):
            maintenance = payload.get("maintenance") or {}
            if isinstance(maintenance, dict) and maintenance.get("status") == "repairing" and seen_repair is None:
                seen_repair = self.now()
            self.sleep(15)
            polls += 1
            _status, _headers, follow = self._mcp_post(
                {
                    "jsonrpc": "2.0",
                    "id": 10 + polls,
                    "method": "tools/call",
                    "params": {
                        "name": "get_job",
                        "arguments": {"id": payload["id"], "wait_seconds": 20},
                    },
                },
                timeout=70,
            )
            try:
                payload = mcp_tool_payload(follow)
            except PomeradoError as exc:
                return self._record(
                    check,
                    started,
                    "error",
                    [],
                    error_code=exc.code,
                    error_message=str(exc),
                    transport="mcp-keyless",
                    tool_name=tool.get("name"),
                    polls=polls,
                )
        return self._from_job(check, tool, started, status, payload, seen_repair, "mcp-keyless", polls)

    def _from_job(
        self,
        check: dict[str, Any],
        tool: dict[str, Any],
        started: float,
        http_status: int,
        job: Any,
        seen_repair: float | None,
        transport: str,
        polls: int,
    ) -> dict[str, Any]:
        job_status = job.get("status") if isinstance(job, dict) else None
        result = job.get("result") if isinstance(job, dict) else None
        error_code = _error_code(job)
        maintenance = job.get("maintenance") if isinstance(job, dict) else None
        maintenance_status = maintenance.get("status") if isinstance(maintenance, dict) else None
        repair_message = maintenance.get("message") if isinstance(maintenance, dict) else None
        repair_observed = maintenance_status in {"repairing", "repaired", "incomplete"} or seen_repair is not None
        repair_duration_ms = None
        if seen_repair is not None and job_status not in {None, "queued", "running"}:
            repair_duration_ms = int((self.now() - seen_repair) * 1000)
        verdict, failures = judge(job_status, result, check.get("golden"), error_code, http_status if not isinstance(job, dict) or job_status is None else None)
        if isinstance(job, dict) and job_status is None and error_code:
            verdict, failures = judge(None, None, check.get("golden"), error_code, 401 if error_code == "sign_in_required" else http_status)
        return self._record(
            check,
            started,
            verdict,
            failures,
            http_status=http_status,
            job_status=job_status,
            result=result,
            error_code=error_code,
            error_message=_error_message(job),
            maintenance_status=maintenance_status,
            repair_observed=repair_observed,
            repair_duration_ms=repair_duration_ms,
            repair_message=repair_message,
            transport=transport,
            tool_name=tool.get("name") or check.get("tool_name"),
            polls=polls,
        )

    def _record(
        self,
        check: dict[str, Any],
        started: float,
        verdict: str,
        failures: list[str],
        http_status: int | None = None,
        job_status: str | None = None,
        result: Any = None,
        error_code: str | None = None,
        error_message: str | None = None,
        maintenance_status: str | None = None,
        repair_observed: bool = False,
        repair_duration_ms: int | None = None,
        repair_message: str | None = None,
        transport: str = "unknown",
        tool_name: str | None = None,
        polls: int = 0,
    ) -> dict[str, Any]:
        finished = self.now()
        record = {
            "source": "live",
            "check_id": check["id"],
            "site": check.get("site"),
            "site_url": check.get("site_url"),
            "tool_id": check.get("tool_id"),
            "tool_name": tool_name or check.get("tool_name"),
            "transport": transport,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started)),
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(finished)),
            "latency_ms": int(max(0, finished - started) * 1000),
            "http_status": http_status,
            "job_status": job_status,
            "polls": polls,
            "maintenance_status": maintenance_status,
            "repair_observed": repair_observed,
            "repair_duration_ms": repair_duration_ms,
            "repair_message": repair_message,
            "golden_failures": failures,
            "verdict": verdict,
            "error_code": error_code,
            "error_message": error_message,
            "preview": preview_result(result),
        }
        return redact(record)
