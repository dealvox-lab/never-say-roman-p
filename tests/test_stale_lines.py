"""Job 2 for human-written lines: E159 (script or target renamed), E160's unit half, E161 (paths, silence);
and E164's SessionStart listing of text-only until."""
import json
import os
import unittest

import _util  # noqa: F401
from test_conditions import Base, git
from test_hooks import HookBase

from nsit import clean, render, rules, stale_lines, written
from nsit.store import Store

LINE = "- Run unit tests with `npm run test:unit`."
MD = "# Shop\n\n## Testing\n\n" + LINE + "\n- Node 20 is required.\n"


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path) or root, exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def pkg(root, scripts):
    write(root, "package.json", json.dumps({"name": "x", "scripts": scripts}) + "\n")


class CheckTest(Base):
    def test_e159_renamed_script_is_flagged_with_a_proposal(self):
        write(self.root, "CLAUDE.md", MD)
        pkg(self.root, {"test": "jest", "build": "tsc"})
        found = stale_lines.check(self.root)
        self.assertEqual(len(found), 1)
        f = found[0]
        self.assertEqual((f["file"], f["line"], f["old"]), ("CLAUDE.md", 5, LINE))
        self.assertIn("no `test:unit` script", f["evidence"])
        self.assertIn("closest: `test`", f["evidence"])
        self.assertEqual(f["proposal"], "Run unit tests with `npm test`")
        self.assertEqual(f["id"], written.line_id("CLAUDE.md", LINE))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".claude")), "the check writes nothing")

    def test_unbackticked_npm_run_counts_too(self):
        write(self.root, "CLAUDE.md", "Run unit tests with npm run test:unit\n")
        pkg(self.root, {"test": "jest"})
        self.assertEqual([f["proposal"] for f in stale_lines.check(self.root)], ["Run unit tests with npm test"])

    def test_script_that_still_exists_or_has_no_close_match_is_silent(self):
        write(self.root, "CLAUDE.md", "- Run `npm run test:unit` and `npm run e2e`, then `pnpm install`.\n")
        pkg(self.root, {"test:unit": "jest", "build": "tsc"})
        self.assertEqual(stale_lines.check(self.root), [])
        write(self.root, "CLAUDE.md", "- Run the browser suite with `npm run e2e`.\n")
        self.assertEqual(stale_lines.check(self.root), [], "no strong match: it may be a script still to come")

    def test_no_package_json_is_silent(self):
        write(self.root, "CLAUDE.md", MD)
        self.assertEqual(stale_lines.check(self.root), [])

    def test_make_target_renamed(self):
        write(self.root, ".claude/rules/testing.md", "Run `make test-unit` before pushing.\n")
        write(self.root, "Makefile", "test:\n\tpytest\nbuild:\n\techo\n")
        found = stale_lines.check(self.root)
        self.assertEqual([(f["file"], f["proposal"]) for f in found],
                         [(".claude/rules/testing.md", "Run `make test` before pushing")])

    def test_line_that_forbids_a_missing_script_is_left_alone(self):
        write(self.root, "CLAUDE.md", "- Never run `npm run test:unit` directly; use `make test`.\n")
        pkg(self.root, {"test": "jest"})
        write(self.root, "Makefile", "test:\n\tnpm test\n")
        self.assertEqual(stale_lines.check(self.root), [])

    def test_e161_path_renamed_in_git_is_flagged(self):
        git(self.root, "init", "-q", "-b", "main")
        write(self.root, "src/api/client.ts", "x\n")
        write(self.root, "CLAUDE.md", "- Never edit `src/api/client.ts` by hand.\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first")
        git(self.root, "mv", "src/api/client.ts", "src/api/http.ts")
        git(self.root, "commit", "-q", "-m", "Rename the client")
        found = stale_lines.check(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["proposal"], "Never edit `src/api/http.ts` by hand")
        self.assertIn("renamed in", found[0]["evidence"])

    def test_e161_path_that_never_existed_is_silent(self):
        git(self.root, "init", "-q", "-b", "main")
        write(self.root, "CLAUDE.md", "- Put the new docs in `docs/v2/guide.md` and see `node.js` notes.\n")
        write(self.root, "docs/v2/guid.md", "x\n")  # similar name, but no rename: not strong enough
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first")
        self.assertEqual(stale_lines.check(self.root), [])

    def test_section_and_own_files_are_skipped(self):
        pkg(self.root, {"test": "jest"})
        write(self.root, "CLAUDE.md", "# X\n\n" + render.START + "\n" + LINE + "\n" + render.END + "\n")
        write(self.root, ".claude/rules/nsit-src.md", LINE + "\n")
        self.assertEqual(stale_lines.check(self.root), [])

    def test_e160_applied_with_replace_line_in_place(self):
        write(self.root, "CLAUDE.md", MD)
        pkg(self.root, {"test": "jest"})
        f = stale_lines.check(self.root)[0]
        store = Store(self.root)
        ok, msg = clean.replace_line(store, self.root, {
            "file": f["file"], "line": f["line"], "old": f["old"], "text": f["proposal"],
            "why": "the test:unit script was renamed to test", "quote": "yes, update it"})
        self.assertTrue(ok, msg)
        with open(os.path.join(self.root, "CLAUDE.md")) as fh:
            after = fh.read()
        self.assertEqual(len(after.splitlines()), len(MD.splitlines()), "the file gets no longer")
        self.assertNotIn("test:unit`", after)
        self.assertIn("- Run unit tests with `npm test`. Why:", after.splitlines()[4])
        self.assertIn("- Node 20 is required.", after)
        self.assertEqual(stale_lines.check(self.root), [], "the placed line is a store rule now, and it is fresh")

    def test_a_list_marker_in_text_is_not_doubled(self):
        write(self.root, "CLAUDE.md", MD)
        pkg(self.root, {"test": "jest"})
        f = stale_lines.check(self.root)[0]
        ok, msg = clean.replace_line(Store(self.root), self.root, {
            "file": "CLAUDE.md", "line": 5, "old": f["old"], "text": "- Run unit tests with `npm test`.",
            "quote": "yes, update it"})
        self.assertTrue(ok, msg)
        with open(os.path.join(self.root, "CLAUDE.md")) as fh:
            self.assertTrue(fh.read().splitlines()[4].startswith("- Run unit tests with `npm test`. Why:"))


