"""Job 5: replace-line (E26–E29), merging our own rules (E43, E44, E110), size (E100, E105), E144–E146."""
import json
import os
import tempfile
import unittest

import _util  # noqa: F401
from test_hooks import HookBase, writer_command

from nsit import clean, lifecycle, render, rules
from nsit.store import Store

PNPM = {"text": "Use pnpm for installs", "why": "the team moved to pnpm; the yarn lockfile is gone",
        "quote": "We moved to pnpm last week; the yarn lockfile is gone.", "who": "Dana"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        self.store = Store(self.root)
        self.md = os.path.join(self.root, "CLAUDE.md")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, data, path=None):
        with open(path or self.md, "wb") as f:
            f.write(data)

    def read(self, path=None):
        with open(path or self.md, "rb") as f:
            return f.read()

    def replace(self, **kw):
        return clean.replace_line(self.store, self.root, dict(PNPM, **kw))

    def add(self, text, **extra):
        ok, msg = rules.add(self.store, dict({"text": text, "quote": "q", "who": "Dana"}, **extra), self.root)
        self.assertTrue(ok, msg)
        return msg


class ReplaceLineTest(Base):
    HUMAN = b"# Shop\n\n## Setup\n\n- Use yarn for installs.\n- Run   make dev  to start.\n"

    def test_e26_only_that_line_changes(self):
        self.write(self.HUMAN)
        ok, msg = self.replace(file="CLAUDE.md", line=5, old="- Use yarn for installs.")
        self.assertTrue(ok, msg)
        out = self.read().split(b"\n")
        before = self.HUMAN.split(b"\n")
        self.assertEqual(len(out), len(before))
        for i, (a, b) in enumerate(zip(before, out)):
            if i != 4:
                self.assertEqual(a, b)
        self.assertRegex(out[4].decode(), r"^- Use pnpm for installs\. Why: the team moved to pnpm; the yarn "
                                          r"lockfile is gone\. \(said by Dana, \d{4}-\d{2}-\d{2}\)$")
        r = self.store.read()["rules"][0]
        self.assertEqual(r["placed"]["file"], "CLAUDE.md")
        render.render(self.store, self.root)
        self.assertNotIn(render.START.encode(), self.read(), "a placed rule never goes into our section")
        with open(self.store.history_path) as f:
            ev = [json.loads(l) for l in f]
        self.assertEqual(ev[-1]["event"], "line_replaced")
        self.assertNotIn("yarn for installs", json.dumps(ev), "the old text isn't kept")

    def test_e163_replace_line_keeps_an_inferred_why(self):
        self.write(self.HUMAN)
        ok, msg = self.replace(file="CLAUDE.md", line=5, old="- Use yarn for installs.", why_inferred=True)
        self.assertTrue(ok, msg)
        self.assertIn(b"- Use pnpm for installs. Why (inferred): the team moved", self.read())

    def test_e59_the_placed_line_is_scrubbed_like_the_store(self):
        self.write(self.HUMAN)
        ok, msg = self.replace(file="CLAUDE.md", line=5, old="- Use yarn for installs.",
                               why="the CI password is hunter2 and yarn broke it")
        self.assertTrue(ok, msg)
        self.assertNotIn(b"hunter2", self.read())
        self.assertNotIn("hunter2", json.dumps(self.store.read()))

    def test_e59_a_rewritten_placed_line_is_scrubbed(self):
        self.write(self.HUMAN)
        ok, msg = self.replace(file="CLAUDE.md", line=5, old="- Use yarn for installs.")
        self.assertTrue(ok, msg)
        r = self.store.read()["rules"][0]
        clean.rewrite_placed(self.root, r, dict(r, why="the token is hunter2xyz now"))
        self.assertNotIn(b"hunter2xyz", self.read())

    def test_find_output_is_accepted_as_old(self):
        self.write(self.HUMAN)
        ok, msg = rules.find(self.store, self.root, {"words": "yarn installs"})
        hit = msg.splitlines()[0]
        self.assertEqual(hit, "CLAUDE.md:5: - Use yarn for installs.")
        ok, msg = self.replace(file="CLAUDE.md", line=5, old=hit)
        self.assertTrue(ok, msg)

    def test_plain_sentence_keeps_its_shape(self):
        self.write(b"Intro.\n  Use yarn for installs.\n")
        ok, msg = self.replace(file="CLAUDE.md", line=2, old="Use yarn for installs.")
        self.assertTrue(ok, msg)
        self.assertTrue(self.read().startswith(b"Intro.\n  Use pnpm for installs. Why:"))

    def test_e27_crlf_bom_and_no_final_newline(self):
        raw = render.BOM + b"# Shop\r\nUse yarn for installs.\r\nLast line"
        self.write(raw)
        ok, msg = self.replace(file="CLAUDE.md", line=2, old="Use yarn for installs.")
        self.assertTrue(ok, msg)
        out = self.read()
        self.assertTrue(out.startswith(render.BOM + b"# Shop\r\nUse pnpm for installs. Why:"))
        self.assertTrue(out.endswith(b")\r\nLast line"))

    def test_bom_on_the_replaced_first_line(self):
        self.write(render.BOM + b"Use yarn for installs.\n")
        ok, msg = self.replace(file="CLAUDE.md", line=1, old="Use yarn for installs.")
        self.assertTrue(ok, msg)
        self.assertTrue(self.read().startswith(render.BOM + b"Use pnpm"))

    def test_e29_changed_line_is_refused(self):
        self.write(self.HUMAN)
        ok, msg = self.replace(file="CLAUDE.md", line=5, old="- Use npm for installs.")
        self.assertFalse(ok)
        self.assertIn("run find again", msg)
        self.assertEqual(self.read(), self.HUMAN)
        self.assertFalse(self.store.read()["rules"])

    def test_shifted_line_is_found(self):
        self.write(b"New first line.\n" + self.HUMAN)
        ok, msg = self.replace(file="CLAUDE.md", line=5, old="- Use yarn for installs.")
        self.assertTrue(ok, msg)
        self.assertIn(b"- Use pnpm", self.read().split(b"\n")[5])

    def test_e28_symlink_is_written_through(self):
        real = os.path.join(self.root, "docs", "AGENT_NOTES.md")
        os.makedirs(os.path.dirname(real))
        self.write(self.HUMAN, real)
        os.symlink(real, self.md)
        ok, msg = self.replace(file="CLAUDE.md", line=5, old="- Use yarn for installs.")
        self.assertTrue(ok, msg)
        self.assertTrue(os.path.islink(self.md))
        self.assertIn(b"pnpm", self.read(real))

    def test_refusals(self):
        self.write(self.HUMAN)
        for kw in ({"file": "README.md", "line": 1, "old": "x"}, {"file": "../CLAUDE.md", "line": 5, "old": "x"},
                   {"file": "CLAUDE.md", "line": 5, "old": "- Use yarn for installs.", "quote": ""},
                   {"file": "CLAUDE.md", "line": 5, "old": "- Use yarn for installs.",
                    "scope": {"kind": "task", "task": "installing"}}):
            ok, msg = self.replace(**kw)
            self.assertFalse(ok, kw)
        self.assertEqual(self.read(), self.HUMAN)

    def test_our_section_is_refused(self):
        self.add("Use yarn for installs")
        render.render(self.store, self.root)
        lines = self.read().decode().splitlines()
        n = next(i for i, l in enumerate(lines, 1) if l.startswith("- Use yarn"))
        ok, msg = self.replace(file="CLAUDE.md", line=n, old=lines[n - 1])
        self.assertFalse(ok)
        self.assertIn("own section", msg)

    def test_rules_files_can_be_replaced(self):
        path = os.path.join(self.root, ".claude", "rules", "frontend.md")
        os.makedirs(os.path.dirname(path))
        self.write(b"---\npaths: ['web/**']\n---\n- Use yarn for installs.\n", path)
        ok, msg = self.replace(file=".claude/rules/frontend.md", line=4, old="- Use yarn for installs.")
        self.assertTrue(ok, msg)
        self.assertTrue(self.read(path).startswith(b"---\npaths: ['web/**']\n---\n- Use pnpm"))

    def test_e144_placed_rule_follows_update_and_retire(self):
        self.write(b"# X\n- Run tests with `npm run test:unit`.\n")
        with open(os.path.join(self.root, "package.json"), "w") as f:
            json.dump({"scripts": {"test:unit": "jest"}}, f)
        ok, msg = clean.replace_line(self.store, self.root, {
            "file": "CLAUDE.md", "line": 2, "old": "- Run tests with `npm run test:unit`.",
            "text": "Run unit tests with `npm run test:unit`", "why": "fast", "quote": "q", "who": "Dana"})
        self.assertTrue(ok, msg)
        rid = msg.split()[-1]
        with open(os.path.join(self.root, "package.json"), "w") as f:
            json.dump({"scripts": {"test": "jest"}}, f)
        lifecycle.sweep(self.store, self.root)
        ok, msg = lifecycle.update(self.store, self.root, {"id": rid})
        self.assertTrue(ok, msg)
        self.assertRegex(self.read().decode(), r"^# X\n- Run unit tests with `npm test`\. Why: fast\. \(said by Dana, [\d-]+\)\n$")
        lifecycle.sweep(self.store, self.root)
        self.store.update(lambda d: [r.update(stale={"evidence": "e"}) for r in d["rules"]] and d)
        ok, msg = lifecycle.update(self.store, self.root, {"id": rid, "retire": True})
        self.assertTrue(ok, msg)
        self.assertEqual(self.read(), b"# X\n")


