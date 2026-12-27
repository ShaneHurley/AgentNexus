"""0.3.2 B: secret formats that 0.3.1 let through, paired with look-alikes that must survive.

All values are synthetic and built at run time so no fixture looks like a live credential.
"""
import unittest

from librarian import privacy

V = "zq" + "7Kp2mXv9Lr4"  # synthetic value
P = V[:6] + "#" + V[6:]

SECRETS = [
    f"DB_PASSWORD={V}",
    f"export POSTGRES_PASSWORD='{V}'",
    f"MYSQL_ROOT_PASSWORD: {V}",
    f'{{"api_key": "{V}"}}',
    f'{{"apiKey":"{V}"}}',
    f'"dbPassword": "{V}"',
    f"client_secret: {V}",
    f"  client-secret: \"{V}\"",
    f"aws_secret_access_key = {V}",
    f"AWS_SECRET_ACCESS_KEY={V}",
    f"GITHUB_TOKEN={V}",
    f"refresh_token: '{V}'",
    f"DATABASE_URL=postgres://app:{V}@db.internal:5432/x",
    f"redis://:{V}@localhost:6379/0",
    f"mongodb+srv://svc:{V}@cluster.example.net",
    f"SECRET_KEY = \"{V} with spaces\"",
    f"password={P}",
    f"'password' => '{V}'",
    f"smtp.password={V}",
    f"DJANGO_SECRET_KEY={V}",
    f"password = {V};",
]

BENIGN = [
    "max_tokens = 4096000",
    "token_count: 123456",
    "tokenizer = tiktoken_cl100k",
    "password_policy: minimum-length",
    "DB_PASSWORD=${DB_PASSWORD}",
    "password = os.environ[\"DB_PASSWORD\"]",
    "api_key = load_api_key()",
    "client_secret: <your-client-secret>",
    "secret_name: production/database",
    "https://example.com:8080/path@here",
    "git@github.com:org/repo.git",
    "The password reset email was sent to the user.",
    "password: changeme",
    "token_url: https://auth.example.com/oauth",
    "primary_key = user_identifier",
    "api_key_id: documented-in-the-guide",
]


class RedactionFormats(unittest.TestCase):
    def test_secret_formats_are_removed(self):
        leaked = [s for s in SECRETS if V in (out := privacy.redact_text(s)[0]) or V[6:] in out]
        self.assertEqual(leaked, [])

    def test_lookalikes_are_preserved(self):
        changed = [s for s in BENIGN if privacy.redact_text(s)[0] != s]
        self.assertEqual(changed, [])

    def test_long_hostile_input_is_bounded(self):
        import time
        start = time.monotonic()
        for text in ("a_" * 200_000, "password" * 50_000, "x://" + "a:" * 100_000):
            privacy.redact_text(text)
        self.assertLess(time.monotonic() - start, 5)

    def test_secrets_split_across_chunks_do_not_reach_storage(self):
        from librarian.extract import extract
        rows = "".join(f"{V}{i:04d}\n" for i in range(400))
        begin = "-----BEGIN " + "PRIVATE KEY-----\n"
        cases = {"complete key": "intro\n" + begin + rows + "-----END " + "PRIVATE KEY-----\ntail marker\n",
                 "truncated key": "intro\n" + begin + rows,
                 "long line": "x" * 2390 + f" DB_PASSWORD={V} tail marker\n"}
        for name, text in cases.items():
            chunks, reason = extract(text.encode(), ".md", None)
            stored = "".join(quote for _, quote, _ in chunks)
            self.assertIsNone(reason, name)
            self.assertNotIn(V[:8], stored, name)
            self.assertIn("redacted", stored, name)

    def test_line_numbers_survive_key_removal(self):
        from librarian.extract import extract
        begin = "-----BEGIN " + "PRIVATE KEY-----"
        end = "-----END " + "PRIVATE KEY-----"
        text = f"one\n{begin}\n{V}\n{V}\n{end}\n# After\nbody\n"
        chunks, _ = extract(text.encode(), ".md", None)
        after = next(loc for loc, quote, _ in chunks if "body" in quote)
        self.assertEqual(after["end"], 7)


if __name__ == "__main__":
    unittest.main()
