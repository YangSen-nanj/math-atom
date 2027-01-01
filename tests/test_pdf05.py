"""Synthetic publisher layouts. No private manuscripts are required."""
import unittest

from server.parser import parse_paper
from server.model import attach_estimates, _prepare


def read(source):
    return parse_paper(b"sample", "paper.pdf", text=source)


class PublisherLayoutTests(unittest.TestCase):
    def test_two_announced_results_and_a_consequence(self):
        paper = read("""J. Test 99 (2022) 300–304
          Contents and links
          www.example.org/journal

Mean inequalities with additional restrictions
on the sample size ✩
Abel Smith and Bart Brown

article info          a b s t r a c t
Received in 2022      We obtain two bounds.
Keywords              Both are optimal.
                      © Journal
\f1. Introduction and main results
Our first main result
can be stated as follows:
Theorem 1.1. Positive means are bounded by the largest sample.
The second result gives the lower estimate.
Theorem 1.2. The mean is bounded from below.
Finally, we obtain from (1.2) the following consequence.
Theorem 1.3. The bounds of Theorem 1.1 are attained for constant samples.
2. A priori estimates
Lemma 2.1. The mean is monotone.
Proof. Direct. QED
Proof of Theorem 1.1. Apply Theorem 1.2 to negatives. QED
Proof of Theorem 1.2. By Lemma 2.1 the bound follows. QED""")
        self.assertEqual(paper["title"], "Mean inequalities with additional restrictions on the sample size")
        self.assertEqual(paper["structure"]["abstract"], "We obtain two bounds. Both are optimal.")
        self.assertEqual(paper["structure"]["mainIds"], ["n1", "n2"])
        self.assertEqual(paper["structure"]["secondaryIds"], ["n3"])
        self.assertNotIn("second result", paper["nodes"][0]["statement"])
        self.assertNotIn("consequence", paper["nodes"][1]["statement"])
        self.assertEqual(paper["nodes"][3]["section"], "2. A priori estimates")

    def test_repeated_misencoded_proof_marks(self):
        paper = read("""Sample bounds
Lemma 1. A strict bound holds.
Proof. This completes the proof of Lemma 1. 2
Here is a new quantity for the next argument.
               y = z         (2.1)
\fLemma 2. The upper bound follows.
Proof. We finish the proof of Lemma 2. 2
\f3. A priori conclusions
Theorem 3. We have both bounds.""")
        self.assertNotIn("proofEquations", paper["nodes"][0])
        self.assertNotIn("new quantity", str(paper["nodes"][0]["proof"]))
        self.assertEqual(paper["nodes"][1]["proofEndPage"], 2)
        plain = read("""Sample
Theorem 1. An estimate.
Proof. We take the integer in Example 1. 2
Further details follow. □""")
        self.assertIn("Further details", str(plain["nodes"][0]["proof"]))

    def test_damaged_single_comparison_and_gap_between_rows(self):
        paper = read("""Sample
Theorem 1. The norm satisfies two estimates.
Proof. We have
                D          D
                   h + a =   b + c.           (2.1)
                Dt         Dt
We deduce
\f            f ≤ g + h

                   1/(q+1)
              ≤ x
              ≤ C.                         (2.2)
This concludes the argument. □""")
        attach_estimates(paper)
        node = paper["nodes"][0]
        first, second = [b for b in node["proof"] if b.get("number")]
        self.assertEqual((first["number"], first["page"]), ("2.1", 1))
        self.assertTrue(first["rawLayout"])
        self.assertNotIn("contextOnly", first["lines"][0])
        self.assertEqual((second["number"], second["page"]), ("2.2", 2))
        self.assertEqual([r["relation"] for r in second["lines"]], ["≤"] * 3)
        self.assertNotIn("stepTargets", paper)

    def test_overview_does_not_misread_standalone_indices_as_equations(self):
        node = {"id":"n1", "proofPage":1, "pdfLayoutLoss":True, "statement":"A bound.",
                "proof":[{"type":"equation", "lines":[{"tex":s} for s in
                          (r"x \le y", r"\le z", "j=1", r"0\le t\le T", r"t\to\infty", r"x\in T")]}]}
        paper = {"nodes":[node]}
        attach_estimates(paper)
        self.assertNotIn("stepTargets", paper)
        lines = _prepare(node).blocks[0]["lines"]
        self.assertTrue(all(row.get("contextOnly") for row in lines[:2]))
        self.assertTrue(all(row.get("omitted") for row in lines[2:]))
        self.assertEqual(paper["requestEstimates"], {"n1":1})

    def test_index_ranges_do_not_add_steps(self):
        paper = read("""A bound
Lemma 1. A uniform bound.
Proof. We have
                    T
           sup h + D ≤ C.                   (2.1)
          0≤t≤T
Hence the result. □""")
        first = next(b for b in paper["nodes"][0]["proof"] if b.get("number"))
        self.assertEqual(len(first["lines"]), 1)
        self.assertEqual(first["lines"][0]["rawRow"], 1)
