"""Job 2 until-conditions: E11, E12, E14, E60–E64, E68, E140–E143."""
import json
import os
import subprocess
import tempfile
import time
import unittest

import _util  # noqa: F401

from nsit import conditions, enforce, rules
from nsit.store import Store


def git(root, *args, **env):
    e = dict(os.environ, GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@example.invalid",
             GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@example.invalid")
    e.update(env)
    return subprocess.run(["git", "-C", root] + list(args), check=True, env=e, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout.decode().strip()


def commit(root, name, msg, **env):
    with open(os.path.join(root, name), "a") as f:
        f.write(msg + "\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", msg, **env)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        self.store = Store(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def repo(self, branch="main"):
        git(self.root, "init", "-q", "-b", branch)
        commit(self.root, "a.txt", "first")

    def add(self, until, **extra):
        data = dict({"text": "Leave src/checkout/ alone", "quote": "q", "who": "Dana", "until": until}, **extra)
        ok, msg = rules.add(self.store, data, self.root)
        self.assertTrue(ok, msg)
        return self.rule(msg.split()[1])

    def rule(self, rid):
        return next(r for r in self.store.read()["rules"] if r["id"] == rid)


class ParseTest(Base):
    def test_shapes_and_text(self):
        u, err = conditions.parse_until({"branch_merged": "redesign"})
        self.assertIsNone(err)
        self.assertEqual(u, {"branch_merged": "redesign", "text": "the redesign branch is merged"})
        u, _ = conditions.parse_until({"date": "2999-01-01", "text": "until Friday"})
        self.assertEqual(u["text"], "until Friday (2999-01-01)")
        u, _ = conditions.parse_until({"date": "2999-01-01", "text": "Friday (2999-01-01)"})
        self.assertEqual(u["text"], "Friday (2999-01-01)")

    def test_rejections(self):
        for raw in ({"date": "Friday"}, {"date": "2999-02-30"}, {"date": "2001-01-01"}, {"color": "red"},
                    {"tag": "v1", "script": "x"}, {}, "redesign", {"branch_merged": "a b"},
                    {"branch_merged": "a..b"}, {"file_exists": "src/*.py"}):
            u, err = conditions.parse_until(raw, self.root)
            if raw == {}:
                self.assertIsNone(err)
                continue
            self.assertIsNotNone(err, raw)

    def test_past_date_rejected_by_writer(self):
        ok, msg = rules.add(self.store, {"text": "x", "quote": "q", "until": {"date": "2001-01-01"}}, self.root)
        self.assertFalse(ok)
        self.assertIn("in the past", msg)

    def test_until_is_rendered(self):
        r = self.add({"branch_merged": "redesign", "text": "the redesign branch is merged"})
        from nsit import render
        self.assertTrue(render.line_for(r).endswith(" Until: the redesign branch is merged."))


class TextOnlyTest(Base):
    """E164: an end code can't check is kept as text, rendered, never retired by code, listed at SessionStart."""
    def test_parse(self):
        self.assertEqual(conditions.parse_until({"text": "PR 42 lands."}), ({"text": "PR 42 lands"}, None))
        for raw in ({"text": ""}, {"text": "a\nb"}, {"text": "x" * 201}, {"text": 5}):
            self.assertIsNotNone(conditions.parse_until(raw)[1], raw)

    def test_rendered_kept_active_and_enforced(self):
        r = self.add({"text": "PR 42 lands"}, enforce={"tool": "Write", "glob": "src/checkout/**",
                                                       "example": "src/checkout/cart.py", "instead": "wait"})
        from nsit import lifecycle, render
        self.assertTrue(render.line_for(r).endswith(" Until: PR 42 lands."), render.line_for(r))
        self.assertIsNone(conditions.until_met(r, self.root))
        self.assertTrue(conditions.applies(r, self.root))
        self.assertEqual(lifecycle.sweep(self.store, self.root)["retired"], [])
        self.assertEqual(self.rule(r["id"])["status"], "active")

    def test_retired_when_the_person_says_so(self):
        r = self.add({"text": "PR 42 lands"})
        ok, msg = rules.retire(self.store, {"id": r["id"], "reason": "PR 42 landed", "quote": "PR 42 landed today"})
        self.assertTrue(ok, msg)
        self.assertEqual(self.rule(r["id"])["status"], "retired")


class DateFileTest(Base):
    def test_e60_date(self):
        r = {"until": {"date": time.strftime("%Y-%m-%d")}}
        self.assertTrue(conditions.until_met(r, self.root))
        self.assertFalse(conditions.until_met({"until": {"date": "2999-01-01"}}, self.root))

    def test_file_exists_and_absent(self):
        os.makedirs(os.path.join(self.root, "legacy"))
        self.assertFalse(conditions.until_met({"until": {"file_absent": "legacy/**"}}, self.root))
        self.assertTrue(conditions.until_met({"until": {"file_exists": "legacy/**"}}, self.root))
        os.rmdir(os.path.join(self.root, "legacy"))
        self.assertTrue(conditions.until_met({"until": {"file_absent": "legacy/**"}}, self.root))

    def test_script_and_make_target(self):
        r = {"until": {"script": "test:e2e"}}
        self.assertFalse(conditions.until_met(r, self.root))
        with open(os.path.join(self.root, "package.json"), "w") as f:
            json.dump({"scripts": {"test:e2e": "x"}}, f)
        self.assertTrue(conditions.until_met(r, self.root))
        m = {"until": {"make_target": "deploy"}}
        with open(os.path.join(self.root, "Makefile"), "w") as f:
            f.write("VAR := 1\nbuild: x\n\techo deploy:\n")
        self.assertFalse(conditions.until_met(m, self.root))
        with open(os.path.join(self.root, "Makefile"), "a") as f:
            f.write("deploy test: build\n")
        self.assertTrue(conditions.until_met(m, self.root))

    def test_bad_package_json_is_unknown(self):
        with open(os.path.join(self.root, "package.json"), "w") as f:
            f.write("{not json")
        self.assertIsNone(conditions.until_met({"until": {"script": "x"}}, self.root))


class GitTest(Base):
    def branch_with_work(self, name="redesign"):
        git(self.root, "checkout", "-q", "-b", name)
        commit(self.root, "b.txt", "work on " + name)
        git(self.root, "checkout", "-q", "main")

    def test_e61_normal_merge(self):
        self.repo()
        self.branch_with_work()
        r = self.add({"branch_merged": "redesign"})
        self.assertIs(conditions.until_met(r, self.root), False)
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge it", "redesign")
        self.assertIs(conditions.until_met(r, self.root), True)

    def test_e62_squash_merge_subject(self):
        self.repo()
        self.branch_with_work()
        r = self.add({"branch_merged": "redesign"})
        git(self.root, "merge", "-q", "--squash", "redesign")
        git(self.root, "commit", "-q", "-m", "Redesigned checkout (#12)")
        self.assertIs(conditions.until_met(r, self.root), False, "a subject must name the branch itself")
        commit(self.root, "c.txt", "Checkout redesign (#12)")
        self.assertIs(conditions.until_met(r, self.root), True)

    def test_e63_branch_deleted_after_merge(self):
        self.repo()
        self.branch_with_work()
        r = self.add({"branch_merged": "redesign"})
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge branch 'redesign'", "redesign")
        git(self.root, "branch", "-q", "-D", "redesign")
        self.assertIs(conditions.until_met(r, self.root), True)

    def test_e140_new_branch_with_no_work_is_not_merged(self):
        self.repo()
        git(self.root, "branch", "redesign")
        r = self.add({"branch_merged": "redesign"})
        self.assertIs(conditions.until_met(r, self.root), False)
        commit(self.root, "a.txt", "unrelated on main")
        self.assertIs(conditions.until_met(r, self.root), False)

    def test_e141_subject_from_before_the_rule_does_not_count(self):
        self.repo()
        commit(self.root, "a.txt", "Plan the redesign")
        self.branch_with_work()
        r = self.add({"branch_merged": "redesign"})
        self.assertIs(conditions.until_met(r, self.root), False)

    def test_default_branch_order(self):
        self.repo("master")
        self.assertEqual(conditions.default_branch(self.root), "master")
        git(self.root, "branch", "main")
        self.assertEqual(conditions.default_branch(self.root), "main")
        git(self.root, "update-ref", "refs/remotes/origin/trunk", "HEAD")
        git(self.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.assertEqual(conditions.default_branch(self.root), "trunk")

    def test_merged_into_origin_default_counts(self):
        self.repo()
        self.branch_with_work()
        r = self.add({"branch_merged": "redesign"})
        tip = git(self.root, "rev-parse", "redesign")
        git(self.root, "update-ref", "refs/remotes/origin/main", tip)
        self.assertIs(conditions.until_met(r, self.root), True)

    def test_tag(self):
        self.repo()
        r = {"until": {"tag": "v2.0.0"}}
        self.assertIs(conditions.until_met(r, self.root), False)
        git(self.root, "tag", "v2.0.0")
        self.assertIs(conditions.until_met(r, self.root), True)

    def test_e11_e64_no_git_stays_active(self):
        for cond in ({"branch_merged": "redesign"}, {"tag": "v1"}):
            r = {"until": cond, "status": "active", "source": {"date": "2026-01-01"}}
            self.assertIsNone(conditions.until_met(r, self.root))
            self.assertTrue(conditions.applies(r, self.root))

    def test_e12_no_commits_stays_active(self):
        git(self.root, "init", "-q", "-b", "main")
        r = {"until": {"branch_merged": "redesign"}, "status": "active"}
        self.assertIsNone(conditions.until_met(r, self.root))
        self.assertTrue(conditions.applies(r, self.root))

    def test_e142_without_created_commit_uses_the_date(self):
        self.repo()
        self.branch_with_work()
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge branch 'redesign'", "redesign")
        old = {"until": {"branch_merged": "redesign"}, "source": {"date": "2099-01-01"}}
        self.assertIs(conditions.until_met(old, self.root), False, "merged before the rule: not this rule's merge")
        new = {"until": {"branch_merged": "redesign"}, "source": {"date": "2000-01-01"}}
        self.assertIs(conditions.until_met(new, self.root), True)


class BlockTimeTest(Base):
    def test_e68_condition_met_mid_session_retires_instead_of_blocking(self):
        self.repo()
        GitTest.branch_with_work(self)
        data = {"text": "Leave src/checkout/ alone", "quote": "q", "who": "Dana",
                "until": {"branch_merged": "redesign"},
                "enforce": {"tool": "Write", "glob": "src/checkout/**", "example": "src/checkout/cart.py"}}
        ok, msg = rules.add(self.store, data, self.root)
        self.assertTrue(ok, msg)
        rid = msg.split()[1]
        self.store.update_json("breaks.json", lambda d: {"version": 1, "counts": {rid: 3}})
        call = {"file_path": os.path.join(self.root, "src/checkout/cart.py")}
        out = enforce.check({}, self.root, "Write", call, lambda: None)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge it", "redesign")
        self.assertIsNone(enforce.check({}, self.root, "Write", call, lambda: None))
        r = self.rule(rid)
        self.assertEqual(r["status"], "retired")
        self.assertIn("redesign", r["retired"]["reason"])
        with open(self.store.history_path) as f:
            self.assertIn('"event": "retired"', f.read())


if __name__ == "__main__":
    unittest.main()
