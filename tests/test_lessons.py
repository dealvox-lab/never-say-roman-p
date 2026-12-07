"""Job 4, learn from what went wrong: E90, E91, E93-E97, and the lesson write path."""
import json
import os
import subprocess
import sys
import unittest

from test_hooks import NSIT, HookBase, writer_command

from _util import SOLUTION
from nsit import lessons
from nsit.store import Store

NO_TARGET = "Exit code 2\nmake: *** No rule to make target 'test'.  Stop."


class LessonBase(HookBase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.cwd)

    def fail(self, command, error=NO_TARGET, sid="s1", **extra):
        return self.hook("PostToolUseFailure", dict({"session_id": sid, "tool_name": "Bash",
                                                     "tool_input": {"command": command}, "error": error}, **extra),
                         NSIT_TRACE="1")

    def ok(self, command, sid="s1"):
        return self.hook("PostToolUse", {"session_id": sid, "tool_name": "Bash", "tool_input": {"command": command},
                                         "tool_response": {"stdout": "fine", "stderr": ""}})

    def stop(self, sid="s1", active=False):
        return self.hook("Stop", {"session_id": sid, "stop_hook_active": active})

    def start(self, sid):
        return self.hook("SessionStart", {"session_id": sid, "source": "startup"})

    def pending(self):
        return self.store.read_json("pending.json").get("lessons", [])

    def writer(self, body):
        """Run the writer the way Claude does: the exact command, through bash, in the project."""
        cmd = writer_command("lesson", body)
        e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION, TMPDIR=self.tmpdir)
        r = subprocess.run(["bash", "-c", cmd], cwd=self.cwd, env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, timeout=30)
        return r.stdout.strip()


class FailureTest(LessonBase):
    def test_e90_clear_signatures_become_lessons(self):
        cases = [("make test", NO_TARGET, "no_such_script"),
                 ("pytest", "Exit code 127\nbash: pytest: command not found", "command_not_found"),
                 ("python3 app.py", "Exit code 1\nModuleNotFoundError: No module named 'flask'", "module_missing"),
                 ("npm run lint", "Exit code 1\nnpm ERR! Missing script: \"lint\"", "no_such_script"),
                 ("cat nope.txt", "Exit code 1\ncat: nope.txt: No such file or directory", "no_such_file")]
        for cmd, err, _ in cases:
            self.fail(cmd, err)
        got = {(l["command"], l["error_type"]) for l in self.pending()}
        self.assertEqual(got, {(c, t) for c, _, t in cases})
        self.assertTrue(all(set(l) >= {"id", "command", "exit_code", "error_type"} for l in self.pending()))
        self.assertNotIn("flask", json.dumps(self.pending()), "the error output is never kept")

    def test_e91_no_signature_is_ignored(self):
        self.fail("grep -r foo .", "Exit code 1\n")
        self.fail("pytest", "Exit code 1\nFAILED tests/test_a.py::test_x - assert 1 == 2")
        self.fail("make test", NO_TARGET, is_interrupt=True)
        self.assertEqual(self.pending(), [])
        self.assertFalse(os.path.exists(self.store.dir), "nothing created")

    def test_secret_in_command_is_scrubbed(self):
        token = "ghp_" + "a" * 36
        self.fail("GITHUB_TOKEN={} gh-release".format(token), "Exit code 127\nbash: gh-release: command not found")
        self.assertNotIn(token, json.dumps(self.pending()))

    def test_e95_same_failure_across_sessions_no_duplicate(self):
        self.fail("make test", sid="a")
        self.fail("make test", sid="b")
        self.assertEqual(len(self.pending()), 1)
        self.assertEqual(sorted(self.pending()[0]["sessions"]), ["a", "b"])

    def test_e87_writer_failure_is_not_a_lesson(self):
        self.fail(writer_command("find", {"words": "x"}), "Exit code 127\nbash: python3: command not found")
        self.assertEqual(self.pending(), [])


