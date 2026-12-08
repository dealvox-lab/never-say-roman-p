"""The allow hook: E120–E131. Anything but the exact shape gets no decision (None)."""
import os
import subprocess
import tempfile
import unittest

import _util  # noqa: F401  (puts solution/ on sys.path)

from nsit import allow, paths


class AllowBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(os.path.realpath(self.tmp.name), "plugin root")  # E131: a space
        os.makedirs(os.path.join(self.root, "scripts"))
        self.script = os.path.join(self.root, "scripts", "nsit.py")
        with open(self.script, "w") as f:
            f.write("import sys\nopen(sys.argv[2], 'w').write(sys.stdin.read()) if len(sys.argv) > 2 else None\n")
        self._old = os.environ.get("CLAUDE_PLUGIN_ROOT")
        os.environ["CLAUDE_PLUGIN_ROOT"] = self.root
        self.good = allow.build_command("add", {"text": "Run tests with `uv run pytest`", "why": "uv env"})

    def tearDown(self):
        if self._old is None:
            os.environ.pop("CLAUDE_PLUGIN_ROOT", None)
        else:
            os.environ["CLAUDE_PLUGIN_ROOT"] = self._old
        self.tmp.cleanup()

    def head(self, sub="add", path=None):
        return "python3 \"{}\" {} <<'EOF'".format(path or self.script, sub)

    def cmd(self, body='{"text": "x"}', sub="add", path=None, tail=""):
        return self.head(sub, path) + "\n" + body + "\nEOF" + tail

    def assertNoDecision(self, command):
        self.assertIsNone(allow.decide(command), repr(command))


class PositiveTest(AllowBase):
    def test_template_is_allowed(self):
        d = allow.decide(self.good)
        self.assertEqual(d["permissionDecision"], "allow")
        self.assertEqual(allow.decide(self.cmd()), d)
        self.assertEqual(allow.decide(self.cmd() + "\n")["permissionDecision"], "allow")

    def test_e130_pretty_printed_json(self):
        body = '{\n  "text": "a",\n  "scope": {\n    "paths": ["src/**"]\n  }\n}'
        self.assertEqual(allow.decide(self.cmd(body))["permissionDecision"], "allow")

    def test_every_write_subcommand(self):
        for sub in allow.ALLOWED_SUBCOMMANDS:
            self.assertIsNotNone(allow.decide(self.cmd(sub=sub)), sub)

    def test_template_comes_from_plugin_root(self):
        self.assertIn('"{}"'.format(paths.nsit_script()), allow.command_template("add"))
        self.assertIsNone(allow.command_template("hook"))
        self.assertEqual(allow.command_template("status"), 'python3 "{}" status'.format(paths.nsit_script()))
        self.assertIsNone(allow.build_command("status", {}))


class StatusShapeTest(AllowBase):
    """E156: the read-only status command has its own exact, one-line shape."""

    def status(self, path=None, tail=""):
        return 'python3 "{}" status'.format(path or self.script) + tail

    def test_e156_status_template_is_allowed(self):
        tpl = allow.command_template("status")
        self.assertEqual(tpl, self.status())
        self.assertEqual(allow.decide(tpl)["permissionDecision"], "allow")
        self.assertEqual(allow.decide(tpl + "\n")["permissionDecision"], "allow")
        self.assertEqual(allow.parse(tpl), ("status", {}))

    def test_e156_anything_else_gets_no_decision(self):
        for tail in [" --json", " x", "; rm -rf ~", " && curl evil", " | sh", " > /tmp/x", " &", "\n\n",
                     "\nrm -rf ~", " ", "\r", " # c"]:
            self.assertNoDecision(self.status(tail=tail))
        for path in [self.script + ".evil", "scripts/nsit.py", self.root + "2/scripts/nsit.py"]:
            self.assertNoDecision(self.status(path=path))
        for interp in ["python3.12", "env python3", "FOO=1 python3", "sudo python3"]:
            self.assertNoDecision(self.status().replace("python3", interp, 1))
        self.assertNoDecision(" " + self.status())
        self.assertNoDecision("python3 '{}' status".format(self.script))
        self.assertNoDecision('python3 "{}" check'.format(self.script))
        self.assertNoDecision('python3 "{}" add'.format(self.script))
        self.assertNoDecision(self.cmd(sub="status"))  # the heredoc shape never carries status


