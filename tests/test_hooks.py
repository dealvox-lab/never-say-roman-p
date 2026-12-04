"""Hook entry point and status: E04, E10, E33, and the allow hook end to end."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from _util import SOLUTION

NSIT = os.path.join(SOLUTION, "scripts", "nsit.py")
EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure",
          "SubagentStart", "Stop"]


def run_hook(event, stdin, cwd, **env):
    e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION)
    e.pop("NSIT_DISABLE", None)
    e.update(env)
    data = stdin if isinstance(stdin, bytes) else stdin.encode()
    return subprocess.run([sys.executable, NSIT, "hook", event], input=data, cwd=cwd, env=e,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)


def writer_command(obj):
    sys.path.insert(0, SOLUTION)
    old = os.environ.get("CLAUDE_PLUGIN_ROOT")
    os.environ["CLAUDE_PLUGIN_ROOT"] = SOLUTION
    try:
        from nsit import allow
        return allow.build_command("add", obj)
    finally:
        if old is None:
            os.environ.pop("CLAUDE_PLUGIN_ROOT", None)
        else:
            os.environ["CLAUDE_PLUGIN_ROOT"] = old


def pre_tool(command):
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}})


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_e33_bad_input_is_a_silent_exit_0(self):
        for event in EVENTS + ["NoSuchEvent", ""]:
            for stdin in ["", "not json", "[]", "null", '{"tool_name": 5}', '{"tool_input": "x"}', b"\xff\xfe"]:
                r = run_hook(event, stdin, self.cwd)
                self.assertEqual(r.returncode, 0, (event, stdin))
                self.assertEqual(r.stdout, b"", (event, stdin))

    def test_hook_without_event_never_exits_2(self):
        e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION)
        r = subprocess.run([sys.executable, NSIT, "hook"], input=b"{}", env=e, cwd=self.cwd,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(r.returncode, 0)

    def test_wired_events_are_silent_no_ops(self):  # and E10: nothing is created
        payload = json.dumps({"source": "startup", "prompt": "always run tests", "tool_name": "Bash",
                              "tool_input": {"command": "ls"}, "tool_response": {}, "agent_id": "a1"})
        for event in EVENTS:
            r = run_hook(event, payload, self.cwd)
            self.assertEqual((r.returncode, r.stdout), (0, b""), event)
        self.assertEqual(os.listdir(self.cwd), [])

    def test_pre_tool_use_allows_only_the_exact_shape(self):
        good = writer_command({"text": "Run tests with `uv run pytest`"})
        r = run_hook("PreToolUse", pre_tool(good), self.cwd)
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "allow")
        for bad in [good + "; rm -rf ~", "cat notes.txt", "", good.replace("python3", "python3.12", 1)]:
            r = run_hook("PreToolUse", pre_tool(bad), self.cwd)
            self.assertEqual((r.returncode, r.stdout), (0, b""), bad)
        other_tool = json.dumps({"tool_name": "Write", "tool_input": {"command": good}})
        self.assertEqual(run_hook("PreToolUse", other_tool, self.cwd).stdout, b"")

    def test_e04_kill_switch(self):
        good = writer_command({"text": "x"})
        r = run_hook("PreToolUse", pre_tool(good), self.cwd, NSIT_DISABLE="1")
        self.assertEqual((r.returncode, r.stdout), (0, b""))


class StatusTest(unittest.TestCase):
    def test_status_is_healthy_and_creates_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION)
            r = subprocess.run([sys.executable, NSIT, "status"], cwd=d, env=e, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = r.stdout.decode().strip().splitlines()
            self.assertEqual(lines[-1], "nsit: healthy")
            self.assertIn("nothing kept yet", r.stdout.decode())
            self.assertEqual(os.listdir(d), [".git"])
            r = subprocess.run([sys.executable, NSIT, "status", "--json"], cwd=d, env=e, stdout=subprocess.PIPE,
                               timeout=30)
            self.assertTrue(json.loads(r.stdout)["healthy"])

    def test_status_reports_a_corrupt_store(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude", "nsit"))
            with open(os.path.join(d, ".claude", "nsit", "rules.json"), "w") as f:
                f.write("{oops")
            e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION)
            r = subprocess.run([sys.executable, NSIT, "status"], cwd=d, env=e, stdout=subprocess.PIPE, timeout=30)
            self.assertEqual(r.returncode, 1)
            self.assertIn("nsit: unhealthy", r.stdout.decode())


if __name__ == "__main__":
    unittest.main()