class CompoundTest(LessonBase):
    """E98: a failure inside a compound line, named by the message itself; output is never kept."""

    def ok_out(self, command, stdout="", stderr="", sid="s1"):
        return self.hook("PostToolUse", {"session_id": sid, "tool_name": "Bash", "tool_input": {"command": command},
                                         "tool_response": {"stdout": stdout, "stderr": stderr}})

    def test_echo_status_after_a_failed_make(self):
        self.ok_out('make test; echo "exit=$?"', stdout="exit=2",
                    stderr="make: *** No rule to make target 'test'.  Stop.")
        ls = self.pending()
        self.assertEqual([(l["command"], l["exit_code"], l["error_type"]) for l in ls],
                         [("make test", "unknown", "no_such_script")])
        self.assertNotIn("Stop.", json.dumps(ls), "output is never stored")

    def test_or_true(self):
        self.ok_out("make test || true", stderr="make: *** No rule to make target `test'.  Stop.")
        self.assertEqual([l["command"] for l in self.pending()], ["make test"])

    def test_failure_names_the_simple_command(self):
        self.fail("cd app && npm run lint", 'Exit code 1\nnpm ERR! Missing script: "lint"')
        self.assertEqual([(l["command"], l["exit_code"]) for l in self.pending()], [("npm run lint", 1)])

    def test_command_not_found_in_compound(self):
        self.fail("cd app && pytest -q", "Exit code 127\nbash: line 1: pytest: command not found")
        self.assertEqual([l["command"] for l in self.pending()], ["pytest -q"])

    def test_text_that_mentions_a_signature_records_nothing(self):
        self.ok_out('grep -rn "command not found" docs', stdout="docs/a.md:3: bash: pytest: command not found\n"
                    "docs/b.md:9: make: *** No rule to make target 'test'.  Stop.")
        self.ok_out("cat notes.txt", stdout="bash: pytest: command not found")
        self.assertEqual(self.pending(), [])
        self.assertFalse(os.path.exists(self.store.dir))

    def test_unnamed_compound_failure_records_nothing(self):
        self.fail("make build && ./deploy.sh", "Exit code 127\n")
        self.fail("cd app && python3 app.py", "Exit code 1\nModuleNotFoundError: No module named 'flask'")
        self.assertEqual(self.pending(), [])

    def test_long_failure_keeps_its_exit_code(self):
        self.fail("make test", "Exit code 2\n" + "x" * (70 * 1024) + "\nmake: *** No rule to make target 'test'.  Stop.")
        self.assertEqual([l["exit_code"] for l in self.pending()], [2])

    def test_only_the_last_64_kb_is_read(self):
        early = "make: *** No rule to make target 'test'.  Stop.\n"
        self.ok_out("make test; echo done", stdout=early + "x" * (70 * 1024))
        self.assertEqual(self.pending(), [])

    def test_a_call_that_names_a_failure_is_not_a_candidate(self):
        self.fail("make test")
        self.ok_out('make test; echo "exit=$?"', stderr="make: *** No rule to make target 'test'.  Stop.")
        self.ok_out("python3 -m pytest -q", stdout="1 passed")
        self.assertEqual(self.pending()[0]["candidates"], ["python3 -m pytest -q"])


class CandidateTest(LessonBase):
    def test_e97_next_successes_are_candidates(self):
        self.ok("ls")  # before any failure: not a candidate
        self.fail("make test")
        for cmd in ("cat Makefile", "make check", "git status", "echo extra"):
            self.ok(cmd)
        self.ok("make check", sid="other")
        self.assertEqual(self.pending()[0]["candidates"], ["cat Makefile", "make check", "git status"])

    def test_writer_is_never_a_candidate(self):
        self.fail("make test")
        self.ok(writer_command("find", {"words": "x"}))
        self.assertEqual(self.pending()[0]["candidates"], [])


class StopTest(LessonBase):
    def test_e94_blocks_once_with_failure_and_candidates(self):
        self.fail("make test")
        self.ok("make check")
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        lid = self.pending()[0]["id"]
        for part in (lid, "make test", "no such script", "make check", "nsit.py\" lesson", "dismiss"):
            self.assertIn(part, out["reason"])
        self.assertIsNone(self.stop())
        self.assertIsNone(self.stop(sid="s1", active=True))

    def test_other_sessions_lessons_dont_block(self):
        self.fail("make test", sid="a")
        self.assertIsNone(self.stop(sid="b"))

    def test_stop_hook_active_never_blocks(self):
        self.fail("make test")
        self.assertIsNone(self.stop(active=True))


