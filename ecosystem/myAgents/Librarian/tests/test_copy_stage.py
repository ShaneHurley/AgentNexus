"""Unit tests for md_links.py."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from librarian.copy_stage import extract_links, rewrite_links


class TestExtractLinks(unittest.TestCase):
    def test_basic_links_and_images(self) -> None:
        text = "See [guide](docs/guide.md) and ![logo](assets/logo.png).\n"
        links = extract_links(text)
        self.assertEqual(len(links), 2)

        self.assertEqual(links[0]["line"], 1)
        self.assertEqual(links[0]["raw_target"], "docs/guide.md")
        self.assertEqual(links[0]["path_part"], "docs/guide.md")
        self.assertEqual(links[0]["fragment"], "")
        self.assertFalse(links[0]["is_image"])
        self.assertEqual(
            text[links[0]["start_char"] : links[0]["end_char"]], "docs/guide.md"
        )

        self.assertEqual(links[1]["raw_target"], "assets/logo.png")
        self.assertTrue(links[1]["is_image"])
        self.assertEqual(
            text[links[1]["start_char"] : links[1]["end_char"]], "assets/logo.png"
        )

    def test_skips_fenced_code_blocks_and_inline_code(self) -> None:
        text = (
            "Real [a](a.md).\n"
            "Inline `[fake](fake.md)` and ``[fake2](fake2.md)``.\n"
            "```markdown\n"
            "[in_fence](fence.md)\n"
            "![img](img.png)\n"
            "```\n"
            "~~~\n"
            "[in_tilde](tilde.md)\n"
            "~~~\n"
            "After [b](b.md).\n"
        )
        links = extract_links(text)
        self.assertEqual([l["raw_target"] for l in links], ["a.md", "b.md"])
        self.assertEqual([l["line"] for l in links], [1, 10])

    def test_ignores_external_and_fragment_only_links(self) -> None:
        text = (
            "[http](http://example.com) "
            "[https](https://example.com/a) "
            "[mail](mailto:a@b.com) "
            "[data](data:image/png;base64,abc) "
            "[tel](tel:+123456) "
            "[anchor](#section-1) "
            "[local](note.md#intro)\n"
        )
        links = extract_links(text)
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["raw_target"], "note.md#intro")
        self.assertEqual(links[0]["path_part"], "note.md")
        self.assertEqual(links[0]["fragment"], "#intro")


class TestRewriteLinks(unittest.TestCase):
    def test_nested_folder_moves_and_fragments(self) -> None:
        text = "Read [ref](../shared/ref.md#details) and [here](self.md#top).\n"
        move_map = {
            "docs/old/page.md": "archive/2026/docs/page.md",
            "docs/shared/ref.md": "reference/ref.md",
            "docs/old/self.md": "archive/2026/docs/self.md",
        }
        new_text, diags = rewrite_links(
            text, "docs/old/page.md", "archive/2026/docs/page.md", move_map
        )
        self.assertEqual(
            new_text,
            "Read [ref](../../../reference/ref.md#details) and [here](self.md#top).\n",
        )
        self.assertEqual(diags[0]["status"], "rewritten")
        self.assertEqual(diags[0]["new_target"], "../../../reference/ref.md#details")
        self.assertEqual(diags[1]["status"], "unchanged")
        self.assertEqual(diags[1]["new_target"], "self.md#top")

    def test_url_encoded_spaces(self) -> None:
        text = "Open [doc](my%20doc.md#sec%201).\n"
        move_map = {
            "notes/index.md": "docs/guides/index.md",
            "notes/my doc.md": "docs/my doc.md",
        }
        new_text, diags = rewrite_links(
            text, "notes/index.md", "docs/guides/index.md", move_map
        )
        self.assertEqual(new_text, "Open [doc](../my%20doc.md#sec%201).\n")
        self.assertEqual(diags[0]["status"], "rewritten")
        self.assertEqual(diags[0]["new_target"], "../my%20doc.md#sec%201")

    def test_images_and_code_untouched(self) -> None:
        text = (
            "![pic](img.png)\n"
            "Inline `![no](img.png)` stays.\n"
            "```\n"
            "[no](img.png)\n"
            "```\n"
            "https link: [ext](https://example.com/img.png)\n"
        )
        move_map = {
            "a/note.md": "b/c/note.md",
            "a/img.png": "assets/img.png",
        }
        new_text, diags = rewrite_links(text, "a/note.md", "b/c/note.md", move_map)
        self.assertIn("![pic](../../assets/img.png)", new_text)
        self.assertIn("Inline `![no](img.png)` stays.", new_text)
        self.assertIn("[no](img.png)", new_text)
        self.assertIn("https://example.com/img.png", new_text)
        self.assertEqual(len(diags), 1)
        self.assertEqual(diags[0]["status"], "rewritten")

    def test_escaped_and_unresolved_links_flagged(self) -> None:
        text = "Bad [esc](../../secret.md) and [missing](nope.md).\n"
        move_map = {
            "docs/a.md": "docs/a.md",
        }
        new_text, diags = rewrite_links(text, "docs/a.md", "docs/a.md", move_map)
        self.assertEqual(new_text, text)
        self.assertEqual(len(diags), 2)
        self.assertEqual(diags[0]["status"], "escaped")
        self.assertEqual(diags[0]["raw_target"], "../../secret.md")
        self.assertEqual(diags[1]["status"], "unresolved")
        self.assertEqual(diags[1]["raw_target"], "nope.md")


if __name__ == "__main__":
    unittest.main()