class HookTest(HookBase):
    def start(self, sid="s1"):
        return self.hook("SessionStart", {"session_id": sid, "source": "startup"})

    def test_e164_text_until_is_listed_in_every_brief(self):
        store = Store(self.cwd)
        ok, msg = rules.add(store, {"text": "Leave src/checkout/ alone", "quote": "q", "who": "Dana",
                                    "until": {"text": "PR 42 lands"}}, self.cwd)
        self.assertTrue(ok, msg)
        rid = msg.split()[1]
        for sid in ("s1", "s2"):
            ctx = self.start(sid)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("only the person can confirm", ctx)
            self.assertIn("- {}: \"Leave src/checkout/ alone\" Until: PR 42 lands.".format(rid), ctx)
        rules.retire(store, {"id": rid, "quote": "PR 42 landed"})
        self.assertNotIn("only the person can confirm", self.start("s3")["hookSpecificOutput"]["additionalContext"])

    def test_e159_session_start_reports_once_per_line(self):
        write(self.cwd, "CLAUDE.md", MD)
        pkg(self.cwd, {"test": "jest"})
        out = self.start()
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Line CLAUDE.md:5 may be out of date", ctx)
        self.assertIn("Proposed line: \"Run unit tests with `npm test`\"", ctx)
        self.assertIn("replace-line", ctx)
        cmd = stale_lines.apply_command(stale_lines.check(self.cwd)[0])
        self.assertIn(cmd, ctx, "a ready command, only the quote to fill in")
        self.assertIn('"old": "- Run unit tests with `npm run test:unit`."', cmd)
        self.assertIn("may be out of date", out["systemMessage"])
        again = self.start("s2")
        self.assertNotIn("may be out of date", again["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("systemMessage", again)
        self.assertFalse(os.path.exists(os.path.join(self.cwd, ".claude")), "nothing is created in the project")

    def test_a_changed_line_is_a_new_line(self):
        write(self.cwd, "CLAUDE.md", MD)
        pkg(self.cwd, {"test": "jest"})
        self.start()
        write(self.cwd, "CLAUDE.md", MD.replace("Run unit tests", "Run the unit tests"))
        self.assertIn("may be out of date", self.start("s2")["hookSpecificOutput"]["additionalContext"])


if __name__ == "__main__":
    unittest.main()
