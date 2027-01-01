"""Regression tests for navigable stages distinct from theorem dependencies."""
import json
import unittest

from server.parser import parse_paper
from server.reading import _accept, _prompt
from server.model import _context, _equations, _prepare, attach_estimates

DOC = """Bounds for a finite average
Theorem    A uniform upper bound
Assume all terms are bounded above. The same bound holds for the mean.
\f01 A bound for the sum
1.1 Add terms
For every term use the same upper bound.
             sum ≤ n M       (1)
Equality requires equality at every position.
\f02 A bound for the mean
2.1 Divide through
By (1), then by positivity, we get
               ≤ sum / n
                       2

               ≤ n M / n
               ≤ M          (2)
This completes the proof. □
\f03 Supplement. Other norms
3.1 Weighted averages
From (2) one gets a related example.
"""


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self.paper = parse_paper(b"fixture", "example.pdf", text=DOC)

    def test_sections_not_promoted_to_results(self):
        root, first, last, extra = self.paper["nodes"]
        self.assertEqual(self.paper["mainId"], root["id"])
        self.assertEqual(root["proofSections"], [first["id"], last["id"]])
        self.assertEqual(root["proofRoots"], [last["id"]])
        self.assertFalse(root["dependencies"])
        self.assertEqual(last["dependencies"], [first["id"]])
        self.assertEqual(extra["sectionType"], "supplement")
        self.assertEqual(extra["dependencies"], [last["id"]])
        self.assertEqual(self.paper["structure"]["secondaryIds"], [])
        self.assertFalse(_accept(self.paper, {
            "mainIds": [root["id"]], "secondaryIds": [extra["id"]], "overview": "单独的补充材料没有被作者称为定理。",
        }))

    def test_reading_plan_has_outline_and_page_evidence(self):
        prompt = json.loads(_prompt(self.paper, DOC, True, False, False))
        self.assertEqual(len(prompt["proof"]), 2)
        self.assertEqual(len(prompt["supplement"]), 1)
        self.assertEqual(prompt["proof"][1]["uses"], ["1"])
        self.assertFalse(_accept(self.paper, {"mainIds":["n1"],"overview":"第 30 节讨论不存在的内容。"}))
        self.assertTrue(_accept(self.paper, {"mainIds":["n1"],"overview":"首先 n2 对有限和进行控制，然后 n3 取平均。"}))
        self.assertIn("第 02 节", self.paper["structure"]["overview"])

    def test_ordered_list_locates_method_by_row(self):
        example = DOC.replace("This completes", "依次用了均值不等式、(1) 及乘法法则。This completes")
        paper = parse_paper(b"fixture", "example.pdf", text=example)
        node = paper["nodes"][2]
        block = next(b for b in node["proof"] if b.get("number") == "2")
        self.assertEqual([line.get("authorMethod") for line in block["lines"]],
                         ["均值不等式", "(1)", "乘法法则"])
        self.assertIn("1", block["lines"][1]["refs"])

    def test_no_method_matching_on_ambiguous_order(self):
        for sentence in ("用了均值不等式、(1) 及乘法法则。", "依次用了(1)、乘法法则。"):
            paper = parse_paper(b"fixture", "example.pdf", text=DOC.replace("This completes", sentence + "This completes"))
            self.assertFalse(any("authorMethod" in line for b in paper["nodes"][2]["proof"]
                                 for line in b.get("lines", [])))

    def test_overview_has_original_position_and_origin_without_derivation_targets(self):
        attach_estimates(self.paper)
        self.assertNotIn("stepTargets", self.paper)
        node = self.paper["nodes"][2]
        nodes = {n["id"]: n for n in self.paper["nodes"]}
        targets = {f"T{i}": n for i, n in enumerate(self.paper["nodes"], 1)}
        data, _ = _context(self.paper, node, targets, _equations(nodes), _prepare(node), local=True, compact=False)
        self.assertEqual(data["task"], "overview")
        self.assertNotIn("stepIds", data["current"])
        self.assertNotIn("Weighted averages", str(data["current"]))
        self.assertIn("By (1)", str(data["current"]["proof"]))
        self.assertEqual(len(next(b for b in data["current"]["proof"]
                                  if isinstance(b, dict) and b["number"] == "2")["lines"]), 3)
