"""Review cases for the standalone compact plugin in the Nexus workspace."""
import unittest

from components.compact import compress


class CompactTests(unittest.TestCase):
    def test_protected_markdown(self):
        for block in ("~~~\nx\n\nx\n\nx\n~~~", "    run()\n\n    run()", "| x |\n\n| x |"):
            with self.subTest(block=block):
                body = "Example\n\nExample\n\n" + block
                self.assertEqual(compress({}, {"path": "a.md", "body": body}), "Example\n\n" + block)

    def test_notice_survives(self):
        note = {"answer": "fn (not found in section)"}
        self.assertEqual(compress(note, {"path": "a.py", "body": "pass"}), note["answer"])

    def test_fenced_code_verbatim_with_nearby_duplicate_prose(self):
        fence = (
            "```text\n"
            "first  \n\n"
            "first  \n\n"
            "first  \n"
            "  \n\n"
            "---\n"
            "last\n"
            "```"
        )
        body = "Intro\n\nIntro\n\n" + fence + "\n\nOutro\n\nOutro"
        result = compress({}, {"path": "a.md", "body": body})
        self.assertEqual(result, "Intro\n\n" + fence + "\n\nOutro")
        self.assertLessEqual(len(result), len(body))

    def test_adjacent_identical_fences_preserved(self):
        fence = "```text\nrepeat\n```"
        body = "Note\n\nNote\n\n" + fence + "\n\n" + fence
        self.assertEqual(compress({}, {"path": "a.md", "body": body}), "Note\n\n" + fence + "\n\n" + fence)

    def test_nested_and_unclosed_fences_preserved(self):
        nested = "~~~~markdown\n```text\nx\n\nx\n```\n~~~~"
        self.assertEqual(compress({}, {"path": "a.md", "body": nested}), nested)
        unclosed = "~~~\na\n\n\n"
        self.assertEqual(compress({}, {"path": "a.md", "body": unclosed}), unclosed)

    def test_divider_separates_code_blocks_and_inline_literals_keep_spacing(self):
        for a, b in (("    a", "    b"), ("| a |", "| b |")):
            body = a + "\n\n---\n\n" + b
            self.assertEqual(compress({}, {"path":"doc.md","body":body}), a + "\n\n" + b)
        literal = "Run `echo 'two  spaces'` exactly"
        self.assertEqual(compress({}, {"path":"doc.md","body":literal}), literal)

    def test_indented_code_and_tables_preserve_blanks_and_whitespace(self):
        cases = (
            "    run()\n\n\n    run()",
            "    a  b\n  \n    c  d",
            "    x\n\n    a | b\n\n    y",
            "\trun()\n\n\trun()",
            "| x   |   y |\n\n\n| x   |   y |",
            "| a |\n  \n| b |",
        )
        for block in cases:
            with self.subTest(block=block):
                body = "Note\n\nNote\n\n" + block + "\n\nEnd\n\nEnd"
                result = compress({}, {"path": "doc.markdown", "body": body})
                self.assertEqual(result, "Note\n\n" + block + "\n\nEnd")
                self.assertLessEqual(len(result), len(body))

    def test_prose_mixed_with_indented_not_deduplicated(self):
        body = "Example\n    code()\n\nExample\n    code()"
        self.assertEqual(compress({}, {"path": "a.md", "body": body}), body)

    def test_ordinary_prose_compaction(self):
        body = (
            "\n\n"
            "Alpha   beta\n\n\n"
            "Alpha   beta\n\n"
            "---\n\n"
            "  - item   one\n\n"
            "Alpha beta\n\n"
        )
        self.assertEqual(compress({}, {"path": "notes.txt", "body": body}), "Alpha beta\n\n  - item one\n\nAlpha beta")

    def test_prose_hr_without_blanks_not_split(self):
        body = "Example\n---\nExample"
        self.assertEqual(compress({}, {"path": "a.md", "body": body}), "Example\nExample")

    def test_unknown_extension_unchanged(self):
        body = "a\n\na\n\n\nb"
        self.assertEqual(compress({}, {"path": "data.json", "body": body}), body)

    def test_python_long_match_guard_and_constraint_comments(self):
        body = (
            "def run(x):\n"
            "    match x:\n"
            "        case value if (\n"
            "            ready(value)\n"
            "            and enabled\n"
            "        ):\n"
            "            # ordinary note\n"
            + "            process()\n" * 5
            + "            # Never retry after 30 ms\n"
            + "            process()\n" * 4
            + "            return value\n"
        )
        result = compress({}, {"path": "a.py", "body": body})
        for expected in (
            "def run(x):",
            "match x:",
            "case value if (",
            "ready(value)",
            "and enabled",
            "        ):",
            "# Never retry after 30 ms",
            "…",
            "return value",
        ):
            self.assertIn(expected, result)
        self.assertNotIn("ordinary note", result)
        self.assertLessEqual(len(result), len(body))

    def test_python_short_unit_behavior(self):
        body = (
            "def quota(left):\n"
            "    # plain comment\n"
            "    # Must be non-negative\n"
            "    if left < 0:\n"
            "        raise ValueError('negative')\n"
            "\n"
            "    return left\n"
        )
        result = compress({}, {"path": "rate.py", "body": body})
        self.assertIn("# Must be non-negative", result)
        self.assertNotIn("plain comment", result)
        self.assertIn("raise ValueError('negative')", result)
        self.assertLessEqual(len(result), len(body))

    def test_python_indented_snippet_and_syntax_fallback(self):
        snippet = (
            "    # Never retry after 30 ms\n"
            "    match x:\n"
            "        case value if (ready(value)\n"
            "                       and enabled):\n"
            + "            process()\n" * 9
            + "            return value"
        )
        result = compress({}, {"path": "a.py", "body": snippet})
        for expected in ("# Never retry after 30 ms", "ready(value)", "and enabled", "…", "return value"):
            self.assertIn(expected, result)
        self.assertLessEqual(len(result), len(snippet))

        broken = "def oops(:\n  pass\n"
        self.assertEqual(compress({}, {"path": "broken.py", "body": broken}), broken.strip())

    def test_caller_constraints_keep_continuation_and_closing_delimiter(self):
        body = ('def reserve(n):\n    """Reserve capacity.\n\n'
                '    The caller holds the queue lock\n    through the subtraction.\n    """\n'
                + '    prepare()\n' * 12 + '    return n')
        result = compress({}, {"path":"queue.py", "body":body})
        self.assertIn("queue lock\n    through the subtraction.", result)
        self.assertEqual(result.count('"""'), 2)
        self.assertIn("…", result)

    def test_multiline_literal_keeps_content_that_looks_like_a_comment(self):
        body = 'def query():\n    return """abc\n# keep\n\ndef"""'
        self.assertEqual(compress({}, {"path":"sql.py", "body":body}), body)
