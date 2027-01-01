"""Document-wide result ranking and plan validation; no live inference."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from server.parser import parse_paper
from server.structure import apply_plan, planner_prompt


def tex(source):
    return parse_paper(source.encode("utf-8"), "test.tex")


def pdf(source):
    with patch("server.parser.extract_text", return_value=source):
        return parse_paper(b"fixture", "test.pdf")


TWO_RESULTS = r"""
\title{Two limits for finite sums}
\newtheorem{theorem}{Theorem}[section]
\newtheorem{technical}[theorem]{Auxiliary Theorem}
\newtheorem{lemma}[theorem]{Lemma}
\begin{document}
\begin{abstract}We prove convergence of two finite sums. The main results are Theorems 2.1 and 2.2.\end{abstract}
\section{Preliminaries}
\begin{lemma}\label{start}Both sequences are bounded.\end{lemma}
\begin{technical}\label{estimate}The tails vanish.\end{technical}
\begin{proof}By Lemma~\ref{start} and \cite[Theorem 2]{P10}, we obtain the estimate.\end{proof}
\section{Convergence}
\begin{theorem}\label{sum-a}The first sum converges.\end{theorem}
\begin{proof}Applying Theorem~\ref{estimate} gives the result.\end{proof}
\begin{theorem}\label{sum-b}The second sum converges.\end{theorem}
\begin{proof}By Theorem~\ref{estimate} we conclude.\end{proof}
\begin{corollary}Both sums have bounded partial sums.\end{corollary}
\begin{thebibliography}{9}
\bibitem[P10]{P10} Prior author. \emph{Bounds on sums}. 2010.
\end{thebibliography}
\end{document}
"""


class StructureTests(unittest.TestCase):
    def test_abstract_announces_co_main_results_and_shared_support(self):
        p = tex(TWO_RESULTS)
        s = p["structure"]
        self.assertEqual(p["mainId"], "n3")
        self.assertEqual(s["source"], "local")
        self.assertEqual(s["mainIds"], ["n3", "n4"])
        self.assertEqual(s["secondaryIds"], ["n2"])
        self.assertEqual(s["explicitSecondaryIds"], ["n2"])
        self.assertIn("convergence", s["abstract"])
        self.assertIn("共同", p["nodes"][0]["role"])
        self.assertIn("定理 2.2", p["nodes"][1]["role"])
        self.assertNotIn("n5", s["secondaryIds"])

    def test_explicit_auxiliary_theorem_and_main_proposition(self):
        paper = tex(r"""
        \begin{theorem}[Auxiliary theorem]\label{old}An estimate.\end{theorem}
        \begin{proposition}[Main result]\label{conclusion}Convergence.\end{proposition}
        \begin{proof}By Theorem~\ref{old} we obtain convergence.\end{proof}
        \begin{corollary}[Secondary result]A consequence.\end{corollary}
        \begin{lemma}A helper.\end{lemma}""")
        self.assertEqual(paper["mainId"], "n2")
        self.assertEqual(paper["structure"]["secondaryIds"], ["n1", "n3"])
        self.assertEqual(paper["nodes"][1]["dependencies"], ["n1"])

    def test_no_theorem_falls_back_to_final_proposition(self):
        p = tex(r"""\begin{lemma}\label{a}The bound.\end{lemma}
        \begin{proposition}Existence.\end{proposition}
        \begin{proof}By \ref{a} the construction works.\end{proof}""")
        self.assertEqual(p["structure"]["mainIds"], ["n2"])
        self.assertEqual(p["structure"]["secondaryIds"], [])

    def test_corollary_does_not_outrank_the_theorem_it_uses(self):
        p = tex(r"""\newtheorem{extra}{Secondary Corollary}
        \begin{proposition}[Technical estimate]A bound.\end{proposition}
        \begin{theorem}\label{a}The solution exists.\end{theorem}
        \begin{corollary}A particular solution exists.\end{corollary}
        \begin{proof}Apply Theorem~\ref{a}.\end{proof}
        \begin{extra}A related consequence.\end{extra}""")
        self.assertEqual(p["structure"]["mainIds"], ["n2"])
        self.assertEqual(p["structure"]["secondaryIds"], ["n4"])
        self.assertEqual(p["nodes"][3]["kind"], "corollary")

    def test_abstract_distinguishes_main_result_from_its_prerequisite(self):
        p = tex(r"""\begin{abstract}Our main result is Theorem~\ref{goal}, a consequence
        of Theorem~\ref{support}.\end{abstract}
        \section{Main results}
        \begin{theorem}\label{support}A bound.\end{theorem}
        \begin{theorem}\label{goal}The limit exists.\end{theorem}
        \begin{proof}Apply Theorem~\ref{support}.\end{proof}""")
        self.assertEqual(p["structure"]["explicitMainIds"], ["n2"])
        self.assertEqual(p["structure"]["mainIds"], ["n2"])
        self.assertEqual(p["structure"]["secondaryIds"], ["n1"])

    def test_two_main_results_in_pdf_with_delayed_proof(self):
        p = pdf("""Two integral identities
        Abstract. We prove identities for two integrals.
        1. Main theorems
        Theorem 1.1. First identity.
        Theorem 1.2. Second identity.
        2. Preliminaries
        Auxiliary Theorem 2.1. An upper bound.
        Lemma 2.2. A helper.
        \f
        3. Proof of Theorem 1.2
        By Theorem 2.1 this follows. QED
        4. Proof of Theorem 1.1
        By Lemma 2.2 this follows. QED""")
        s = p["structure"]
        self.assertEqual(s["mainIds"], ["n1", "n2"])
        self.assertEqual(s["secondaryIds"], ["n3"])
        self.assertEqual(p["nodes"][0]["proofPage"], 2)
        self.assertEqual(p["nodes"][0]["dependencies"], ["n4"])
        self.assertEqual(p["nodes"][1]["dependencies"], ["n3"])
        self.assertIn("Proof of Theorem 1.1", p["nodes"][0]["proofHeading"])
        self.assertEqual(s["abstract"], "We prove identities for two integrals.")

    def test_explicit_chinese_headings(self):
        p = pdf("""有限和
        1. 基本结论
        副定理 1.1. 两个序列均有界。
        主定理 1.2. 两个序列均收敛。
        证明：由定理 1.1 即得。□
        引理 1.3. 另一个估计。""")
        self.assertEqual(p["structure"]["mainIds"], ["n2"])
        self.assertEqual(p["structure"]["secondaryIds"], ["n1"])
        self.assertEqual(p["nodes"][1]["dependencies"], ["n1"])

    def test_planner_contains_global_context_and_every_id_in_retry(self):
        p = tex(TWO_RESULTS)
        for compact in (False, True):
            request = json.loads(planner_prompt(p, compact=compact))
            self.assertEqual(request["task"], "structure")
            self.assertEqual(request["title"], p["title"])
            self.assertEqual(set(request["index"]), {n["id"] for n in p["nodes"]})
            self.assertIn("Convergence", request["sections"])
            self.assertTrue(request["contributions"])
            self.assertEqual(request["references"][0]["title"], "Bounds on sums")
            self.assertTrue(request["index"]["n3"]["hasProof"])
            self.assertEqual(request["index"]["n3"]["dependencies"], ["n2"])

    def test_reject_invented_duplicate_ids_demotion_or_disallowed_secondary(self):
        p = tex(TWO_RESULTS)
        original = deepcopy(p)
        for main, secondary in [
            (["n0"], ["n2"]), (["n3", "n3"], ["n2"]), (["n2"], ["n3", "n4"]),
            (["n4"], ["n2", "n3"]), (["n3", "n4"], ["n2", "n1"]),
            (["n3", "n4", "n5"], ["n2"]), (["n3", "n4"], ["n2", "n2"]),
            (["n3", "n4"], ["n3"]), (["n3", []], []), ([], []), ("n3", []),
        ]:
            plan = {"mainIds": main, "secondaryIds": secondary, "overview": "模型概述"}
            with self.subTest(plan=plan):
                self.assertFalse(apply_plan(p, plan))
                self.assertEqual(p, original)

    def test_valid_model_reranking_is_reusable_and_changes_no_sources(self):
        source = r"""\begin{theorem}One conclusion.\end{theorem}
        \begin{theorem}Another conclusion.\end{theorem}
        \begin{lemma}A helper.\end{lemma}"""
        p = tex(source)
        self.assertTrue(apply_plan(p, p["structure"]))
        self.assertEqual(p["structure"]["source"], "local")
        original = deepcopy(p)
        self.assertTrue(apply_plan(p, {
            "mainIds": ["n2"], "secondaryIds": ["n1"], "overview": "第二个结论为主要结果。",
            "sections": ["invented"], "dependencies": ["n3"],
        }))
        self.assertEqual(p["mainId"], "n2")
        self.assertEqual(p["structure"]["source"], "model")
        self.assertNotIn("invented", p["structure"]["sections"])
        self.assertIn("主要结论", p["nodes"][1]["role"])
        for a, b in zip(p["nodes"], original["nodes"]):
            self.assertEqual({k: v for k, v in a.items() if k != "role"},
                             {k: v for k, v in b.items() if k != "role"})
        fresh = tex(source)
        self.assertTrue(apply_plan(fresh, p["structure"]))
        self.assertEqual(fresh, p)


if __name__ == "__main__":
    unittest.main()

