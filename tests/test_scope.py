"""Job 3, apply a rule only where it belongs: E70-E77 at the unit layer, the stemming and the trace."""
import json
import os
import unittest

from test_hooks import HookBase

from nsit import globs, match, rules
from nsit.store import Store

MIGRATION_RULE = {"text": "Never edit an existing migration; add a new one",
                  "why": "deployed databases already ran them",
                  "quote": "In db/migrations never edit an existing migration, add a new one",
                  "scope": {"kind": "paths", "paths": ["db/migrations"]}}
DEPLOY_RULE = {"text": "Run make smoke before deploying", "why": "the deploy script doesn't run tests",
               "quote": "Before deploying, always run make smoke",
               "scope": {"kind": "task", "task": "deploying", "keywords": ["deploy"],
                         "commands": ["make deploy", "deploy.sh"]}}


class GlobTest(unittest.TestCase):
    def test_folder_is_normalised(self):
        self.assertEqual(globs.normalise("db/migrations/"), "db/migrations/**")
        self.assertEqual(globs.normalise("./db//migrations/"), "db/migrations/**")
        self.assertIsNone(globs.normalise("../elsewhere/**"))
        self.assertIsNone(globs.normalise("/etc/passwd", "/home/x/proj"))
        self.assertEqual(globs.normalise("/home/x/proj/src/a.py", "/home/x/proj"), "src/a.py")

    def test_basic_matching(self):
        m = globs.matches
        self.assertTrue(m("db/migrations/**", "db/migrations/002_add.sql"))
        self.assertTrue(m("db/migrations/**", "db/migrations/old/1.sql"))
        self.assertFalse(m("db/migrations/**", "db/migrations_old/1.sql"))
        self.assertFalse(m("db/migrations/**", "app/db/migrations/1.sql"))
        self.assertTrue(m("src/**/*.ts", "src/a.ts"))
        self.assertTrue(m("src/**/*.ts", "src/x/y/a.ts"))
        self.assertFalse(m("src/*.ts", "src/x/a.ts"))
        self.assertTrue(m("*.md", "docs/a.md"), "no slash: the file name at any depth")
        self.assertTrue(m("/*.md", "README.md"))
        self.assertFalse(m("/*.md", "docs/a.md"), "leading slash anchors to the root")

    def test_e76_spaces_brackets_braces_are_literal(self):
        m = globs.matches
        self.assertTrue(m("my docs/**", "my docs/a.md"))
        self.assertFalse(m("my docs/**", "my/docs/a.md"))
        self.assertTrue(m("photos [2024]/**", "photos [2024]/a.jpg"))
        self.assertFalse(m("photos [2024]/**", "photos 2/a.jpg"), "[ is not a bracket class")
        self.assertTrue(m("photos [2024/**", "photos [2024/a.jpg"), "an unclosed [ still works")
        self.assertTrue(m("lib {old}/*.py", "lib {old}/a.py"))
        self.assertFalse(m("lib {old}/*.py", "lib old/a.py"))

    def test_e76_rendered_escaping(self):
        self.assertEqual(globs.render("photos [2024/**"), "'photos \\[2024/**'")
        self.assertEqual(globs.render("my docs/**"), "'my docs/**'")
        self.assertEqual(globs.render("it's {x}/*"), "'it''s \\{x\\}/*'")

    def test_relpath(self):
        self.assertEqual(globs.relpath("/p", "/p/a/b.py"), "a/b.py")
        self.assertIsNone(globs.relpath("/p", "/other/b.py"))
        self.assertIsNone(globs.relpath("/p", "/p/../q/b.py"))


class StemTest(unittest.TestCase):
    def hits(self, kw, text):
        return match.count_hits([kw], text) == 1

    def test_word_forms_match(self):
        for text in ("deploy to staging", "Deploying now", "the deployment failed", "it deployed", "deploys"):
            self.assertTrue(self.hits("deploy", text), text)
        self.assertTrue(self.hits("deployment", "deploy to staging"))
        self.assertTrue(self.hits("tests", "run the tests"))
        self.assertTrue(self.hits("test", "testing the parser"))

    def test_no_false_matches(self):
        self.assertFalse(self.hits("deploy", "update the dependency"))
        self.assertFalse(self.hits("test", "attest the build"))
        self.assertFalse(self.hits("deploy", "redeploy"), "matches start at a word boundary")
        self.assertFalse(self.hits("api", "rapid fix"))
        self.assertFalse(self.hits("api", "apiary"), "short stems must match whole")
        self.assertTrue(self.hits("api", "apis"), "a plural is still the same word")
        self.assertTrue(self.hits("api", "api"))
        self.assertFalse(self.hits("deploy", "fix the typo in README"))

    def test_multi_word_keyword_is_consecutive(self):
        self.assertTrue(self.hits("make deploy", "make deploy ENV=staging"))
        self.assertFalse(self.hits("make deploy", "make smoke && echo deploy"))


