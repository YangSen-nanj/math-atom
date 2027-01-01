"""Offline usage contracts for first read, node analysis and passage questions."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient
import httpx

from server.app import app
from server.usage import Meter


PAPER = (Path(__file__).resolve().parents[1] / "examples/two-theorems.tex").read_bytes()
KEY = "offline-only-metrics-test"
PRIVATE = "private-provider-diagnostics"
MODEL = {"x-atom-provider": "kimi", "x-atom-key": KEY, "x-atom-model": "offline"}
METRICS = {"x-atom-metrics": "1"}
FILE = {"x-atom-filename": "paper.tex"}
PLAN = {"mainIds": ["n2"], "secondaryIds": ["n3"], "overview": "利用三角不等式估计样本均值的误差。"}
NODE = {"summary": "均值的误差界", "meaning": "均值的误差受分量控制。", "role": "控制误差。", "uses": []}
ANSWER = {"answer": "对各分量使用三角不等式。"}


def counters(calls, reported=0, total=None, inputs=None, outputs=None):
    return {"calls": calls, "reported": reported, "total": total, "input": inputs, "output": outputs}


def reply(data, usage=None, finish="stop"):
    content = data if isinstance(data, str) else json.dumps(data)
    message = {"content": content, "reasoning_content": PRIVATE}
    body = {"choices": [{"message": message, "finish_reason": finish}]}
    if usage is not None:
        body["usage"] = {**usage, "internal_note": PRIVATE}
    return httpx.Response(200, json=body)


class UsageTests(unittest.TestCase):
    def test_only_valid_counters_are_used(self):
        for invalid in (None, [], {}, {"prompt_tokens": 1}, {"output_tokens": 9},
                        {"total_tokens": True}, {"total_tokens": -1}, {"total_tokens": 1.5},
                        {"total_tokens": "150"}, {"total_tokens": 2**63}):
            with self.subTest(invalid=invalid):
                meter = Meter()
                meter.begin()
                meter.record(invalid)
                self.assertEqual(meter.snapshot(), counters(1))
        # A reported zero is different from absent usage.
        meter = Meter()
        meter.begin()
        meter.record({"prompt_tokens": 0, "completion_tokens": 0})
        self.assertEqual(meter.snapshot(), counters(1, 1, 0, 0, 0))

    def test_inconsistent_or_missing_breakdown_preserves_provider_total(self):
        for second in ({"total_tokens": 30}, {"total_tokens": 30, "input_tokens": 25, "output_tokens": 4}):
            with self.subTest(second=second):
                meter = Meter()
                meter.begin()
                meter.record({"prompt_tokens": 8, "completion_tokens": 2})
                meter.begin()
                meter.record(second)
                self.assertEqual(meter.snapshot(), counters(2, 2, 40))


class MetricsApiTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.calls = []
        self.replies = []
        original = httpx.AsyncClient

        async def respond(request):
            body = json.loads(request.content)
            self.calls.append(body)
            self.assertNotIn(KEY.encode(), request.content)
            self.assertEqual(request.headers.get("authorization"), "Bearer " + KEY)
            if self.handler:
                return await self.handler(body)
            result = self.replies.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        self.handler = None
        self.enterContext(patch("httpx.AsyncClient", lambda **kw: original(
            transport=httpx.MockTransport(respond), **kw)))

    def events(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        for private in (KEY, PRIVATE, "internal_note", "reasoning_content"):
            self.assertNotIn(private, response.text)
        events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        self.assertTrue(events[-1]["done"])
        self.assertFalse(any(e.get("done") for e in events[:-1]))
        return events

    def prepare(self, provider="kimi"):
        headers = {**FILE, **MODEL, **METRICS, "x-atom-provider": provider, "x-atom-prepare": "1"}
        return self.events(self.client.post("/api/parse", headers=headers, content=PAPER))

    def ask(self, model="offline", metrics=True):
        headers = {**MODEL, "x-atom-model": model}
        if metrics:
            headers.update(METRICS)
        return self.events(self.client.post("/api/ask", headers=headers, json={"selection": "x+y"}))

    def test_first_read_and_cached_plan_have_separate_running_totals(self):
        self.replies = [
            reply(PLAN, {"prompt_tokens": 100, "completion_tokens": 28, "total_tokens": 128,
                         "completion_tokens_details": {"reasoning_tokens": 18},
                         "prompt_tokens_details": {"cached_tokens": 70}, "prompt_cache_hit_tokens": 70}),
            reply(NODE, {"input_tokens": 17, "output_tokens": 5}),
            reply(NODE),
            reply(NODE, {"prompt_tokens": 31, "completion_tokens": 10}),
        ]
        first = self.prepare()
        self.assertEqual([e["usage"] for e in first[:-1] if "usage" in e],
                         [counters(1), counters(1, 1, 128, 100, 28)])
        self.assertEqual(first[-1]["usage"], counters(1, 1, 128, 100, 28))
        self.assertEqual(first[-1]["paper"]["mainId"], "n2")
        self.assertNotIn("usage", first[-1]["paper"])
        headers = {**FILE, **MODEL, **METRICS, "x-atom-plan": quote(json.dumps(PLAN)), "x-atom-stream": "1"}
        second = self.events(self.client.post("/api/parse", headers=headers, content=PAPER))
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(len([e for e in second if "node" in e]), 3)
        self.assertEqual([e["usage"] for e in second[:-1] if "usage" in e], [
            counters(1), counters(1, 1, 22, 17, 5), counters(2, 1, 22, 17, 5),
            counters(3, 1, 22, 17, 5), counters(3, 2, 63, 48, 15)])
        self.assertEqual(second[-1]["usage"], counters(3, 2, 63, 48, 15))

    def test_discovery_before_stream_and_streaming_overview_share_one_meter(self):
        paper = rb"""Our main result is that the square of any real number is nonnegative.
        To prove this, distinguish the signs of the two identical factors."""
        discovery = {"results": [{"kind": "theorem", "start": 1, "end": 1, "quote": "Our main result",
                                  "proofStart": 2, "proofEnd": 2, "proofQuote": "To prove this"}]}
        plan = {"mainIds": ["n1"], "secondaryIds": [], "overview": "两个相同实数的乘积一定非负。"}
        self.replies = [reply(discovery, {"total_tokens": 9}), reply(plan, {"total_tokens": 18}),
                        reply({"summary": "实数平方非负", "meaning": "同号相乘非负。"}, {"total_tokens": 36})]
        headers = {**FILE, **MODEL, **METRICS, "x-atom-stream": "1"}
        events = self.events(self.client.post("/api/parse", headers=headers, content=paper))
        tasks = [json.loads(body["messages"][1]["content"])["task"] for body in self.calls]
        self.assertEqual(tasks, ["discovery", "structure", "overview"])
        self.assertEqual([e["node"]["id"] for e in events if "node" in e], ["n1"])
        self.assertEqual(events[-1]["usage"], counters(3, 3, 63))

    def test_truncated_first_read_counts_both_attempts(self):
        self.replies = [reply("", {"prompt_tokens": 10, "completion_tokens": 24}, finish="length"),
                        reply(PLAN, {"input_tokens": 9, "output_tokens": 31, "total_tokens": 40})]
        events = self.prepare()
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(any(e.get("progress", {}).get("stage") == "retry" for e in events))
        self.assertIn("paper", events[-1])
        self.assertEqual(events[-1]["usage"], counters(2, 2, 74, 19, 55))

    def test_legacy_format_retry_counts_http_error_usage(self):
        self.replies = [httpx.Response(422, json={"error": PRIVATE + KEY, "usage": {"total_tokens": 2}}),
                        reply(PLAN, {"prompt_tokens": 4, "completion_tokens": 6})]
        final = self.prepare("local")[-1]
        self.assertIn("response_format", self.calls[0])
        self.assertNotIn("response_format", self.calls[1])
        self.assertIn("paper", final)
        self.assertEqual(final["usage"], counters(2, 2, 12))

    def test_nonstream_parse_reports_all_requests_only_when_opted_in(self):
        for opt_in in (False, True):
            with self.subTest(opt_in=opt_in):
                self.replies = [reply(data, {"total_tokens": 11}) for data in (PLAN, NODE, NODE, NODE)]
                headers = {**FILE, **MODEL}
                if opt_in:
                    headers.update(METRICS)
                response = self.client.post("/api/parse", headers=headers, content=PAPER)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(PRIVATE, response.text)
                paper = response.json()
                self.assertEqual(len(paper["nodes"]), 3)
                if opt_in:
                    self.assertEqual(paper["usage"], counters(4, 4, 44))
                else:
                    self.assertNotIn("usage", paper)
        # The local parser has no model cost even if the header is present.
        local = self.client.post("/api/parse", headers={**FILE, **METRICS}, content=PAPER)
        self.assertEqual(local.status_code, 200)
        self.assertNotIn("usage", local.json())
        self.assertEqual(len(self.calls), 8)

    def test_ask_compatibility_and_unreported_usage(self):
        self.replies = [reply(ANSWER, {"total_tokens": 41}), reply(ANSWER)]
        legacy = self.ask(metrics=False)
        self.assertEqual(len(legacy), 1)
        self.assertNotIn("usage", legacy[0])
        current = self.ask()
        self.assertEqual(current[-1]["usage"], counters(1))
        self.assertEqual({k: v for k, v in current[-1].items() if k != "usage"}, legacy[0])

    def test_malformed_optional_usage_does_not_discard_the_answer(self):
        for usage in (["missing"], {"completion_tokens_details": "unknown"}):
            self.replies = [httpx.Response(200, json={"choices": [
                {"message": {"content": json.dumps(ANSWER)}}], "usage": usage})]
            result = self.ask()[-1]
            self.assertEqual(result["usage"], counters(1))
            self.assertEqual(result["answer"], ANSWER["answer"])

    def test_errors_keep_usage_without_exposing_upstream_details(self):
        self.replies = [httpx.Response(401, json={"error": KEY + PRIVATE, "usage": {"total_tokens": 7}}),
                        reply("broken JSON " + PRIVATE, {"total_tokens": 13}),
                        httpx.ReadTimeout(PRIVATE), httpx.Response(429, text=PRIVATE + KEY)]
        final = self.prepare()[-1]
        self.assertIn("error", final)
        self.assertNotIn("paper", final)
        self.assertEqual(final["usage"], counters(1, 1, 7))
        for expected in (counters(1, 1, 13), counters(1), counters(1)):
            final = self.ask()[-1]
            self.assertIn("error", final)
            self.assertEqual(final["usage"], expected)
        self.assertEqual(len(self.calls), 4)

    def test_concurrent_questions_do_not_share_meter_or_events(self):
        # Hold both HTTP exchanges open on the same application event loop.
        both_started = asyncio.Event()

        async def overlap(body):
            if len(self.calls) == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), timeout=3)
            count = {"first": 17, "second": 43}[body["model"]]
            return reply(ANSWER, {"input_tokens": count, "output_tokens": 3})

        self.handler = overlap
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.ask, ("first", "second")))
        for events, model, count in zip(results, ("first", "second"), (17, 43)):
            expected = counters(1, 1, count + 3, count, 3)
            self.assertEqual(events[-1]["model"], model)
            self.assertEqual([event["usage"] for event in events], [counters(1), expected, expected])


if __name__ == "__main__":
    unittest.main()
