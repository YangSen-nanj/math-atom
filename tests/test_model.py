"""Model contract tests. Never contact a live service."""
import asyncio
import json
import os
import unittest
from copy import deepcopy
from unittest.mock import patch

import httpx

from server import model

KEY = "sk-PRIVATE-example"
BASE = "http://localhost:11434/v1/"
DEEPSEEK = "https://api.deepseek.com/v1"


def sample():
    main = {
        "id": "main", "label": "定理 1", "kind": "theorem", "title": "主定理",
        "statement": "给定正数 $x$，则 $x^2 > 0$。", "summary": "本地摘要",
        "meaning": "", "role": "", "assumptions": ["$x>0$"],
        "dependencies": ["lem"], "external": ["method"],
        "proof": [
            {"type": "text", "text": "用引理 2 和 [AB, Theorem 1] 的结论。方法借鉴 [CD]。由 (1) 得"},
            {"type": "equation", "number": "2",
             "lines": [{"tex": "x^2 = xx", "trivial": True}, {"tex": ">0"}]},
        ],
    }
    lemma = {
        "id": "lem", "label": "引理 2", "kind": "lemma", "title": "辅助结论",
        "statement": "对正数成立。", "summary": "本地摘要", "meaning": "", "role": "",
        "assumptions": [], "dependencies": [], "external": [],
        "proof": [{"type": "text", "text": "此引理用于定理 1。"},
                  {"type": "equation", "number": "1", "definition": True, "lines": [{"tex": "y:=x"}]}],
    }
    return {
        "nodes": [lemma, main], "title": "一篇论文", "mainId": "main",
        "structure": {"mainIds": ["main"], "secondaryIds": [], "overview": "本文研究正数。", "source": "local"},
        "references": [{"id": "result", "label": "[AB]", "title": "外部定理"},
                       {"id": "method", "label": "[CD]", "title": "另一篇论文"}]
    }


def response(obj):
    return httpx.Response(200, json={"choices": [{"message": {
        "content": obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False),
    }}]})


async def run(handler, paper=None, key=KEY, url=BASE, model_id="qwen3:8b", **options):
    client = httpx.AsyncClient

    def mock_client(**options):
        return client(transport=httpx.MockTransport(handler), **options)

    paper = paper or sample()
    options.setdefault("structure", paper["structure"])  # Unit tests skip the independent planner by default.
    with patch.object(model.httpx, "AsyncClient", mock_client):
        return await model.enrich_paper(
            paper, base_url=url, model=model_id, api_key=key, **options,
        )


