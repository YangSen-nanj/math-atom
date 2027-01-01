"""Focus workflow tests. All model responses are served by an offline transport."""
from hashlib import sha256
import json
import shutil
from unittest import TestCase, skipUnless
from unittest.mock import patch
from urllib.parse import quote

import httpx
from fastapi.testclient import TestClient
from server.app import app
from test_reading import FORMAL, EXAMPLES, INFORMAL, PLAN, RANGE_PLAN, informal_results

KEY = "offline-example-token"
LOCAL = {"x-atom-workflow": "focus", "x-atom-filename": "example.tex"}
MODEL = {"x-atom-provider": "deepseek", "x-atom-key": KEY, "x-atom-stream": "1",
         "x-atom-metrics": "1", "x-atom-makb": "1"}
DETAIL = {"meaning": "各分量的误差即使同号，均值偏差仍然受上界控制。",
          "role": "这是全文的主要稳定性结论，给出了分量误差向平均值传递的定量上界。",
          "summary": "不应该重写结论。", "uses": [], "dependencies": ["n404"]}
SUM = {"n1": "和的绝对值不超过各项绝对值的和。",
       "n2": "单项误差至多为 $\\varepsilon$ 时，均值的误差至多为 $\\varepsilon$。",
       "n3": "均值唯一地最小化平方偏差之和。"}
ANSWER = {"mainIds": PLAN["mainIds"], "secondaryIds": PLAN["secondaryIds"], "summaries": SUM}


def saved_plan(paper):
    return {k:paper["structure"][k] for k in ("mainIds", "secondaryIds", "overview")}


def rows(r):
    assert r.status_code == 200, r.text[:250]
    return [json.loads(s) for s in r.text.splitlines() if s]