class RunsCommandTest(unittest.TestCase):
    """E73: a Bash command matches a task rule only when it runs one of the rule's commands."""

    def test_runs(self):
        for line in ("make deploy", "make deploy ENV=staging", "cd app && make deploy", "make smoke; make deploy",
                     "ENV=prod make deploy", "sudo -E make deploy", "make -C infra deploy",
                     "make test | tee log && make deploy 2>&1", "echo $(make deploy)", "bash -c 'make deploy'",
                     "/usr/bin/make deploy", "make smoke\nmake deploy"):
            self.assertTrue(match.runs("make deploy", line), line)
        for line in ("./deploy.sh", "scripts/deploy.sh staging", "bash scripts/deploy.sh", "sh ./deploy.sh"):
            self.assertTrue(match.runs("deploy.sh", line), line)
        self.assertTrue(match.runs("python3 -m pytest", "python3 -m pytest -q"), "extra options on the line are fine")

    def test_e153_word_forms_of_an_e_word_match(self):
        for text in ("we are releasing 2.3 today", "released it?", "cut a release", "two releases"):
            self.assertTrue(match.count_hits(["release"], text), text)
        for text in ("migrating the db", "write a migration"):
            self.assertTrue(match.count_hits(["migrate"], text), text)

    def test_e152_an_option_in_the_rule_must_be_on_the_line(self):
        self.assertFalse(match.runs("git commit --no-verify", "git commit -m 'fix typo'"))
        self.assertTrue(match.runs("git commit --no-verify", "git commit --no-verify -m x"))
        self.assertTrue(match.runs("git commit --no-verify", "git commit -m x --no-verify"))
        self.assertFalse(match.runs("git push --force", "git push origin main"))
        self.assertFalse(match.runs("git push --force", "git push --force-with-lease"))
        self.assertTrue(match.runs("git push --force", "git push --force origin main"))
        self.assertTrue(match.runs("git push --force=yes", "git push --force=yes"))
        self.assertTrue(match.runs("pytest", "python3 -m pytest -q"))
        self.assertFalse(match.runs("python3 -m pytest", "python3 app.py"))

    def test_mentions_do_not_run(self):
        for line in ("grep -r deploy .", "grep -rn 'make deploy' .", "git log --grep deploy",
                     "echo make deploy", "cat deploy.sh", "make smoke", "make deployment-docs",
                     "git commit -m 'make deploy works'", "ls > deploy", "vim Makefile # make deploy",
                     "make smoke > make"):
            self.assertFalse(match.runs("make deploy", line), line)
        self.assertFalse(match.runs("deploy.sh", "cat deploy.sh"))
        self.assertFalse(match.runs("deploy.sh", "grep -r deploy.sh ."))

    def test_no_commands_never_match(self):
        scope = {"kind": "task", "task": "deploying", "keywords": ["deploy"], "commands": []}
        self.assertEqual(match.rule_commands(scope), [], "no fallback to keywords")

    def test_odd_input_never_raises(self):
        for line in ("echo 'unclosed", "", "&&", ";;;", "$(", "make deploy\\"):
            match.runs("make deploy", line)