class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_main_theorem_does_not_require_a_proof_synopsis(self):
        paper = sample()
        result = {"summary": "正数的平方严格为正。", "meaning": "两个正数的乘积仍为正。", "uses": []}
        out = await run(lambda _: response(result), paper, node_id="main")
        self.assertEqual(out["warnings"], [])
        main = out["nodes"][1]
        self.assertEqual(main["modelFields"], ["summary", "meaning"])
        self.assertEqual(main["proof"], paper["nodes"][1]["proof"])

    async def test_deepseek_budget_and_longer_context(self):
        paper = sample()
        paper["nodes"][1]["proof"][0]["text"] += "论证" * 3400 + "最后一步。"
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return response({
                "summary": "简短结论", "meaning": "解释条件。\n再解释结论。", "role": "证明思路",
                "steps": [{"id": "S1", "explanation": "由两正数相乘仍为正得出。"}],
            })

        with patch.dict(os.environ, {"MATH_ATOM_DEEPSEEK_THINKING": ""}):
            out = await run(handler, paper, url=DEEPSEEK, model_id="deepseek-v4-pro", node_id="main")
        self.assertEqual(len(requests), 1)
        payload = requests[0]
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertNotIn("temperature", payload)
        self.assertEqual(payload["max_tokens"], 16384)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertNotIn("/no_think", payload["messages"][0]["content"])
        self.assertIn('"summary"', payload["messages"][0]["content"])
        current = json.loads(payload["messages"][1]["content"])["current"]
        self.assertIn("最后一步。", current["proof"][0])
        self.assertEqual(current["proofStatus"], "available")
        self.assertEqual(out["warnings"], [])
        self.assertEqual(out["nodes"][1]["modelFields"], ["summary", "meaning", "role"])
        self.assertEqual(out["nodes"][1]["proof"], paper["nodes"][1]["proof"])
        self.assertNotIn("stepIds", current)
        self.assertFalse(any("id" in row for b in current["proof"] if isinstance(b, dict)
                             for row in b["lines"]))
        self.assertEqual(out["nodes"][1]["meaning"], "解释条件。\n再解释结论。")

    async def test_thinking_override_is_scoped_to_official_service(self):
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return response({"meaning": "这是直观理解。"})

        with patch.dict(os.environ, {"MATH_ATOM_DEEPSEEK_THINKING": "disabled"}):
            await run(handler, url=DEEPSEEK, model_id="deepseek-v4-pro", node_id="main")
            await run(handler, url=BASE, model_id="deepseek-v4-pro", node_id="main")
            await run(handler, url=BASE, node_id="main")
        official, proxy, local = requests
        self.assertEqual(official["thinking"], {"type": "disabled"})
        self.assertTrue(2048 <= official["max_tokens"] <= 6144)
        self.assertNotIn("thinking", proxy)
        self.assertNotIn("thinking", local)
        self.assertIn("/no_think", local["messages"][0]["content"])
        self.assertEqual(local["max_tokens"], 1500)

    async def test_only_truncation_is_retried_once(self):
        for finish, content, reasoning, diagnostic in [
            ("length", "", KEY, "推理阶段已截断"),
            ("length", '{"summary":', KEY, "输出被截断"),
            ("stop", None, KEY, "没有最终答案"),
            ("stop", "   ", "", "空白正文"),
            ("stop", '{"meaning":' + KEY, "", "不是有效的 JSON"),
            ("stop", "{}", "", "没有可采用"),
            ("content_filter", "", "", "拒绝生成"),
        ]:
            with self.subTest(diagnostic=diagnostic):
                requests, completed = [], []

                def handler(request):
                    requests.append(request)
                    message = {"content": content, "reasoning_content": reasoning}
                    return httpx.Response(200, json={"choices": [{"finish_reason": finish, "message": message}]})

                out = await run(handler, url=DEEPSEEK, model_id="deepseek-v4-pro",
                                node_id="lem", on_node=completed.append)
                self.assertEqual(len(requests), 2 if finish == "length" else 1)
                self.assertEqual(completed, [])
                self.assertEqual(out["nodes"], sample()["nodes"])
                self.assertTrue(out["warnings"][0].startswith("引理 2 "))
                self.assertIn(diagnostic, out["warnings"][0])
                self.assertNotIn(KEY, str(out))

    async def test_only_steps_does_not_relabel_local_meaning(self):
        paper = sample()
        main = paper["nodes"][1]
        main["meaning"] = "保留原文摘录。"
        result = {
            "meaning": main["meaning"],
            "steps": [{"id": "S1", "explanation": "正数之积为正。"}],
        }
        events = []
        out = await run(lambda _: response(result), paper, node_id="main", on_node=events.append)
        self.assertEqual(events, [])
        self.assertEqual(out["nodes"][1]["proof"], main["proof"])
        self.assertEqual(out["nodes"][1]["meaning"], main["meaning"])
        self.assertIn("定理 1", out["warnings"][0])
        self.assertIn("没有可采用", out["warnings"][0])

    async def test_missing_proof_does_not_authorize_invented_steps_or_premises(self):
        paper = sample()
        main = paper["nodes"][1]
        main["statement"] = "由 [AB] 的结论得出。"
        main["proof"] = []

        def handler(request):
            messages = json.loads(request.content)["messages"]
            self.assertIn("没有可读的证明", messages[0]["content"])
            current = json.loads(messages[1]["content"])["current"]
            self.assertEqual(current["proofStatus"], "missing")
            self.assertEqual(current["proof"], [])
            return response({
                "meaning": "结论的直观解释。", "summary": "结论", "role": "编造的证明方法",
                "assumptions": ["捏造的假设"], "steps": [{"id": "S1", "explanation": "猜测"}],
                "uses": [{"target": "R1", "kind": "premise", "quote": main["statement"]}],
            })

        out = await run(handler, paper, node_id="main")
        annotated = out["nodes"][1]
        self.assertEqual(annotated["modelFields"], ["summary", "meaning"])
        self.assertIn("没有可读的证明", out["warnings"][0])
        for name in ("assumptions", "proof", "external", "dependencies", "role"):
            self.assertEqual(annotated[name], main[name])

    async def test_pdf_damage_and_unreadable_glyphs(self):
        paper = sample()
        main = paper["nodes"][1]
        main["pdfLayoutLoss"] = True
        main["statement"] += "\ue888"
        main["proof"].append({"type": "equation", "lines": [{"tex": "\U000f0010"}]})
        main["proof"].append({"type": "equation", "rawLayout": "?", "lines": [{"tex": "ambiguous"}]})
        paper["nodes"][0]["statement"] = "另一条\ue505。"

        def handler(request):
            prompt = json.loads(request.content)["messages"][1]["content"]
            current = json.loads(prompt)["current"]
            self.assertIn("上下标", current["sourceNote"])
            self.assertEqual(current["proofStatus"], "partial")
            self.assertNotIn("ambiguous", prompt)
            self.assertFalse(model._BAD_GLYPH.search(prompt))
            return response({"meaning": "可读部分。"})

        out = await run(handler, paper, node_id="main")
        self.assertEqual(out["nodes"][1]["statement"], main["statement"])
        main["statement"] = "\ue444\U000f0111\ufffd"
        out = await run(lambda _: self.fail("unreadable"), paper, node_id="main")
        self.assertIn("未调用模型", out["warnings"][0])
        main["statement"] = ""  # The PDF sanitizer may already have removed every glyph.
        out = await run(lambda _: self.fail("unreadable"), paper, node_id="main")
        self.assertIn("未调用模型", out["warnings"][0])

    async def test_statement_formula_links_and_background_context(self):
        paper = sample()
        lemma, main = paper["nodes"]
        lemma["statementEquations"] = ["4.20"]
        main["leadIn"] = "我们借鉴 [CD] 的构造。"
        main["external"] = []
        main["equationDependencies"] = [{"target": "lem", "source": "statement", "number": "4.20"}]

        def handler(request):
            current = json.loads(json.loads(request.content)["messages"][1]["content"])["current"]
            self.assertEqual(current["leadIn"], main["leadIn"])
            self.assertEqual(current["equationDependencies"], [
                {"target": "T2", "source": "statement", "number": "4.20"}])
            return response({
                "uses": [{"target": "R2", "kind": "premise", "quote": main["leadIn"]}],
                "steps": [{"id": "S1", "explanation": "代入式 (4.20) 得到所求。", "refs": ["4.20", "9.9"]}],
            })

        out = await run(handler, paper, node_id="main")
        self.assertEqual(out["nodes"][1]["external"], [])
        self.assertEqual(out["nodes"][1]["proof"], main["proof"])

    async def test_one_node_keeps_main_and_context(self):
        paper = sample()
        original = deepcopy(paper)
        requests, completed = [], []

        def handler(request):
            data = json.loads(json.loads(request.content)["messages"][1]["content"])
            requests.append(data)
            return response({"summary": "辅助结论", "meaning": "辅助结论的含义。", "role": "为 T1 提供依据。"})

        out = await run(handler, paper, node_id="lem", on_node=completed.append)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["mainId"], "T1")
        self.assertEqual(requests[0]["current"]["id"], "T2")
        self.assertEqual(requests[0]["current"]["rank"], "supporting")
        self.assertEqual(requests[0]["current"]["usedBy"], ["定理 1"])
        self.assertEqual(requests[0]["nodeTask"]["label"], "引理 2")
        self.assertEqual(requests[0]["nodeTask"]["source"], original["nodes"][0]["statement"])
        self.assertIn(original["nodes"][1]["statement"], requests[0]["main"])
        self.assertEqual(out["mainId"], "main")
        self.assertEqual(out["warnings"], [])
        self.assertEqual(out["nodes"][0]["role"], "为 定理 1 提供依据。")
        self.assertTrue(out["nodes"][0]["modelAnnotated"])
        self.assertEqual(completed, [out["nodes"][0]])
        self.assertEqual(out["nodes"][1], original["nodes"][1])
        self.assertEqual(paper, original)

    async def test_invalid_node_never_calls_provider(self):
        for key in ("missing", ""):
            with self.assertRaises(ValueError):
                await run(lambda _: self.fail("unexpected call"), node_id=key)

    async def test_callback_after_each_success_and_none_on_failure(self):
        events = []

        def handler(request):
            data = json.loads(json.loads(request.content)["messages"][1]["content"])
            events.append(data["current"]["id"])
            return response({"summary": "摘要"})

        def observe(node):
            self.assertTrue(node["modelAnnotated"])
            events.append(node["id"])

        await run(handler, on_node=observe)
        self.assertEqual(events, ["T1", "main", "T2", "lem"])
        events.clear()
        out = await run(lambda _: response({}), node_id="main", on_node=observe)
        self.assertEqual(events, [])
        self.assertNotIn("0/2", str(out["warnings"]))

    async def test_bound_chain_definitions_and_temporary_aliases(self):
        paper = sample()
        main = paper["nodes"][1]
        main["statement"] = r"记 $f_\star=\min_x f(x)$，$\Delta_k=f(x_k)-f_\star$。"
        main["proof"][1]["lines"] = [
            {"tex": r"\Delta_{k+1}=f(x_{k+1})-f_\star"},
            {"tex": r"\le \Delta_k-c\Delta_k"},
            {"tex": r"=(1-c)\Delta_k"},
        ]

        def handler(request):
            data = json.loads(json.loads(request.content)["messages"][1]["content"])
            lines = data["current"]["proof"][1]["lines"]
            self.assertNotIn("id", lines[0])
            self.assertEqual(lines[-1]["bound"], r"\Delta_{k+1} \le")
            return response({
                "role": "利用引理 2（T2），保留数学记号 $T2$。",
                "steps": [
                    {"id": "S1", "explanation": "由引理2（T2）和 R1 得到不等式。"},
                    {"id": "S2", "explanation": r"化简得 $\Delta_{k+1} = (1-c)\Delta_k$。"},
                ],
            })

        out = await run(handler, paper, node_id="main")
        self.assertEqual(out["nodes"][1]["role"], "利用引理 2，保留数学记号 $T2$。")
        self.assertEqual(out["nodes"][1]["proof"], main["proof"])

    async def test_provenance_and_equations(self):
        paper = sample()
        original = deepcopy(paper)
        called = []

        def handler(request):
            self.assertEqual(str(request.url), BASE + "chat/completions")
            self.assertEqual(request.headers["authorization"], f"Bearer {KEY}")
            self.assertNotIn(KEY.encode(), request.content)
            payload = json.loads(request.content)
            current = json.loads(payload["messages"][1]["content"])["current"]
            called.append(current["id"])
            if current["id"] == "T2":
                self.assertNotIn("id", current["proof"][1]["lines"][0])
                return response({
                    "summary": "引理的结论", "meaning": "引理的含义。", "role": "提供依据。",
                    "uses": [{"target": "T1", "quote": "此引理用于定理 1。", "kind": "premise"}],
                })
            self.assertNotIn("id", current["proof"][1]["lines"][0])
            self.assertNotIn("stepIds", current)
            return response({
                "id": "fake", "statement": "伪造陈述", "proof": [], "dependencies": [],
                "summary": "正数的平方为正。", "meaning": "直观含义。", "role": "证明思路。",
                "uses": [
                    {"target": "R1", "kind": "premise", "quote": "用引理 2 和 [AB, Theorem 1] 的结论。"},
                    {"target": "R2", "kind": "method", "quote": "方法借鉴 [CD]。"},
                    {"target": "R2", "kind": "premise", "quote": "由 [CD] 的定理得到"},
                    {"target": "R2", "kind": "premise", "quote": "用引理 2 和 [AB, Theorem 1] 的结论。"},
                    {"target": "T99", "kind": "premise", "quote": "由 (1) 得"},
                ],
                "steps": [
                    {"id": "S1", "explanation": "由 (1) 得两因子均为正。", "refs": ["2", "1", "999", {}]},
                    {"id": "S2", "explanation": "不得出现"},
                ],
            })

        out = await run(handler, paper)
        self.assertEqual(called, ["T1", "T2"])
        self.assertEqual(out["warnings"], [])
        self.assertEqual(out["modelUsed"], "qwen3:8b")
        self.assertEqual(paper, original)
        lemma, main = out["nodes"]
        self.assertEqual(lemma["dependencies"], [])  # A cycle would contradict the current graph.
        self.assertEqual(main["dependencies"], ["lem"])
        self.assertEqual(main["external"], ["result"])
        self.assertEqual(main["modelEvidence"][1]["quote"], "方法借鉴 [CD]。")
        self.assertEqual(main["statement"], original["nodes"][1]["statement"])
        self.assertEqual(main["summary"], "正数的平方为正。")
        self.assertEqual(main["proof"][0], original["nodes"][1]["proof"][0])
        lines = main["proof"][1]["lines"]
        self.assertNotIn("explanation", lines[0])
        self.assertEqual(lines[1]["tex"], ">0")
        self.assertNotIn("explanation", lines[1])

    async def test_citation_inside_local_proposition(self):
        paper = sample()
        lemma, main = paper["nodes"]
        lemma.update(kind="proposition", label="命题 2", external=["result"])
        quote = "用命题 2（转述自 [AB]）得出结论。"
        main["proof"][0]["text"] = quote
        main["external"] = []
        out = await run(lambda _: response({
            "summary": "摘要",
            "uses": [{"target": "R1", "quote": quote, "kind": "premise"}],
        }), paper)
        self.assertEqual(out["nodes"][1]["external"], [])
        self.assertEqual(out["nodes"][1]["dependencies"], ["lem"])
        self.assertEqual(out["nodes"][0]["external"], ["result"])

    async def test_tiny_model_rewritten_formula_is_ignored(self):
        paper = sample()
        result = {"summary": "错误的公式 $x^2 = 0$。", "role": "使用正数乘积的性质。",
                  "steps": [{"id": "S1", "explanation": "所以 x = 0。"}]}
        out = await run(lambda _: response(result), paper, model_id="qwen3:0.6b")
        self.assertEqual(out["nodes"][1]["summary"], "本地摘要")
        self.assertEqual(out["nodes"][1]["proof"], paper["nodes"][1]["proof"])
        self.assertEqual(out["nodes"][1]["role"], result["role"])
        self.assertIn("小模型", str(out["warnings"]))

    async def test_ignores_uncertain_pdf_formula_and_method_only_citation(self):
        paper = sample()
        main = paper["nodes"][1]
        main["external"] = []
        main["proof"][1]["rawLayout"] = "x  2"
        result = {
            "summary": "摘要",
            "uses": [{"target": "R2", "kind": "premise", "quote": "方法借鉴 [CD]。"},
                     {"target": "R2", "kind": "premise", "quote": "[CD]"}],
            "steps": [{"id": "S1", "explanation": "误读"}],
        }
        out = await run(lambda _: response(result), paper)
        self.assertEqual(out["nodes"][1]["external"], [])
        self.assertEqual(out["nodes"][1]["proof"], main["proof"])

    async def test_unusable_json_and_malformed_fields(self):
        for invalid in ["garbage", "[]", {"summary": [], "uses": [3, {"kind": ["a"]}],
                                          "steps": [{"id": {}, "tex": "bad"}]}]:
            with self.subTest(response=invalid):
                out = await run(lambda _: response(invalid))
                self.assertNotIn("modelUsed", out)
                self.assertEqual(out["nodes"], sample()["nodes"])
                self.assertTrue(out["warnings"])

    async def test_older_server_without_json_mode(self):
        def handler(request):
            self.assertNotIn("authorization", request.headers)
            if "response_format" in json.loads(request.content):
                return httpx.Response(422)
            return response('<think>hidden</think>\n\x60\x60\x60json\n{"summary":"摘要"}\n\x60\x60\x60')

        out = await run(handler, key="")
        self.assertEqual(out["nodes"][0]["summary"], "摘要")
        self.assertNotIn("hidden", str(out))

    async def test_errors_and_credentials_do_not_leak(self):
        for status in [303, 401, 429, 500]:
            out = await run(lambda _: httpx.Response(status, text=KEY, headers={"location": "https://example.com"}))
            self.assertTrue(out["warnings"])
            self.assertNotIn(KEY, str(out))
            self.assertNotIn("modelUsed", out)
        out = await run(lambda _: response({"summary": KEY}))
        self.assertNotIn(KEY, str(out))

    async def test_timeout_keeps_previous_nodes(self):
        responses = [response({"summary": "已完成"})]

        async def handler(_):
            if responses:
                return responses.pop()
            await asyncio.sleep(5)

        out = await run(handler, timeout=0.02)
        self.assertEqual(out["nodes"][1]["summary"], "已完成")
        self.assertEqual(out["nodes"][0]["summary"], "本地摘要")
        self.assertIn("超时", str(out["warnings"]))
        self.assertIn("引理 2", out["warnings"][-2])


