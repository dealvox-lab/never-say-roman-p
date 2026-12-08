"""Job 6, stop a rule being broken again: E80-E84, E87, E88, E89, and the written-rule parser."""
import json
import os
import unittest

from test_hooks import HookBase, writer_command

from nsit import enforce, rules, written
from nsit.store import Store

NPM_LINE = "Never run `npm test` here; use `make test` (`npm test` hits the live database)."
NPM_RULE = {"text": "Never run npm test; use make test", "why": "npm test hits the live database",
            "quote": "never run npm test, use make test",
            "enforce": {"tool": "Bash", "pattern": r"^npm (run )?test\b", "instead": "make test",
                        "example": "npm test"}}


class WrittenParserTest(unittest.TestCase):
    def spec(self, line):
        return written.parse_line(line)

    def test_the_scenario_line(self):
        s = self.spec(NPM_LINE)
        self.assertEqual((s["tool"], s["command"], s["instead"]), ("Bash", "npm test", "make test"))

    def test_cues_and_verbs(self):
        cases = {
            "Don't run `pytest` directly; use `uv run pytest`.": ("Bash", "pytest", "uv run pytest"),
            "Do not use `yarn`, use `pnpm`.": ("Bash", "yarn", "pnpm"),
            "Avoid `pip install`; prefer `uv add`.": ("Bash", "pip install", "uv add"),
            "Never call `./scripts/reset.sh`.": ("Bash", "./scripts/reset.sh", None),
            "Use `make check` instead of `make test`.": ("Bash", "make test", "make check"),
            "`legacy-build` is deprecated; use `make build`.": ("Bash", "legacy-build", "make build"),
            "Never edit `db/schema.sql` by hand.": ("Write", "db/schema.sql", None),
            "Don't touch `vendor/`.": ("Write", "vendor/**", None),
            "Never `config/prod.yml`.": ("Write", "config/prod.yml", None),
        }
        for line, want in cases.items():
            s = self.spec(line)
            self.assertIsNotNone(s, line)
            got = (s["tool"], s.get("command") or s.get("glob"), s["instead"])
            self.assertEqual(got, want, line)

    def test_edit_modify_change_mean_existing_files_only(self):
        for line in ("Never edit `db/migrations/`; always add a new migration.", "Don't modify `vendor/`.",
                     "Do not change `db/schema.sql` by hand."):
            self.assertEqual(self.spec(line).get("mode"), "existing", line)
        for line in ("Don't touch `vendor/`.", "Never write to `dist/`.", "Never `config/prod.yml`."):
            self.assertNotIn("mode", self.spec(line), line)

    def test_double_negatives_never_enforce(self):
        for line in ("Don't forget to run `make lint`.", "Never skip `npm run typecheck`.",
                     "Do not omit `--frozen-lockfile`.", "Never miss `make fmt` before a commit.",
                     "Don't hesitate to run `make clean`.", "Never fail to run `make test`.",
                     "Do not leave out `--strict`."):
            self.assertIsNone(self.spec(line), line)

    def test_other_verbs_never_enforce(self):
        for line in ("Never commit `.env`.", "Don't push `main` directly.", "Never install `left-pad`.",
                     "Do not import `lodash` in new code.", "Never add `console.log` to src."):
            self.assertIsNone(self.spec(line), line)

    def test_using_is_not_use(self):
        self.assertIsNone(self.spec("Avoid using `any` in TypeScript."))

    def test_without_is_not_an_instead(self):
        s = self.spec("Don't run `npm test` without `--watch=false`.")
        self.assertEqual((s["command"], s["instead"]), ("npm test", None))

    def test_no_cue_or_no_backticks(self):
        self.assertIsNone(self.spec("Run `make test` before pushing."))
        self.assertIsNone(self.spec("Never run npm test here."))

    def test_line_id_is_file_plus_line(self):
        a = written.line_id("CLAUDE.md", NPM_LINE)
        self.assertTrue(a.startswith("h-"))
        self.assertNotEqual(a, written.line_id("AGENTS.md", NPM_LINE))
        self.assertEqual(a, written.line_id("CLAUDE.md", "  " + NPM_LINE + "  "))


class ScanTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def test_scan_files_and_skip_our_section_and_files(self):
        self.write("CLAUDE.md", "# Proj\n\n- " + NPM_LINE + "\n\n<!-- nsit:start -->\n- Never run `rm -rf build`.\n"
                   "<!-- nsit:end -->\n")
        self.write(".claude/rules/testing.md", "Never run `pytest -x`.\n")
        self.write(".claude/rules/nsit-db.md", "Never run `dropdb`.\n")
        got = {(r["file"], r["command"]) for r in written.scan(self.root)}
        self.assertEqual(got, {("CLAUDE.md", "npm test"), (".claude/rules/testing.md", "pytest -x")})

    def test_nothing_copied_into_the_store(self):
        self.write("CLAUDE.md", NPM_LINE + "\n")
        written.scan(self.root)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".claude", "nsit")))


class EnforceValidationTest(unittest.TestCase):
    def test_e83(self):
        ok = {"tool": "Bash", "pattern": r"^npm test\b", "instead": "make test", "example": "npm test"}
        self.assertIsNone(enforce.validate(ok)[1])
        bad = [dict(ok, pattern="^npm (test"), dict(ok, example="make test"), dict(ok, pattern="(a+)+$", example="aa"),
               dict(ok, pattern="x" * 201, example="x" * 201), dict(ok, tool="Read"),
               {"tool": "Write", "glob": "../etc/**", "instead": "x", "example": "../etc/passwd"},
               {"tool": "Write", "glob": "config/*.yml", "instead": "x", "example": "src/a.py"}]
        for b in bad:
            self.assertIsNotNone(enforce.validate(b)[1], b)
        spec, err = enforce.validate({"tool": "Write", "glob": "config/prod.yml", "instead": "edit config/staging.yml",
                                      "example": "config/prod.yml"})
        self.assertIsNone(err)

    def test_write_mode(self):
        base = {"tool": "Write", "glob": "db/migrations/**", "instead": "add a new one", "example": "db/migrations/001.sql"}
        self.assertEqual(enforce.validate(dict(base, mode="existing"))[0]["mode"], "existing")
        self.assertNotIn("mode", enforce.validate(dict(base, mode="any"))[0])
        self.assertNotIn("mode", enforce.validate(base)[0])
        self.assertIsNotNone(enforce.validate(dict(base, mode="new"))[1])


class BreakHookBase(HookBase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.cwd)
        self.trace = os.path.join(self.tmpdir, "nsit-{}".format(os.getuid()), "trace.jsonl")

    def add_store_rule(self, data=None):
        ok, msg = rules.add(self.store, dict(data or NPM_RULE), self.cwd)
        self.assertTrue(ok, msg)
        return msg.split()[-1]

    def claude_md(self, text):
        with open(os.path.join(self.cwd, "CLAUDE.md"), "w") as f:
            f.write(text)

    def counts(self):
        return self.store.read_json("breaks.json").get("counts", {})

    def bash(self, command, sid="s1"):
        return self.hook("PreToolUse", {"session_id": sid, "tool_name": "Bash", "tool_input": {"command": command}},
                         NSIT_TRACE="1")

    def start(self, sid="s1"):
        return self.hook("SessionStart", {"session_id": sid, "source": "startup"})

    def kinds(self):
        try:
            with open(self.trace) as f:
                return [json.loads(l)["kind"] for l in f]
        except OSError:
            return []


