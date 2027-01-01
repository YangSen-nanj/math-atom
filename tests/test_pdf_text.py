"""PDF excerpt quality and a real delayed-proof regression fixture."""
import json
from pathlib import Path
import shutil
import unittest

from server.parser import parse_paper
from server.pdf_text import _preview, _subject, prepare_pdf


class PDFTextTests(unittest.TestCase):
    def test_clean_private_delimiters_in_all_preview_fields(self):
        raw = "A ﬁnite sum has a unique solution satisfying \uf8f1 u ∈ H 1 \uf8f4"
        result = {
            "nodes": [{
                "label": "定理 1", "title": "定理 1", "statement": raw,
                "assumptions": [raw], "proof": [
                    {"type": "text", "text": raw},
                    {"type": "equation", "rawLayout": raw, "lines": [{"tex": raw}]},
                ],
            }],
            "references": [{"label": "[B]", "title": "\ufffd\U000f1111", "authors": raw}],
        }
        prepare_pdf(result)
        node = result["nodes"][0]
        self.assertEqual(node["meaning"], "A finite sum has a unique solution…")
        self.assertTrue(node["statementLayoutLoss"])
        self.assertTrue(node["pdfLayoutLoss"])
        self.assertFalse(set("\uf8f1\uf8f4\ufffd\U000f1111") & set(json.dumps(result, ensure_ascii=False)))

    def test_fallback_is_an_equation_locator(self):
        for fragment in ("it holds that $$f=g$$", "for any 2 < p < ∞", "∫∇u ≤ ∥v∥"):
            with self.subTest(fragment=fragment):
                self.assertEqual(_preview(fragment, True, ["2.7"]), "见原文公式 (2.7)")
        self.assertEqual(_preview("Every orbit converges.", False, []), "Every orbit converges.")

    def test_heading_comes_from_a_descriptive_lead_in(self):
        self.assertEqual(_subject("The following maximum principle (see [2]) will be used."),
                         "maximum principle")
        self.assertFalse(_subject("The following fact is useful."))
        self.assertFalse(_subject("Some unrelated bound."))

    def test_delayed_proof_matches_in_both_formats(self):
        for ext in ("tex", "pdf"):
            if ext == "pdf" and not shutil.which("pdftotext"):
                continue
            with self.subTest(ext=ext):
                source = Path(__file__).resolve().parents[1] / "examples" / ("heat-flow." + ext)
                paper = parse_paper(source.read_bytes(), source.name)
                self.assertEqual(len(paper["nodes"]), 5)
                nodes = {node["id"]: node for node in paper["nodes"]}
                main = nodes[paper["mainId"]]
                self.assertEqual(main["label"], "定理 1.1")
                self.assertCountEqual([nodes[key]["label"] for key in main["dependencies"]],
                                      ["引理 2.1", "引理 2.2", "命题 2.3"])
                self.assertIn("uniqueness", str(main["proof"]).lower())
                self.assertIn("Integrate the cosine", str(paper["nodes"][-1]["proof"]))
                if ext == "pdf":
                    self.assertEqual((main["page"], main["proofPage"], main["proofEndPage"]), (1, 3, 3))
                    self.assertIn("unique global strong solution", main["summary"])
                    self.assertNotIn("∈", main["summary"])
                    self.assertTrue(main["statementLayoutLoss"])
