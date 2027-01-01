"""Parser contract and end-to-end checks on the two distributable source files."""
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from server.parser import parse_paper


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def parse_tex(text: str) -> dict:
    return parse_paper(text.encode(), "example.tex")


def parse_pdf_layout(text: str) -> dict:
    with patch("server.parser.extract_text", return_value=text):
        return parse_paper(b"", "layout.pdf")


class ParserTests(unittest.TestCase):
    def check_example(self, ext):
        path = EXAMPLES / ("gradient-descent." + ext)
        result = parse_paper(path.read_bytes(), path.name)
        self.assertEqual(result["title"], "梯度下降法的线性收敛性")
        nodes = result["nodes"]
        self.assertEqual([n["label"] for n in nodes],
                         ["引理 2.1", "命题 2.2", "引理 2.3", "引理 2.4", "定理 3.1"])
        self.assertEqual(result["mainId"], nodes[4]["id"])
        self.assertCountEqual(nodes[4]["dependencies"], [nodes[2]["id"], nodes[3]["id"]])
        self.assertEqual(nodes[2]["dependencies"], [nodes[0]["id"]])
        self.assertEqual(nodes[3]["dependencies"], [nodes[1]["id"]])
        self.assertEqual(nodes[3]["external"], ["RW98"])
        self.assertEqual(result["references"][0]["label"], "[RW98]")
        blocks = {block["number"]: block for n in nodes for block in n["proof"] if "number" in block}
        self.assertEqual(list(blocks), list("123456789"))
        for number, reference in [("3", "2"), ("4", "1"), ("5", "3"), ("6", "3"), ("9", "8")]:
            self.assertIn(reference, blocks[number]["lines"][0]["refs"])
        return result, blocks

    def test_tex_complete_paper(self):
        result, blocks = self.check_example("tex")
        self.assertEqual(result["authors"], "Math Atom")
        self.assertIn(r"\le", result["nodes"][0]["summary"])
        self.assertEqual(len(blocks["1"]["lines"]), 4)
        self.assertIn(r"\frac", blocks["1"]["lines"][3]["tex"])
        self.assertEqual(result["references"][0]["title"], "Variational Analysis")

    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler not installed")
    def test_pdf_complete_paper(self):
        result, blocks = self.check_example("pdf")
        self.assertEqual(result["nodes"][-1]["page"], 3)
        self.assertIn("\n", blocks["1"]["rawLayout"])
        self.assertIn("PDF", result["warnings"][0])

    def test_pdf_alignment_anchors_keep_stacked_fragments_and_source_page(self):
        paper = parse_pdf_layout("""Bounds
        Theorem 1.1. It is bounded.
        Proof. We begin.
        \f
                     j
                x = a
                  ≤ b
                  ≤ c       (3.1)
        QED""")
        block = paper["nodes"][0]["proof"][-1]
        self.assertEqual(block["page"], 2)
        self.assertEqual(block["number"], "3.1")
        self.assertEqual([line["relation"] for line in block["lines"]], ["=", "≤", "≤"])
        rows = block["rawLayout"].splitlines()
        self.assertIn("j", rows[0])
        for line in block["lines"]:
            row = rows[line["rawRow"]]
            self.assertEqual(row[line["relationColumn"]], line["relation"])
            self.assertEqual(line["tex"], row.strip())

    def test_pdf_different_left_sides_do_not_form_one_derivation(self):
        paper = parse_pdf_layout("""Bounds
        Theorem 1.1. Both numbers are bounded.
        Proof. We have
                    j
               x = a
               y = b        (1.2)
        QED""")
        block = paper["nodes"][0]["proof"][-1]
        self.assertIn("rawLayout", block)
        self.assertEqual(len(block["lines"]), 1)
        self.assertNotIn("relation", block["lines"][0])

    def test_explicit_citation_roles_and_nested_proposition(self):
        result = parse_tex(r"""
        \begin{theorem}[Main theorem]\label{thm:main}If $x,y>0$, then $x+y>0$.\end{theorem}
        \begin{proof}
            We follow the method of \cite{idea} and use the result of \cite{applied}.
            \begin{proposition}[\cite[Theorem 1]{wrapped}]\label{a}Every square is nonnegative.\end{proposition}
            \begin{proof}By \cite[Lemma 2]{wrapped}.\end{proof}
            Applying Proposition~\ref{a} completes the proof.
        \end{proof}
        \bibitem[AB01]{idea} A method paper.
        \bibitem[CD04]{applied} A theorem paper.
        \bibitem[EF06]{wrapped} A third paper.
        """)
        main, prop = result["nodes"]
        self.assertEqual(main["dependencies"], [prop["id"]])
        self.assertEqual(main["external"], ["applied"])
        self.assertEqual(prop["external"], ["wrapped"])
        self.assertNotIn("wrapped", str(main["proof"]))
        self.assertEqual(main["assumptions"], ["If $x,y>0$"])
        self.assertEqual(main["summary"], "$x+y>0$.")
        self.assertEqual(prop["title"], "[EF06, Theorem 1]")
        self.assertCountEqual([r["label"] for r in result["references"]], ["[AB01]", "[CD04]", "[EF06]"])

    def test_no_edge_for_method_or_bibliographic_mention(self):
        p = parse_tex(r"""
        \begin{lemma}若 $x > 0$，则 $x^2 > 0$。\end{lemma}
        \begin{proof}
        借鉴文献 \cite{old} 的技巧。另见 \cite{overview}。
        使用 \cite[定理 2]{src} 中的结论，随后采用 \cite{proof} 的方法。
        \end{proof}""")
        self.assertEqual(p["nodes"][0]["external"], ["src"])
        self.assertEqual(p["nodes"][0]["dependencies"], [])
        self.assertEqual(p["nodes"][0]["assumptions"], ["若 $x > 0$"])

    def test_grouped_references_and_separate_proof_section(self):
        p = parse_tex(r"""
        \begin{theorem}\label{main}If $a>0$ then $a^2>0$.\end{theorem}
        \begin{lemma}A.\end{lemma}
        \begin{lemma}B.\end{lemma}
        \begin{lemma}C.\end{lemma}
        \section[Proof]{Proof of Theorem \ref{main}}
        \begin{proof}By Lemmas 1 and 2, and Lemma 3 of [AB20], we are done.\end{proof}
        \bibitem[AB20]{source}A. Author and B. Author. \emph{Title}. 2020.""")
        main, a, b, c = p["nodes"]
        self.assertEqual(main["dependencies"], [a["id"], b["id"]])
        self.assertEqual(main["external"], ["source"])
        self.assertEqual(main["assumptions"], ["If $a>0$"])
        self.assertFalse(c["proof"])

    def test_source_at_start_of_restatement(self):
        p = parse_tex(r"""
        \begin{proposition}\label{wrapped}(\cite{AB20}) Every square is nonnegative.\end{proposition}
        \begin{theorem}\label{main}The claim.\end{theorem}
        \begin{proof}By \autoref{wrapped} the result follows.\end{proof}""")
        prop, main = p["nodes"]
        self.assertEqual(prop["external"], ["AB20"])
        self.assertEqual(main["dependencies"], [prop["id"]])
        self.assertFalse(main["external"])

    def test_custom_environments_forward_references_and_postponed_proof(self):
        p = parse_tex(r"""
        \title{A \textbf{small} example}\date{January 2024}
        \newtheorem{result}{Theorem}[section]
        \newtheorem{de}[result]{Definition}
        \newtheorem{helper}[result]{Lemma}
        \section{Results}
        % \begin{lemma}A comment.\end{lemma}
        \begin{de}A set.\end{de}
        \begin{result}\label{thm:main}The conclusion.\end{result}
        \begin{helper}\label{h}The ingredient.\end{helper}
        \begin{proof}Direct calculation.\end{proof}
        \begin{proof}[Proof of Theorem~\ref{thm:main}]
        Apply \cref{h}. Also see Theorem~\ref{thm:main}.
        \end{proof}
        \section{Appendix}
        \begin{result}Other result.\end{result}
        """)
        main, helper, other = p["nodes"]
        self.assertEqual(p["title"], "A small example")
        self.assertEqual(p["year"], "2024")
        self.assertEqual([main["label"], helper["label"], other["label"]], ["定理 1.2", "引理 1.3", "定理 2.1"])
        self.assertEqual(main["dependencies"], [helper["id"]])
        self.assertIn("引理 1.3", main["proof"][0]["text"])
        self.assertEqual(helper["proof"][0]["text"], "Direct calculation.")

    def test_equation_numbers_tags_and_definitions(self):
        result = parse_tex(r"""
        \numberwithin{equation}{section}
        \section{Data}
        \begin{lemma}\label{first}
        Let $f$ be differentiable. Then it is continuous.
        \end{lemma}
        \begin{proof}
        Define \begin{equation}g:=x^2\label{def}\end{equation}
        Hence by \eqref{def},
        \begin{align}
        g&=x\cdot x\label{prod}\\
        &= x^2\tag{3.5}\label{same}
        \end{align}
        By \eqref{same} we get \[\begin{aligned} a &= b \\ &= c\\ &\ge d\end{aligned}\]
        \end{proof}""")
        blocks = [b for b in result["nodes"][0]["proof"] if b["type"] == "equation"]
        self.assertEqual([b.get("number") for b in blocks], ["1.1", "1.2", "3.5", None])
        self.assertTrue(blocks[0]["definition"])
        self.assertEqual(blocks[1]["lines"][0]["refs"], ["1.1"])
        self.assertEqual(blocks[-1]["lines"][0]["refs"], ["3.5"])
        self.assertEqual(blocks[-1]["lines"][2]["tex"], r"\ge d")

    def test_pdf_textual_references(self):
        source = """Test paper
        Lemma 1. If x > 0, then x is nonzero.
        Proof. Direct. QED
        Theorem 2 (Main result). The map is injective.
        Proof. By Lemma 1 and [3, Theorem 1], the claim follows.
        Using the method of [4] is also possible.
        x = 3      (2)
        References
        [3] A. Author, A theorem, 1990.
        [4] A. Author, A method, 1992."""
        with patch("server.parser.extract_text", return_value=source):
            p = parse_paper(b"", "Test.pdf")
        lemma, main = p["nodes"]
        self.assertEqual(main["dependencies"], [lemma["id"]])
        self.assertEqual(main["external"], ["3"])
        self.assertEqual(main["proof"][-1]["number"], "2")
        self.assertNotIn("References", str(main["proof"]))

    def test_pdf_wrapped_proposition(self):
        source = """A paper
        Theorem 2. The main result. Proof. We need the following result.
        Proposition 3 ([AB20]). An ingredient.
        By Proposition 3, the proof is complete. QED
        References
        [AB20] Prior work."""
        with patch("server.parser.extract_text", return_value=source):
            p = parse_paper(b"", "Test.pdf")
        main, prop = p["nodes"]
        self.assertEqual(main["dependencies"], [prop["id"]])
        self.assertEqual(prop["external"], ["AB20"])
        self.assertEqual(main["external"], [])
        self.assertNotIn("proof is complete", prop["statement"])
        self.assertIn("proof is complete", main["proof"][0]["text"])

    def test_delayed_proof_plural_section_two_subsections_and_page_ranges(self):
        paper = parse_pdf_layout("""Continuity on finite intervals
        Table of Contents
        Theorem 1.1. Continuity . . . . . 3
        4. Proofs of Theorem 1.1      9
        1. Main result
        Our main result is as follows.
        Theorem
        1.1. Every map in the class has
        \f
        a continuous extension to the boundary.
        Remark. We postpone the proof to Section 4.
        3. Technical results
        The following bound will be useful.
        Lemma 3.1. Uniform estimate.
        (3.1)      c = 1
        Proof. Direct. □
        Lemma 3.2. A second estimate.
        Proof. Computing the maximum gives
                  b = 2               (3.2)
        QED
        Proposition 3.3. A limit exists.
        Proof. Direct. □
        Lemma 3.4. An unrelated result.
        Proof. Direct. □
        \f
        4. Proofs of
        Theorem 1.1
        4.1. Existence of a limit.
        Combining (3.1) and (3.2) gives the estimate.
        As in [21], we use the same method.
        \f
        4.2. Extension to the boundary.
        By Proposition 3.3, this suffices.
        This completes the proof of Theorem 1.1.
        Acknowledgments. We thank the organizers.
        References
        [21] Another article.
        """)
        main, first, second, prop, unrelated = paper["nodes"]
        self.assertEqual(main["id"], paper["mainId"])
        self.assertEqual([main[k] for k in ("page", "statementEndPage", "proofPage", "proofEndPage")],
                         [1, 2, 3, 4])
        self.assertNotIn("Remark", main["statement"])
        self.assertIn("continuous extension", main["statement"])
        self.assertIn("4.1. Existence", str(main["proof"]))
        self.assertIn("4.2. Extension", str(main["proof"]))
        self.assertNotIn("organizers", str(main["proof"]))
        self.assertEqual(first["leadIn"], "The following bound will be useful.")
        self.assertCountEqual(main["dependencies"], [first["id"], second["id"], prop["id"]])
        self.assertEqual(main["external"], [])
        self.assertNotIn("estimate", str(unrelated["proof"]))
        self.assertEqual(main["equationDependencies"], [
            {"target": first["id"], "source": "statement", "number": "3.1"},
            {"target": second["id"], "source": "proof", "number": "3.2"},
        ])

    def test_pdf_named_delayed_proof_ranges_and_no_phantom_headings(self):
        for heading in ["Proof of Theorem 1.1.", "4. Proof of Theorem 1.1\nProof.",
                        "Proof of Theorem\n1.1.", "定理 1.1 的证明："]:
            with self.subTest(heading=heading):
                paper = parse_pdf_layout(f"""A paper
                Theorem 1.1 (Main result). The conclusions hold.
                Remark. Theorem 1.1 has several consequences.
                Lemma 3.1. A.
                Lemma 3.2. B.
                Lemma 3.3. C.
                Lemma 3.4. D.
                Lemma 3.5. Extra.
                {heading}
                Lemmas 3.1–3.4 imply a useful estimate.
                Lemma 3.1 gives more.
                Theorem 1.1 follows by combining these estimates.
                □""")
                main, *helpers = paper["nodes"]
                self.assertEqual(len(helpers), 5)
                self.assertEqual(main["dependencies"], [h["id"] for h in helpers[:4]])
                self.assertFalse(helpers[-1]["proof"])
                self.assertIn("gives more", str(main["proof"]))

    def test_unresolved_proof_target_does_not_attach_to_last_lemma(self):
        paper = parse_pdf_layout("""Theorem 1.1. The main estimate.
        Lemma 2.1. An elementary bound.
        Proof of Theorem 8.8. By Lemma 2.1, this follows. □""")
        self.assertFalse(any(n["proof"] for n in paper["nodes"]))

    def test_named_closing_sentence_identifies_detached_proof(self):
        paper = parse_pdf_layout("""Theorem 1.1. Every sequence converges.
        Lemma 2.1. Tails are small.
        Proof. This is immediate. □
        3. Convergence
        By Lemma 2.1, the sequence is Cauchy.
        This completes the proof of Theorem 1.1.
        Appendix""")
        main, lemma = paper["nodes"]
        self.assertEqual(main["dependencies"], [lemma["id"]])
        self.assertIn("Cauchy", str(main["proof"]))
        self.assertNotIn("Cauchy", str(lemma["proof"]))

    def test_tex_plain_section_and_typed_formula_provenance(self):
        p = parse_tex(r"""
        \begin{theorem}\label{main}The assertion.\end{theorem}
        \begin{lemma}Bound A.\begin{equation}a=2\label{eq:a}\end{equation}\end{lemma}
        \begin{lemma}Bound B.\end{lemma}
        \begin{proof}\begin{equation}b=3\label{eq:b}\end{equation}\end{proof}
        \begin{lemma}Unrelated.\end{lemma}
        \section{Proof of Theorem~\ref{main}}
        By \eqref{eq:a} and \eqref{eq:b}, the estimate follows.
        \subsection{Conclusion}
        The result follows by continuity.
        \section{Applications}
        No further assumptions are needed.
        """)
        main, a, b, extra = p["nodes"]
        self.assertEqual(main["dependencies"], [a["id"], b["id"]])
        self.assertFalse(extra["proof"])
        self.assertEqual(main["equationDependencies"], [
            {"target": a["id"], "source": "statement", "number": "1"},
            {"target": b["id"], "source": "proof", "number": "2"},
        ])
        self.assertIn("continuity", str(main["proof"]))
        self.assertNotIn("assumptions", str(main["proof"]))

    def test_ambiguous_equation_numbers_and_methods_do_not_add_edges(self):
        p = parse_tex(r"""
        \begin{lemma}A.\end{lemma}
        \begin{proof}\begin{equation}a=1\tag{2.2}\end{equation}\end{proof}
        \begin{lemma}B.\end{lemma}
        \begin{proof}\begin{equation}b=2\tag{2.2}\end{equation}\end{proof}
        \begin{lemma}C.\end{lemma}
        \begin{proof}\begin{equation}c=3\tag{2.3}\end{equation}\end{proof}
        \begin{theorem}D.\end{theorem}
        \begin{proof}By (2.2), we get the estimate.
        The method of Lemma 3 and the method of (2.3) suggest this procedure.
        \end{proof}""")
        self.assertEqual(p["nodes"][-1]["dependencies"], [])

    def test_step_references_exclude_goals_and_previous_sentences(self):
        paper = parse_pdf_layout("""A worked example
        Theorem 1.1. The following bound holds.
                  x < 8            (1.2)
        Lemma 2.1. First bound.
                  x < 4            (2.1)
        Lemma 2.2. Second bound.
                  y < 1            (2.2)
        Proof of Theorem 1.1.
        It remains to prove the final estimate (1.2). First, we calculate
                  y = 0            (3.1)
        Combining this with (2.1) gives (3.1). Next, by (2.2) we have
                  y < 2            (3.2)
        This completes the proof of Theorem 1.1.""")
        steps = [b for b in paper["nodes"][0]["proof"] if b["type"] == "equation"]
        self.assertEqual(len(steps), 2)
        self.assertNotIn("refs", steps[0]["lines"][0])
        self.assertEqual(steps[1]["lines"][0]["refs"], ["2.2"])

    def test_leading_attribution_is_local_to_the_restatement(self):
        paper = parse_pdf_layout("""Uniform bounds
        Theorem 1.1. A uniform bound holds.
        2. Auxiliary results
        The following inequality (see [7]) is needed.
        Lemma 2.1. All values are bounded.
        Proof of Theorem 1.1. By Lemma 2.1 the conclusion follows, as in [8].
        References
        [7] Source paper.
        [8] Technique paper.""")
        main, lemma = paper["nodes"]
        self.assertEqual(main["external"], [])
        self.assertEqual(lemma["external"], ["7"])
        self.assertEqual(main["dependencies"], [lemma["id"]])

    def test_cycles_warn_and_do_not_propagate(self):
        p = parse_tex(r"""
        \begin{theorem}\label{a}A.\end{theorem}
        \begin{proof}By \ref{b}.\end{proof}
        \begin{lemma}\label{b}B.\end{lemma}
        \begin{proof}By \ref{a}.\end{proof}""")
        self.assertIn("形成环", str(p["warnings"]))
        self.assertEqual(p["nodes"][1]["dependencies"], [])

    def test_invalid_inputs_and_no_file_expansion(self):
        for data, name in [(b"", "empty.tex"), (b"oops", "bad.pdf"), (b"abc", "a.txt"),
                           (b"\\input{/etc/passwd}", "missing.tex"), (b"\x00", "bad.tex")]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                parse_paper(data, name)
        with patch("subprocess.run") as execute:
            paper = parse_tex(r"""
            \input{/etc/passwd}
            \begin{lemma}True.\end{lemma}
            \begin{proof}\write18{echo foo}\end{proof}""")
            execute.assert_not_called()
            self.assertIn("外部 TeX", str(paper["warnings"]))


if __name__ == "__main__":
    unittest.main()

