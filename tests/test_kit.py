"""Run the extension CLI in an isolated, freshly exported kit. No network or application server."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import check_makb as check


class KitTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.files, self.count = check.snapshot(None)
        self.extra = self.temp / 'example23.json'
        base = json.loads(self.files["routes.json"])
        entry = base["cards"][0]
        entry.update(id="SAMPLE23-01", tags=["示例测试专用词"], next=["FLOW-01"])
        self.pack = dict(source="示例", citation="测试用", cards=[entry])
        self.extra.write_text(json.dumps(self.pack))

    def test_export_try_and_install(self):
        out = self.temp / 'kit.zip'
        check.export_kit(out, self.files)
        with ZipFile(out) as z:
            self.assertIsNone(z.testzip())
            self.assertFalse(any(path.endswith(('.pdf', '.tex', '.env')) for path in z.namelist()))
            z.extractall(self.temp)
        folder = self.temp / "MAKB"
        target = folder / 'knowledge' / self.extra.name
        self.assertTrue((folder / check.PROMPT).is_file())

        def run(*args):
            return subprocess.run([sys.executable, "-B", "scripts/check_makb.py", *args],
                                  cwd=folder, capture_output=True, encoding='utf-8')

        before = run("--query", "示例测试专用词")
        self.assertEqual(before.returncode, 0, before.stderr)
        self.assertIn("无命中", before.stdout)
        after = run(self.extra, "--query", "示例测试专用词")
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertIn("SAMPLE23-01", after.stdout)
        self.assertFalse(target.exists())
        self.assertEqual(run("--install", self.extra).returncode, 0)
        self.assertEqual(target.read_bytes(), self.extra.read_bytes())
        self.assertNotEqual(run("--install", self.extra).returncode, 0)
        self.assertIn(str(self.count + 1) + " 张", run().stdout)

    def test_reject_bad_input(self):
        for changes in ({"id": "FLOW-01"}, {"next": ["UNKNOWN-91"]}, {"steps": ["$x", "y"]},
                        {"tags": "无效"}, {"tip": "过短"}, {"steps": ["仅一步"]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                card = {**self.pack["cards"][0], **changes}
                data = json.dumps({**self.pack, "cards": [card]}).encode()
                check.validate({**self.files, "candidate.json": data})
        with self.assertRaisesRegex(ValueError, "重复的 JSON"):
            check.validate({"candidate.json": b'{"source":"a","source":"b"}'})
        with self.assertRaisesRegex(ValueError, "原文定位"):
            pack = {**self.pack, "titleKey": "a" * 64, "anchors": {"命题 1": ["FLOW-01"]}}
            check.validate({**self.files, "candidate.json": json.dumps(pack).encode()})