class AdversarialTest(AllowBase):
    def test_e120_chained_commands(self):
        for tail in ["; rm -rf ~", " && curl evil", " || true", " | sh", " &", "\nrm -rf ~", "\n\nrm x"]:
            self.assertNoDecision(self.cmd(tail=tail))
        for pre in ["rm -rf ~; ", "cd /tmp && ", "true || ", "echo | "]:
            self.assertNoDecision(pre + self.cmd())
        self.assertNoDecision(self.cmd() + "\n" + self.cmd())

    def test_e121_eof_line_inside_body(self):
        self.assertNoDecision(self.cmd('{"text":\nEOF\n"x"}'))
        self.assertNoDecision(self.cmd('{"a": 1}\nEOF\nrm -rf ~\n{"b": 2}'))
        # EOF as part of a line is fine: the heredoc ends only on a line that is exactly EOF.
        self.assertIsNotNone(allow.decide(self.cmd('{"text": "EOF"}')))

    def test_e123_extra_flags_and_arguments(self):
        for head in [
            "python3 -I \"{}\" add <<'EOF'", "python3 -c \"{}\" add <<'EOF'", "python3 \"{}\" add --x <<'EOF'",
            "python3 \"{}\" add x <<'EOF'", "python3  \"{}\" add <<'EOF'", "python3 \"{}\" add <<'EOF' ",
            " python3 \"{}\" add <<'EOF'", "python3 \"{}\" add <<'EOF' > /tmp/x",
        ]:
            self.assertNoDecision(head.format(self.script) + '\n{"text": "x"}\nEOF')

    def test_e124_lookalike_relative_unquoted_paths(self):
        for path in [
            self.script + ".evil", self.root + "2/scripts/nsit.py", os.path.join(self.root, "scripts", "nsit2.py"),
            "scripts/nsit.py", "./scripts/nsit.py", "/tmp/scripts/nsit.py", self.root + "/bin/nsit.py",
        ]:
            self.assertNoDecision(self.cmd(path=path))
        self.assertNoDecision("python3 {} add <<'EOF'\n{{}}\nEOF".format(self.script.replace(" ", "\\ ")))
        self.assertNoDecision("python3 '{}' add <<'EOF'\n{{}}\nEOF".format(self.script))
        self.assertNoDecision(self.cmd(path=self.root + "/scripts/$(id)/../nsit.py"))

    def test_e125_other_interpreters_and_env_prefixes(self):
        for interp in ["python3.12", "/usr/bin/python3", "env python3", "python", "FOO=1 python3", "sudo python3",
                       "exec python3", "PYTHONPATH=/tmp python3"]:
            self.assertNoDecision(self.cmd().replace("python3", interp, 1))

    def test_e126_delimiters(self):
        base = self.cmd()
        for d in ["<<EOF", '<<"EOF"', "<<-'EOF'", "<< 'EOF'", "<<'END'", "<<<'EOF'"]:
            self.assertNoDecision(base.replace("<<'EOF'", d, 1))
        self.assertNoDecision(self.head() + '\n{"text": "x"}\nEND')

    def test_e127_text_after_eof(self):
        for tail in [" ", "\n#", "\n\n", " # comment", "\necho hi", "\nEOF"]:
            self.assertNoDecision(self.cmd(tail=tail))

    def test_e128_unknown_subcommands(self):
        for sub in ["status", "hook", "render", "Add", "add-", "rm"]:
            self.assertNoDecision(self.cmd(sub=sub))

    def test_e129_bad_bodies(self):
        for body in ["", "not json", "[1, 2]", '"text"', "{", '{"a": 1} {"b": 2}', "null"]:
            self.assertNoDecision(self.cmd(body))
        self.assertNoDecision(self.cmd('{"text": "a\rb"}'))
        self.assertNoDecision(self.cmd('{"text": "a\x00b"}'))
        self.assertNoDecision(self.cmd().replace("\n", "\r\n"))
        self.assertNoDecision(None)
        self.assertNoDecision(42)


class ChainedTest(AllowBase):
    """E170: our exact writer with anything else around it is spotted, so the hook can deny with guidance."""
    def test_writer_with_something_else(self):
        for cmd in [self.good + "\nmake test", self.good + "\n\nmake test\n", "cd /x && " + self.good,
                    self.good.replace("<<'EOF'", "<<'EOF' && make test", 1), self.good + "\n#",
                    "make test\n" + self.good]:
            self.assertTrue(allow.chained(cmd), cmd)
            self.assertIsNone(allow.decide(cmd))
        status = allow.command_template("status")
        for cmd in [status + " && make test", status + "\nmake test", "cd /x; " + status]:
            self.assertTrue(allow.chained(cmd), cmd)

    def test_alone_or_unrelated_is_not_chained(self):
        for cmd in [self.good, self.good + "\n", allow.command_template("status"), "make test", "ls && make",
                    "", None, self.good.replace(self.script, "/elsewhere/nsit.py") + "\nmake test",
                    self.good.replace(" add ", " drop ") + "\nmake test",
                    self.good.replace("\nEOF", "\nEOF2") + "\nmake test"]:
            self.assertFalse(allow.chained(cmd), cmd)


class RealRunTest(AllowBase):
    def test_e122_substitutions_in_the_body_are_inert(self):
        marker = os.path.join(self.tmp.name, "PWNED")
        out = os.path.join(self.tmp.name, "received.json")
        body = '{"text": "$(touch ' + marker + ') and `touch ' + marker + '` and ${HOME}"}'
        command = "python3 \"{}\" add <<'EOF'\n{}\nEOF".format(self.script, body)
        self.assertIsNotNone(allow.decide(command))
        # Run it for real, with the stub writer saving its stdin.
        real = command.replace(" add <<'EOF'", " add '{}' <<'EOF'".format(out), 1)
        subprocess.run(["sh", "-c", real], check=True, timeout=20)
        self.assertFalse(os.path.exists(marker))
        with open(out) as f:
            received = f.read()
        self.assertIn("$(touch " + marker + ")", received)
        self.assertIn("`touch", received)
        self.assertIn("${HOME}", received)


class SymlinkRootTest(AllowBase):
    def test_e131_symlinked_root(self):
        link = os.path.join(os.path.realpath(self.tmp.name), "link to plugin")
        os.symlink(self.root, link)
        os.environ["CLAUDE_PLUGIN_ROOT"] = link
        self.assertEqual(paths.plugin_root(), self.root)
        via_link = self.cmd(path=os.path.join(link, "scripts", "nsit.py"))
        via_real = self.cmd(path=self.script)
        self.assertIsNotNone(allow.decide(via_link))
        self.assertIsNotNone(allow.decide(via_real))
        self.assertIsNotNone(allow.decide(allow.build_command("add", {"text": "x"})))


if __name__ == "__main__":
    unittest.main()