class FocusTests(TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.calls = []
        self.bodies = []
        self.replies = []
        original = httpx.AsyncClient

        def respond(request):
            assert request.headers["authorization"] == "Bearer " + KEY
            body = json.loads(request.content)
            prompt = json.loads(body["messages"][1]["content"])
            self.bodies.append(body)
            self.calls.append(prompt)
            answer = self.replies.pop(0)
            if callable(answer):
                answer = answer(prompt)
            if isinstance(answer, httpx.Response):
                return answer
            text = answer if isinstance(answer, str) else json.dumps(answer)
            return httpx.Response(200, json={
                "choices": [{"message": {"content": text, "reasoning_content": "private reasoning"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50}})

        self.enterContext(patch("httpx.AsyncClient", lambda **kwargs:
                                original(transport=httpx.MockTransport(respond), **kwargs)))

    def tearDown(self):
        self.assertEqual(self.replies, [])
        self.assertNotIn("MAKB", str(self.bodies))
        self.assertNotIn(KEY, str(self.bodies))

    def tasks(self):
        return [p["task"] for p in self.calls]

    def submit(self, data=FORMAL, *, context=None, model=False, **headers):
        if context is not None:
            blob = json.dumps(context, ensure_ascii=False).encode(errors="backslashreplace")
            data = blob + data
            headers["x-atom-context"] = str(len(blob))
        r = self.client.post("/api/parse", headers={**LOCAL, **(MODEL if model else {}), **headers},
                             content=data)
        self.assertNotIn(KEY, r.text)
        self.assertNotIn("private reasoning", r.text)
        return r

    def prepare(self, *answers, data=FORMAL, **headers):
        self.replies.extend(answers or [ANSWER])
        response = self.submit(data, model=True, **{"x-atom-prepare": "1", **headers})
        events = rows(response)
        self.assertFalse(any("node" in row or "paper" in row for row in events[:-1]))
        self.progress = [e["progress"] for e in events if "progress" in e]
        return events[-1]

    def test_combined_map_and_summary_once_then_one_click(self):
        end = self.prepare()
        self.assertEqual(self.tasks(), ["structure"])
        self.assertEqual(self.bodies[0]["model"], "deepseek-v4-pro")
        self.assertEqual(self.calls[0]["summaryIds"], list(SUM))
        self.assertNotIn("overview", self.calls[0]["request"])
        self.assertNotIn("overview", self.calls[0])
        p = end["paper"]
        self.assertEqual(p["mainId"], "n2")
        self.assertEqual(p["sourceMap"]["digest"], sha256(FORMAL).hexdigest())
        self.assertGreater(end["usage"]["elapsedMs"], 0)
        self.assertEqual(end["usage"]["total"], 150)
        for n in p["nodes"]:
            self.assertEqual(n["summary"], SUM[n["id"]])
            self.assertEqual(n["modelFields"], ["summary"])
            self.assertEqual((n["meaning"], n["role"]), ("", ""))
            self.assertNotIn("modelAnnotated", n)
            self.assertNotIn("makb", n)
        self.replies.append(DETAIL)
        events = rows(self.submit(context=p["sourceMap"], model=True, **{
            "x-atom-node": "n2", "x-atom-plan": quote(json.dumps(saved_plan(p))),
        }))
        self.assertEqual(self.tasks(), ["structure", "detail"])
        self.assertEqual(self.calls[-1]["current"]["rank"], "main")
        self.assertEqual(self.calls[-1]["structure"]["overview"], saved_plan(p)["overview"])
        self.assertEqual([e["node"] for e in events if "node" in e], [{
            "id": "n2", "meaning": DETAIL["meaning"], "role": DETAIL["role"],
            "modelFields": ["meaning", "role"], "modelAnnotated": True,
        }])
        self.assertEqual(events[-1]["usage"]["calls"], 1)

    def test_missing_summaries_single_batch_no_extra_interpretation(self):
        first = {**PLAN, "summaries": {"n1": SUM["n1"], "n2": "$x^2未闭合", "n3": 8, "n100": "错误的节点"}}
        end = self.prepare(first, {"summaries": {"n1": "错误覆盖原结论", "n2": SUM["n2"], "n3": "未知"}})
        self.assertEqual(self.tasks(), ["structure", "summaries"])
        self.assertEqual(self.calls[-1]["summaryIds"], ["n2", "n3"])
        self.assertEqual(set(self.calls[-1]["index"]), {"n2", "n3"})
        self.assertNotIn("proof", str(self.calls[-1]))
        self.assertEqual(end["usage"]["total"], 300)
        p = end["paper"]
        self.assertEqual(p["nodes"][0]["summary"], SUM["n1"])
        self.assertEqual(p["nodes"][1]["summary"], SUM["n2"])
        self.assertNotIn("modelFields", p["nodes"][2])
        self.assertIn("保留本地摘录", str(p["warnings"]))
        self.assertEqual(self.progress[-1]["stage"], "summaries")


    def test_provider_rejection_preserves_graph_after_structure_validation(self):
        first = {**PLAN, "summaries": {"n1": SUM["n1"]}}
        end = self.prepare(first, httpx.Response(429, json={"usage": {"total_tokens": 10}}))
        self.assertEqual(self.tasks(), ["structure", "summaries"])
        self.assertEqual(end["usage"]["total"], 160)
        paper = end["paper"]
        self.assertEqual(paper["mainId"], "n2")
        self.assertEqual(paper["nodes"][0]["summary"], SUM["n1"])
        self.assertNotIn("modelFields", paper["nodes"][1])
        self.assertIn("已限流", str(paper["warnings"]))
        self.assertIn("保留本地摘录", str(paper["warnings"]))

    def test_large_paper_batched_only_for_remaining_statements(self):
        src = ("\n".join(r"\begin{theorem} For a positive integer with index " + str(i)
                         + r" there exists a larger integer. \end{theorem}" for i in range(53))).encode()
        def reply(q):
            ids = q["summaryIds"]
            assert len(ids) <= 24
            digest = {"summaries": {k: "存在更大的整数。" for k in ids}}
            if q["task"] == "structure":
                digest.update(mainIds=q["local"]["mainIds"], overview="本文证明任一正整数均存在更大的整数。")
            return digest
        end = self.prepare(reply, reply, reply, data=src)
        self.assertEqual(self.tasks(), ["structure", "summaries", "summaries"])
        self.assertEqual([len(q["summaryIds"]) for q in self.calls], [24, 24, 5])
        self.assertEqual(len(end["paper"]["nodes"]), 53)
        self.assertEqual(end["usage"]["calls"], 3)
        self.assertTrue(all(n["modelFields"] == ["summary"] for n in end["paper"]["nodes"]))

    def test_invalid_settings_never_fall_back_to_eager_analysis(self):
        for headers in ({}, {"x-atom-node": "n777"}, {"x-atom-prepare": "1", "x-atom-node": "n1"},
                        {"x-atom-prepare":"1", "x-atom-model":"deepseek-v4pro"}):
            self.assertEqual(self.submit(model=True, **headers).status_code, 422)
        self.assertFalse(self.calls)

    def test_pure_local_import_then_one_click_without_prior_plan(self):
        p = self.submit().json()
        self.assertTrue(all(not n["meaning"] and not n["role"] for n in p["nodes"]))
        self.assertFalse(self.calls)
        self.replies.append({"meaning": "这一步就是三角不等式。", "role": "不详"})
        events = rows(self.submit(model=True, **{"x-atom-node": "n1"}))
        self.assertEqual(self.tasks(), ["detail"])
        self.assertEqual([e["node"]["modelFields"] for e in events if "node" in e], [["meaning"]])
        self.assertIn("部分解读", str(events[-1]["warnings"]))

    def test_indirect_role_follows_the_actual_chain_of_uses(self):
        self.replies.extend([DETAIL, DETAIL])
        raw = (EXAMPLES / "gradient-descent.tex").read_bytes()
        rows(self.submit(raw, model=True, **{"x-atom-node": "n1"}))
        current = self.calls[0]["current"]
        self.assertEqual(current["pathToMain"], ["引理 2.1", "引理 2.3", "定理 3.1"])
        self.assertEqual(current["nextResult"]["label"], "引理 2.3")
        rows(self.submit(model=True, **{"x-atom-node": "n3"}))
        self.assertNotIn("pathToMain", self.calls[1]["current"])
        self.assertEqual(self.tasks(), ["detail", "detail"])

    def test_local_cache_replay_digest_plan_and_anchor_validation(self):
        p = self.prepare()["paper"]
        metadata = {**p["sourceMap"], "plan": saved_plan(p)}
        cached = self.submit(context=metadata).json()
        self.assertEqual(cached["structure"], p["structure"])
        self.assertEqual(cached["sourceMap"], p["sourceMap"])
        self.assertEqual(cached["structure"]["source"], "model")
        self.assertNotEqual(cached["id"], p["id"])
        self.assertTrue(all(not n["meaning"] and not n["role"] for n in cached["nodes"]))
        self.assertEqual(self.submit(FORMAL+b" ",context=metadata).status_code,422)
        for bad in [{"digest": ""},{"digest":"0"*64}, {"plan":{}},
                    {"plan": {**PLAN, "mainIds":["n404"]}}, {"anchors":[{}]}, {"links":[{}]},
                    {"summary":"fake"}, {"plan":{**PLAN,"overview":chr(0xd800)}}]:
            self.assertEqual(self.submit(context={**metadata, **bad}).status_code,422)
        self.assertEqual(self.submit(**{"x-atom-context":"5"}).status_code,422)
        self.assertEqual(self.tasks(), ["structure"])

    def test_unnumbered_paper_rebuild_then_click(self):
        plan = {**RANGE_PLAN, "summaries":{"n1":"得到端点估计。", "n2":"方差有明确上界。"}}
        p = self.prepare(informal_results,plan,data=INFORMAL)["paper"]
        metadata = {**p["sourceMap"], "plan": saved_plan(p)}
        restored = self.submit(INFORMAL,context=metadata).json()
        self.assertEqual(restored["sourceMap"],p["sourceMap"])
        self.assertEqual(restored["structure"],p["structure"])
        self.assertEqual(self.tasks(), ["discovery","structure"])
        self.replies.append(DETAIL)
        ev = rows(self.submit(INFORMAL,context=metadata,model=True,**{"x-atom-node":"n2"}))
        self.assertTrue(any(e.get("node",{}).get("id")=="n2" for e in ev))
        self.assertEqual(self.tasks(), ["discovery","structure","detail"])
        metadata["anchors"][0]["quote"]="forged quote"
        self.assertEqual(self.submit(INFORMAL,context=metadata).status_code,422)

    def test_ask_does_not_use_makb(self):
        self.replies.append({"answer":"记住区间长度。"})
        end=rows(self.client.post("/api/ask",headers={**MODEL,"x-atom-workflow":"focus"},
                                  json={"selection":"能量估计", "question":"如何使用 Gronwall？"}))[-1]
        self.assertEqual(self.tasks(),["ask"])
        self.assertEqual(end["usage"]["calls"],1)
        self.assertGreater(end["usage"]["elapsedMs"],0)
        self.assertFalse(end["makb"]["enabled"])

    def test_invalid_clicked_response_is_not_a_success(self):
        self.replies.append({"summary":"只输出结论。","meaning":"未知","role":"不详"})
        events = rows(self.submit(model=True, **{"x-atom-node":"n1"}))
        self.assertFalse(any("node" in e for e in events))
        self.assertTrue(events[-1]["warnings"])
        self.assertEqual(self.tasks(),["detail"])

    @skipUnless(shutil.which("pdftotext"), "Poppler required")
    def test_pdf_uses_identical_contract(self):
        raw=(EXAMPLES/"two-theorems.pdf").read_bytes()
        end=self.prepare(data=raw,**{"x-atom-filename":"paper.pdf","x-atom-provider":"kimi"})
        self.assertEqual(self.tasks(),["structure"])
        self.assertEqual(self.bodies[0]["model"],"kimi-k3.1-pro")
        self.assertEqual(len(end["paper"]["nodes"]),3)
        restored=self.submit(raw,context={**end["paper"]["sourceMap"],"plan":saved_plan(end["paper"])},
                             **{"x-atom-filename":"paper.pdf"}).json()
        for n, m in zip(end["paper"]["nodes"],restored["nodes"]):
            self.assertEqual(n["statement"],m["statement"])
            self.assertEqual(n["proof"],m["proof"])