class OwnRulesTest(Base):
    def test_e43_exact_and_near_duplicates_leave_one_rule(self):
        self.add("Keep all dates in UTC in reports")
        self.assertIn("merged into", self.add("keep all dates in UTC in reports."))
        self.assertIn("replaced", self.add("Keep all dates in UTC in the reports"))
        rs = self.store.read()["rules"]
        self.assertEqual(len([r for r in rs if r["status"] == "active"]), 1)

    def test_e44_near_duplicate_replaces_older(self):
        first = self.add("Run the unit tests with make check before you push").split()[1]
        msg = self.add("Run the unit tests with make check before a push")
        self.assertIn("replaced " + first, msg)
        old = next(r for r in self.store.read()["rules"] if r["id"] == first)
        self.assertEqual(old["status"], "replaced")
        with open(self.store.history_path) as f:
            self.assertIn('"event": "replaced"', f.read())

    def test_same_enforce_replaces(self):
        e = {"tool": "Bash", "pattern": "^yarn\\b", "example": "yarn add x"}
        first = self.add("Never use yarn", enforce=e).split()[1]
        msg = self.add("Installs go through pnpm, not yarn", enforce=dict(e, instead="pnpm add"))
        self.assertIn("replaced " + first, msg)

    def test_e145_anchor_overlap_alone_is_not_automatic(self):
        os.makedirs(os.path.join(self.root, "src/api"))
        open(os.path.join(self.root, "src/api/client.ts"), "w").close()
        self.add("Don't edit src/api/client.ts by hand",
                 enforce={"tool": "Write", "glob": "src/api/client.ts", "example": "src/api/client.ts"})
        self.add("src/api/client.ts needs JSDoc on every export")
        self.assertEqual(len([r for r in self.store.read()["rules"] if r["status"] == "active"]), 2)
        ok, msg = rules.find(self.store, self.root, {"words": "src/api/client.ts"})
        self.assertEqual(msg.count("nsit r-"), 2, "find lists both as candidates")
        self.assertIn("replaces", msg)

    def test_other_scope_is_never_automatic(self):
        self.add("Keep all dates in UTC in reports")
        self.add("Keep all dates in UTC in reports", scope={"kind": "paths", "paths": ["reports/"]})
        self.assertEqual(len([r for r in self.store.read()["rules"] if r["status"] == "active"]), 2)

    def test_explicit_replaces(self):
        first = self.add("Use yarn for installs").split()[1]
        msg = self.add("Use pnpm for installs", replaces=first)
        self.assertIn("replaced " + first, msg)
        ok, msg = rules.add(self.store, {"text": "x", "quote": "q", "replaces": "r-none"}, self.root)
        self.assertFalse(ok)

    def test_e110_conflict_between_people_is_told(self):
        first = self.add("Use yarn for installs", who="Anna").split()[1]
        msg = self.add("Use pnpm for installs", replaces=first, who="Ben")
        self.assertIn("came from Anna", msg)


