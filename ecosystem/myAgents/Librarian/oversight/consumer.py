"""Consumer checks owned by integration, unchanged by workers."""
import unittest

ROW = dict(path="lib/rate.py", title="quota", symbol="quota", start=1, end=5,
           body='def quota(left):\n    """Return remaining calls."""\n    if left < 0:\n        raise ValueError("negative")\n    return left',
           sha256="a"*64)


class Contract(unittest.TestCase):
    def test_extract(self):
        from components.extract import extract
        units = extract(ROW["path"], ROW["body"])
        self.assertTrue(any(x["symbol"] == "quota" and x["start"] == 1 and x["end"] == 5 and x["body"] == ROW["body"] for x in units))

    def test_ai(self):
        from components.ai import propose
        a = propose(ROW.copy())
        self.assertIn("quota", a["aliases"])
        self.assertIn("quota", a["answer"])
        self.assertTrue(a["conditions"])
        self.assertIsInstance(a["references"], list)
        self.assertEqual(a["key"], propose(dict(ROW,start=2,end=6))["key"])

    def test_human(self):
        from components.human import render
        a = render(ROW.copy(), dict(instructions="STYLE_X", technical="STYLE_Y"), "operators")
        for s in ("STYLE_X", "STYLE_Y", "operators", "quota"):
            self.assertIn(s, a["prompt"])
        self.assertIn("lib/rate.py:1-5", a["markdown"])
        self.assertIn("flowchart", a["diagram"])
        self.assertIn("-->", a["diagram"])
        self.assertNotIn("STYLE_X", a["markdown"])
        self.assertIsInstance(a["comment"], str)
        body = ('def quota(left):\n    """Check availability."""\n'
                '    offer = left > 0 and enabled\n    if offer:\n'
                '        reserve()\n        return left\n    return 0')
        out = render(dict(ROW, start=41, end=47, body=body),
                     dict(instructions="STYLE_X", technical="STYLE_Y"), "operators")
        md = out["markdown"]
        for expected in ("Line 43", "left > 0", "Line 44", "if offer", "File SHA-256"):
            self.assertIn(expected, md)

    def test_compact(self):
        from components.compact import compress
        block = "```text\nfirst\n\nfirst\n\nfirst\n\n\nlast\n```"
        self.assertIn(block, compress({}, dict(path="a.md", body=block + "\n\nend")))
        body = ("def run(x):\n    # Never retry after 30 ms\n    match x:\n"
                "        case value if (ready(value)\n                       and enabled):\n"
                + "            process()\n" * 9 + "            return value")
        result = compress({}, dict(path="a.py", body=body))
        for expected in ("Never retry after 30 ms", "ready(value)", "and enabled", "return value"):
            self.assertIn(expected, result)
        self.assertLessEqual(len(result), len(body))

    def test_filing(self):
        from components.filing import plan
        rows = [dict(path="Note-v1."+str(i)+".md", sha256=str(i%10)*64, size=1) for i in (9,10)]
        result = plan(rows)
        self.assertEqual([r["path"] for r in result if r["recommended"]], ["Note-v1.10.md"])
        self.assertTrue(all(r["target"] and r["version_group"] for r in result))
        with self.assertRaises(ValueError):
            plan([dict(rows[0],path="../evil")])
