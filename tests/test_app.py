"""Exercise Math Atom's HTTP contract with the real parser and sample files."""
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient

from server.app import app


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TEX = (EXAMPLES / "gradient-descent.tex").read_bytes()


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def upload(self, filename, data, provider=None, **headers):
        if filename:
            headers["x-atom-filename"] = quote(filename)
        if provider:
            headers["x-atom-provider"] = provider
        return self.client.post("/api/parse", content=data, headers=headers)

    def check_paper(self, response):
        self.assertEqual(response.status_code, 200, response.text[:300])
        paper = response.json()
        self.assertEqual(paper["title"], "梯度下降法的线性收敛性")
        # Parser IDs differ from curated IDs. Compare every edge by its label.
        labels = {n["id"]: n["label"] for n in paper["nodes"]}
        refs = {r["id"]: r["label"] for r in paper["references"]}
        self.assertEqual(labels[paper["mainId"]], "定理 3.1")
        expected = {
            "定理 3.1": (["引理 2.3", "引理 2.4"], [], ["8", "9"]),
            "引理 2.3": (["引理 2.1"], [], ["4"]),
            "引理 2.4": (["命题 2.2"], ["[RW98]"], ["5", "6", "7"]),
            "引理 2.1": ([], [], ["1"]),
            "命题 2.2": ([], [], ["2", "3"]),
        }
        self.assertCountEqual(labels.values(), expected.keys())
        self.assertEqual(len(labels), len(paper["nodes"]))
        equations = {}
        for node in paper["nodes"]:
            deps, external, numbers = expected[node["label"]]
            self.assertCountEqual([labels[k] for k in node["dependencies"]], deps)
            self.assertCountEqual([refs[k] for k in node["external"]], external)
            self.assertTrue(node["statement"])
            numbered = [b for b in node["proof"] if b["type"] == "equation" and b.get("number")]
            self.assertEqual([b["number"] for b in numbered], numbers)
            equations.update({b["number"]: b["lines"] for b in numbered})
        links = {(num, ref) for num, lines in equations.items()
                 for line in lines for ref in line.get("refs", [])}
        for link in [("3", "2"), ("4", "1"), ("5", "3"), ("6", "3"), ("9", "8")]:
            self.assertIn(link, links)
        for _, target in links:
            self.assertIn(target, equations)
        return equations

    def test_providers(self):
        response = self.client.get("/api/providers")
        self.assertEqual(response.status_code, 200)
        providers = {p["id"]: p for p in response.json()}
        self.assertTrue({"local", "siliconflow", "openrouter"} <= providers.keys())
        self.assertEqual(providers["deepseek"]["url"], "https://api.deepseek.com")
        self.assertEqual(providers["deepseek"]["model"], "deepseek-v4-pro")
        for p in providers.values():
            self.assertTrue(p["name"] and p["url"] and p["model"])
            self.assertNotIn("api_key", p)

    def test_example_has_cross_node_references_but_no_row_annotations(self):
        equations = self.check_paper(self.client.get("/api/example"))
        for step, ref in [(1, "4"), (2, "7")]:
            line = equations["8"][step]
            self.assertNotIn("explanation", line)
            self.assertIn(ref, line["refs"])

    def test_download_and_reimport_tex(self):
        source = self.client.get("/api/example/source")
        self.assertEqual(source.status_code, 200)
        self.assertIn("gradient-descent.tex", source.headers["content-disposition"])
        self.assertEqual(source.content, TEX)
        equations = self.check_paper(self.upload("梯度下降.tex", source.content))
        self.assertEqual(len(equations["8"]), 4)
        self.assertIn(r"\nabla f(x_k)", equations["8"][1]["tex"])

    @unittest.skipUnless(shutil.which("pdftotext"), "PDF import requires Poppler")
    def test_import_pdf(self):
        pdf = (EXAMPLES / "gradient-descent.pdf").read_bytes()
        self.check_paper(self.upload("论文.PDF", pdf))

    def test_bad_uploads(self):
        for filename, content, status in [
            (None, TEX, 400),
            ("paper.txt", TEX, 400),
            ("paper.tex", b"", 400),
            ("paper.pdf", TEX, 400),
            ("paper.tex", b"No numbered results.", 422),
        ]:
            with self.subTest(filename=filename, status=status):
                response = self.upload(filename, content)
                self.assertEqual(response.status_code, status)
                self.assertTrue(response.json()["detail"])
        with patch("server.app.MAX_BYTES", 8):
            self.assertEqual(self.upload("paper.tex", TEX).status_code, 413)

    @patch("server.app.enrich_paper")
    def test_only_allowlisted_provider_receives_credentials(self, enrich):
        secret = "test-key-never-send"
        headers = {"x-atom-key": secret, "x-atom-model": quote("team/math model")}
        rejected = self.upload("paper.tex", TEX, provider="https://untrusted.invalid/v1", **headers)
        self.assertEqual(rejected.status_code, 400)
        enrich.assert_not_awaited()

        enrich.side_effect = lambda paper, **kwargs: paper
        accepted = self.upload("paper.tex", TEX, provider="openrouter", **headers)
        self.check_paper(accepted)
        enrich.assert_awaited_once()
        options = enrich.await_args.kwargs
        self.assertEqual(options["base_url"], "https://openrouter.ai/api/v1")
        self.assertEqual(options["model"], "team/math model")
        self.assertEqual(options["api_key"], secret)
        self.assertNotIn(secret, accepted.text)
        self.assertNotIn(secret, self.client.get("/api/providers").text)

    @patch("server.app.enrich_paper")
    def test_stream_one_result(self, enrich):
        import json
        def generate(paper, *, node_id, on_node, **kwargs):
            selected = next(n for n in paper['nodes'] if n['id'] == node_id)
            on_node({**selected, 'modelAnnotated': True})
            return {**paper, 'warnings': [*paper['warnings'], 'partial']}
        enrich.side_effect = generate
        options = {'x-atom-node':'n5', 'x-atom-stream':'1'}
        stream = self.upload("demo.tex", TEX, "local", **options)
        self.assertEqual(stream.status_code, 200)
        events = [json.loads(line) for line in stream.text.splitlines() if line]
        self.assertEqual(events[0]['node']['id'], "n5")
        self.assertEqual(events[-1], {'done':True,'warnings':['partial']})
        options['x-atom-node'] = 'unknown'
        self.assertEqual(self.upload("demo.tex", TEX, "local", **options).status_code, 422)
        enrich.assert_awaited_once()
