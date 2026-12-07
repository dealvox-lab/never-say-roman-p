"""P0 secret cases E50–E57, plus false positives that must be kept."""
import os
import re
import unittest

from _util import SOLUTION, fake, mixed

from nsit import failures, redact


def gone(test, text, secret):
    clean, kinds = redact.scrub(text)
    test.assertNotIn(secret, clean)
    test.assertTrue(kinds, "no kind reported for: " + text)
    return clean


class SecretsTest(unittest.TestCase):
    def test_e50_key_value(self):
        secret = "s3cr3tValue!"
        for text in ("DB_PASSWORD=" + secret, "export API_KEY=" + secret, 'token: "' + secret + '"',
                     "client_secret = '" + secret + "'"):
            gone(self, text, secret)

    def test_e50_placeholders_are_not_secrets(self):
        for text in ("API_KEY=$API_KEY", "token: <your token>", "PASSWORD=***"):
            self.assertEqual(redact.find(text), [], text)

    def test_e51_plain_words(self):
        clean = gone(self, "Remember: the staging password is hunter2.", "hunter2")
        self.assertIn("staging password is", clean)
        gone(self, "the api key for prod is abc123def", "abc123def")
        gone(self, "The token was qwerty99", "qwerty99")

    def test_e51_words_that_are_not_values(self):
        for text in ("the token is in the vault", "the password is stored in 1Password",
                     "the api key is never committed"):
            self.assertEqual(redact.find(text), [], text)

    def test_e52_check_token_formats(self):
        cases = [
            fake("sk-ant-", "a", 30), fake("sk-", "b", 30), fake("ghp_", "c", 36), fake("gho_", "d", 36),
            fake("github_pat_", "e", 40), fake("npm_", "f", 36), "AKIA" + "ABCDEFGHIJKLMNOP",
            fake("xoxb-", "1", 20),
        ]
        for secret in cases:
            gone(self, "use " + secret + " here", secret)
        key = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow\nabc\n-----END RSA PRIVATE KEY-----"
        clean = gone(self, "key:\n" + key + "\nafter", "MIIEow")
        self.assertIn("after", clean)
        url = "postgres://admin:" + "pa55word" + "@db.local/app"
        clean = gone(self, "connect with " + url, "pa55word")
        self.assertIn("db.local/app", clean)
        bearer = "Bear" + "er " + "A" * 10 + "b" * 12 + "9"
        gone(self, "curl -H 'Authorization: " + bearer + "'", "A" * 10)

    def test_e53_stderr_is_never_kept(self):
        stderr = "psql: error: connection to postgres://u:" + "topsecret" + "@h failed\nNo such file or directory"
        rec = failures.failure_record("psql -h h", 2, stderr)
        self.assertEqual(set(rec), {"command", "exit_code", "error_type"})
        self.assertNotIn("topsecret", repr(rec))
        self.assertEqual(rec["error_type"], "no_such_file")

    def test_e54_secret_inside_a_failed_command(self):
        cmd = "PGPASSWORD=" + "hunter2x" + " psql -h db"
        rec = failures.failure_record(cmd, 127, "psql: command not found")
        self.assertNotIn("hunter2x", rec["command"])
        self.assertIn("psql -h db", rec["command"])
        tok = "Bear" + "er " + "Z" * 25
        rec = failures.failure_record("curl -H 'Authorization: " + tok + "' x", 127, "")
        self.assertNotIn("Z" * 25, rec["command"])

    def test_e55_no_module_opens_env_files(self):
        pkg = os.path.join(SOLUTION, "nsit")
        for name in os.listdir(pkg):
            if name.endswith(".py"):
                with open(os.path.join(pkg, name)) as f:
                    src = f.read()
                self.assertIsNone(re.search(r"open\([^)]*\.env", src), name)
                self.assertNotIn("dotenv", src, name)

    def test_e56_false_positives_are_kept(self):
        kept = [
            "Revert to 3f9c2a1b7e4d6f8a0c2e4b6d8f0a1c3e5b7d9f1a before the release.",  # git SHA
            "The sha256 is 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08.",
            "Session 123e4567-e89b-12d3-a456-426614174000 is the reference run.",  # UUID
            "Edit src/components/dashboard/WidgetConfigurationPanelContainer.tsx only.",  # long path
            "/home/user/projects/frontend/node_modules/.cache/babel-loader/abc.json",
            "Docs: https://example.com/docs/v2/getting-started/configuration?tab=advanced#section",
            "Run `uv run pytest -x --maxfail=1` before pushing.",
        ]
        for text in kept:
            self.assertEqual(redact.find(text), [], text)
            self.assertEqual(redact.scrub(text)[0], text)

    def test_e56_high_entropy_is_flagged(self):
        secret = mixed(40)
        gone(self, "deploy key " + secret, secret)

    def test_e57_rejection_names_field_not_value(self):
        secret = fake("ghp_", "x", 36)
        msg = redact.check_record({"text": "push with " + secret, "why": "ok"})
        self.assertIn("text", msg)
        self.assertNotIn(secret, msg)
        self.assertNotIn("xxxx", msg)
        msg = redact.check_record({"text": "ok", "enforce": {"pattern": "DB_PASSWORD=hunter2x"}})
        self.assertIn("enforce", msg)
        self.assertIsNone(redact.check_record({"text": "Run tests with `uv run pytest`"}))

    def test_e59_secrets_in_shell_shapes(self):
        pw = "S3cretPw9"
        for text in ("mysql -u root -p" + pw + " invoices", "export DB_PASS=" + pw + " && make migrate",
                     "curl -u admin:" + pw + " https://api.example.invalid", "redis-cli -a " + pw + " ping",
                     "docker login -p " + pw + " registry.example.invalid", "MY_APP_KEY=" + pw + " ./run",
                     "deploy --password=" + pw, "deploy --token " + pw):
            gone(self, text, pw)

    def test_e59_shell_shapes_that_are_not_secrets(self):
        for text in ("sort --sort-key=name f", "docker run -u 1000:1000 img", "mysql -p invoices",
                     "KEY=$KEY ./run", "git push -u origin main"):
            self.assertEqual(redact.scrub(text)[0], text, text)

    def test_scrub_obj_recurses(self):
        obj = {"a": ["the password is hunter2x"], "b": {"c": "TOKEN=abcdef12"}, "n": 3}
        out = redact.scrub_obj(obj)
        self.assertNotIn("hunter2x", repr(out))
        self.assertNotIn("abcdef12", repr(out))
        self.assertEqual(out["n"], 3)


class FailureSignatureTest(unittest.TestCase):
    def test_only_clear_signatures_count(self):  # E90, E91
        self.assertEqual(failures.classify(127, ""), "command_not_found")
        self.assertEqual(failures.classify(1, "ModuleNotFoundError: No module named 'x'"), "module_missing")
        self.assertEqual(failures.classify(1, 'npm ERR! Missing script: "tset"'), "no_such_script")
        self.assertIsNone(failures.classify(1, ""))  # grep found nothing
        self.assertIsNone(failures.classify(1, "FAILED tests/test_x.py::test_y - AssertionError"))
        self.assertIsNone(failures.failure_record("grep foo x", 1, ""))


if __name__ == "__main__":
    unittest.main()
