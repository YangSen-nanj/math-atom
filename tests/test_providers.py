"""Exercise the official Chat Completions presets without using a network."""
import json
from pathlib import Path
import unittest
from urllib.parse import quote
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from server.app import app
from server.providers import PROVIDERS, configure, describe


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TEX = (EXAMPLES / "two-theorems.tex").read_bytes()
EXPECTED = {
    "openai": ("api.openai.com", "/v1/chat/completions", "max_completion_tokens", "xhigh"),
    "deepseek": ("api.deepseek.com", "/chat/completions", "max_tokens", "max"),
    "glm": ("open.bigmodel.cn", "/api/paas/v4/chat/completions", "max_tokens", "max"),
    "kimi": ("api.moonshot.cn", "/v1/chat/completions", "max_completion_tokens", "max"),
    "doubao": ("ark.cn-beijing.volces.com", "/api/v3/chat/completions", "max_completion_tokens", "max"),
}


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def call(self, provider, **overrides):
        headers = {"x-atom-filename": "two-theorems.tex", "x-atom-key": "offline-only-123",
                   "x-atom-provider": provider, "x-atom-stream": "1",
                   "x-atom-effort": "max", "x-atom-timeout": "1200", **overrides}
        return self.client.post("/api/parse", headers=headers, content=TEX)

    def test_cost_estimates_exclude_the_shared_planner(self):
        response = self.client.post("/api/parse", headers={"x-atom-filename":"two-theorems.tex"}, content=TEX)
        estimates = response.json()["requestEstimates"]
        self.assertEqual(estimates, {"n1":1, "n2":1, "n3":1})

    def test_official_service_requests(self):
        providers = {p["id"]: p for p in self.client.get("/api/providers").json()}
        client_type = httpx.AsyncClient
        for name, (host, path, token_field, effort) in EXPECTED.items():
            with self.subTest(name=name):
                self.assertTrue(providers[name]["keyRequired"])
                self.assertIn("max", [e["value"] for e in providers[name]["efforts"]])
                calls = []

                def handle(request):
                    self.assertEqual((request.url.host, request.url.path), (host, path))
                    self.assertEqual(request.headers["authorization"], "Bearer offline-only-123")
                    body = json.loads(request.content)
                    self.assertEqual(body["model"], providers[name]["model"])
                    self.assertEqual(body["reasoning_effort"], effort)
                    self.assertEqual(body[token_field], 32768)
                    self.assertFalse("max_completion_tokens" in body and "max_tokens" in body)
                    self.assertEqual("thinking" in body, name not in ("openai", "kimi"))
                    self.assertNotIn("/no_think", body["messages"][0]["content"])
                    data = json.loads(body["messages"][1]["content"])
                    if data.get("task") == "structure":
                        calls.append("plan")
                        self.assertEqual(len(data["index"]), 3)
                        reply = {"mainIds": ["n2"], "secondaryIds": ["n3"], "overview": "研究稳定性与最优性。"}
                    elif data["task"] == "ask":
                        calls.append("ask")
                        reply = {"answer": "由**三角不等式**估计。"}
                    else:
                        calls.append("overview")
                        reply = {"summary": "结论摘录", "meaning": "### 关键点\n\n用 $x$ 表示误差。",
                                 "role": "给出主要估计。", "uses": []}
                    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)},
                                                                   "finish_reason": "stop"}]})

                def fake_client(**kwargs):
                    self.assertEqual(kwargs["timeout"], 1200)
                    return client_type(transport=httpx.MockTransport(handle), **kwargs)

                with patch("server.model.httpx.AsyncClient", fake_client):
                    response = self.call(name)
                    self.assertEqual(calls, ["plan", "overview", "overview", "overview"])
                    answer = self.client.post("/api/ask", headers={
                        "x-atom-provider": name, "x-atom-effort": "max", "x-atom-timeout": "1200",
                        "x-atom-key": "offline-only-123",
                    }, json={"selection": "Taking the absolute value."})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("offline-only", response.text)
                self.assertEqual(calls, ["plan", "overview", "overview", "overview", "ask"])
                events = [json.loads(row) for row in response.text.splitlines() if row]
                progress = [e["progress"] for e in events if "progress" in e]
                self.assertEqual(progress[0]["stage"], "structure")
                self.assertEqual(progress[-1]["completed"], progress[-1]["total"])
                self.assertEqual(progress[-1]["total"], 3)
                self.assertTrue(events[-1]["done"])
                nodes = [e["node"] for e in events if "node" in e]
                self.assertEqual({n["id"] for n in nodes}, {"n1", "n2", "n3"})
                self.assertIn("### 关键点\n", nodes[0]["meaning"])
                self.assertTrue(all("steps" not in node["modelFields"] for node in nodes))
                self.assertEqual(answer.status_code, 200)
                self.assertEqual(json.loads(answer.text), {
                    "makb": {"enabled": False, "hits": [], "version": ""},
                    "done": True, "model": providers[name]["model"], "answer": "由**三角不等式**估计。",
                })

    def test_budget_and_off_modes(self):
        for key in EXPECTED:
            meta = describe(key)
            for option in meta["efforts"]:
                effort = option["value"]
                opts = dict(provider=key, model=meta["model"], base_url=meta["url"], effort=effort)
                base = {"model": meta["model"], "temperature": 0.1, "max_tokens": 1300}
                first = configure(base, **opts)
                retry = configure(base, retry=True, **opts)
                self.assertGreater(retry[EXPECTED[key][2]], first[EXPECTED[key][2]])
                self.assertEqual(base["max_tokens"], 1300)
                if effort == "off":
                    if key == "openai":
                        self.assertEqual(first["reasoning_effort"], "none")
                    else:
                        self.assertEqual(first["thinking"]["type"], "disabled")
                        self.assertNotIn("reasoning_effort", first)
                if effort == "default":
                    self.assertNotIn("reasoning_effort", first)
                    self.assertNotIn("thinking", first)

    def test_invalid_settings_never_make_requests(self):
        with patch("server.app.enrich_paper") as task:
            for key in EXPECTED:
                self.assertEqual(self.call(key, **{"x-atom-key": ""}).status_code, 422)
            self.assertEqual(self.call("glm", **{"x-atom-effort": "off"}).status_code, 422)
            self.assertEqual(self.call("openai", **{"x-atom-scope": "invalid"}).status_code, 422)
            self.assertEqual(self.call("kimi", **{"x-atom-timeout": "0"}).status_code, 422)
            task.assert_not_awaited()

    def test_untrusted_endpoint_gets_no_service_flags(self):
        body = {"model": "deepseek-v4-pro", "max_tokens": 1500}
        self.assertEqual(configure(body, provider="openrouter", base_url=PROVIDERS["openrouter"][1],
                                   model=body["model"], effort="max"), body)

    def test_plan_header_excludes_client_metadata(self):
        with patch("server.app.enrich_paper") as task:
            task.side_effect = lambda paper, **kwargs: paper
            plan = {"mainIds": ["n2"], "secondaryIds": ["n3"], "overview": "示例"}
            data = quote(json.dumps({**plan, "unsafe": "no", "contributions": ["invented"]}))
            self.call("deepseek", **{"x-atom-node": "n2", "x-atom-plan": data})
            self.assertEqual(task.await_args.kwargs["structure"], plan)

    def test_six_cloud_presets_import_click_and_ask_without_metrics(self):
        """The focus workflow uses one selected service for all three operations."""
        from test_focus import ANSWER, DETAIL, SUM, rows, saved_plan

        names = {
            "openai": "gpt-5.4", "deepseek": "deepseek-v4-pro", "glm": "glm-5.4",
            "kimi": "kimi-k3.1-pro", "doubao": "doubao-seed-2-2-turbo-261215",
            "qwen": "qwen3.7-plus",
        }
        metadata = {p["id"]: p for p in self.client.get("/api/providers").json()}
        original = httpx.AsyncClient
        for name, model in names.items():
            with self.subTest(name=name):
                if name == "qwen":
                    target = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
                else:
                    target = "https://" + "".join(EXPECTED[name][:2])
                self.assertEqual(metadata[name]["model"], model)
                self.assertTrue(metadata[name]["keyRequired"])
                self.assertEqual(metadata[name]["url"] + "/chat/completions", target)
                calls = []
                key = "fake-local-presets-key"
                headers = {"x-atom-workflow": "focus", "x-atom-provider": name,
                           "x-atom-key": key, "x-atom-makb": "1", "x-atom-stream": "1"}
                file_headers = {**headers, "x-atom-filename": "two-theorems.tex"}

                def respond(req):
                    self.assertEqual(str(req.url), target)
                    self.assertEqual(req.headers.get("authorization"), "Bearer " + key)
                    self.assertNotIn(key.encode(), req.content)
                    self.assertNotIn(b"MAKB", req.content)
                    body = json.loads(req.content)
                    self.assertEqual(body["model"], model)
                    self.assertFalse(body.get("stream"))
                    self.assertEqual(body["response_format"], {"type": "json_object"})
                    if name == "qwen":
                        self.assertTrue(body["enable_thinking"])
                        self.assertLess(body["thinking_budget"], body["max_completion_tokens"])
                        self.assertNotIn("/no_think", body["messages"][0]["content"])
                    task = json.loads(body["messages"][1]["content"])["task"]
                    calls.append(task)
                    reply = {"structure": ANSWER, "detail": DETAIL, "ask": {"answer": "三角不等式。"}}[task]
                    return httpx.Response(200, json={
                        "choices": [{"finish_reason": "stop", "message": {
                            "content": json.dumps(reply), "reasoning_content": "private upstream data"}}],
                        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                    })

                def offline(**kwargs):
                    return original(transport=httpx.MockTransport(respond), **kwargs)

                with patch("httpx.AsyncClient", offline):
                    start = rows(self.client.post("/api/parse", content=TEX, headers={
                        **file_headers, "x-atom-prepare": "1"}))
                    paper = start[-1]["paper"]
                    self.assertEqual(paper["mapModel"], model)
                    self.assertEqual([n["summary"] for n in paper["nodes"]], list(SUM.values()))
                    prefix = json.dumps({**paper["sourceMap"], "plan": saved_plan(paper)}).encode()
                    clicked = rows(self.client.post("/api/parse", content=prefix + TEX, headers={
                        **file_headers, "x-atom-context": str(len(prefix)), "x-atom-node": "n2"}))
                    self.assertEqual([e["node"]["meaning"] for e in clicked if "node" in e], [DETAIL["meaning"]])
                    asked = rows(self.client.post("/api/ask", headers=headers,
                                                  json={"selection": "How does the bound follow?"}))
                self.assertEqual(asked[-1]["answer"], "三角不等式。")
                self.assertFalse(asked[-1]["makb"]["enabled"])
                self.assertEqual(calls, ["structure", "detail", "ask"])
                events = start + clicked + asked
                self.assertFalse(any("usage" in e for e in events))
                self.assertNotIn("private upstream data", str(events))
                self.assertNotIn(key, str(events))

    def test_dashscope_non_streaming_thinking_and_json(self):
        service = describe("qwen")
        self.assertIn("千问", service["name"])
        self.assertEqual(service["defaultEffort"], "max")
        options = {e["value"] for e in service["efforts"]}
        self.assertEqual(options, {"max", "high", "low", "off", "default"})
        for effort in options:
            with self.subTest(effort=effort):
                opts = dict(provider="qwen", model=service["model"], base_url=service["url"], effort=effort)
                payload = {"model": service["model"], "response_format": {"type": "json_object"},
                           "max_tokens": 3000, "temperature": 0.1}
                body = configure(payload, **opts)
                self.assertFalse(body["stream"])
                self.assertFalse({"thinking", "reasoning_effort", "extra_body", "temperature", "max_tokens"} & body.keys())
                self.assertEqual(body["response_format"], payload["response_format"])
                self.assertLess(body["max_completion_tokens"],
                                configure(payload, retry=True, **opts)["max_completion_tokens"])
                if effort == "default":
                    self.assertNotIn("enable_thinking", body)
                else:
                    self.assertEqual(body["enable_thinking"], effort != "off")
                if effort in ("off", "default"):
                    self.assertNotIn("thinking_budget", body)
                else:
                    self.assertGreaterEqual(body["max_completion_tokens"] - body["thinking_budget"], 4096)
        # Older manually selected Plus models do not accept JSON mode while thinking.
        legacy = {"model": "qwen-plus", "response_format": {"type": "json_object"}}
        opts = dict(provider="qwen", model=legacy["model"], base_url=service["url"])
        self.assertNotIn("response_format", configure(legacy, effort="high", **opts))
        self.assertIn("response_format", configure(legacy, effort="off", **opts))
        for overrides in ({"x-atom-key": ""}, {"x-atom-effort": "invalid"}):
            self.assertEqual(self.call("qwen", **overrides).status_code, 422)
