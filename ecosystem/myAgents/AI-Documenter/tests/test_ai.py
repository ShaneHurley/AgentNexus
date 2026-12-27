"""Unit tests for components.ai.propose."""

import unittest

from components.ai import propose


class TestAIPropose(unittest.TestCase):
    def test_indented_method_exact_signature_guards_and_imports(self):
        body = (
            "    @staticmethod\n"
            "    async def fetch(\n"
            "        url: str,\n"
            "        timeout_ms: int = 500,\n"
            "    ) -> bytes | None:\n"
            '        """Fetch bytes unless disabled. Never retry on HTTP 400."""\n'
            "        import urllib.request\n"
            "        from urllib.error import HTTPError\n"
            "        if not url:\n"
            '            raise ValueError("empty url")\n'
            "        if timeout_ms <= 0:\n"
            "            return None\n"
            "        try:\n"
            "            return urllib.request.urlopen(url).read()\n"
            "        except HTTPError:\n"
            "            raise RuntimeError('fetch failed')\n"
        )
        section = dict(
            path="net/client.py",
            title="Client.fetch",
            symbol="Client.fetch",
            start=40,
            end=55,
            body=body,
        )
        out = propose(section)

        self.assertIn("Client.fetch", out["aliases"])
        self.assertIn("fetch", out["aliases"])
        self.assertIn("@staticmethod", out["answer"])
        self.assertIn(
            "async def fetch(\n"
            "    url: str,\n"
            "    timeout_ms: int = 500,\n"
            ") -> bytes | None:",
            out["answer"],
        )
        self.assertIn("Never retry on HTTP 400.", out["answer"])
        self.assertIn("urllib.request", out["references"])
        self.assertIn("urllib.error.HTTPError", out["references"])
        self.assertTrue(any('if not url: raise ValueError("empty url")' in c for c in out["conditions"]))
        self.assertTrue(any("if timeout_ms <= 0: return None" in c for c in out["conditions"]))
        self.assertTrue(any("except HTTPError: raise RuntimeError('fetch failed')" in c for c in out["conditions"]))
        self.assertTrue(any("Never retry on HTTP 400." in c for c in out["conditions"]))

    def test_key_stability_across_line_shifts_and_scope_collision_safety(self):
        base = dict(path="a/b_c.py", title="check", symbol="check", start=1, end=3, body="def check(x):\n    return x\n")
        shifted = dict(base, start=120, end=122)
        other_path = dict(base, path="a_b/c.py")
        other_symbol = dict(base, symbol="verify")
        empty_symbol = dict(path="docs/note.md", title="Rate Limits", symbol="", start=5, end=8, body="Max 10 req/s.")
        empty_symbol_shifted = dict(empty_symbol, start=50, end=53)

        self.assertEqual(propose(base)["key"], propose(shifted)["key"])
        self.assertNotEqual(propose(base)["key"], propose(other_path)["key"])
        self.assertNotEqual(propose(base)["key"], propose(other_symbol)["key"])
        self.assertEqual(propose(empty_symbol)["key"], propose(empty_symbol_shifted)["key"])
        self.assertNotIn("", propose(empty_symbol)["aliases"])
        self.assertIn("Rate Limits", propose(empty_symbol)["aliases"])

    def test_python_relative_imports_class_bases_and_elif_else_negations(self):
        body = (
            "from . import helpers\n"
            "from ..core import BaseLimiter\n"
            "import json as _json\n\n"
            "class BurstLimiter(BaseLimiter):\n"
            '    """Enforce burst cap."""\n'
            "    def allow(self, n: int) -> bool:\n"
            "        assert n >= 0, 'n must be non-negative'\n"
            "        if n == 0:\n"
            "            return True\n"
            "        elif n > 10:\n"
            '            raise ValueError("limit 10 exceeded")\n'
            "        else:\n"
            "            return n <= 10\n"
        )
        out = propose(dict(path="pkg/limiter.py", title="BurstLimiter", symbol="BurstLimiter", start=1, end=14, body=body))

        self.assertIn(".helpers", out["references"])
        self.assertIn("..core.BaseLimiter", out["references"])
        self.assertIn("json", out["references"])
        self.assertIn("BaseLimiter", out["references"])
        self.assertTrue(any("assert n >= 0" in c for c in out["conditions"]))
        self.assertTrue(any("if n == 0: return True" in c for c in out["conditions"]))
        self.assertTrue(any('elif n > 10: raise ValueError("limit 10 exceeded")' in c for c in out["conditions"]))

    def test_python_syntax_error_fallback_does_not_crash(self):
        body = (
            "import os\n"
            "def broken(x: int\n"
            "    if x < 0:\n"
            '        raise ValueError("negative ms")\n'
        )
        out = propose(dict(path="bad.py", title="broken", symbol="broken", start=1, end=4, body=body))

        self.assertIn("broken", out["aliases"])
        self.assertIn("os", out["references"])
        self.assertIn("negative ms", out["answer"])
        self.assertTrue(any("raise ValueError" in c for c in out["conditions"]))

    def test_markdown_links_constraints_units_exceptions_and_negations(self):
        body = (
            "## Upload Policy\n\n"
            "Files must not exceed 25 MB. Timeout is 30 s.\n"
            "- Do not upload executables unless approved by [Security](https://en.wikipedia.org/wiki/Foo_(bar)).\n"
            "- Exception: admins may bypass the 10 req/s limit.\n"
            "- See [guide][g] and ![diagram](./img/flow.png).\n\n"
            "[g]: https://example.com/docs/upload\n"
        )
        out = propose(dict(path="docs/upload.md", title="Upload Policy", symbol="", start=1, end=8, body=body))

        self.assertIn("https://en.wikipedia.org/wiki/Foo_(bar)", out["references"])
        self.assertNotIn("https://en.wikipedia.org/wiki/Foo_(bar", out["references"])
        self.assertIn("./img/flow.png", out["references"])
        self.assertIn("https://example.com/docs/upload", out["references"])
        self.assertEqual(len(out["references"]), 3)
        self.assertIn("Files must not exceed 25 MB.", out["answer"])
        self.assertIn("Timeout is 30 s.", out["answer"])
        self.assertTrue(any("must not exceed 25 MB" in c for c in out["conditions"]))
        self.assertTrue(any("Timeout is 30 s." in c for c in out["conditions"]))
        self.assertTrue(any("Do not upload executables unless approved" in c for c in out["conditions"]))
        self.assertTrue(any("Exception: admins may bypass the 10 req/s limit." in c for c in out["conditions"]))

    def test_plain_text_preserves_units_negations_and_urls(self):
        body = (
            "Cache TTL is 15 minutes. Never store PII without encryption.\n"
            "Reference: https://example.org/spec.\n"
            "Plain overview line.\n"
        )
        section = dict(path="notes/policy.txt", title="Cache Policy", symbol="", start=1, end=3, body=body)
        original = section.copy()
        out = propose(section)

        self.assertEqual(section, original)
        self.assertIn("Cache Policy", out["answer"])
        self.assertIn("15 minutes", out["answer"])
        self.assertIn("Never store PII without encryption.", out["answer"])
        self.assertIn("https://example.org/spec", out["references"])
        self.assertTrue(any("15 minutes" in c for c in out["conditions"]))
        self.assertTrue(any("Never store PII without encryption." in c for c in out["conditions"]))
        self.assertFalse(any(c == "Plain overview line." for c in out["conditions"]))

    def test_missing_symbol_does_not_substitute_other_definition(self):
        server_body = (
            "class Server:\n"
            "    def fetch(self):\n"
            '        raise RuntimeError("server only")\n'
            '        return "server"\n'
        )
        out = propose(dict(path="s.py", title="Client.fetch", symbol="Client.fetch", start=1, end=4, body=server_body))
        self.assertIn("Client.fetch", out["aliases"])
        self.assertIn("not found", out["answer"].lower())
        self.assertNotIn("def fetch", out["answer"])
        self.assertNotIn("server only", out["answer"])
        self.assertEqual(out["conditions"], [])

        first_body = "def first():\n    raise ValueError('wrong')\n"
        missing = propose(dict(path="m.py", title="missing", symbol="missing", start=1, end=2, body=first_body))
        self.assertIn("not found", missing["answer"].lower())
        self.assertNotIn("def first", missing["answer"])
        self.assertEqual(missing["conditions"], [])

        mixed_body = (
            "class Client:\n"
            "    def other(self):\n"
            "        return 0\n"
            "def fetch():\n"
            '    return "module"\n'
        )
        mixed = propose(dict(path="x.py", title="Client.fetch", symbol="Client.fetch", start=1, end=5, body=mixed_body))
        self.assertIn("not found", mixed["answer"].lower())
        self.assertNotIn('"module"', mixed["answer"])

        nested_match = propose(
            dict(
                path="p.py",
                title="pkg.Client.fetch",
                symbol="pkg.Client.fetch",
                start=1,
                end=3,
                body="class Client:\n    def fetch(self):\n        return 'client'\n",
            )
        )
        self.assertIn("def fetch(self):", nested_match["answer"])
        self.assertIn("return 'client'", nested_match["answer"])

    def test_python_answer_preserves_body_with_docstring_and_conditions(self):
        delay_body = (
            "def delay():\n"
            '    """Return the delay."""\n'
            "    return 500 / 1000\n"
        )
        out = propose(dict(path="d.py", title="delay", symbol="delay", start=1, end=3, body=delay_body))
        self.assertIn("def delay():", out["answer"])
        self.assertIn("Return the delay.", out["answer"])
        self.assertIn("return 500 / 1000", out["answer"])

        quota_body = (
            "def quota(left):\n"
            '    """Return remaining calls."""\n'
            "    if left < 0:\n"
            '        raise ValueError("negative")\n'
            "    return left\n"
        )
        quota_out = propose(dict(path="lib/rate.py", title="quota", symbol="quota", start=1, end=5, body=quota_body))
        self.assertIn("return left", quota_out["answer"])
        self.assertTrue(any("if left < 0: raise ValueError(\"negative\")" in c for c in quota_out["conditions"]))

        one_liner = propose(
            dict(path="o.py", title="one", symbol="one", start=1, end=1, body='def one(): """doc"""; return 42\n')
        )
        self.assertIn("return 42", one_liner["answer"])
        self.assertEqual(one_liner["answer"].count("def one():"), 1)

    def test_early_return_implies_negated_guard_for_following_raise(self):
        body = (
            "def check(valid, value):\n"
            "    if valid:\n"
            "        return value\n"
            "    raise ValueError()\n"
        )
        out = propose(dict(path="v.py", title="check", symbol="check", start=1, end=4, body=body))
        self.assertIn("if valid: return value", out["conditions"])
        self.assertIn("not valid: raise ValueError()", out["conditions"])
        self.assertNotIn("raise ValueError()", out["conditions"])

        chained_body = (
            "def choose(a, b):\n"
            "    if a:\n"
            "        return 1\n"
            "    if b:\n"
            "        return 2\n"
            "    raise ValueError()\n"
        )
        chained = propose(dict(path="c.py", title="choose", symbol="choose", start=1, end=6, body=chained_body))
        self.assertIn("not a; not b: raise ValueError()", chained["conditions"])

        fallthrough_body = (
            "def always_raises(flag):\n"
            "    if flag:\n"
            "        x = 1\n"
            "    raise ValueError()\n"
        )
        ft = propose(dict(path="ft.py", title="always_raises", symbol="always_raises", start=1, end=4, body=fallthrough_body))
        self.assertIn("raise ValueError()", ft["conditions"])

    def test_else_branch_return_is_preserved(self):
        body = (
            "def validate(x):\n"
            "    if x < 0:\n"
            "        raise ValueError()\n"
            "    else:\n"
            "        return None\n"
        )
        out = propose(dict(path="e.py", title="validate", symbol="validate", start=1, end=5, body=body))
        self.assertIn("if x < 0: raise ValueError()", out["conditions"])
        self.assertIn("else (not (x < 0)): return None", out["conditions"])

    def test_python312_type_params_quoted_decorator_and_lambda_return_annotation(self):
        import ast
        from components.ai import _unparse_header

        lam_body = "def f() -> lambda x: x:\n    return lambda x: x\n"
        lam_out = propose(dict(path="l.py", title="f", symbol="f", start=1, end=2, body=lam_body))
        self.assertIn("def f() -> lambda x: x:", lam_out["answer"])

        nested_lam_body = "def g() -> lambda x: lambda y: x + y:\n    return lambda x: lambda y: x + y\n"
        nested_lam_out = propose(dict(path="nl.py", title="g", symbol="g", start=1, end=2, body=nested_lam_body))
        self.assertIn("def g() -> lambda x: lambda y: x + y:", nested_lam_out["answer"])

        dec_body = '@dec("""a\n    b""")\ndef h[T](x: T) -> T:\n    return x\n'
        dec_out = propose(dict(path="g.py", title="h", symbol="h", start=1, end=4, body=dec_body))
        self.assertIn('@dec("""a\n    b""")', dec_out["answer"])
        self.assertIn("def h[T](x: T) -> T:", dec_out["answer"])

        cls_body = "class Box[T](Generic[T]):\n    value: T\n"
        cls_out = propose(dict(path="b.py", title="Box", symbol="Box", start=1, end=2, body=cls_body))
        self.assertIn("class Box[T](Generic[T]):", cls_out["answer"])
        self.assertEqual(
            _unparse_header(ast.parse(cls_body).body[0]),
            "class Box[T](Generic[T]):",
        )
        self.assertEqual(
            _unparse_header(ast.parse("def id[T](x: T) -> T:\n    return x\n").body[0]),
            "def id[T](x: T) -> T:",
        )


if __name__ == "__main__":
    unittest.main()