class ScopeHookBase(HookBase):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.cwd, "db", "migrations"))
        os.makedirs(os.path.join(self.cwd, "app"))
        self.store = Store(self.cwd)
        self.ids = {}
        for name, r in (("mig", MIGRATION_RULE), ("deploy", DEPLOY_RULE)):
            ok, msg = rules.add(self.store, dict(r), self.cwd)
            self.assertTrue(ok, msg)
            self.ids[name] = msg.split()[-1]
        self.trace = os.path.join(self.tmpdir, "nsit-{}".format(os.getuid()), "trace.jsonl")

    def tool(self, tool, path, **extra):
        return self.hook("PreToolUse", dict({"tool_name": tool, "tool_input": {
            "file_path": os.path.join(self.cwd, path), "content": "x"}}, **extra), NSIT_TRACE="1")

    def prompt(self, text, **extra):
        return self.hook("UserPromptSubmit", dict({"prompt": text}, **extra), NSIT_TRACE="1")

    def bash(self, command, **extra):
        return self.hook(
            "PreToolUse", dict({"tool_name": "Bash", "tool_input": {"command": command}}, **extra), NSIT_TRACE="1")

    def traced(self):
        try:
            with open(self.trace) as f:
                return [json.loads(line) for line in f]
        except OSError:
            return []


class PathRuleTest(ScopeHookBase):
    def decision(self, out):
        return out["hookSpecificOutput"]["permissionDecision"] if out else None

    def test_e71_write_without_read_is_preflighted_once(self):
        out = self.tool("Edit", "db/migrations/002_add_email.sql")
        self.assertEqual(self.decision(out), "deny")
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertTrue(reason.startswith("Not an error."))
        self.assertIn("Never edit an existing migration; add a new one. Why: deployed databases already ran them.",
                      reason)
        self.assertIn("db/migrations/", reason)
        self.assertIn("retry the same write", reason)
        self.assertIsNone(self.tool("Edit", "db/migrations/002_add_email.sql"), "the retry goes through")
        self.assertIsNone(self.tool("Write", "db/migrations/003_new.sql"), "once per session per rule")

    def test_e71_write_after_read_is_not_preflighted(self):
        self.assertIsNone(self.tool("Read", "db/migrations/002_add_email.sql"))
        self.assertIsNone(self.tool("Edit", "db/migrations/002_add_email.sql"))

    def test_e70_other_folders_get_nothing(self):
        self.assertIsNone(self.tool("Edit", "app/models.py"))
        self.assertIsNone(self.tool("Write", "db/seed.sql"))
        self.assertIsNone(self.tool("Edit", "/etc/hosts"))
        kinds = [(t["kind"], t["ids"]) for t in self.traced()]
        self.assertEqual(kinds, [("path_preflight", []), ("path_preflight", [])], "evaluated, nothing injected")

    def test_e72_e75_once_per_agent(self):
        self.assertEqual(self.decision(self.tool("Edit", "db/migrations/1.sql")), "deny")
        self.assertIsNone(self.tool("Edit", "db/migrations/1.sql"))
        out = self.tool("Edit", "db/migrations/1.sql", agent_id="sub-1", agent_type="general-purpose")
        self.assertEqual(self.decision(out), "deny", "a subagent gets the rule too")
        self.assertIsNone(self.tool("Edit", "db/migrations/1.sql", agent_id="sub-1"))
        self.assertEqual(self.decision(self.tool("Edit", "db/migrations/1.sql", session_id="s2")), "deny")

    def test_compact_resets_seen(self):
        self.tool("Edit", "db/migrations/1.sql")
        self.hook("SessionStart", {"source": "compact"})
        self.assertEqual(self.decision(self.tool("Edit", "db/migrations/1.sql")), "deny")

    def test_no_session_id_never_denies(self):
        out = self.hook("PreToolUse", {"session_id": None, "tool_name": "Edit",
                                       "tool_input": {"file_path": os.path.join(self.cwd, "db/migrations/1.sql")}})
        self.assertIsNone(out)

    def test_e76_folder_with_spaces_and_brackets(self):
        rules.add(self.store, {"text": "Keep originals", "quote": "keep the originals please",
                               "scope": {"kind": "paths", "paths": ["photos [2024]/"]}}, self.cwd)
        self.assertEqual(self.decision(self.tool("Write", "photos [2024]/a.jpg")), "deny")
        self.assertIsNone(self.tool("Write", "photos 2/a.jpg"))

    def test_trace_holds_ids_only(self):
        self.tool("Edit", "db/migrations/1.sql")
        self.prompt("deploy to staging please")
        with open(self.trace) as f:
            blob = f.read()
        self.assertIn(self.ids["mig"], blob)
        self.assertIn(self.ids["deploy"], blob)
        for word in ("migration", "smoke", "staging", "deployed databases", "1.sql"):
            self.assertNotIn(word, blob)
        self.assertEqual(oct(os.stat(self.trace).st_mode & 0o777), "0o600")

    def test_no_trace_without_the_flag(self):
        self.hook("PreToolUse", {"tool_name": "Edit", "tool_input": {
            "file_path": os.path.join(self.cwd, "db/migrations/1.sql")}})
        self.assertFalse(os.path.exists(self.trace))