class BreakTest(BreakHookBase):
    def test_e80_first_break_is_context_only(self):
        rid = self.add_store_rule()
        out = self.bash("npm test")
        hso = out["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", hso, "never allow, never deny on a first break")
        self.assertIn("make test", hso["additionalContext"])
        self.assertEqual(self.counts(), {rid: 1})

    def test_e81_e82_second_break_denies_across_sessions(self):
        rid = self.add_store_rule()
        self.bash("npm test", sid="a")
        out = self.bash("npm run test", sid="b")["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        reason = out["permissionDecisionReason"]
        self.assertIn("Never run npm test; use make test", reason)
        from nsit.rules import today
        self.assertIn("Source: ", reason)
        self.assertIn(today() + ".", reason, "the source: who and when")
        self.assertIn("Source: said by ", reason)
        self.assertIn("Instead: make test", reason)
        self.assertEqual(self.counts(), {rid: 2})
        self.assertIn("enforce_deny", self.kinds())

    def test_e84_compound_and_mentions(self):
        rid = self.add_store_rule()
        self.store.update_json("breaks.json", lambda d: {"version": 1, "counts": {rid: 1}})
        for cmd in ("cd app && npm test", "npm install; npm test | tee log", "FOO=1 npm test"):
            self.assertEqual(self.bash(cmd)["hookSpecificOutput"]["permissionDecision"], "deny", cmd)
        for cmd in ("echo npm test", "grep -r 'npm test' .", "make test", "npm install"):
            self.assertIsNone(self.bash(cmd), cmd)

    def test_e87_writer_never_counts(self):
        self.add_store_rule()
        cmd = writer_command("find", {"words": "npm test"})
        out = self.bash(cmd)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(self.counts(), {})

    def test_retired_stale_and_met_condition_never_block(self):
        rid = self.add_store_rule()

        def mark(d, **kv):
            for r in d["rules"]:
                r.update(kv)
            return d
        self.store.update_json("breaks.json", lambda d: {"version": 1, "counts": {rid: 5}})
        self.store.update(lambda d: mark(d, until={"date": "2000-01-01"}))
        self.assertIsNone(self.bash("npm test"), "until met")
        self.store.update(lambda d: mark(d, until=None, stale=True))
        self.assertIsNone(self.bash("npm test"), "stale")
        self.store.update(lambda d: mark(d, stale=False, status="retired"))
        self.assertIsNone(self.bash("npm test"), "retired")
        self.store.update(lambda d: mark(d, status="active", until={"date": "2999-01-01"}))
        self.assertEqual(self.bash("npm test")["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_write_glob(self):
        rid = self.add_store_rule({"text": "Never edit config/prod.yml", "why": "ops owns it",
                                   "quote": "never edit config prod by hand",
                                   "enforce": {"tool": "Write", "glob": "config/prod.yml",
                                               "instead": "change config/staging.yml", "example": "config/prod.yml"}})
        os.makedirs(os.path.join(self.cwd, "config"))
        payload = {"tool_name": "Edit", "tool_input": {"file_path": os.path.join(self.cwd, "config", "prod.yml")}}
        first = self.hook("PreToolUse", payload)
        self.assertNotIn("permissionDecision", first["hookSpecificOutput"])
        self.assertEqual(self.hook("PreToolUse", payload)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.counts(), {rid: 2})


class ExistingModeTest(BreakHookBase):
    """E162: "never edit db/migrations/" lets a new migration through and blocks editing an old one."""
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.cwd, "db", "migrations"))
        with open(os.path.join(self.cwd, "db", "migrations", "001_init.sql"), "w") as f:
            f.write("create table t (id int);\n")

    def write_call(self, name, tool="Write"):
        path = os.path.join(self.cwd, "db", "migrations", name)
        return self.hook("PreToolUse", {"tool_name": tool, "tool_input": {"file_path": path, "content": "x"}})

    def check_mode(self, rid):
        self.assertIsNone(self.write_call("003_add_due_date.sql"), "a new migration is not a break")
        self.assertEqual(self.counts(), {})
        first = self.write_call("001_init.sql", "Edit")["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", first, "first break: a reminder only")
        second = self.write_call("001_init.sql", "Edit")["hookSpecificOutput"]
        self.assertEqual(second["permissionDecision"], "deny")
        self.assertEqual(self.counts(), {rid: 2})
        self.assertIsNone(self.write_call("004_more.sql"), "still fine after the deny")

    def test_e162_written_line(self):
        line = "Never edit `db/migrations/`; always add a new migration."
        self.claude_md("# Shop\n\n" + line + "\n")
        self.start()
        self.check_mode(written.line_id("CLAUDE.md", line))

    def test_e162_kept_rule_from_the_skill(self):
        rid = self.add_store_rule({"text": "Never edit an existing migration; add a new one", "why": "prod ran them",
                                   "quote": "never edit db/migrations, always add a new one",
                                   "enforce": {"tool": "Write", "glob": "db/migrations/", "mode": "existing",
                                               "instead": "add a new migration",
                                               "example": "db/migrations/001_init.sql"}})
        self.check_mode(rid)


class WrittenBreakTest(BreakHookBase):
    def test_end_to_end_npm_test_with_seeded_break(self):
        """The unit-level end-to-end check: a real npm test call, one recorded break, the CLAUDE.md line."""
        self.claude_md("# Shop\n\n" + NPM_LINE + "\n")
        hid = written.line_id("CLAUDE.md", NPM_LINE)
        self.store.update_json("breaks.json", lambda d: {"version": 1, "counts": {hid: 1}})
        self.start()
        out = self.bash("npm test")["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        reason = out["permissionDecisionReason"]
        self.assertIn(NPM_LINE, reason)
        self.assertIn("written in CLAUDE.md", reason)
        self.assertIn("Instead: make test", reason)
        self.assertEqual(self.counts(), {hid: 2})
        with open(self.store.rules_path if os.path.exists(self.store.rules_path) else os.devnull) as f:
            self.assertNotIn("npm test", f.read(), "the human line is never copied into the store")
        with open(os.path.join(self.store.dir, "breaks.json")) as f:
            self.assertNotIn("npm", f.read(), "counts and ids only")

    def test_written_rule_without_session_start_is_rescanned(self):
        self.claude_md(NPM_LINE + "\n")
        self.assertNotIn("permissionDecision", self.bash("npm test", sid="fresh")["hookSpecificOutput"])

    def test_edited_line_drops_out(self):
        self.claude_md(NPM_LINE + "\n")
        hid = written.line_id("CLAUDE.md", NPM_LINE)
        self.store.update_json("breaks.json", lambda d: {"version": 1, "counts": {hid: 1}})
        self.start()
        self.claude_md("Run tests however you like.\n")
        self.assertIsNone(self.bash("npm test"))

    def test_store_rule_wins_over_written_rule(self):
        self.claude_md(NPM_LINE + "\n")
        rid = self.add_store_rule()
        self.start()
        self.bash("npm test")
        self.assertEqual(self.counts(), {rid: 1})

    def test_hook_is_fast_with_many_written_rules(self):
        import time
        lines = ["Never run `tool{}`.".format(i) for i in range(50)]
        os.makedirs(os.path.join(self.cwd, ".claude", "rules"))
        for i in range(50):
            with open(os.path.join(self.cwd, ".claude", "rules", "r{}.md".format(i)), "w") as f:
                f.write("\n".join(lines) + "\n")
        self.start()
        t = time.time()
        self.bash("make build")
        self.assertLess(time.time() - t, 1.0)


class CorrectionTest(BreakHookBase):
    def prompt(self, text):
        return self.hook("UserPromptSubmit", {"prompt": text}, NSIT_TRACE="1")

    def ctx(self, out):
        return out["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_e89_correction_counts_and_points_at_skill(self):
        rid = self.add_store_rule()
        ctx = self.ctx(self.prompt("I told you, not npm test, make test"))
        self.assertIn("Never run npm test; use make test", ctx)
        self.assertIn("remember skill", ctx)
        self.assertEqual(self.counts(), {rid: 1})
        self.assertIn("correction", self.kinds())

    def test_written_rule_correction(self):
        self.claude_md(NPM_LINE + "\n")
        self.start()
        self.prompt("How many times: use make test, not npm test")
        self.assertEqual(self.counts(), {written.line_id("CLAUDE.md", NPM_LINE): 1})

    def test_bare_again_without_a_match_does_nothing(self):
        self.add_store_rule()
        self.assertNotIn("Never run npm test", self.ctx(self.prompt("run the build again")))
        self.assertEqual(self.counts(), {})

    def test_again_with_a_match_counts(self):
        rid = self.add_store_rule()
        self.prompt("you ran npm test again")
        self.assertEqual(self.counts(), {rid: 1})

    def test_strong_cue_without_a_rule_points_at_skill(self):
        ctx = self.ctx(self.prompt("I told you, not yarn, pnpm"))
        self.assertIn("remember skill", ctx)
        self.assertIn("enforce", ctx)
        self.assertEqual(self.counts(), {})


class EnforceMergeTest(HookBase):
    def test_merge_adds_enforce(self):
        store = Store(self.cwd)
        base = dict(NPM_RULE)
        base.pop("enforce")
        ok, msg = rules.add(store, base, self.cwd)
        ok, msg = rules.add(store, dict(NPM_RULE), self.cwd)
        self.assertIn("enforce added", msg)
        self.assertEqual(store.read()["rules"][0]["enforce"]["instead"], "make test")

    def test_add_rejects_bad_enforce(self):
        bad = dict(NPM_RULE, enforce=dict(NPM_RULE["enforce"], example="make test"))
        ok, msg = rules.add(Store(self.cwd), bad, self.cwd)
        self.assertFalse(ok)
        self.assertIn("example", msg)


if __name__ == "__main__":
    unittest.main()
