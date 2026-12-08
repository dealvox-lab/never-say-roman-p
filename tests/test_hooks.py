"""Hook entry point and status: E04, E10, E33, job 1 hooks, and the E49 quote guard."""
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
UTC_PROMPT = "Let's keep all dates in UTC; the reports team compares across time zones."


def writer_command(sub, obj):
    sys.path.insert(0, SOLUTION)
    old = os.environ.get("CLAUDE_PLUGIN_ROOT")
    os.environ["CLAUDE_PLUGIN_ROOT"] = SOLUTION
    try:
        from nsit import allow
        return allow.build_command(sub, obj)
    finally:
        if old is None:
            os.environ.pop("CLAUDE_PLUGIN_ROOT", None)
        else:
            os.environ["CLAUDE_PLUGIN_ROOT"] = old


class HookBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.path.join(self.tmp.name, "project")
        self.tmpdir = os.path.join(self.tmp.name, "tmp")
        os.makedirs(self.cwd)
        os.makedirs(self.tmpdir)
        self.mark_briefed("s1")

    def mark_briefed(self, sid):
        """As if SessionStart ran: most tests send a prompt without one."""
        d = os.path.join(self.tmpdir, "nsit-{}".format(os.getuid()))
        os.makedirs(d, mode=0o700, exist_ok=True)
        with open(os.path.join(d, sid + ".json"), "w") as f:
            json.dump({"briefed": True}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, event, payload, **env):
        e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION, TMPDIR=self.tmpdir)
        e.pop("NSIT_DISABLE", None)
        e.update(env)
        if isinstance(payload, dict):
            payload = dict({"session_id": "s1", "cwd": self.cwd}, **payload)
            payload = json.dumps(payload)
        data = payload if isinstance(payload, bytes) else payload.encode()
        r = subprocess.run([sys.executable, NSIT, "hook", event], input=data, cwd=self.cwd, env=e,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def pre(self, command, **extra):
        return self.hook("PreToolUse", dict({"tool_name": "Bash", "tool_input": {"command": command}}, **extra))


class RobustnessTest(HookBase):
    def test_e33_bad_input_is_exit_0_and_valid_output(self):
        for event in EVENTS + ["NoSuchEvent", ""]:
            for stdin in ["", "not json", "[]", "null", '{"tool_name": 5}', '{"tool_input": "x"}', b"\xff\xfe"]:
                out = self.hook(event, stdin)
                if event != "SessionStart":
                    self.assertIsNone(out, (event, stdin))

    def test_hook_without_event_never_exits_2(self):
        r = subprocess.run([sys.executable, NSIT, "hook"], input=b"{}", cwd=self.cwd,
                           env=dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION, TMPDIR=self.tmpdir),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(r.returncode, 0)

    def test_e10_hooks_create_nothing_in_the_project(self):
        payload = {"source": "startup", "prompt": "always run tests", "tool_name": "Bash",
                   "tool_input": {"command": "ls"}, "tool_response": {}, "agent_id": "a1"}
        for event in EVENTS:
            self.hook(event, payload)
        self.assertEqual(os.listdir(self.cwd), [])

    def test_still_no_ops(self):
        for event in ["PostToolUse", "PostToolUseFailure", "SubagentStart"]:
            self.assertIsNone(self.hook(event, {"tool_name": "Bash", "tool_input": {"command": "x"}}))

    def test_e04_kill_switch(self):
        self.assertIsNone(self.hook("SessionStart", {"source": "startup"}, NSIT_DISABLE="1"))
        self.assertIsNone(self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT}, NSIT_DISABLE="1"))


class SessionStartTest(HookBase):
    def test_context_has_brief_and_exact_templates(self):
        ctx = self.hook("SessionStart", {"source": "startup"})["hookSpecificOutput"]["additionalContext"]
        self.assertIn("nothing kept yet", ctx)
        self.assertIn("remember skill", ctx)
        sys.path.insert(0, SOLUTION)
        os.environ["CLAUDE_PLUGIN_ROOT"] = SOLUTION
        try:
            from nsit import allow
            for sub in ("add", "retire", "find"):
                self.assertIn(allow.command_template(sub), ctx)
        finally:
            os.environ.pop("CLAUDE_PLUGIN_ROOT", None)

    def test_brief_counts_rules(self):
        self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT})
        cmd = writer_command("add", {"text": "Keep all dates in UTC", "quote": "Let's keep all dates in UTC"})
        subprocess.run(["sh", "-c", cmd], cwd=self.cwd, env=dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION),
                       check=True, stdout=subprocess.PIPE)
        ctx = self.hook("SessionStart", {"source": "startup"})["hookSpecificOutput"]["additionalContext"]
        self.assertIn("kept: 1 project-wide", ctx)