class TaskRuleTest(ScopeHookBase):
    def ctx(self, out):
        return out["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_matching_prompt_gets_the_rule_under_a_heading(self):
        ctx = self.ctx(self.prompt("deploy to staging"))
        self.assertIn("task rules agreed earlier", ctx)
        self.assertIn(".claude/nsit/task-rules.md", ctx)
        self.assertIn("- Run make smoke before deploying. Why: the deploy script doesn't run tests.", ctx)
        self.assertIsNone(self.prompt("now deploy to production"), "once per session")

    def test_e73_no_match_no_output(self):
        self.assertIsNone(self.prompt("fix the typo in README"))
        self.assertIsNone(self.prompt("update the dependency list"))
        self.assertEqual([(t["kind"], t["ids"]) for t in self.traced()],
                         [("task_prompt", []), ("task_prompt", [])])

    def test_cue_and_task_rule_together(self):
        ctx = self.ctx(self.prompt("From now on we deploy on Fridays"))
        self.assertIn("remember skill", ctx)
        self.assertIn("Run make smoke", ctx)

    def test_bash_command_match_is_preflighted_once(self):
        out = self.bash("make deploy ENV=staging")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertTrue(out["hookSpecificOutput"]["permissionDecisionReason"].startswith("Not an error."))
        self.assertIsNone(self.bash("make deploy ENV=staging"))
        self.assertIsNone(self.bash("make smoke"), "make smoke is not a deploy command")

    def test_bash_after_prompt_injection_is_not_denied(self):
        self.prompt("deploy to staging")
        self.assertIsNone(self.bash("make deploy"))
        self.assertEqual([(t["kind"], t["ids"], t.get("seen")) for t in self.traced()][-1],
                         ("task_preflight", [], [self.ids["deploy"]]), "matched, but already shown")

    def test_prompt_after_bash_block_is_not_injected_again(self):
        self.assertEqual(self.bash("make deploy")["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIsNone(self.prompt("deploy to staging"), "the block already showed the rule")

    def test_keyword_only_command_passes_silently(self):
        for line in ("grep -r deploy .", "git log --grep deploy", "cat deploy.sh", "echo 'make deploy'"):
            self.assertIsNone(self.bash(line), line)
        self.assertTrue(all(t["ids"] == [] for t in self.traced() if t["kind"] == "task_preflight"))
        out = self.bash("make deploy")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", "nothing was used up")

    def test_rule_without_commands_never_blocks_bash(self):
        ok, msg = rules.add(self.store, {"text": "Tag the release in the changelog", "why": "support reads it",
                                         "quote": "When releasing, tag it in the changelog",
                                         "scope": {"kind": "task", "task": "releasing", "keywords": ["release"]}},
                            self.cwd)
        self.assertTrue(ok, msg)
        self.assertIsNone(self.bash("./release.sh && git push --tags"))
        self.assertIsNone(self.bash("release"))

    def test_at_most_five(self):
        for i in range(7):
            ok, msg = rules.add(self.store, {"text": "Deploy rule %d" % i, "quote": "deploy rule words here",
                                             "scope": {"kind": "task", "task": "deploying", "keywords": ["deploy"]}},
                                self.cwd)
            self.assertTrue(ok, msg)
        ctx = self.ctx(self.prompt("deploy it"))
        self.assertEqual(sum(1 for line in ctx.splitlines() if line.startswith("- ")), 5)
        self.assertIn("Deploy rule 6", ctx, "newest first")

    def test_e77_task_rule_never_in_claude_md(self):
        from nsit import render
        render.render(self.store, self.cwd)
        md = os.path.join(self.cwd, "CLAUDE.md")
        self.assertFalse(os.path.exists(md) and "smoke" in open(md).read())
        with open(os.path.join(self.store.dir, "task-rules.md")) as f:
            self.assertIn("When: deploying.", f.read())

    def test_writer_commands_are_not_task_matched(self):
        from test_hooks import writer_command
        out = self.bash(writer_command("find", {"words": "make deploy"}))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")


if __name__ == "__main__":
    unittest.main()
