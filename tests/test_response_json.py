import json
import unittest

from server.response_json import loads


class ResponseJSONTests(unittest.TestCase):
    def test_strict_json_preserved(self):
        values = [r"\frac{\alpha}{x}", r"\\", r"\rho+\beta", '\nnext\tvalue\r\n',
                  'comma,] and "quoted"', "百分之五 \\%", "α≤β", "a\\\"b", "Then\nu = 1"]
        data = {"sections": [{"points": values}]}
        self.assertEqual(loads(json.dumps(data)), data)
        self.assertEqual(loads(r'{"quote":"a\/b\u03B1"}'), {"quote": "a/bα"})

    def test_repair_one_object_only(self):
        for wrapper in ("\ufeff  {} ", "答案如下\n{}\n以上。", "\x60\x60\x60json\n{}\n\x60\x60\x60",
                        "摘录\n\x60\x60\x60JSON\n{}\n\x60\x60\x60\n完毕。"):
            content = wrapper.format('{"blocks":[{"id":"b1",}, ], "sections":[],}')
            self.assertEqual(loads(content), {"blocks":[{"id":"b1"}], "sections":[]})

    def test_tex_inside_strings_only(self):
        for tex in (r"$\frac{\rho}{\beta} + \nabla u$", r"\begin{equation}\rho",
                    r"$\alpha\in\mathbb R$, $\partial_t u$.", r"\underline{x} + \theta",
                    r"\eqref{eq:1} \ref{lem:2} \cite{Lin}", r"$\nu(\bmu+\bmd)\tag{1}$"):
            self.assertEqual(loads('{"quote":"' + tex + '"}')["quote"], tex)
        mixed = '{"quote":"a,\n] ' + r'\partial x, \\rho, \"ok\"' + '",}'
        self.assertEqual(loads(mixed), {"quote": 'a,\n] \\partial x, \\rho, "ok"'})

    def test_refuse_ambiguous_or_partial_text(self):
        for bad in ('{"a":{}', '{"a":[1,', '{"quote":"cut', '{"a":1}{"b":2}', '{"a":1}\n{}',
                    '{"a":[],"a":{}}', '[{"a":[]}]', 'answer [ {} ]', '{"a":NaN}',
                    '<think>{"x":1}</think>\n{}', '<THINK>foo</THINK>\n{}',
                    'prefix { "x": [ { "blocks":[] } ', '[]', '{"a":true,,"b":1}',
                    '{"a":[,]}', '{"a":{,}}', r'{"x":"\u12"}', '{"q":"private raw data}',
                    '{' + '[' * 5000 + '}', '\x60\x60\x60json\n{"blocks":[]}', "x" * 1000001, None):
            with self.subTest(sample=str(bad)[:32]), self.assertRaises(ValueError) as ctx:
                loads(bad)
            self.assertEqual(str(ctx.exception), "无效的模型 JSON")
            self.assertIsNone(ctx.exception.__context__)

    def test_no_unwrapping_of_fake_nested_answer(self):
        self.assertNotIn("blocks", loads('{"metadata":{"blocks":[{"id":"b5"}]}}'))


if __name__ == "__main__":
    unittest.main()