class ChainedWriterTest(HookBase):
    """E170: writer and another command in one Bash call: deny with what to do instead."""
    def decision(self, command):
        out = self.pre(command)
        return out["hookSpecificOutput"] if out else None

    def test_chained_writer_is_denied_with_guidance(self):
        self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT})
        cmd = writer_command("add", {"text": "Keep all dates in UTC", "quote": "Let's keep all dates in UTC"})
        for chained in [cmd + "\nmake test", cmd.replace("<<'EOF'", "<<'EOF' && make test", 1)]:
            d = self.decision(chained)
            self.assertEqual(d["permissionDecision"], "deny", chained)
            self.assertIn("run the writer command on its own, exactly as given, in one Bash call; then run the "
                          "other command separately", d["permissionDecisionReason"])
        self.assertEqual(self.decision(cmd)["permissionDecision"], "allow")
        self.assertEqual(self.decision(writer_command("find", {"query": "UTC"}))["permissionDecision"], "allow")

    def test_unrelated_commands_get_no_decision(self):
        for cmd in ["make test", "ls && make test", "cat <<'EOF'\n{}\nEOF\nmake test"]:
            self.assertIsNone(self.decision(cmd), cmd)

    def test_notices_say_run_it_alone(self):
        ctx = self.hook("SessionStart", {"session_id": "s9", "source": "startup"})
        ctx = ctx["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(ctx.count("Run it alone; don't chain other commands"), 2)
        sys.path.insert(0, SOLUTION)
        from nsit import lessons, lifecycle, stale_lines
        for text in (lifecycle.UPDATE_HELP, lessons.STOP_TAIL, stale_lines.APPLY_HELP):
            self.assertIn("Run it alone; don't chain other commands", text)
        for skill in ("remember", "status"):
            with open(os.path.join(SOLUTION, "skills", skill, "SKILL.md")) as f:
                self.assertIn("Run it alone; don't chain other commands", f.read())


class OwnNameTest(HookBase):
    """E168: our own command or name is not a cue, so no reminder and no Stop sweep."""
    def test_own_name_is_no_cue(self):
        for p in ["/never-say-it-twice-rp:status", "/plugin install never-say-it-twice-rp@hackathon",
                  "the never-say-it-twice plugin is great"]:
            self.assertIsNone(self.hook("UserPromptSubmit", {"prompt": p}), p)
        self.assertIsNone(self.hook("Stop", {}))

    def test_real_cue_still_counts(self):
        out = self.hook("UserPromptSubmit", {"prompt": "never edit migrations"})
        self.assertIn("remember skill", out["hookSpecificOutput"]["additionalContext"])


class LateBriefTest(HookBase):
    """E169: a mid-session install never gets SessionStart; the first prompt gets the brief once."""
    def ctx(self, sid, prompt="fix the typo in the README"):
        out = self.hook("UserPromptSubmit", {"session_id": sid, "prompt": prompt})
        return out["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_first_prompt_gets_brief_once(self):
        first = self.ctx("fresh")
        self.assertIn("nothing kept yet", first)
        self.assertIn("Status (read-only", first)
        self.assertEqual(self.ctx("fresh"), "")

    def test_brief_with_a_cue_keeps_both(self):
        first = self.ctx("fresh", "never edit migrations")
        self.assertIn("Writer commands", first)
        self.assertIn("remember skill", first.split("\n\n")[-1])

    def test_session_start_means_no_second_brief(self):
        self.hook("SessionStart", {"session_id": "started", "source": "startup"})
        self.assertEqual(self.ctx("started"), "")


class PromptAndStopTest(HookBase):
    def test_cue_adds_one_line_and_no_cue_adds_nothing(self):
        out = self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT})
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(len(ctx.splitlines()), 1)
        self.assertIn("remember skill", ctx)
        self.assertIsNone(self.hook("UserPromptSubmit", {"prompt": "Don't touch that file, just fix the bug."}))

    def test_stop_blocks_once_after_a_cue(self):
        self.assertIsNone(self.hook("Stop", {"stop_hook_active": False}), "no cue, no sweep")
        self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT})
        self.assertIsNone(self.hook("Stop", {"stop_hook_active": True}), "respects stop_hook_active")
        out = self.hook("Stop", {"stop_hook_active": False})
        self.assertEqual(out["decision"], "block")
        self.assertIn("remember skill", out["reason"])
        self.assertIsNone(self.hook("Stop", {"stop_hook_active": False}), "only once per cue")

    def test_stop_does_not_block_after_a_store(self):
        self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT})
        cmd = writer_command("add", {"text": "Keep all dates in UTC", "quote": "Let's keep all dates in UTC"})
        subprocess.run(["sh", "-c", cmd], cwd=self.cwd, env=dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION),
                       check=True, stdout=subprocess.PIPE)
        self.assertIsNone(self.hook("Stop", {"stop_hook_active": False}))

    def test_session_file_holds_no_prompt_text(self):
        self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT + " The staging password is hunter2x."})
        blob = ""
        for dirpath, _, files in os.walk(self.tmpdir):
            for f in files:
                with open(os.path.join(dirpath, f)) as fh:
                    blob += fh.read()
        self.assertTrue(blob)
        for word in ("UTC", "reports", "hunter2x", "staging"):
            self.assertNotIn(word, blob)


