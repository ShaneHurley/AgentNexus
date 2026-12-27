import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import subprocess
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless((ROOT/'node_modules').is_dir(),"Install the pinned local renderer for HTML")
class Page(unittest.TestCase):
    def test_offline_assets(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/"review.json").write_text(json.dumps(dict(audience="engineers",source="x.py:1-3",writer="offline",myVoice="v4.1.0",sha256="b"*64)))
            (folder/"guide.md").write_text("# Hello\n<script>alert(1)</script>\n![](https://example.org/spy)")
            (folder/"comment.txt").write_text("# Reject < 0")
            (folder/"flow.mmd").write_text("flowchart TD\nA[Start] --> B[Stop]")
            subprocess.run(["node",str(ROOT/'page.mjs'),tmp],check=True)
            html=(folder/"index.html").read_text()
            self.assertNotIn("<script>",html)
            self.assertNotIn('src="https:',html)
            self.assertIn("flow.svg",html)
            svg=(folder/'flow.svg').read_text()
            self.assertNotIn("@import",svg)
            ElementTree.fromstring(svg)

class Accuracy(unittest.TestCase):
    def render(self,body,symbol="f"):
        from components.human import render
        return render(dict(body=body, title=symbol, symbol=symbol, start=1, end=len(body.splitlines()), path="demo.py",sha256="a"*64),
                      {"instructions":"plain","technical":"facts"},"reader")
    def test_mismatch(self):
        for body in ["def unrelated(): pass","def f(): pass\ndef f(): pass"]:
            with self.assertRaises(ValueError):
                self.render(body)
    def test_nested_guard(self):
        result=self.render("def f():\n    def inner(x):\n        if x: raise ValueError()\n    return inner")
        self.assertFalse(result["comment"])
        self.assertNotIn("ValueError",result["markdown"])
    def test_no_docstring(self):
        self.assertIn("x + y",self.render("def f(x,y): return x + y")["markdown"])
    def test_long_label(self):
        self.assertIn("and last",self.render("def f(x,last):\n    if "+"x and "*20+"last: return 0")["diagram"])
    def test_explicit_handler(self):
        graph=self.render("def f():\n    try:\n        prepare()\n        raise KeyError()\n    except KeyError:\n        recover()\n    finally:\n        close()")["diagram"]
        self.assertIn("recover",graph)
        self.assertNotIn("n2 -->|except",graph)
        self.assertNotIn("n4 -->|finally",graph)
