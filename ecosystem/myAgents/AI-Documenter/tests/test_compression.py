import unittest
from components.compact import compress
from components.verbatim import compress as original

class Compression(unittest.TestCase):
    def test_preserve_fences_conditions_and_negation(self):
        for body in ["Never run if size > 101 ms.\nOnly with 20 V.",
                     "~~~\na =  42\n~~~", "x | y\nA | B", "    indented\n    more"]:
            unit={"path":"d.md","body":body}
            self.assertEqual(compress({"answer":body},unit),body)
            self.assertEqual(original({},unit),body)

    def test_repeat(self):
        text="Keep a 20 ms margin."
        body=text+"\n\n"+text
        self.assertEqual(compress({"answer":body},{"path":"d.txt","body":body}),text)

    def test_markdown_with_inline_backticks_compacts_without_losing_facts(self):
        body = (
            "## Research allowance\n\n"
            "---\n\n"
            "Set `helpers = false`   to disable cheap researchers.\n\n\n"
            "A resting pool waits 30 minutes before retry via PolicyGateway.\n\n"
            "A resting pool waits 30 minutes before retry via PolicyGateway.\n\n"
            "```python\n"
            "x =  1\n"
            "```"
        )
        out = compress({"answer": body}, {"path": "guide.md", "body": body})
        self.assertLess(len(out), len(body))
        self.assertIn("`helpers = false`", out)
        self.assertIn("30 minutes", out)
        self.assertIn("PolicyGateway", out)
        self.assertEqual(out.count("A resting pool waits 30 minutes"), 1)
        self.assertIn("```python\nx =  1\n```", out)
        self.assertNotIn("---", out)

    def test_long_python_compacts_with_ellipsis_and_guards(self):
        filler = "\n".join(f"    step_{i} = item_{i}" for i in range(18))
        body = (
            "def process(data, limit=30):\n"
            '    """Validate and process payload.\n\n'
            "    Extra background commentary that repeats nothing critical.\n"
            "    Must finish within 30 seconds.\n"
            '    """\n'
            "    if limit <= 0:\n"
            '        raise ValueError("bad limit")\n'
            f"{filler}\n"
            "    return data\n"
        )
        out = compress({"answer": body, "conditions": []}, {"path": "job.py", "body": body})
        self.assertLess(len(out), len(body.strip()))
        self.assertIn("def process(data, limit=30):", out)
        self.assertIn("ValueError", out)
        self.assertIn("30", out)
        self.assertIn("…", out)

    def test_missing_symbol_notice_preserved(self):
        msg = "Client.fetch (not found in section)"
        section = {"path": "s.py", "body": "def other():\n    return 1"}
        self.assertEqual(compress({"answer": msg}, section), msg)
        self.assertEqual(original({"answer": msg}, section), msg)

    def test_structured_full_returns_note_answer(self):
        from components.structured_full import compress as full_compress
        note = {"answer": "def f():\n    return 1\nConditions:\n- none"}
        section = {"path": "f.py", "body": "def f():\n    return 1"}
        self.assertEqual(full_compress(note, section), note["answer"])

    def test_long_python_preserves_upper_snake_policy_constants(self):
        filler = "\n".join(f"    step_{i} = item_{i}" for i in range(16))
        body = (
            "def run_job(proc):\n"
            '    """Run subprocess under policy timeout."""\n'
            f"{filler}\n"
            "    code = proc.wait(CHECK_SECONDS)\n"
            "    return code\n"
        )
        out = compress({"answer": body, "conditions": []}, {"path": "worker.py", "body": body})
        self.assertIn("CHECK_SECONDS", out)
        self.assertIn("…", out)

class ReviewedCases(unittest.TestCase):
    def note(self, body, name="f"):
        from components.ai import propose
        return propose(dict(body=body,symbol=name,path="job.py",title=name))
    def test_nested_symbol(self):
        out=self.note("def outer():\n    if flag:\n        def inner():\n            return 1", "outer.inner")
        self.assertIn("return 1",out["answer"])
    def test_string_whitespace(self):
        out=self.note('    def f():\n        return """a\n        b"""')
        self.assertIn('"""a\n        b"""',out['answer'])
    def test_loop_guard(self):
        out=self.note('def f(xs):\n    for x in xs:\n        raise ValueError()')
        self.assertIn("for x in xs: raise ValueError()",out["conditions"])
    def test_suppression(self):
        out=self.note('def f():\n    with suppress(ValueError):\n        raise ValueError()\n    raise RuntimeError()')
        self.assertIn("raise RuntimeError()",out["conditions"])
