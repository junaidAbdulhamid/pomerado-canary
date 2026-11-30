"""Unit tests. None of these call Pomerado."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from canary.client import (
    HttpResult,
    PomeradoClient,
    PomeradoError,
    judge,
    parse_mcp_body,
)
from canary.golden import check_golden
from canary.metrics import format_pass, summarize
from canary.redact import redact
from canary.runner import execute, replay_recorded
from canary.simulator import Simulator
from canary.xpost import posts_from


class GoldenTests(unittest.TestCase):
    def test_pass_and_silent_empty(self) -> None:
        spec = {
            "require_keys": ["items"],
            "types": {"items": "array"},
            "non_empty": ["items"],
            "item_keys": {"items": ["sku"]},
        }
        self.assertEqual(check_golden({"items": [{"sku": "A"}]}, spec), [])
        failures = check_golden({"items": []}, spec)
        self.assertIn("items is empty", failures)

    def test_honest_empty_is_not_silent(self) -> None:
        spec = {"non_empty_unless_reason": {"field": "products", "reason_field": "empty_result_reason"}}
        self.assertEqual(
            check_golden({"products": [], "empty_result_reason": "No parts matched."}, spec),
            [],
        )
        self.assertTrue(check_golden({"products": [], "empty_result_reason": None}, spec))


class JudgeTests(unittest.TestCase):
    def test_sign_in_is_not_a_pass_rate_event(self) -> None:
        verdict, failures = judge(None, None, {"require_keys": ["x"]}, "sign_in_required", 401)
        self.assertEqual(verdict, "access_blocked")
        self.assertEqual(failures, [])

    def test_success_with_bad_shape_is_silent(self) -> None:
        verdict, failures = judge("succeeded", {"items": []}, {"non_empty": ["items"]}, None, None)
        self.assertEqual(verdict, "silent_failure")
        self.assertTrue(failures)


class RedactTests(unittest.TestCase):
    def test_job_id_and_watch_url_dropped(self) -> None:
        cleaned = redact(
            {
                "id": "job_" + "a" * 32,
                "watch_url": "https://app.pomerado.ai/jobs/job_" + "b" * 32,
                "message": "see job_" + "c" * 32,
            }
        )
        self.assertEqual(cleaned["id"], "job_redacted")
        self.assertIsNone(cleaned["watch_url"])
        self.assertNotIn("job_" + "c" * 32, cleaned["message"])


class MetricsTests(unittest.TestCase):
    def test_blocked_calls_do_not_create_a_pass_rate(self) -> None:
        summary = summarize(
            [
                {"source": "live", "verdict": "access_blocked", "latency_ms": 61},
                {"source": "live", "verdict": "access_blocked", "latency_ms": 156},
            ]
        )
        live = summary["by_source"]["live"]
        self.assertEqual(live["runs"], 0)
        self.assertEqual(live["access_blocked"], 2)
        self.assertIsNone(live["pass_rate"])
        self.assertEqual(format_pass(live), "not measured")
        self.assertEqual(live["latency_ms"]["min"], 61)
        self.assertEqual(live["latency_ms"]["max"], 156)


class SimulatorTests(unittest.TestCase):
    def test_seed_is_stable_and_covers_repair_and_silent(self) -> None:
        first = Simulator(7).run_rotation(repeats=2)
        second = Simulator(7).run_rotation(repeats=2)
        self.assertEqual(first, second)
        self.assertTrue(any(row["verdict"] == "silent_failure" for row in first))
        self.assertTrue(any(row["repair_observed"] and row["verdict"] == "pass" for row in first))
        self.assertTrue(all(row["source"] == "sim" for row in first))
        self.assertTrue(all("job_" + "a" * 8 not in json.dumps(row) for row in first))
        self.assertIsNone(__import__("re").search(r"job_[0-9a-f]{32}", json.dumps(first)))


class RecordedTests(unittest.TestCase):
    def test_replay_matches_the_measured_refusals(self) -> None:
        records = replay_recorded()
        self.assertEqual([row["latency_ms"] for row in records], [156, 61, 116])
        self.assertTrue(all(row["verdict"] == "access_blocked" for row in records))
        self.assertTrue(all(row["error_code"] == "sign_in_required" for row in records))
        summary = summarize(records)
        self.assertIsNone(summary["by_source"]["live"]["pass_rate"])


class ClientTests(unittest.TestCase):
    def test_refuses_mutating_path(self) -> None:
        client = PomeradoClient(api_key="test", transport=object())
        with self.assertRaises(PomeradoError):
            client._json("POST", "/v1/jobs/job_x/cancel", {})

    def test_scripted_mcp_success_and_silent(self) -> None:
        tool = {
            "id": "tool_" + "1" * 32,
            "name": "Search one-way flights",
            "effect": "read",
            "login": None,
        }
        succeeded = {
            "id": "job_" + "d" * 32,
            "status": "succeeded",
            "result": {"flights": [{"airline": "United"}], "origin": "SFO", "destination": "JFK", "has_more": False},
            "maintenance": None,
            "error": None,
        }
        silent = {
            "id": "job_" + "e" * 32,
            "status": "succeeded",
            "result": {"flights": [], "origin": "SFO", "destination": "JFK", "has_more": False, "empty_results_reason": None},
            "maintenance": None,
            "error": None,
        }

        class Script:
            def __init__(self, payload: dict) -> None:
                self.payload = payload
                self.calls: list[str] = []

            def request(self, method, url, headers, body, timeout):
                self.calls.append(url)
                if url.endswith("/v1/tools/" + tool["id"]):
                    return HttpResult(200, {}, json.dumps(tool).encode())
                raw = body.decode()
                if "initialize" in raw:
                    return HttpResult(200, {"Content-Type": "text/event-stream"}, b'event: message\ndata: {"result":{"protocolVersion":"2025-06-18"}}\n\n')
                if "notifications/initialized" in raw:
                    return HttpResult(202, {"Content-Type": "application/json"}, b"")
                sse = (
                    'event: message\ndata: '
                    + json.dumps(
                        {
                            "result": {
                                "content": [{"type": "text", "text": json.dumps(self.payload)}],
                                "isError": False,
                            },
                            "jsonrpc": "2.0",
                            "id": 2,
                        }
                    )
                    + "\n\n"
                )
                return HttpResult(200, {"Content-Type": "text/event-stream"}, sse.encode())

        check = {
            "id": "google-flights-sfo-jfk",
            "site": "Google Flights",
            "site_url": "https://flights.google.com",
            "tool_id": tool["id"],
            "tool_name": "Search one-way flights",
            "golden": {
                "require_keys": ["flights", "origin"],
                "types": {"flights": "array"},
                "non_empty_unless_reason": {"field": "flights", "reason_field": "empty_results_reason"},
                "item_keys": {"flights": ["airline"]},
            },
        }
        clock = {"t": 1_700_000_000.0}

        def now() -> float:
            clock["t"] += 0.05
            return clock["t"]

        ok = PomeradoClient(api_key=None, transport=Script(succeeded), sleep=lambda _s: None, now=now)
        record = ok.run_check(check, max_wait_s=5)
        self.assertEqual(record["verdict"], "pass")
        self.assertNotIn("job_" + "d" * 32, json.dumps(record))

        bad = PomeradoClient(api_key=None, transport=Script(silent), sleep=lambda _s: None, now=now)
        silent_record = bad.run_check(check, max_wait_s=5)
        self.assertEqual(silent_record["verdict"], "silent_failure")

    def test_sse_parser(self) -> None:
        messages = parse_mcp_body(b'event: message\ndata: {"ok": true}\n\n', "text/event-stream")
        self.assertEqual(messages, [{"ok": True}])


class DraftTests(unittest.TestCase):
    def test_thread_uses_measured_fields_and_fits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "runs.jsonl"
            execute("recorded", log)
            execute("sim", log, seed=7, repeats=2)
            # rebuild summary the way the CLI does, without touching the repo
            from canary.store import read_jsonl

            summary = summarize(read_jsonl(log))
            catalog = json.loads(Path("data/catalog.json").read_text(encoding="utf-8"))
            posts = posts_from(summary, catalog, summary["by_source"]["sim"])
        self.assertEqual(len(posts), 3)
        self.assertTrue(all(len(post) <= 280 for post in posts))
        self.assertIn("No pass rate", posts[1])
        self.assertIn("61–156 ms", posts[1])
        self.assertNotIn("100%", posts[1])
        self.assertIn("not Pomerado", posts[2])
        self.assertIn("silent", posts[2])


if __name__ == "__main__":
    unittest.main()
