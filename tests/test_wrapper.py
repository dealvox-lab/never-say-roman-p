"""hooks/run.sh: E07, E08, E09, and one clear message when Python is missing."""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

from _util import SOLUTION

WRAPPER = os.path.join(SOLUTION, "hooks", "run.sh")
STARTUP = b'{"session_id": "s", "hook_event_name": "SessionStart", "source": "startup"}'
RESUME = b'{"session_id": "s", "hook_event_name": "SessionStart", "source": "resume"}'
PRE = b'{"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}'


def script(path, body):
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class WrapperBase(unittest.TestCase):
    TOOLS = ["sh", "grep", "uname", "dirname", "cat", "printf", "touch"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.bin)
        for tool in self.TOOLS:
            real = shutil.which(tool)
            if real:
                os.symlink(real, os.path.join(self.bin, tool))
        self.marker = os.path.join(self.tmp.name, "python-ran")

    def tearDown(self):
        self.tmp.cleanup()

    def fake_python(self, version_ok=True):
        probe = "exit 0" if version_ok else "exit 1"
        script(os.path.join(self.bin, "python3"),
               'if [ "$1" = "-c" ]; then {}; fi\ntouch "{}"\nexit 0'.format(probe, self.marker))

    def run_wrapper(self, event, stdin, **env):
        e = {"PATH": self.bin, "CLAUDE_PLUGIN_ROOT": SOLUTION, "HOME": self.tmp.name}
        e.update(env)
        return subprocess.run([os.path.join(self.bin, "sh"), WRAPPER, event], input=stdin, env=e,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)

    def assertOneMessage(self, r, words):
        self.assertEqual(r.returncode, 0)
        lines = r.stdout.decode().strip().splitlines()
        self.assertEqual(len(lines), 1, r.stdout)
        msg = json.loads(lines[0])["systemMessage"]
        self.assertIn("never-say-it-twice is inactive", msg)
        self.assertIn(words, msg)

    def assertSilent(self, r):
        self.assertEqual((r.returncode, r.stdout), (0, b""))


class MissingPythonTest(WrapperBase):
    def test_no_python3_on_path(self):
        self.assertOneMessage(self.run_wrapper("SessionStart", STARTUP), "python3 was not found")
        self.assertSilent(self.run_wrapper("SessionStart", RESUME))
        for event in ["PreToolUse", "UserPromptSubmit", "PostToolUse", "PostToolUseFailure", "SubagentStart", "Stop"]:
            self.assertSilent(self.run_wrapper(event, PRE))

    def test_kill_switch_even_when_missing(self):
        self.assertSilent(self.run_wrapper("SessionStart", STARTUP, NSIT_DISABLE="1"))

    def test_e08_python_older_than_3_8(self):
        self.fake_python(version_ok=False)
        self.assertOneMessage(self.run_wrapper("SessionStart", STARTUP), "older than 3.8")
        self.assertFalse(os.path.exists(self.marker))


class MacStubTest(WrapperBase):
    def setUp(self):
        super(MacStubTest, self).setUp()
        os.unlink(os.path.join(self.bin, "uname"))
        script(os.path.join(self.bin, "uname"), "echo Darwin")
        self.fake_python()
        self.stub = os.path.join(self.bin, "python3")

    def test_e07_stub_without_developer_tools_is_missing(self):
        script(os.path.join(self.bin, "xcode-select"), "exit 2")
        self.assertOneMessage(self.run_wrapper("SessionStart", STARTUP, NSIT_PY_STUB=self.stub), "macOS stub")
        self.assertSilent(self.run_wrapper("PreToolUse", PRE, NSIT_PY_STUB=self.stub))
        self.assertFalse(os.path.exists(self.marker), "the stub must never run")

    def test_stub_with_developer_tools_runs(self):
        script(os.path.join(self.bin, "xcode-select"), "echo /Library/Developer/CommandLineTools")
        self.assertSilent(self.run_wrapper("PreToolUse", PRE, NSIT_PY_STUB=self.stub))
        self.assertTrue(os.path.exists(self.marker))


class PassThroughTest(unittest.TestCase):
    def test_e09_large_input_reaches_nsit_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as d:
            root = os.path.join(d, "plugin copy")
            os.makedirs(os.path.join(root, "hooks"))
            os.makedirs(os.path.join(root, "scripts"))
            shutil.copy(WRAPPER, os.path.join(root, "hooks", "run.sh"))
            out = os.path.join(d, "received.bin")
            with open(os.path.join(root, "scripts", "nsit.py"), "w") as f:
                f.write("import os, sys\nopen(os.environ['OUT'], 'wb').write(sys.stdin.buffer.read())\n")
            payload = os.urandom(2 * 1024 * 1024)
            env = dict(os.environ, CLAUDE_PLUGIN_ROOT=root, OUT=out)
            env.pop("NSIT_DISABLE", None)
            for event in ["PreToolUse", "SessionStart"]:
                r = subprocess.run(["sh", os.path.join(root, "hooks", "run.sh"), event], input=payload, env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                with open(out, "rb") as f:
                    self.assertEqual(f.read(), payload, event)


if __name__ == "__main__":
    unittest.main()