def input_data(request):
    return json.loads(json.loads(request.content)["messages"][1]["content"])


def overview():
    return response({"summary": "主结论", "meaning": "**含义**\n\n这里给出适用范围。", "role": "用作后续估计。"})


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_plan_first_full_order_and_cached_node(self):
        paper = sample()
        extra = {**deepcopy(paper["nodes"][1]), "label": "定理 3", "id": "other", "title": "另一结果",
                 "dependencies": [], "external": [], "proof": []}
        paper["nodes"].append(extra)
        paper["structure"]["secondaryIds"] = ["other"]
        calls, events = [], []

        def handler(request):
            data = input_data(request)
            if data["task"] == "structure":
                calls.append("structure")
                self.assertCountEqual(data["index"], ["lem", "main", "other"])
                return response({"mainIds": ["other"], "secondaryIds": ["main"], "overview": "两个定理协作。"})
            self.assertEqual(data["structure"]["overview"], "两个定理协作。")
            calls.append((data["task"], data["current"]["id"]))
            self.assertNotIn("stepIds", data["current"])
            return overview()

        result = await run(handler, paper, structure=None, on_event=events.append)
        self.assertEqual(calls, ["structure", ("overview", "T1"), ("overview", "T2"), ("overview", "T3")])
        self.assertEqual(result["mainId"], "other")
        self.assertEqual(paper["mainId"], "main")
        self.assertEqual(events[1]["structure"]["source"], "model")
        self.assertEqual(events[1]["mainId"], "other")
        self.assertTrue(result["nodes"][0]["modelAnnotated"])
        self.assertEqual(events[-1]["stage"], "complete")
        self.assertEqual((events[-1]["completed"], events[-1]["total"]), (3, 3))
        self.assertEqual([e["completed"] for e in events[1:]], [0, 0, 1, 2, 3])
        calls.clear()
        single = await run(handler, paper, structure=result["structure"], node_id="lem")
        self.assertEqual(calls, [("overview", "T3")])
        self.assertEqual(single["mainId"], "other")

    async def test_invalid_plan_cannot_inject_nodes_or_block_later_calls(self):
        def handler(request):
            if input_data(request)["task"] == "structure":
                return response({"mainIds": ["not-in-paper"], "overview": "不要采纳"})
            return overview()

        result = await run(handler, structure={"mainIds": ["bogus"], "overview": "无效"}, node_id="lem")
        self.assertEqual(result["mainId"], "main")
        self.assertNotIn("不要采纳", str(result))
        self.assertEqual(result["nodes"][0]["summary"], "主结论")
        self.assertIn("核验", result["warnings"][0])

    async def test_no_node_cap_and_failed_node_is_isolated(self):
        paper = sample()
        for i in range(20):
            node = {**deepcopy(paper["nodes"][0]), "id": f"lem{i}", "label": f"引理 {i+3}"}
            paper["nodes"].append(node)
            paper["nodes"][1]["dependencies"].append(node["id"])
        calls = []

        def handler(request):
            data = input_data(request)
            calls.append((data["current"]["id"], data["task"]))
            if data["current"]["id"] == "T5":
                return httpx.Response(500, text=KEY)
            self.assertEqual(data["task"], "overview")
            return overview()

        result = await run(handler, paper)
        self.assertEqual(calls[:3], [("T1", "overview"), ("T2", "overview"), ("T3", "overview")])
        self.assertEqual(len(calls), 22)
        self.assertEqual(calls[-1], ("T22", "overview"))
        self.assertEqual(sum(n.get("modelAnnotated", False) for n in result["nodes"]), 21)
        self.assertIn("HTTP 500", str(result["warnings"]))
        self.assertNotIn(KEY, str(result))

    async def test_long_proof_is_excerpted_only_for_overview_and_never_changed(self):
        paper = sample()
        main = paper["nodes"][1]
        main["proof"][0]["text"] = "原文" * 9000 + "代入式 (1)。"
        main["proof"][1]["lines"] = [{"tex": f"x_{i} > 0"} for i in range(10)]
        model.attach_estimates(paper)
        self.assertNotIn("stepTargets", paper)
        self.assertEqual(paper["requestEstimates"], {"lem": 1, "main": 1})
        events, snapshots, calls = [], [], []

        def handler(request):
            data = input_data(request)
            calls.append(data["task"])
            current = data["current"]
            self.assertEqual(current["proofStatus"], "partial")
            self.assertNotIn("stepIds", current)
            return overview()

        result = await run(handler, paper, node_id="main", on_event=events.append, on_node=snapshots.append)
        self.assertEqual(calls, ["overview"])
        self.assertEqual(len(snapshots), 1)
        self.assertNotIn("steps", snapshots[0]["modelFields"])
        self.assertEqual(snapshots[0]["proof"], main["proof"])
        self.assertEqual([e["stage"] for e in events], ["structure", "overview", "complete"])
        self.assertEqual((events[-1]["completed"], events[-1]["total"]), (1, 1))
        self.assertEqual(result["nodes"][1]["proof"], main["proof"])

    async def test_truncated_response_retries_with_compact_prompt_and_provider_budget(self):
        paper = sample()
        paper["nodes"][0]["proof"][0]["text"] += "很长的上下文。" * 500
        calls, events = [], []

        def handler(request):
            calls.append(json.loads(request.content))
            if len(calls) == 1:
                return httpx.Response(200, json={"choices": [
                    {"message": {"reasoning_content": KEY}, "finish_reason": "length"}]})
            return overview()

        result = await run(handler, paper, url="https://api.openai.com/v1", provider="openai",
                           effort="high", model_id="gpt-5.4", node_id="lem", on_event=events.append)
        self.assertEqual(len(calls), 2)
        self.assertGreater(calls[1]["max_completion_tokens"], calls[0]["max_completion_tokens"])
        self.assertLess(len(calls[1]["messages"][1]["content"]), len(calls[0]["messages"][1]["content"]))
        self.assertNotIn("/no_think", str(calls))
        self.assertEqual([e["stage"] for e in events], ["structure", "overview", "retry", "complete"])
        self.assertEqual(events[-1]["completed"], 1)
        self.assertNotIn(KEY, str(events))
        self.assertTrue(result["nodes"][0]["modelAnnotated"])

    async def test_pdf_rows_get_context_notes_not_invented_formulas(self):
        paper = sample()
        block = paper["nodes"][1]["proof"][1]
        block["rawLayout"] = "   2\na = b\n  ≤ c"
        block["lines"] = [
            {"tex": "a = b", "relation": "=", "rawRow": 1, "refs": ["1", "standalone"]},
            {"tex": "≤ c", "relation": "≤", "rawRow": 2},
        ]

        def handler(request):
            data = input_data(request)
            lines = data["current"]["proof"][1]["lines"]
            self.assertTrue(all(r["contextOnly"] and "tex" not in r for r in lines))
            self.assertEqual(lines[0]["refs"], ["1", "standalone"])
            return overview()

        out = await run(handler, paper, node_id="main")
        self.assertEqual(out["nodes"][1]["proof"][1], block)

    async def test_cancel_propagates_without_retry_or_completion(self):
        calls, events = [], []

        async def handler(request):
            calls.append(request)
            raise asyncio.CancelledError()

        with self.assertRaises(asyncio.CancelledError):
            await run(handler, on_event=events.append)
        self.assertEqual(len(calls), 1)
        self.assertNotEqual(events[-1]["stage"], "complete")

    async def test_multiline_display_and_markdown_survive_json(self):
        display = (
            "先由**定义**展开，再使用正性。\n\n$$\n"
            "\\begin{aligned}\n"
            "x^2 &= x \\cdot x \\\\\n"
            "&> 0\n"
            "\\end{aligned}\n"
            "$$\n\n式 (1) 说明了所用条件。"
        )
        out = await run(lambda _: response({
            "meaning": display, "steps": [{"id": "S1", "explanation": display}],
        }), node_id="main")
        self.assertNotIn("explanation", out["nodes"][1]["proof"][1]["lines"][1])
        self.assertEqual(out["nodes"][1]["meaning"], display)
        for broken in ["$$\nx=\nabla f\n$$", "$x=\nabla f$", r"$\frac{1}{x$", "$$x = \frac{1}{x}$$",
                       r"$$\begin{aligned}x=y\end{array}$$", "$x_1"]:
            self.assertEqual(model._narration(broken, 1000, False, {}), "")

    async def test_wrong_model_or_permissions_abort_the_whole_queue(self):
        for code in (400, 401, 402, 403, 404, 422, 429):
            requests = []

            def handler(request):
                requests.append(request)
                return httpx.Response(code, text="upstream details: " + KEY)

            out = await run(handler, structure=None, provider="deepseek", model_id="deepseek-v4-pro", url=DEEPSEEK)
            self.assertEqual(len(requests), 1, code)
            self.assertTrue(out["warnings"])
            self.assertNotIn(KEY, str(out))

    async def test_local_planner_compacts_large_paper_without_losing_ids(self):
        paper = sample()
        for i in range(100):
            paper["nodes"].append({
                **paper["nodes"][0], "id": f"n{i}", "label": f"引理 {i + 3}",
                "summary": "很长的结论。" * 80, "statement": "很多公式和原文。" * 40,
            })
        full = model._planner_input(paper, local=False, compact=False)
        local = model._planner_input(paper, local=True, compact=False)
        self.assertLess(len(local), len(full))
        self.assertEqual(set(json.loads(local)["index"]), {n["id"] for n in paper["nodes"]})
