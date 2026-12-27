"""Edge-case unit tests for components.extract."""

import re
import unittest

from components.extract import extract

_LINE_SPLIT_RE = re.compile(r"\r\n|\r|\n")


def _lines(text: str) -> list[str]:
    if not text:
        return []
    parts = _LINE_SPLIT_RE.split(text)
    if text.endswith(("\n", "\r")):
        parts.pop()
    return parts


class TestExtract(unittest.TestCase):
    def assert_valid_units(self, text: str, units: list[dict]) -> None:
        lines = _lines(text)
        seen_spans: set[tuple[int, int]] = set()
        covered: set[int] = set()

        for unit in units:
            self.assertEqual(set(unit.keys()), {"title", "symbol", "start", "end", "body"})
            self.assertIsInstance(unit["title"], str)
            self.assertIsInstance(unit["symbol"], str)
            self.assertIsInstance(unit["start"], int)
            self.assertIsInstance(unit["end"], int)
            self.assertIsInstance(unit["body"], str)

            start, end = unit["start"], unit["end"]
            self.assertGreaterEqual(start, 1)
            self.assertLessEqual(start, end)
            self.assertLessEqual(end, len(lines))
            self.assertNotIn((start, end), seen_spans)
            seen_spans.add((start, end))

            expected = "\n".join(lines[start - 1 : end])
            self.assertEqual(unit["body"], expected)
            covered.update(range(start, end + 1))

        nonblank = {i for i, line in enumerate(lines, start=1) if line.strip()}
        self.assertTrue(nonblank.issubset(covered), f"uncovered lines: {sorted(nonblank - covered)}")

    def test_python_async_decorators_and_nested_qualified_methods(self):
        text = (
            "\"\"\"Module header.\"\"\"\n"
            "import asyncio\n"
            "\n"
            "@dec_one\n"
            "@dec_two(\n"
            "    flag=True,\n"
            ")\n"
            "async def fetch():\n"
            "    return await asyncio.sleep(0)\n"
            "\n"
            "LIMIT = 10\n"
            "\n"
            "@outer_dec\n"
            "class Service:\n"
            "    class Inner:\n"
            "        @staticmethod\n"
            "        async def run():\n"
            "            return 1\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    asyncio.run(fetch())\n"
        )
        units = extract("pkg/service.py", text)
        self.assert_valid_units(text, units)

        by_symbol = {u["symbol"]: u for u in units if u["symbol"]}
        self.assertIn("fetch", by_symbol)
        self.assertEqual((by_symbol["fetch"]["start"], by_symbol["fetch"]["end"]), (4, 9))
        self.assertTrue(by_symbol["fetch"]["body"].startswith("@dec_one\n"))

        self.assertEqual((by_symbol["Service"]["start"], by_symbol["Service"]["end"]), (13, 18))
        self.assertEqual((by_symbol["Service.Inner"]["start"], by_symbol["Service.Inner"]["end"]), (15, 18))
        self.assertEqual(
            (by_symbol["Service.Inner.run"]["start"], by_symbol["Service.Inner.run"]["end"]),
            (16, 18),
        )
        self.assertTrue(by_symbol["Service.Inner.run"]["body"].startswith("        @staticmethod\n"))

        # Leading module notes, mid-file constant, and trailing main block are covered.
        self.assertTrue(any(u["symbol"] == "" and u["start"] == 1 and u["end"] == 2 for u in units))
        self.assertTrue(any(u["symbol"] == "" and u["start"] == 11 and u["end"] == 11 for u in units))
        self.assertTrue(any(u["symbol"] == "" and u["start"] == 20 and u["end"] == 21 for u in units))

    def test_python_without_defs_and_syntax_error_fallback(self):
        script = "VALUE = 42\nprint(VALUE)\n"
        script_units = extract("scripts/run.py", script)
        self.assert_valid_units(script, script_units)
        self.assertEqual(len(script_units), 1)
        self.assertEqual(script_units[0]["symbol"], "")

        broken = "def oops(:\n    return 1\n"
        broken_units = extract("bad.py", broken)
        self.assert_valid_units(broken, broken_units)
        self.assertEqual(len(broken_units), 1)
        self.assertEqual(broken_units[0]["symbol"], "")
        self.assertEqual(broken_units[0]["body"], "def oops(:\n    return 1")

        null_bytes = "x = 1\x00\ny = 2\n"
        null_units = extract("null.py", null_bytes)
        self.assert_valid_units(null_bytes, null_units)
        self.assertEqual(len(null_units), 1)

    def test_python_nested_function_kept_inside_enclosing_unit(self):
        text = (
            "def outer():\n"
            "    def helper():\n"
            "        return 1\n"
            "    return helper()\n"
        )
        units = extract("mod.py", text)
        self.assert_valid_units(text, units)
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0]["symbol"], "outer")
        self.assertEqual((units[0]["start"], units[0]["end"]), (1, 4))

    def test_markdown_sections_ignore_fenced_headings_and_handle_preamble(self):
        text = (
            "Intro paragraph.\n"
            "\n"
            "# Overview ###\n"
            "Text with #hashtag.\n"
            "````markdown\n"
            "# Not a heading inside 4-backtick fence\n"
            "```\n"
            "## Still fenced\n"
            "```\n"
            "````\n"
            "\n"
            "## Details\n"
            "~~~\n"
            "# Not a heading inside tilde fence\n"
            "~~~\n"
            "Done.\n"
        )
        units = extract("docs/guide.md", text)
        self.assert_valid_units(text, units)

        self.assertEqual([u["title"] for u in units], ["preamble", "Overview", "Details"])
        self.assertTrue(all(u["symbol"] == "" for u in units))
        self.assertEqual((units[0]["start"], units[0]["end"]), (1, 1))
        self.assertEqual((units[1]["start"], units[1]["end"]), (3, 10))
        self.assertEqual((units[2]["start"], units[2]["end"]), (12, 16))

    def test_markdown_unclosed_fence_and_no_headings(self):
        text = "Plain intro.\n\n```sh\n# comment\necho hi\n"
        units = extract("notes.markdown", text)
        self.assert_valid_units(text, units)
        self.assertEqual(len(units), 1)
        self.assertEqual((units[0]["start"], units[0]["end"]), (1, 5))

    def test_python_parenthesized_multiline_decorators(self):
        simple = "@(\n    decorator\n)\ndef f():\n    pass\n"
        simple_units = extract("dec.py", simple)
        self.assert_valid_units(simple, simple_units)
        self.assertEqual(len(simple_units), 1)
        self.assertEqual(simple_units[0]["symbol"], "f")
        self.assertEqual((simple_units[0]["start"], simple_units[0]["end"]), (1, 5))
        self.assertTrue(simple_units[0]["body"].startswith("@(\n"))

        complex_src = (
            "val = (a\n"
            "       @ b)\n"
            "\n"
            "@ (  # comment\n"
            "    # inside parens\n"
            "    wrap\n"
            ")\n"
            "@(\n"
            "    second\n"
            ")\n"
            "class Box:\n"
            "    def helper(self):\n"
            "        @local_dec\n"
            "        def inner():\n"
            "            return 0\n"
            "        return inner()\n"
            "\n"
            "    @(\n"
            "        method_dec\n"
            "    )\n"
            "    async def run(self):\n"
            "        return 1\n"
        )
        units = extract("box.py", complex_src)
        self.assert_valid_units(complex_src, units)
        by_symbol = {u["symbol"]: u for u in units if u["symbol"]}
        self.assertEqual((by_symbol["Box"]["start"], by_symbol["Box"]["end"]), (4, 22))
        self.assertTrue(by_symbol["Box"]["body"].startswith("@ (  # comment\n"))
        self.assertEqual((by_symbol["Box.run"]["start"], by_symbol["Box.run"]["end"]), (18, 22))
        self.assertTrue(by_symbol["Box.run"]["body"].startswith("    @(\n"))

    def test_markdown_setext_headings_and_edge_cases(self):
        text = (
            "Overview\n"
            "========\n"
            "Text\n"
            "\n"
            "Details\n"
            "-------\n"
            "More\n"
        )
        units = extract("docs/setext.md", text)
        self.assert_valid_units(text, units)
        self.assertEqual([u["title"] for u in units], ["Overview", "Details"])
        self.assertEqual([(u["start"], u["end"]) for u in units], [(1, 3), (5, 7)])

        tricky = (
            "Line one\n"
            "Line two\n"
            "========\n"
            "```md\n"
            "Not Setext\n"
            "==========\n"
            "```\n"
            "\n"
            "---\n"
            "\n"
            "# ATX\n"
            "---\n"
            "- item\n"
            "---\n"
            "> quote\n"
            "---\n"
        )
        tricky_units = extract("docs/tricky.md", tricky)
        self.assert_valid_units(tricky, tricky_units)
        self.assertEqual([u["title"] for u in tricky_units], ["Line one Line two", "ATX"])
        self.assertEqual([(u["start"], u["end"]) for u in tricky_units], [(1, 9), (11, 16)])

    def test_plain_text_crlf_and_blank_inputs(self):
        self.assertEqual(extract("empty.py", ""), [])
        self.assertEqual(extract("ws.md", "   \n\t\n\r\n"), [])

        text = "\r\nalpha\r\nbeta\r\n\r\n"
        units = extract("notes.txt", text)
        self.assert_valid_units(text, units)
        self.assertEqual(len(units), 1)
        self.assertEqual((units[0]["start"], units[0]["end"]), (2, 3))
        self.assertEqual(units[0]["body"], "alpha\nbeta")
        self.assertEqual(units[0]["symbol"], "")


if __name__ == "__main__":
    unittest.main()
