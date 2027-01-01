"""First-read API tests using the real parser and an offline Chat Completions service."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient
import httpx

from server.app import app
from server.reading import connect


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
INFORMAL = (EXAMPLES / "informal.tex").read_bytes()
FORMAL = (EXAMPLES / "two-theorems.tex").read_bytes()
KEY = "offline-test-secret-123"
OVERVIEW = "先估计各分量的误差，再用三角不等式控制样本均值的变化。"
PLAN = {"mainIds": ["n2"], "secondaryIds": ["n3"], "overview": OVERVIEW}
RANGE_PLAN = {"mainIds": ["n2"], "secondaryIds": [],
              "overview": "把端点估计配方，就得到只依赖区间长度的方差上界。"}


def informal_results(prompt):
    # Line IDs differ for TeX and PDFs. Select the same original passages in both.
    lines = prompt["lines"]

    def row(prefix):
        return next(int(i) for i, text in lines.items() if text.startswith(prefix))

    a, b, c, d = map(row, ("We begin with", "To prove the estimate", "Our main result", "To prove this bound"))
    return {"results": [
        {"kind": "lemma", "start": a, "end": b - 1, "quote": "We begin with",
         "proofStart": b, "proofEnd": c - 1, "proofQuote": "To prove the estimate"},
        {"kind": "theorem", "start": c, "end": d - 1, "quote": "Our main result",
         "proofStart": d, "proofEnd": max(map(int, lines)), "proofQuote": "To prove this bound"},
    ]}


def explain(prompt):
    if prompt["task"] == "overview":
        return {"summary": "方差的上界", "meaning": "方差受区间长度控制。",
                "role": "证明方差上界是最优的。", "uses": []}
    raise AssertionError("Expected an overview request")


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.requests = []
        self.prompts = []
        self.replies = []
        original = httpx.AsyncClient

        def respond(request):
            self.requests.append(request)
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            self.prompts.append(prompt)
            if not self.replies:
                return httpx.Response(500)
            reply = self.replies.pop(0)
            if callable(reply):
                reply = reply(prompt)
            if isinstance(reply, int):
                return httpx.Response(reply, text=f"private upstream diagnostic {KEY}")
            message = {"content": json.dumps(reply), "reasoning_content": "private model reasoning"}
            return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}]})

        def offline(**kwargs):
            return original(transport=httpx.MockTransport(respond), **kwargs)

        self.enterContext(patch("httpx.AsyncClient", offline))

    def post(self, data, name="test.tex", **headers):
        response = self.client.post("/api/parse", content=data, headers={
            "x-atom-filename": name, "x-atom-provider": "kimi", "x-atom-key": KEY,
            "x-atom-model": "kimi-offline-test", "x-atom-stream": "1", **headers,
        })
        for private in (KEY, "private upstream diagnostic", "private model reasoning"):
            self.assertNotIn(private, response.text)
        for req in self.requests:
            self.assertEqual(req.headers.get("authorization"), "Bearer " + KEY)
            self.assertNotIn(KEY.encode(), req.content)
        return response

    def stream(self, response):
        self.assertEqual(response.status_code, 200, response.text[:300])
        self.assertEqual(response.headers["cache-control"], "no-store")
        events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        self.assertTrue(events[-1]["done"])
        return events

    def prepare(self, data, *replies, name="test.tex"):
        self.replies = list(replies)
        events = self.stream(self.post(data, name, **{"x-atom-prepare": "1"}))
        self.stages = []
        for event in events[:-1]:
            # Neither a local graph nor a not-yet-validated model plan may be published.
            self.assertEqual(set(event), {"progress"})
            self.assertFalse({"structure", "mainId", "nodes", "node", "paper", "overview"} & event["progress"].keys())
            self.stages.append(event["progress"]["stage"])
        self.assertEqual(self.stages[0], "extract")
        self.assertEqual(set(events[-1]), {"done", "paper"} if "paper" in events[-1] else {"done", "error"})
        return events[-1]

    def replay(self, data, context, **headers):
        prefix = json.dumps(context, ensure_ascii=False).encode()
        return self.post(prefix + data, **{"x-atom-node": "n2", "x-atom-context": str(len(prefix)), **headers})

    def tasks(self):
        return [p["task"] for p in self.prompts]

    def test_local_miss_never_sends_data_without_opt_in(self):
        response = self.client.post("/api/parse", content=INFORMAL, headers={"x-atom-filename": "informal.tex"})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.headers["x-atom-recoverable"], "1")
        self.assertIn("AI", response.json()["detail"])
        self.assertEqual(self.requests, [])

    def test_introductory_definition_does_not_hide_following_derivation_rows(self):
        tex = rb"""
        \begin{lemma}For nonnegative $x,y$ let $z=x+y$. Then the estimate follows.\end{lemma}
        \begin{proof}Define
        \[\begin{aligned}
            D &:= x^2 + y^2 \\
              &\le (x+y)^2 \\
              &= z^2
        \end{aligned}\]
        \end{proof}"""
        local = self.client.post("/api/parse", headers={"x-atom-filename":"mixed.tex"}, content=tex).json()
        self.assertNotIn("stepTargets", local)
        lines = local["nodes"][0]["proof"][1]["lines"]
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0]["trivial"])
        self.assertIn(":=", lines[0]["tex"])
        self.assertTrue(all("explanation" not in line for line in lines))
        self.assertFalse(self.tasks())

    def test_known_headings_only_need_the_structure_call(self):
        paper = self.prepare(FORMAL, PLAN)["paper"]
        self.assertEqual(self.tasks(), ["structure"])
        self.assertIn("body", self.prompts[0])
        self.assertEqual(self.stages[-1], "verify")
        self.assertEqual(paper["mapModel"], "kimi-offline-test")
        self.assertEqual(paper["structure"]["source"], "model")
        self.assertEqual(paper["structure"]["overview"], OVERVIEW)
        self.assertEqual(paper["requestEstimates"], {"n1": 1, "n2": 1, "n3": 1})
        self.assertFalse(any(n.get("modelAnnotated") for n in paper["nodes"]))

    def test_recover_informal_tex_then_replay_only_the_selected_result(self):
        paper = self.prepare(INFORMAL, informal_results, RANGE_PLAN)["paper"]
        self.assertEqual(self.tasks(), ["discovery", "structure"])
        self.assertLess(self.stages.index("discovery"), self.stages.index("structure"))
        self.assertEqual(paper["mainId"], "n2")
        lemma, result = paper["nodes"]
        self.assertIn("endpoint estimate", lemma["statement"])
        self.assertIn("sharp range bound", result["statement"])
        self.assertEqual(result["dependencies"], [lemma["id"]])
        self.assertEqual(result["equationDependencies"], [{"target": "n1", "number": "1", "source": "statement"}])
        self.assertEqual(len(paper["sourceMap"]["anchors"]), 2)

        context = {**paper["sourceMap"], "plan": {**RANGE_PLAN, "contributions": ["discard me"]}}
        self.replies = [explain, explain]
        events = self.stream(self.replay(INFORMAL, context))
        self.assertEqual(self.tasks(), ["discovery", "structure", "overview"])
        self.assertEqual(self.prompts[2]["structure"]["overview"], RANGE_PLAN["overview"])
        self.assertNotIn("discard me", str(self.prompts))
        self.assertNotIn("stepIds", self.prompts[2]["current"])
        self.assertNotIn("stepTargets", paper)
        results = [e["node"] for e in events if "node" in e]
        self.assertEqual({n["id"] for n in results}, {"n2"})
        self.assertEqual(results[-1]["dependencies"], ["n1"])
        self.assertEqual(results[-1]["statement"], result["statement"])
        self.assertNotIn("steps", results[-1]["modelFields"])
        self.assertEqual(results[-1]["proof"], result["proof"])

    @unittest.skipUnless(shutil.which("pdftotext"), "PDF import requires Poppler")
    def test_informal_pdf_has_real_page_and_equation_positions(self):
        paper = self.prepare((EXAMPLES / "informal.pdf").read_bytes(), informal_results,
                             RANGE_PLAN, name="informal.pdf")["paper"]
        lemma, result = paper["nodes"]
        self.assertEqual((lemma["page"], result["proofPage"], result["proofEndPage"]), (1, 1, 1))
        self.assertEqual(self.tasks(), ["discovery", "structure"])
        self.assertEqual(result["dependencies"], [lemma["id"]])
        self.assertEqual(result["proofEquations"], ["3"])

    def test_context_rejects_another_file_or_invalid_evidence_before_billing(self):
        context = self.prepare(INFORMAL, informal_results, RANGE_PLAN)["paper"]["sourceMap"]
        changed = deepcopy(context)
        changed["anchors"][0]["quote"] = "not in this document"
        self.assertEqual(self.replay(INFORMAL + b"\n", context).status_code, 422)
        self.assertEqual(self.replay(INFORMAL, changed).status_code, 422)
        self.assertEqual(self.post(INFORMAL, **{"x-atom-node": "n2"}).status_code, 422)
        for length in ("a", "-1", "9999999999", "3"):
            self.assertEqual(self.post(INFORMAL, **{"x-atom-context": length}).status_code, 400)
        self.assertEqual(self.tasks(), ["discovery", "structure"])

    def test_unconfirmed_plan_is_corrected_before_publication(self):
        first = {**PLAN, "mainIds": ["n404"], "overview": "不可向读者展示的错误草稿。"}
        final = self.prepare(FORMAL, first, PLAN)
        self.assertEqual(self.tasks(), ["structure", "structure"])
        self.assertIn("review", self.stages)
        self.assertIn("correction", self.prompts[1])
        self.assertEqual(final["paper"]["mainId"], "n2")
        self.assertNotIn(first["overview"], str(final))

    def test_two_invalid_plans_never_publish_the_local_draft(self):
        final = self.prepare(FORMAL, {**PLAN, "overview": ""}, {**PLAN, "mainIds": ["n3"]})
        self.assertIn("未通过", final["error"])
        self.assertEqual(self.tasks(), ["structure", "structure"])
        self.assertNotIn("verify", self.stages)

    def test_filename_fallback_is_for_local_display_only(self):
        tex = FORMAL.replace(r"\title{有限样本均值的稳定性与最优性}".encode(), b"")
        name = "private-local-fallback.tex"
        paper = self.prepare(tex, PLAN, name=name)["paper"]
        self.assertEqual(paper["title"], "private-local-fallback")
        self.assertTrue(paper["titleFromFile"])
        self.replies = [explain] * len(paper["nodes"])
        self.stream(self.post(tex, name, **{"x-atom-plan": quote(json.dumps(PLAN))}))
        self.assertEqual(self.tasks(), ["structure", "overview", "overview", "overview"])
        for request in self.requests:
            self.assertNotIn(b"private-local-fallback", request.content)

    def test_cached_plan_does_not_skip_supporting_nodes(self):
        preview = self.prepare(FORMAL, PLAN)["paper"]
        self.replies = [explain] * len(preview["nodes"])
        events = self.stream(self.post(FORMAL, **{"x-atom-plan": quote(json.dumps(PLAN))}))
        self.assertEqual(self.tasks(), ["structure", "overview", "overview", "overview"])
        original = {n["id"]: n["proof"] for n in preview["nodes"]}
        self.assertEqual(original, {e["node"]["id"]: e["node"]["proof"] for e in events if "node" in e})
        for data in self.prompts[1:]:
            self.assertNotIn("stepIds", data["current"])
            self.assertNotIn("focus", data)
            self.assertEqual(data["structure"]["overview"], OVERVIEW)

    def test_old_workflows_are_rejected_before_billing(self):
        for extras in ({"x-atom-focus": ""}, {"x-atom-focus": "junk"}, {"x-atom-focus": "0-1"},
                       {"x-atom-knowledge": "1"}, {"x-atom-scope": "theorems"},
                       {"x-atom-focus": "0-1", "x-atom-prepare": "1"}):
            response = self.post(FORMAL, **{"x-atom-node": "n2", **extras})
            self.assertEqual(response.status_code, 422)
        self.assertEqual(self.requests, [])

    def test_unverified_discovery_never_becomes_a_node(self):
        invented = {"results": [{"kind": "lemma", "start": 6, "end": 7, "quote": "Invented passage"}]}
        final = self.prepare(INFORMAL, invented, invented)
        self.assertIn("原文", final["error"])
        self.assertEqual(self.tasks(), ["discovery", "discovery"])

    def test_authentication_failure_never_triggers_another_request(self):
        self.assertIn("鉴权失败", self.prepare(INFORMAL, 401)["error"])
        self.assertEqual(self.tasks(), ["discovery"])
        self.assertIn("鉴权失败", self.prepare(FORMAL, 403)["error"])
        self.assertEqual(self.tasks(), ["discovery", "structure"])

    def test_reflected_credential_is_rejected(self):
        final = self.prepare(FORMAL, {**PLAN, "overview": OVERVIEW + KEY})
        self.assertIn("检查", final["error"])
        self.assertEqual(len(self.requests), 1)

    def test_no_billing_for_unreadable_files(self):
        for text in (b"\0", rb"\begin{document}\input{missing}\end{document}", b"% no text"):
            self.assertTrue(self.prepare(text)["error"])
        with patch("server.reading.extract_text", return_value="1\n\f2\n\f3\n"):
            self.assertIn("OCR", self.prepare(b"%PDF-1.5", name="scanned.pdf")["error"])
        self.assertEqual(self.requests, [])


class EvidenceTests(unittest.TestCase):
    def test_partial_quote_cannot_hide_negation_method_or_external_source(self):
        premise = {"id": "n1", "label": "引理 1", "kind": "lemma", "title": "引理 1",
                   "statement": "The endpoint estimate holds.", "proof": [], "dependencies": []}
        for text, quote in [
            ("We argue without using the endpoint estimate.", "using the endpoint estimate"),
            ("We argue without using the endpoint estimate.", "without using the endpoint estimate"),
            ("By Lemma 1 of [9] we finish.", "By Lemma 1"),
            ("We borrow a method from the endpoint estimate.", "from the endpoint estimate"),
        ]:
            with self.subTest(text=text, quote=quote):
                target = {"id": "n2", "label": "定理 1", "kind": "theorem", "title": "定理 1",
                          "statement": "Result.", "dependencies": [], "proof": [{"type": "text", "text": text}]}
                proposal = {"from": "n2", "to": "n1", "quote": quote}
                self.assertEqual(connect({"nodes": [premise, target]}, [proposal]), [])
                self.assertEqual(target["dependencies"], [])

    def test_link_requires_a_directional_quote_in_the_proof_and_no_cycle(self):
        def node(key, statement, proof):
            return {"id": key, "kind": "proposition", "label": key, "title": key,
                    "statement": statement, "proof": [{"type": "text", "text": proof}], "dependencies": []}

        quote = "apply the endpoint estimate"
        nodes = [node("n1", "We establish the endpoint estimate.", "Use the range bound."),
                 node("n2", "By Proposition 1 we obtain the range bound.",
                      "The endpoint estimate is interesting. We borrow the method from the endpoint estimate. "
                      "Next we apply the endpoint estimate.")]
        paper = {"nodes": nodes}
        link = {"from": "n2", "to": "n1", "quote": quote}
        invalid = [{"quote": "By Proposition 1"}, {"quote": "We borrow the method from the endpoint estimate"},
                   {"quote": "The endpoint estimate is interesting."}, {"quote": "use the endpoint estimate"},
                   {"from": "unknown"}, {"to": "n2"}, {"to": "unknown"}]
        self.assertEqual(connect(paper, [{**link, **v} for v in invalid]), [])
        self.assertEqual(connect(paper, [link, link]), [link])
        self.assertEqual(nodes[1]["dependencies"], ["n1"])
        self.assertEqual(nodes[1]["modelEvidence"][0]["quote"], quote)
        reverse = {"from": "n1", "to": "n2", "quote": "Use the range bound"}
        self.assertEqual(connect(paper, [reverse]), [])
        self.assertEqual(nodes[0]["dependencies"], [])
