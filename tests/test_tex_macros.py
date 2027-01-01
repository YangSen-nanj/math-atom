"""Document-local, non-executing TeX math alias extraction."""
import unittest

from server.tex_macros import read_macros


class TexMacroTests(unittest.TestCase):
    def test_velocity_director_and_norm(self):
        macros = read_macros(r"""
        \documentclass{article}
        \newcommand{\bmu}{\bm{u}}
        \def\bmd{\boldsymbol{d}}
        \newcommand*\norm[1]{\left\Vert #1\right\Vert}
        \begin{document}
        \begin{proof}
        $\bmu_0^\delta=j_\delta*\bmu_0,\quad\bmd_0^\delta=j_\delta*\bmd_0$.
        \end{proof}
        \end{document}
        """)
        self.assertEqual(macros, {r"\bmu": r"\bm{u}", r"\bmd": r"\boldsymbol{d}",
                                  r"\norm": r"\left\Vert #1\right\Vert"})
        self.assertEqual(read_macros(r"\begin{document}$\bmu$"), {})

    def test_nested_forward_aliases_and_parameters(self):
        macros = read_macros(r"""
        \DeclareRobustCommand{\bmu}{\vectorstyle{u}}
        \newcommand {\vectorstyle} [1] {\mathbf{#1}}
        \def\pair#1#2{\left\{#1,#2\right\}}
        \DeclareMathOperator{\curl}{curl}
        \DeclareMathOperator*{\esssup}{ess\,sup}
        """)
        self.assertEqual(macros, {r"\bmu": r"\vectorstyle{u}", r"\vectorstyle": r"\mathbf{#1}",
                                  r"\pair": r"\left\{#1,#2\right\}",
                                  r"\curl": r"\operatorname{curl}",
                                  r"\esssup": r"\operatorname*{ess\,sup}"})

    def test_scoping_comments_and_redefinitions(self):
        macros = read_macros(r"""
        % \def\hidden{x}
        \begin{comment}\newcommand\remark{x}\end{comment}
        \newcommand\bmu{\bm{x}}
        \renewcommand*{\bmu}{\bm{u}}
        \providecommand{\bmu}{w}
        \providecommand\bmd{\bm{d}}
        \begin{document}
        \def\Reals{\mathbb{R}}
        {\def\bmd{\bm{x}}}
        \begingroup\def\bmd{w}\endgroup
        $\def\bmu{local}\bmu$
        $$\def\bmd{local}\bmd$$
        \[\def\bmu{local}\bmu\]
        \begin{proof}\def\bmu{a}\end{proof}
        \begin{verbatim}\def\foo{x}\end{verbatim}
        \end{document}
        \def\bmu{b}
        """)
        self.assertEqual(macros, {r"\bmu": r"\bm{u}", r"\bmd": r"\bm{d}", r"\Reals": r"\mathbb{R}"})

    def test_unsafe_nested_and_reserved_definitions(self):
        self.assertEqual(read_macros(r"""
        \def\frac#1#2{#1+#2}
        \renewcommand{\left}{x}
        \def\backslash{q}
        \def\textcolor#1#2{#1+#2}
        \def\right{y}
        \newcommand{\trap}{\input{file}}
        \newcommand{\img}{\includegraphics{paper}}
        \def\evil{\href{http://localhost}{x}}
        \newcommand{\meta}{\gdef\alsoevil{bad}}
        \def\action{\csname input\endcsname}
        \def\another{\write18{command}}
        \def\trusted{\htmlClass{hidden}{y}}
        \def\safe{\mathbf{u}}
        """), {r"\safe": r"\mathbf{u}"})

    def test_cycles_and_aliases_to_cycles(self):
        self.assertEqual(read_macros(r"""
        \newcommand{\first}{\second}
        \newcommand{\second}{\first}
        \def\third{\third}
        \def\bad{\first+\third}
        \def\safe{\mathbf{x}}
        """), {r"\safe": r"\mathbf{x}"})

    def test_unsupported_arity_and_invalid_input(self):
        self.assertEqual(read_macros(r"""
        \newcommand{\optional}[2][x]{#1+#2}
        \newcommand{\gap}[2]{#2}
        \newcommand{\bad}{#1}
        \def\weird#2{#2}
        \def\delim#1.#2{#1+#2}
        \def\good#1{#1^2}
        \def\unterminated{\bm{u}
        """), {r"\good": r"#1^2"})

    def test_bounded_definitions(self):
        self.assertEqual(read_macros(r"\def\bmu{" + "x"*8192 + r"}\def\bmd{d}"), {r"\bmd": "d"})
        self.assertEqual(read_macros(r"\newcommand" + " "*262000), {})
        names = ("x" + a + b for a in "abcdefghiJKL" for b in "abcdefghijklmnopqrstuvwxyz")
        self.assertLessEqual(len(read_macros("".join("\\def\\" + name + "{q}" for name in names))), 256)


class MacroRouteTests(unittest.TestCase):
    def test_supplemental_declarations(self):
        from fastapi.testclient import TestClient
        from server.app import app

        with TestClient(app) as client:
            def send(body):
                return client.post("/api/tex-macros", content=body, headers={"X-Atom-Tex-Macros": "1"})

            self.assertEqual(send(br"\def\bmu{\bm{u}}").json(), {"texMacros": {r"\bmu":r"\bm{u}"}})
            self.assertEqual(client.post("/api/tex-macros", content=b"no-header").status_code, 400)
            self.assertEqual(send(br"\def\trap{\input{path}}").status_code, 422)
            self.assertEqual(send(b" "*131073).status_code, 413)
            self.assertEqual(send(b"\xff").status_code, 422)
