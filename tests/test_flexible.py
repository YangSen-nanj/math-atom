"""Unusual heading styles retain their source, number (if any), and proof."""
from unittest import TestCase
from unittest.mock import patch

from server.paper_source import extract_text, pdf_spans
from server.parser import parse_paper


def as_pdf(text):
    with patch("server.parser.extract_text", return_value=text):
        return parse_paper(b"", "paper.pdf")


class FlexibleHeadings(TestCase):
    def test_named_and_unnumbered_results_with_delayed_proofs(self):
        p = as_pdf("""Finite intervals
            Main Theorem (Closure). Every closed subinterval
            \f
            of a compact interval is compact.
            Remark. We defer the proof.
            Lemma. A first bound holds.
            Proof. One direct computation. □
            Lemma (Estimate). A second bound holds.
            Lemma 1. The endpoints are included.
            Proof. Direct. □
            \f
            Proof of Lemma (Estimate). A second computation. □
            Proof of the Main Theorem. By Lemma 1 the result follows. □
            References
            [2] A different source.""")
        main, a, b, actual = p["nodes"]
        self.assertEqual(main["id"], p["mainId"])
        self.assertEqual(main["title"], "Closure")
        self.assertEqual(main["statement"], "Every closed subinterval of a compact interval is compact.")
        self.assertEqual((main["page"], main["statementEndPage"], main["proofPage"]), (1, 2, 3))
        self.assertEqual(main["dependencies"], [actual["id"]])
        self.assertIn("未编号", a["label"])
        self.assertNotEqual(a["label"], b["label"])
        self.assertEqual(actual["label"], "引理 1")
        self.assertIn("first bound", a["statement"])
        self.assertIn("second computation", str(b["proof"]))
        self.assertNotIn("second computation", str(actual["proof"]))

    def test_separate_heading_line_and_ambiguous_proof(self):
        p = as_pdf("""First steps
            Theorem
            Every point is a limit.
            Theorem
            There are infinitely many points.
            Proof of the theorem.
            This cannot be assigned unambiguously. □""")
        a, b = p["nodes"]
        self.assertNotEqual(a["label"], b["label"])
        self.assertIn("Every point", a["statement"])
        self.assertIn("infinitely", b["statement"])
        self.assertFalse(a["proof"] or b["proof"])

    def test_small_caps_and_chinese_spacing_preserve_layout(self):
        p = as_pdf("""Estimates
            M A I N  T H E O R E M   1 . 2. All values are bounded.
            L E M M A  2 . 1. There is a uniform bound.
            P R O O F. Let us calculate
                       j
                      x = 0
                        ≤ 1           (2.1)
            □
            P R O O F of T H E O R E M 1 . 2. Apply Lemma 2.1. □""")
        main, lemma = p["nodes"]
        self.assertEqual([main["label"], lemma["label"]], ["定理 1.2", "引理 2.1"])
        self.assertEqual(main["dependencies"], [lemma["id"]])
        self.assertEqual(lemma["proof"][-1]["number"], "2.1")
        self.assertEqual([line["relation"] for line in lemma["proof"][-1]["lines"]], ["=", "≤"])
        p = as_pdf("""闭区间
            引 理 一、闭区间有界。
            证 明：两端点有限。□
            主 定 理（有界性）：有限个闭区间的并有界。
            证 明：由引理一可得。□""")
        a, b = p["nodes"]
        self.assertEqual(a["label"], "引理 一")
        self.assertEqual(b["title"], "有界性")
        self.assertEqual(b["dependencies"], [a["id"]])
        self.assertEqual(p["mainId"], b["id"])

    def test_manual_tex_headings_with_formal_helpers_and_counter(self):
        p = parse_paper(rb"""
            \section{Estimates}
            \noindent {\bf Lemma (Average).}\label{avg} The average is bounded.
            \emph{Proof.} Apply the triangle inequality. \qed This is commentary.
            \paragraph*{Main Theorem.}\label{goal} A finite average exists.
            \begin{lemma}This is independent.\end{lemma}
            \textsc{Proof of Theorem~\ref{goal}.} By \ref{avg} we conclude.
            \section{Applications}
            Outside the proof.
        """, "source.tex")
        avg, main, formal = p["nodes"]
        self.assertEqual(avg["title"], "Average")
        self.assertNotIn("commentary", str(avg["proof"]))
        self.assertEqual(main["dependencies"], [avg["id"]])
        self.assertEqual(main["id"], p["mainId"])
        self.assertNotIn("Outside", str(main["proof"]))
        self.assertEqual(formal["label"], "引理 1")
        self.assertFalse(formal["proof"])

    def test_formatted_declarations_thmtools_and_starred_alias(self):
        p = parse_paper(rb"""
            \newtheorem{bound}{\textsc{Lemma}}[section]
            \declaretheorem[name=Theorem,sibling=bound]{big}
            \declaretheorem[name={Proposition},numbered=no]{small}
            \newtheorem*{myresult*}{Main Theorem}
            \begin{document}
            \section{Results}
            \begin{bound}A useful inequality.\end{bound}
            \begin{big}A related result.\end{big}
            \begin{small}One application.\end{small}
            \begin{myresult*}All applications.\end{myresult*}
            \begin{proof}Applying Lemma 1.1 gives the result.\end{proof}
            \end{document}
        """, "source.tex")
        a, b, c, d = p["nodes"]
        self.assertEqual((a["label"], b["label"]), ("引理 1.1", "定理 1.2"))
        self.assertTrue(c["label"].startswith("命题（未编号"))
        self.assertTrue(d["label"].startswith("定理（未编号"))
        self.assertEqual(d["dependencies"], [a["id"]])
        self.assertEqual(p["mainId"], d["id"])

    def test_running_references_are_not_new_results(self):
        _, spans, _ = pdf_spans("""A paper
            Our method is based on the approach of
            Theorem (A prior estimate). This was known earlier.
            Lemma 3 shows how to argue.
            Theorem 1 follows from the observations below.
            定理一的证明只需要一个界。
            Theorem
            is another word for a proven result.
            References
            Theorem. A title in the bibliography.""")
        self.assertFalse(spans)

    def test_bare_article_starts_statement_not_letter_number(self):
        p = as_pdf("""Some estimates
            Theorem
            A uniformly bounded family satisfies the estimate.
            Proof. Direct. □
            Lemma (missing statement).
            References""")
        self.assertEqual(len(p["nodes"]), 1)
        self.assertTrue(p["nodes"][0]["statement"].startswith("A uniformly"))
        self.assertIn("未编号", p["nodes"][0]["label"])

    def test_empty_manual_heading_does_not_break_nested_edges(self):
        p = parse_paper(rb"""
            \textbf{Lemma.}
            \begin{theorem}The assertion holds.\end{theorem}
            \begin{proof}
            \begin{claim}Every element has a bound.\end{claim}
            This concludes the proof.
            \end{proof}
        """, "demo.tex")
        main, helper = p["nodes"]
        self.assertEqual(main["dependencies"], [helper["id"]])

    def test_private_parser_markers_cannot_come_from_tex(self):
        raw = "start\ue000\ue001\ue002\ue003end"
        self.assertEqual(extract_text(raw.encode(), "x.tex"), "startend")
