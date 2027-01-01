"""Original synthetic layouts for long proofs in multiple numbered parts."""
from pathlib import Path
import shutil
from unittest import TestCase, skipUnless

from server.chapters import chapter_spans
from server.paper_source import extract_text


def pages(*bodies):
    return "\f".join(
        f"讲义{' ' * i}课堂笔记\n\n{body}\n\n整理稿{' ' * (i + 1)}{i}\n"
        for i, body in enumerate(bodies, 1)
    ) + "\f"


class ChapterTests(TestCase):
    def test_long_proof_and_supplements(self):
        doc = pages(
            "有限和与平均值\n练习讲解\n定理    均值估计\n给定一列有界实数，算术平均不超过其上界。\n"
            "\n关于前提的说明\n    此处不涉及无限和。",
            "01 用逐项不等式求和\n1.1    正项情形\n设上界为常数。\n            a ≤ c\n              ≤ M       (3)",
            "1.2    一般情形\n    同理可得一般形式。\n",
            "02 除以正整数\n2.1    保持不等号方向\n用第一节的估计除以项数。定理得证。 □\n"
            "2.2    等号情形\n仅在每项相等时成立。",
            "03 另一种思路\n利用凸性也可证明。",
            "04 补充一     关于极限\n有限平均不一定有极限。□\n参考文献\n[1] 练习集。",
        )
        title, (main, first, second, *extras) = chapter_spans(doc)
        self.assertEqual(title, "有限和与平均值")
        self.assertEqual((main.kind, main.number, main.heading), ("theorem", "", "均值估计"))
        self.assertEqual(main.statement, "给定一列有界实数，算术平均不超过其上界。")
        self.assertTrue(main.main)
        self.assertEqual(main.proof, "")
        self.assertEqual((main.page, main.statement_end_page, main.proof_page, main.proof_end_page), (1, 1, 2, 4))
        self.assertEqual((first.page, first.proof_page, first.proof_end_page), (2, 2, 3))
        self.assertEqual(first.heading, first.statement)
        self.assertEqual(first.section, "01 用逐项不等式求和")
        self.assertIn("1.1    正项情形", first.proof)
        self.assertIn("1.2    一般情形", first.proof)
        self.assertIn("            a ≤ c\n              ≤ M       (3)", first.proof)
        self.assertIn("2.2    等号情形", second.proof)
        self.assertNotIn("参考文献", extras[-1].proof)
        self.assertEqual([s.number for s in (first, second, *extras)], ["01", "02", "03", "04"])
        for stage in (first, second, *extras):
            self.assertEqual(stage.kind, "claim")
            self.assertEqual(stage.is_supplement, stage in extras)
            self.assertEqual(stage.children, [])
            self.assertNotIn("课堂笔记", stage.proof)
            self.assertNotIn("整理稿", stage.proof)

    def test_explicit_proof_opening_and_appendix(self):
        doc = """Averaging real numbers
Main Theorem (A uniform estimate).
All averages lie between the two extrema.
Remark. We use only finite sums.
Proof.
1. Upper estimate
Bound each term from above.
2. Lower estimate
Apply the first section to the negatives.
3. Appendix
Variations on this approach.
References
[1] Another source."""
        _, (main, a, b, tail) = chapter_spans(doc)
        self.assertEqual(main.heading, "A uniform estimate")
        self.assertEqual(main.statement, "All averages lie between the two extrema.")
        self.assertFalse(a.is_supplement or b.is_supplement)
        self.assertTrue(tail.is_supplement)
        self.assertEqual(tail.proof, "Variations on this approach.")

    def test_multiple_proofs_and_nonproofs_fall_through(self):
        for text in [
            "Note\nTheorem 1. An estimate.\nProof.\n1. Step one\nCompute.\n2. Step two\nDone. □",
            "Notes\n定理    极限\n设一列实数收敛。\n01 界\n引理 1. 有界性。\n02 极限\n定理得证。",
            "Notes\n定理   初等估计\n只有一节。\n01 证明\n直接计算。□",
            "Notes\n定理   初等估计\n没有证明。\n01 历史\n作者介绍。\n02 参考文献\n文章索引。",
            "Notes\n01 Introduction\nAn equation.\n02 Proofs\nProof. Done. □",
            "Notes\n定理   初等估计\n01 缺陈述\n只有介绍。\n02 结束\n定理得证。",
        ]:
            with self.subTest(text=text):
                self.assertIsNone(chapter_spans(text))

    def test_chinese_chapter_numbers_and_page_boundaries(self):
        text = pages(
            "整数求和\n定理    两种排列的和相同\n给定有限个整数，",
            "任意排列不改变总和。\n第 1 节 交换相邻两项\n交换律保证和不变。",
            "第 2 节 逐步还原排列\n重复第一节可还原。证毕。",
        )
        _, (root, first, last) = chapter_spans(text)
        self.assertEqual((root.page, root.statement_end_page, root.proof_page, root.proof_end_page), (1, 2, 2, 3))
        self.assertIn("任意排列", root.statement)
        self.assertEqual((first.heading, last.heading), ("交换相邻两项", "逐步还原排列"))

    @skipUnless(shutil.which("pdftotext"), "Poppler required")
    def test_multi_result_pdf_falls_through(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "heat-flow.pdf"
        self.assertIsNone(chapter_spans(extract_text(example.read_bytes(), example.name)))