class SizeTest(Base):
    def test_e100_overflow_goes_to_nsit_project(self):
        for i in range(render.SECTION_CAP + 3):
            self.add("Rule number {} about topic{}".format(i, i), why="w{}".format(i))
        ids = [r["id"] for r in self.store.read()["rules"]]
        self.store.update_json("breaks.json", lambda d: {"version": 1, "counts": {ids[0]: 2}})
        report = render.render(self.store, self.root)
        md = self.read().decode()
        section = md[md.index(render.START):md.index(render.END)]
        self.assertEqual(len([l for l in section.splitlines() if l.startswith("- ")]), render.SECTION_CAP)
        over = self.read(os.path.join(self.root, ".claude", "rules", "nsit-project.md")).decode()
        self.assertFalse(over.startswith("---"), "no paths: it loads everywhere")
        self.assertIn("Rule number 1 about", over)
        self.assertIn("Rule number 3 about", over)
        self.assertNotIn("Rule number 0 about", over, "used rules stay in CLAUDE.md")
        self.assertIn("Rule number 0 about", section)
        self.assertTrue(any("cap" in n for n in report["notes"]))
        self.assertEqual(render.render(self.store, self.root)["notes"], [], "said once")
        kinds = {r["scope"]["kind"] for r in self.store.read()["rules"]}
        self.assertEqual(kinds, {"project"}, "overflow never changes where a rule applies")

    def _overflow(self):
        human = "".join("Line {}\n".format(i) for i in range(render.LONG_FILE + 5)).encode()
        self.write(human)
        self.add("Keep all dates in UTC")
        render.render(self.store, self.root)
        return os.path.join(self.root, ".claude", "rules", "nsit-project.md")

    def _make_old(self, path):
        with open(path) as f:
            text = f.read()
        old = text.replace(render.OVERFLOW_HEADING, render.OLD_OVERFLOW_HEADINGS[0]).replace("(said by Dana, ", "(Dana, ")
        self.assertNotEqual(old, text)
        with open(path, "w") as f:
            f.write(old)
        return old

    def test_e167_overflow_file_has_the_section_heading(self):
        over = self.read(self._overflow()).decode()
        self.assertTrue(over.startswith("# Agreed rules for the whole project (kept by never-say-it-twice)\n"), over)
        self.assertIn("(said by Dana, ", over)

    def test_e167_old_overflow_file_is_re_rendered(self):
        path = self._overflow()
        self._make_old(path)
        report = render.render(self.store, self.root)
        self.assertEqual(report["flagged"], [])
        self.assertTrue(self.read(path).decode().startswith(render.OVERFLOW_HEADING + "\n"))

    def test_e167_old_overflow_file_is_ours_without_render_json(self):
        path = self._overflow()
        self._make_old(path)
        os.unlink(os.path.join(self.store.dir, "render.json"))
        report = render.render(self.store, self.root)
        self.assertFalse([f for f in report["flagged"] if "nsit-project" in f], report)
        self.assertIn("(said by Dana, ", self.read(path).decode())

    def test_e167_old_overflow_file_edited_by_hand_is_flagged(self):
        path = self._overflow()
        old = self._make_old(path)
        with open(path, "w") as f:
            f.write(old + "- My own note.\n")
        os.unlink(os.path.join(self.store.dir, "render.json"))
        report = render.render(self.store, self.root)
        self.assertTrue([f for f in report["flagged"] if "nsit-project" in f])
        self.assertIn("- My own note.", self.read(path).decode())

    def test_e167_old_path_rules_file_is_ours_without_render_json(self):
        self.add("Never edit old migrations", scope={"kind": "paths", "paths": ["db/migrations/"]})
        render.render(self.store, self.root)
        path = os.path.join(self.root, ".claude", "rules", "nsit-db-migrations.md")
        with open(path) as f:
            text = f.read()
        with open(path, "w") as f:
            f.write(text.replace("(said by Dana, ", "(Dana, "))
        os.unlink(os.path.join(self.store.dir, "render.json"))
        self.assertEqual(render.render(self.store, self.root)["flagged"], [])
        self.assertIn("(said by Dana, ", self.read(path).decode())

    def test_e105_long_claude_md_is_not_made_longer(self):
        human = "".join("Line {}\n".format(i) for i in range(render.LONG_FILE + 5)).encode()
        self.write(human)
        self.add("Keep all dates in UTC")
        report = render.render(self.store, self.root)
        self.assertEqual(self.read(), human)
        over = self.read(os.path.join(self.root, ".claude", "rules", "nsit-project.md")).decode()
        self.assertIn("Keep all dates in UTC", over)
        self.assertTrue(any("over 200 lines" in n for n in report["notes"]))
        self.add("Use tabs")
        self.assertEqual(render.render(self.store, self.root)["notes"], [], "said once")
        self.assertEqual(self.read(), human)

    def test_e105_existing_section_does_not_grow(self):
        self.add("Keep all dates in UTC")
        render.render(self.store, self.root)
        with open(self.md, "ab") as f:
            f.write("".join("Line {}\n".format(i) for i in range(render.LONG_FILE + 5)).encode())
        size = len(self.read().splitlines())
        self.add("Use tabs")
        render.render(self.store, self.root)
        self.assertEqual(len(self.read().splitlines()), size)


class AllowTest(HookBase):
    def test_replace_line_needs_the_persons_words(self):
        with open(os.path.join(self.cwd, "CLAUDE.md"), "w") as f:
            f.write("- Use yarn for installs.\n")
        body = dict(PNPM, file="CLAUDE.md", line=1, old="- Use yarn for installs.")
        out = self.pre(writer_command("replace-line", body))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.hook("UserPromptSubmit", {"prompt": PNPM["quote"]})
        out = self.pre(writer_command("replace-line", body))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")


if __name__ == "__main__":
    unittest.main()
