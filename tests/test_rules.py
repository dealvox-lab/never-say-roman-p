"""Writer: add / retire / find. Date stamped by code, defaults, duplicate merge, secrets refused."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

from _util import SOLUTION, fake

from nsit import rules
from nsit.store import Store

NSIT = os.path.join(SOLUTION, "scripts", "nsit.py")
UTC = {"text": "Keep all dates in UTC", "why": "the reports team compares across time zones",
       "quote": "Let's keep all dates in UTC"}


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "config", "user.name", "Dana Example"], check=True)
        self.store = Store(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def only_rule(self):
        rs = self.store.read()["rules"]
        self.assertEqual(len(rs), 1)
        return rs[0]

    def test_date_is_stamped_by_code(self):
        ok, msg = rules.add(self.store, dict(UTC, date="1999-01-01", source={"date": "1999-01-01"}), self.root)
        self.assertTrue(ok, msg)
        r = self.only_rule()
        self.assertEqual(r["source"]["date"], time.strftime("%Y-%m-%d"))
        self.assertNotIn("1999", json.dumps(r))

    def test_defaults(self):
        rules.add(self.store, {"text": "Use tabs", "quote": "we use tabs"}, self.root)
        r = self.only_rule()
        self.assertEqual(r["why"], "not stated")
        self.assertEqual(r["source"]["who"], "Dana Example")
        self.assertEqual(r["scope"], {"kind": "project"})
        rules.add(self.store, {"text": "Ship on Fridays", "quote": "Anna says ship on Fridays", "who": "Anna (PM)"},
                  self.root)
        self.assertEqual(self.store.read()["rules"][1]["source"]["who"], "Anna (PM)")

    def test_exact_duplicate_merges(self):
        ok, first = rules.add(self.store, UTC, self.root)
        ok, second = rules.add(self.store, dict(UTC, text="keep all dates in   UTC."), self.root)
        self.assertTrue(first.startswith("added r-"))
        self.assertEqual(second, "merged into " + first.split()[-1])
        self.assertEqual(len(self.store.read()["rules"]), 1)
        ok, third = rules.add(self.store, dict(UTC, scope={"kind": "paths", "paths": ["src/**"]}), self.root)
        self.assertTrue(third.startswith("added"), "same text, other scope is a different rule")

    def test_rejections(self):
        secret = fake("ghp_", "k", 36)
        cases = [
            ({"text": "push with " + secret, "quote": "q"}, "text contains a secret"),
            ({"text": "", "quote": "q"}, "one non-empty line"),
            ({"text": "a\nb", "quote": "q"}, "one non-empty line"),
            ({"text": "x" * 301, "quote": "q"}, "longer than"),
            ({"text": "x"}, "quote"),
            ({"text": "x", "quote": "q", "scope": {"kind": "folder"}}, "scope.kind"),
            ({"text": "x", "quote": "q", "scope": {"kind": "paths"}}, "scope.paths"),
        ]
        for data, words in cases:
            ok, msg = rules.add(self.store, data, self.root)
            self.assertFalse(ok)
            self.assertIn(words, msg)
            self.assertNotIn(secret, msg)
        self.assertFalse(self.store.exists(), "a rejected rule creates nothing")

    def test_retire(self):
        ok, msg = rules.add(self.store, UTC, self.root)
        rid = msg.split()[-1]
        ok, msg = rules.retire(self.store, {"text": "keep all dates in utc", "reason": "moved to local time",
                                            "quote": "that's no longer true"})
        self.assertEqual(msg, "retired " + rid)
        r = self.only_rule()
        self.assertEqual(r["status"], "retired")
        self.assertEqual(r["retired"]["reason"], "moved to local time")
        ok, msg = rules.retire(self.store, {"id": rid, "quote": "forget that"})
        self.assertFalse(ok)

    def test_find_returns_nsit_and_human_lines(self):
        with open(os.path.join(self.root, "CLAUDE.md"), "w") as f:
            f.write("# Notes\n- Dates are shown in local time on the dashboard.\n")
        rules.add(self.store, UTC, self.root)
        ok, out = rules.find(self.store, self.root, {"words": "dates time"})
        self.assertTrue(ok)
        self.assertIn("nsit r-", out)
        self.assertIn("CLAUDE.md:2: - Dates are shown in local time", out)


class CliTest(unittest.TestCase):
    def test_add_through_the_cli_renders_claude_md(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            env = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION)
            r = subprocess.run([sys.executable, NSIT, "add"], input=json.dumps(UTC).encode(), cwd=d, env=env,
                               stdout=subprocess.PIPE, timeout=30)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn(b"added r-", r.stdout)
            with open(os.path.join(d, "CLAUDE.md")) as f:
                md = f.read()
            self.assertRegex(md, r"- Keep all dates in UTC\. Why: the reports team compares across time zones\. "
                                 r"\(.+, \d{4}-\d{2}-\d{2}\)")
            r = subprocess.run([sys.executable, NSIT, "add"], input=b"not json", cwd=d, env=env,
                               stdout=subprocess.PIPE, timeout=30)
            self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
