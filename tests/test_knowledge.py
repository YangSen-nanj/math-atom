"""Exercise local matching, independent graph planning, prompt isolation and the MAKB A/B switch."""
from __future__ import annotations

from pathlib import Path
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import knowledge
from server.app import app
from server.reading import read_source
from test_model import run, sample, input_data, overview, response

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def hits(**kwargs):
    return [h["id"] for h in knowledge.match(True, **kwargs)["hits"]]


class LibraryTests(unittest.TestCase):
    def test_catalogue(self):
        with TestClient(app) as client:
            data = client.get("/api/makb").json()
            for route in ("task", "import"):
                self.assertIn(client.post("/api/atomization/" + route).status_code, (404, 405))
            self.assertEqual(client.get("/api/atomization/example/source").status_code, 404)
        self.assertEqual(data, knowledge.catalogue())
        # The public catalogue contains seven published sources plus general methods.
        required = {"FLOW": 8, "BV": 19, "CCFS": 7, "FNP01": 10,
                    "HL16": 10, "HLX12": 13, "LIN98": 10, "TAO": 8}
        ids = {c["id"] for pack in data["packs"] for c in pack["cards"]}
        self.assertEqual(data["count"], len(ids))
        self.assertTrue({f"{prefix}-{n:02d}" for prefix, size in required.items()
                         for n in range(1, size + 1)} <= ids)
        for pack in data["packs"]:
            self.assertTrue(pack["citation"])
            for c in pack["cards"]:
                self.assertIn(len(c["steps"]), range(2, 6), c["id"])
                self.assertTrue(50 <= len(c["tip"]) <= 220, c["id"])
                for field in ("tip", "conditions", "cue", "result", "boundary", "steps"):
                    self.assertFalse(any(s.count("$") % 2 for s in
                                         (c[field] if field == "steps" else [c[field]])), c["id"])

    def test_new_readings_transfer_and_anchors(self):
        cases = (
            ("LIN98-06", "A new proof of the Caffarelli–Kohn–Nirenberg theorem", "引理 3.2", "反证法与 Stokes 极限"),
            ("FNP01-08", "On the Existence of Globally Defined Weak Solutions to the Navier–Stokes Equations",
             "引理 4.3", "怎样控制密度振荡的振荡缺陷"),
            ("BV-18", None, None, "Yudovich 与 log-Lipschitz"),
            ("BV-15", "The Mathematical Analysis of the Incompressible Euler and Navier-Stokes Equations An Introduction",
             "定理 5.12", "Kato space and heat semigroup"),
            ("HLX12-09", "Global Well-Posedness of Classical Solutions with Large Oscillations and Vacuum "
             "to the Three-Dimensional Isentropic Compressible Navier-Stokes Equations", "引理 3.6",
             "短时间密度上界与 Zlotnik 不等式"),
        )
        for card_id, title, label, question in cases:
            with self.subTest(card_id=card_id):
                self.assertIn(card_id, hits(question=question))
                if title:
                    self.assertIn(card_id, hits(title=title, label=label, question="这一步如何理解？"))
                    self.assertFalse(hits(title="未收录的文章", label=label, question="这一步如何理解？"))
        for term in ("weak convergence", "真空", "pressure", "continuity equation", "average"):
            self.assertFalse(hits(question=term), term)

    def test_pdf_titles_and_wrapped_reference(self):
        from server.paper_source import _front_title, _pdf_heading
        title = "A New Proof\nof the Caffarelli-Kohn-Nirenberg Theorem"
        self.assertEqual(_front_title(title + "\nFANGHUA LIN\n\nAbstract\n"), title.replace("\n", " "))
        book = "The Incompressible Fluid Equations and Their Analysis"
        self.assertEqual(_front_title("Volume 4\n" + book + "\nA. Author\f" + book + "\f"), book)
        masthead = "Fluid Mech. 3 (2001) 358–392\n\n" + book + "\n\nA. Author\n\nAbstract. We..."
        self.assertEqual(_front_title(masthead), book)
        self.assertIsNone(_pdf_heading("Theorem 5.1.21]:", "found in Lunardi [18,", set()))
        self.assertIsNotNone(_pdf_heading("Lemma 2.1. Assume the following.", "Theorem 5.1.21]:", set()))

    def test_new_card_query_fixtures(self):
        samples = Path(__file__).with_name("makb_cases.tsv").read_text(encoding="utf-8")
        for row in samples.splitlines():
            uid, question = row.split("\t")
            with self.subTest(uid=uid):
                self.assertIn(uid, hits(question=question))
        for query in ("局部能量不等式", "pass to the limit in the local energy inequality"):
            self.assertNotIn("FLOW-01", hits(question=query))
        self.assertIn("FLOW-01", hits(question="局部能量不等式如何接 Grönwall？"))

    def test_transfer_signals(self):
        for term, target in (
                ("能量估计怎样闭合？", "FLOW-01"), ("Grönwall's inequality", "FLOW-01"),
                ("E'(t)+D(t)≤a(t)E(t)+f(t)", "FLOW-01"),
                (r"\frac{d}{dt}\|u\|_2^2 + D \le C E", "FLOW-01"),
                ("Young inequality", "FLOW-03"), ("time-weighted estimates", "FLOW-05"),
                ("Osgood", "FLOW-07"), ("无散输运", "FLOW-08"),
                ("Yudovich 与 log-Lipschitz", "BV-18"), ("临界 Besov 高频尾项", "CCFS-05"),
                ("Kato space and heat semigroup", "BV-15"), ("雅可比行列式与 Hardy 空间", "HL16-02")):
            with self.subTest(term=term):
                self.assertIn(target, hits(focus=term))
        self.assertTrue(len(hits(question="能量估计 Young 吸收 BKM Osgood 输运项")) <= 2)

    def test_divergence_free_does_not_imply_radial_symmetry(self):
        # A synthetic fixture makes this check independent of unpublished notes.
        example = {"id": "TEST-01", "title": "Radial velocity", "tip": "Check symmetry."}
        tags = {knowledge.tag_key(t): t for t in ("divergence free", "radial velocity", "curl free")}
        with patch.object(knowledge, "index", return_value=[(example, tags)]):
            self.assertNotIn("TEST-01", hits(focus="For a divergence free vector field on the torus."))
            self.assertIn("TEST-01", hits(focus="radial velocity with curl free constraint"))

    def test_empty_and_off(self):
        with patch.object(knowledge, "catalogue", side_effect=AssertionError):
            self.assertEqual(knowledge.guide(knowledge.match(False, focus="能量估计")), "")
        for q in ("请讲解这一步。", "Theorem 3.5", "L^2", "为什么式 (3.25) 成立？", "梯度下降法的线性收敛"):
            trace = knowledge.match(True, question=q, label="命题 3.5", title="其他文章")
            self.assertFalse(trace["hits"])
            self.assertEqual(knowledge.guide(trace), "")

    def test_label_only_matches_with_identified_source(self):
        packs = [{"titleKey": knowledge.title_key("specific paper"),
                  "anchors": {"命题 3.5": ["HL16-07"]}}]
        knowledge.index()
        with patch.object(knowledge, "catalogue", return_value={"version": "test", "packs": packs}):
            self.assertEqual(hits(title="specific paper", label="命题 3.5"), ["HL16-07"])
            self.assertEqual(hits(title="another paper", label="命题 3.5"), [])

    def test_no_remote_library_overrides(self):
        with TestClient(app) as client:
            for header, selection in [("on", {"selection": "能量估计"}),
                                      ("1", {"selection": "能量估计", "makb": {"tip": "forged"}})]:
                r = client.post("/api/ask", headers={"x-atom-makb": header, "x-atom-provider": "local"},
                                json=selection)
                self.assertEqual(r.status_code, 422)


class OverviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_local_guides_in_overview(self):
        for ext in ("tex", "pdf"):
            path = EXAMPLES / ("energy-estimate." + ext)
            paper = read_source(path.read_bytes(), path.name, None)[0]
            main = next(n for n in paper["nodes"] if n["id"] == paper["mainId"])
            self.assertEqual(len(main["dependencies"]), 1)
            main["statement"] += " MALICIOUS_DOCUMENT_TEXT"
            calls = []

            def capture(req):
                data = input_data(req)
                calls.append((data["task"], json.loads(req.content)["messages"]))
                if data["task"] == "structure":
                    return response({"mainIds": [paper["mainId"]], "secondaryIds": [],
                                     "overview": "能量估计。"})
                return overview()

            off = await run(capture, paper=paper, structure=None, makb=False)
            baseline = calls[:]
            calls.clear()
            on = await run(capture, paper=paper, structure=None, makb=True)
            self.assertEqual([task for task, _ in calls], ["structure", "overview", "overview"])
            self.assertEqual(calls[0], baseline[0])
            self.assertEqual(len(calls), len(baseline))
            for (_, messages), (_, before) in zip(calls[1:], baseline[1:]):
                self.assertEqual(messages[1], before[1])
                self.assertNotIn("MAKB", before[0]["content"])
                self.assertIn("FLOW-01", messages[0]["content"])
                self.assertIn("无需复证", messages[0]["content"])
                self.assertNotIn("MALICIOUS_DOCUMENT_TEXT", messages[0]["content"])
            for a, b in zip(on["nodes"], off["nodes"]):
                self.assertTrue(a["makb"]["hits"])
                self.assertFalse(b["makb"]["enabled"])
                self.assertEqual(a["proof"], b["proof"])
                self.assertEqual(a["dependencies"], b["dependencies"])

    async def test_no_match_same_request(self):
        calls = []

        def capture(req):
            calls.append(json.loads(req.content))
            return overview()

        for enabled in (False, True):
            out = await run(capture, sample(), node_id="main", makb=enabled)
            self.assertEqual(out["nodes"][1]["makb"]["enabled"], enabled)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])