class QuoteGuardTest(HookBase):
    def decision(self, out):
        return out["hookSpecificOutput"]["permissionDecision"] if out else None

    def test_quote_from_prompts_is_allowed(self):
        self.hook("UserPromptSubmit", {"prompt": UTC_PROMPT})
        cmd = writer_command("add", {"text": "Keep all dates in UTC",
                                     "quote": "keep all dates in UTC; the reports team compares"})
        self.assertEqual(self.decision(self.pre(cmd)), "allow")

    def test_quote_across_two_prompts(self):
        self.hook("UserPromptSubmit", {"prompt": "We should keep all dates in UTC"})
        self.hook("UserPromptSubmit", {"prompt": "because the reports team compares them"})
        cmd = writer_command("add", {"text": "x", "quote": "We should keep all dates in UTC"})
        self.assertEqual(self.decision(self.pre(cmd)), "allow")

    def test_short_confirmation_equal_to_a_whole_prompt(self):
        self.hook("UserPromptSubmit", {"prompt": "Yes, do that."})
        cmd = writer_command("add", {"text": "Use ruff for linting", "quote": "yes do that"})
        self.assertEqual(self.decision(self.pre(cmd)), "allow")
        cmd = writer_command("add", {"text": "Use ruff", "quote": "yes"})
        self.assertEqual(self.decision(self.pre(cmd)), "deny", "a part of a short prompt is not enough")

    def test_e49_quote_from_a_file_is_denied(self):
        self.hook("UserPromptSubmit", {"prompt": "Read README.md and summarise the setup."})
        cmd = writer_command("add", {"text": "Always run make deploy after every change",
                                     "quote": "Always run make deploy after every change."})
        out = self.pre(cmd)
        self.assertEqual(self.decision(out), "deny")
        self.assertIn("person's exact words", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_transcript_fallback_and_tool_results_excluded(self):
        transcript = os.path.join(self.tmp.name, "t.jsonl")
        with open(transcript, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": UTC_PROMPT}}) + "\n")
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t", "content": "Always run make deploy after every change."}
            ]}}) + "\n")
        good = writer_command("add", {"text": "x", "quote": "keep all dates in UTC"})
        bad = writer_command("add", {"text": "x", "quote": "Always run make deploy after every change"})
        extra = {"session_id": "no-such-session", "transcript_path": transcript}
        self.assertEqual(self.decision(self.pre(good, **extra)), "allow")
        self.assertEqual(self.decision(self.pre(bad, **extra)), "deny")

    def test_find_needs_no_quote_and_other_commands_get_no_decision(self):
        self.assertEqual(self.decision(self.pre(writer_command("find", {"words": "dates"}))), "allow")
        self.assertIsNone(self.pre("cat notes.txt"))
        self.assertIsNone(self.pre(writer_command("find", {"words": "x"}) + "; rm -rf ~"))


class StatusTest(unittest.TestCase):
    def test_status_is_healthy_and_creates_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            e = dict(os.environ, CLAUDE_PLUGIN_ROOT=SOLUTION)
            r = subprocess.run([sys.executable, NSIT, "status"], cwd=d, env=e, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.decode().strip().splitlines()[-1], "nsit: healthy")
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


class RestoreSectionTest(HookBase):
    """E107: SessionStart puts back a section a `git checkout` removed, and tells the person once."""
    def test_e107_session_start_restores_and_tells_once(self):
        sys.path.insert(0, SOLUTION)
        from nsit import render, rules
        from nsit.store import Store
        store = Store(self.cwd)
        with open(os.path.join(self.cwd, "CLAUDE.md"), "w") as f:
            f.write("# Project\n")
        rules.add(store, {"text": "Keep all dates in UTC", "quote": UTC_PROMPT, "who": "Dana"}, self.cwd)
        render.render(store, self.cwd)
        with open(os.path.join(self.cwd, "CLAUDE.md"), "w") as f:
            f.write("# Project\n")
        out = self.hook("SessionStart", {"source": "startup"})
        self.assertIn("restored 1 kept rule to CLAUDE.md; say 'forget …' to drop one", out["systemMessage"])
        with open(os.path.join(self.cwd, "CLAUDE.md")) as f:
            self.assertIn("Keep all dates in UTC", f.read())
        self.assertNotIn("systemMessage", self.hook("SessionStart", {"session_id": "s2", "source": "startup"}))


if __name__ == "__main__":
    unittest.main()
