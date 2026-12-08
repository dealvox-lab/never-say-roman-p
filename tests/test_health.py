"""Graceful failure and status: E157 (unknown hook events), E158 (no git), E154 (.claude/ unwritable),
E155 (internal errors), and the status command's brief line and skill (E156's other half)."""
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

from test_hooks import NSIT, HookBase, writer_command

from _util import SOLUTION
from nsit import health, hooks

NO_TARGET = "Exit code 2\nmake: *** No rule to make target 'test'.  Stop."
UTC_PROMPT = "Let's keep all dates in UTC; the reports team compares across time zones."


class HealthBase(HookBase):
    def start(self, sid, **env):
        out = self.hook("SessionStart", {"session_id": sid, "source": "startup"}, **env)
        return out or {}

    def context(self, out):
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def status(self, **env):
        e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION, TMPDIR=self.tmpdir)
        e.pop("NSIT_DISABLE", None)
        e.update(env)
        r = subprocess.run([sys.executable, NSIT, "status"], cwd=self.cwd, env=e, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=30)
        self.assertNotIn(b"Traceback", r.stderr)
        return r.returncode, r.stdout.decode()

    def health_file(self):
        with open(os.path.join(self.tmpdir, "nsit-{}".format(os.getuid()), health.FILE)) as f:
            return f.read()


class UnknownEventTest(HealthBase):
    def test_e157_every_registered_event_has_a_handler(self):
        with open(os.path.join(SOLUTION, "hooks", "hooks.json")) as f:
            events = set(json.load(f)["hooks"])
        self.assertTrue(events <= set(hooks.HANDLERS), events - set(hooks.HANDLERS))

    def test_e157_an_unknown_event_exits_0_silently(self):
        self.assertIsNone(self.hook("SomeFutureEvent", {"hook_event_name": "SomeFutureEvent"}))
        self.assertIsNone(self.hook("", {}))


class NoGitTest(HealthBase):
    NO_GIT = {"PATH": "/nonexistent-nsit-test"}

    def test_e158_git_missing_brief_says_it_once_per_project(self):
        first = self.context(self.start("s1", **self.NO_GIT))
        self.assertIn(health.GIT_LINE, first)
        again = self.context(self.start("s2", **self.NO_GIT))
        self.assertNotIn("git: not available", again)
        self.assertIn("never-say-it-twice (project memory)", again)

    def test_e158_not_a_repo_counts_as_not_available(self):
        self.assertIn(health.GIT_LINE, self.context(self.start("s1")))  # a temp folder outside any repo
        self.assertNotIn("git: not available", self.context(self.start("s2")))

    def test_e158_a_repo_says_nothing_and_clears_the_mark(self):
        self.start("s1")
        subprocess.run(["git", "init", "-q", self.cwd], check=True)
        self.assertNotIn("git: not available", self.context(self.start("s2")))
        code, out = self.status()
        self.assertIn("git:          ok", out)

    def test_e158_status_shows_the_git_line_and_stays_healthy(self):
        code, out = self.status(**self.NO_GIT)
        self.assertIn("git:          not available, git-based conditions stay active", out)
        self.assertEqual(code, 0, out)
        self.assertIn("nsit: healthy", out)


@unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can write anywhere")
class UnwritableTest(HealthBase):
    def setUp(self):
        super().setUp()
        os.chmod(self.cwd, stat.S_IRUSR | stat.S_IXUSR)

    def tearDown(self):
        os.chmod(self.cwd, stat.S_IRWXU)
        super().tearDown()

    def fail(self, sid="s1"):
        return self.hook("PostToolUseFailure", {"session_id": sid, "tool_name": "Bash",
                                                "tool_input": {"command": "make test"}, "error": NO_TARGET})

    def test_e154_first_failed_write_tells_the_person_once(self):
        out = self.fail()
        self.assertEqual(out, {"systemMessage": health.UNWRITABLE_MESSAGE})
        self.assertIsNone(self.fail())
        self.assertIsNone(self.fail(sid="s2"))
        self.assertNotIn("errors", self.health_file())  # an environment problem, not an internal error
        self.assertEqual(os.listdir(self.cwd), [])

    def test_e154_the_writer_rejects_clearly(self):
        self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT})
        cmd = writer_command("add", {"text": "Keep all dates in UTC", "quote": UTC_PROMPT,
                                     "scope": {"kind": "project"}})
        body = cmd.split("\n", 1)[1].rsplit("\nEOF", 1)[0]
        e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION, TMPDIR=self.tmpdir)
        r = subprocess.run([sys.executable, NSIT, "add"], input=body.encode(), cwd=self.cwd, env=e,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn(b"Traceback", r.stderr)
        self.assertIn("rejected: " + health.UNWRITABLE_MESSAGE, r.stdout.decode())
        self.assertIsNone(self.fail())  # the writer already told; hooks stay quiet

    def test_e154_status_shows_it(self):
        code, out = self.status()
        self.assertEqual(code, 1)
        self.assertIn("problem:      " + health.UNWRITABLE_PROBLEM, out)


class InternalErrorTest(HealthBase):
    def setUp(self):
        super().setUp()
        self._tempdir = tempfile.tempdir
        tempfile.tempdir = self.tmpdir
        self._stop = hooks.HANDLERS["Stop"]

    def tearDown(self):
        hooks.HANDLERS["Stop"] = self._stop
        tempfile.tempdir = self._tempdir
        super().tearDown()

    def crash(self, exc):
        def boom(data):
            raise exc
        hooks.HANDLERS["Stop"] = boom
        out, err, old = io.StringIO(), io.StringIO(), sys.stderr
        sys.stderr = err
        try:
            code = hooks.run("Stop", stdin=io.StringIO(json.dumps({"session_id": "s1", "cwd": self.cwd})), stdout=out)
        finally:
            sys.stderr = old
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "never-say-it-twice: Stop hook skipped: {}\n".format(type(exc).__name__))
        self.assertEqual(out.getvalue(), "")

    def test_e155_errors_are_counted_by_type_only(self):
        self.crash(KeyError("secret-x"))
        self.crash(KeyError("secret-y"))
        self.crash(TypeError("secret-z"))
        text = self.health_file()
        self.assertIn("KeyError", text)
        for s in ("secret-x", "secret-y", "secret-z", self.cwd):
            self.assertNotIn(s, text)
        code, out = self.status()
        self.assertIn("errors:       3 internal errors", out)
        self.assertIn("KeyError x2", out)

    def test_e155_next_session_start_says_it_once(self):
        self.crash(KeyError("secret-x"))
        msg = self.start("s2").get("systemMessage", "")
        self.assertIn("never-say-it-twice hit 1 internal error last session; run /never-say-it-twice-rp:status",
                      msg)
        self.assertNotIn("internal error", self.start("s3").get("systemMessage", ""))
        self.crash(ValueError())  # a new error after the report starts a new count
        self.crash(ValueError())
        self.assertIn("hit 2 internal errors last session", self.start("s4").get("systemMessage", ""))


class StatusCommandTest(HealthBase):
    def test_e156_brief_gives_the_status_command(self):
        ctx = self.context(self.start("s1"))
        line = 'python3 "{}" status'.format(os.path.join(os.path.realpath(SOLUTION), "scripts", "nsit.py"))
        self.assertIn("Status (read-only, for /never-say-it-twice-rp:status). Run it alone; don't chain other commands. " + line, ctx)
        out = self.pre(line)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_e156_status_skill_exists(self):
        with open(os.path.join(SOLUTION, "skills", "status", "SKILL.md")) as f:
            text = f.read()
        self.assertTrue(text.startswith("---\nname: status\n"))
        self.assertIn('nsit.py" status', text)


if __name__ == "__main__":
    unittest.main()
