import unittest

from sbautosave.redact import MASK, redact


class TestRedact(unittest.TestCase):
    def masked(self, text, secret):
        out = redact(text)
        self.assertNotIn(secret, out, out)
        self.assertIn(MASK, out)
        return out

    def test_pem_block(self):
        key = "AAAAB3NzaC1yc2EAAAADAQABAAABAQ\nCxyz"
        s = f"-----BEGIN OPENSSH PRIVATE KEY-----\n{key}\n-----END OPENSSH PRIVATE KEY-----"
        out = self.masked("key:\n" + s, "AAAAB3Nza")
        self.assertNotIn("BEGIN", out)

    def test_prefixed_tokens(self):
        for tok in ("sk-ant-api03-abcdefghijklmnopqrstuvwx",
                    "ghp_" + "a1B2" * 9,
                    "xoxb-123-456-abcdefABCDEF",
                    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"):
            self.masked(f"token {tok} here", tok)

    def test_key_value_pairs_keep_key(self):
        cases = {
            "password=hunter2": "password=",
            'PASSWORD: "hunter2"': "PASSWORD:",
            "пароль: qwerty123": "пароль:",
            "token = abcdef123456": "token =",
            'api_key: "zzz"': "api_key:",
        }
        for s, keep in cases.items():
            secret = s.split("=" if "=" in s else ":", 1)[1].strip().strip('"')
            out = self.masked(s, secret)
            self.assertTrue(out.startswith(keep), out)

    def test_url_credentials(self):
        out = self.masked("postgres://admin:s3cret@db:5432/x", "s3cret")
        self.assertEqual(out, f"postgres://{MASK}@db:5432/x")

    def test_email(self):
        self.masked("write to john.doe@example.com", "john.doe@example.com")

    def test_long_hex_and_base64(self):
        self.masked("hash " + "a3f9" * 12, "a3f9" * 12)
        self.masked("blob " + "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo0NTY3ODkw", "QUJDREVGR0hJ")

    def test_not_masked(self):
        for s in ("/home/u/.local/share/power/venv/bin/power-mcp",
                  "commit 1f88faf and 7b9d9c6e1a",
                  "checked sha256 against the manifest",
                  "session 2fca0fc5-b916-42e2-a0cd-455b251cfe15",
                  "пароль від Wi-Fi я змінив",
                  "token budget is small",
                  "Пароль:     \nпомилка: 401",
                  "git clone git@git.example.ua:team/repo.git",
                  "Co-Authored-By: Claude <noreply@anthropic.com>",
                  "key type sk-ecdsa-sha2-nistp256@openssh.com"):
            self.assertEqual(redact(s), s)


if __name__ == "__main__":
    unittest.main()


class TestRedactReview(unittest.TestCase):
    def test_prefixed_env_keys(self):
        for s, secret in (("DB_PASSWORD=hunter2", "hunter2"), ("export GITHUB_TOKEN=abc123def", "abc123def"),
                          ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI", "wJalrXUtnFEMI"),
                          ("MYSQL_PWD=qwerty", "qwerty"), ("PGPASSWORD=pgpass1", "pgpass1"),
                          ("GITLAB_API_KEY=0123abcd", "0123abcd"), ("APP_SECRET=s3cr3t", "s3cr3t"),
                          ("ROCKETCHAT_TOKEN: tok123", "tok123"), ("STRIPE_SECRET_KEY=sk_test_x1", "sk_test_x1")):
            out = redact(s)
            self.assertNotIn(secret, out, s)
            self.assertIn(MASK, out)

    def test_json_quoted_keys(self):
        for s in ('{"password": "hunter2"}', '"api_key":"zzz123"', "'DB_PASSWORD': 'hunter2'"):
            out = redact(s)
            self.assertNotIn("hunter2", out)
            self.assertNotIn("zzz123", out)

    def test_bearer_and_authorization(self):
        for s in ("Authorization: Bearer abcDEF123456789", "-H 'Authorization: Basic dXNlcjpwYXNz'",
                  "curl -H \"Authorization: Token tok_abcdef12\"", "Bearer eyJhbGciOiJIUzI1NiJ9xyz"):
            out = redact(s)
            for secret in ("abcDEF123456789", "dXNlcjpwYXNz", "tok_abcdef12", "eyJhbGciOiJIUzI1NiJ9xyz"):
                self.assertNotIn(secret, out, s)

    def test_cli_password_flags(self):
        for s, secret in (("mysql -uroot -pS3cretPass db", "S3cretPass"), ("--password hunter2", "hunter2"),
                          ("--password=hunter2", "hunter2")):
            self.assertNotIn(secret, redact(s), s)

    def test_still_not_masked(self):
        for s in ("mysql -p", "PASSWORD_RESET_URL in the config", "password field in the form", "ls -la -p"):
            self.assertEqual(redact(s), s)


class TestRedactPaymentTokens(unittest.TestCase):
    def test_payment_tokens(self):
        for tok in ("card_pX7YBMue1J2Z3Fn9xPHFbMkkIF3abc", "ba_proQ1w2E3r4T5y6U7i8O9p0abcd", "pm_1Nabc2DefGhi3JklMno",
                    "tok_1MzaWq2eZvKYlo2CqLq4", "cus_NffrFeUfNV2Hib", "acct_1032D82eZvKYlo2C",
                    "card_prod_XxXxxXxxQWeRtYuIoPaSdFgH", "ba_prod_XxxxABCxDExxFGhIJkLmNoPq"):
            out = redact(f"| `{tok}` |")
            self.assertNotIn(tok, out)
            self.assertIn(MASK, out)

    def test_payment_like_words_not_masked(self):
        for s in ("card_payments_imported", "ba_program", "pm_status", "tok_count"):
            self.assertEqual(redact(s), s)