class ExpiryTest(LessonBase):
    def test_e93_lesson_lives_its_session_and_the_next(self):
        self.fail("make test", sid="a")
        self.start("b")
        self.assertEqual(len(self.pending()), 1)
        self.start("b")  # the same session starting again doesn't age it twice
        self.assertEqual(len(self.pending()), 1)
        self.start("c")
        self.assertEqual(self.pending(), [])


class WriterTest(LessonBase):
    def lesson(self):
        self.fail("make test")
        self.ok("make check")
        return self.pending()[0]["id"]

    def test_resolve_stores_rule_with_source_why_enforce_anchor(self):
        lid = self.lesson()
        out = self.writer({"action": "resolve", "id": lid, "text": "Use make check, not make test",
                           "instead": "make check"})
        self.assertTrue(out.startswith("added r-"), out)
        rule = self.store.read()["rules"][0]
        self.assertEqual(rule["source"]["who"], "learned from a failed run")
        self.assertEqual(rule["source"]["lesson"], lid)
        self.assertNotIn("quote", rule["source"])
        self.assertIn("make test", rule["why"])
        self.assertIn("no such script", rule["why"])
        self.assertEqual(rule["enforce"]["tool"], "Bash")
        self.assertEqual(rule["enforce"]["instead"], "make check")
        self.assertEqual(rule["enforce"]["example"], "make test")
        self.assertEqual(rule["anchors"], [{"kind": "make_target", "name": "test", "file": "Makefile"}])
        self.assertEqual(self.pending(), [])
        with open(os.path.join(self.cwd, "CLAUDE.md")) as f:
            self.assertIn("(learned from a failed run, ", f.read())

    def test_resolved_rule_is_enforced(self):
        lid = self.lesson()
        self.writer({"action": "resolve", "id": lid, "text": "Use make check, not make test", "instead": "make check"})
        out = self.hook("PreToolUse", {"tool_name": "Bash", "tool_input": {"command": "make test"}})
        self.assertIn("make check", out["hookSpecificOutput"]["additionalContext"])

    def test_resolve_refuses_text_without_the_failed_command(self):
        lid = self.lesson()
        out = self.writer({"action": "resolve", "id": lid, "text": "Always run make deploy", "instead": "make deploy"})
        self.assertTrue(out.startswith("rejected:"), out)
        self.assertEqual(len(self.pending()), 1)

    def test_dismiss_and_list(self):
        lid = self.lesson()
        self.assertIn(lid, self.writer({"action": "list"}))
        self.assertTrue(self.writer({"action": "dismiss", "id": lid}).startswith("dismissed"))
        self.assertEqual(self.pending(), [])
        self.assertEqual(self.store.read().get("rules"), [])

    def test_anchor_kinds(self):
        A = lessons.anchor_for
        self.assertEqual(A("npm run lint", "no_such_script"), {"kind": "npm_script", "name": "lint", "file": "package.json"})
        self.assertEqual(A("pytest -x", "command_not_found"), {"kind": "command", "name": "pytest"})
        self.assertEqual(A("cat docs/a.md", "no_such_file"), {"kind": "file", "name": "docs/a.md"})
        self.assertIsNone(A("python3 app.py", "module_missing"))


class AllowLessonTest(LessonBase):
    def decide(self, body):
        out = self.hook("PreToolUse", {"tool_name": "Bash", "tool_input": {"command": writer_command("lesson", body)}},
                        NSIT_TRACE="1")
        return out["hookSpecificOutput"]

    def test_e96_real_id_allowed_without_quote(self):
        self.fail("make test")
        lid = self.pending()[0]["id"]
        self.assertEqual(self.decide({"action": "resolve", "id": lid, "text": "Use make check, not make test",
                                      "instead": "make check"})["permissionDecision"], "allow")
        self.assertEqual(self.decide({"action": "dismiss", "id": lid})["permissionDecision"], "allow")
        self.assertEqual(self.decide({"action": "list"})["permissionDecision"], "allow")

    def test_unknown_id_is_denied(self):
        out = self.decide({"action": "resolve", "id": "l-0000000000", "text": "Use x, not y", "instead": "x"})
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("no pending lesson", out["permissionDecisionReason"])
        self.fail("make test")
        out = self.decide({"action": "resolve", "text": "Use x, not y"})
        self.assertEqual(out["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
