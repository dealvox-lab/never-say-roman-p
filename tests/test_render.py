"""Rendering: E20, E21, E24, E25/E107 (restored), E27, path rules (E76), task rules (E77), empty store (E10)."""
import os
import tempfile
import unittest

import _util  # noqa: F401

from nsit import render, rules
from nsit.store import Store


def rule(text, kind="project", **scope):
    return {"text": text, "why": "because", "quote": text, "who": "Dana", "scope": dict(scope, kind=kind)}


class RenderBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        self.store = Store(self.root)
        self.md = os.path.join(self.root, "CLAUDE.md")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, *rs):
        for r in rs:
            ok, msg = rules.add(self.store, r, self.root)
            self.assertTrue(ok, msg)
        return render.render(self.store, self.root)

    def read(self, path=None):
        with open(path or self.md, "rb") as f:
            return f.read()


class ClaudeMdTest(RenderBase):
    def test_e20_existing_file_only_gains_our_section(self):
        human = b"# Project\n\nHuman line one.\n- keep this exactly   as is\n"
        with open(self.md, "wb") as f:
            f.write(human)
        self.add(rule("Keep all dates in UTC"))
        out = self.read()
        self.assertTrue(out.startswith(human))
        self.assertIn(b"- Keep all dates in UTC. Why: because. (said by Dana, ", out)
        before = out
        render.render(self.store, self.root)
        self.assertEqual(self.read(), before, "a second render changes nothing")
        self.add(rule("Use tabs"))
        self.assertTrue(self.read().startswith(human))
        self.assertEqual(self.read().count(render.START.encode()), 1)

    def test_e21_only_agents_md(self):
        with open(os.path.join(self.root, "AGENTS.md"), "w") as f:
            f.write("# Agents\n")
        self.add(rule("Keep all dates in UTC"))
        self.assertTrue(self.read().startswith(b"@AGENTS.md\n\n" + render.START.encode()))

    def test_no_claude_md_is_created_with_the_section(self):
        self.add(rule("Keep all dates in UTC"))
        self.assertTrue(self.read().startswith(render.START.encode()))

    def test_e24_hand_edit_is_flagged_not_overwritten(self):
        self.add(rule("Keep all dates in UTC"))
        edited = self.read().replace(b"Keep all dates in UTC", b"Keep all dates in UTC (except logs)")
        with open(self.md, "wb") as f:
            f.write(edited)
        report = self.add(rule("Use tabs"))
        self.assertEqual(self.read(), edited)
        self.assertTrue(any("edited by hand" in f for f in report["flagged"]))

    def test_e107_removed_section_is_restored_and_said_once(self):
        with open(self.md, "w") as f:
            f.write("# Project\n")
        self.add(rule("Keep all dates in UTC"), rule("Use tabs"))
        whole = self.read()
        with open(self.md, "w") as f:  # git checkout -- CLAUDE.md
            f.write("# Project\n")
        report = render.render(self.store, self.root, allow_create=False)
        self.assertEqual(self.read(), whole)
        self.assertEqual(report["notes"], ["restored 2 kept rules to CLAUDE.md; say 'forget …' to drop one"])
        self.assertEqual(report["flagged"], [])
        self.assertEqual(render.render(self.store, self.root, allow_create=False)["notes"], [], "said once")

    def test_e107_deleted_file_is_restored_too(self):
        self.add(rule("Keep all dates in UTC"))
        os.unlink(self.md)
        report = render.render(self.store, self.root, allow_create=False)
        self.assertIn(b"Keep all dates in UTC", self.read())
        self.assertIn("restored 1 kept rule to CLAUDE.md", report["notes"][0])

    def test_never_written_section_is_not_created_at_session_start(self):
        with open(self.md, "w") as f:
            f.write("# Project\n")
        rules.add(self.store, rule("Keep all dates in UTC"), self.root)
        report = render.render(self.store, self.root, allow_create=False)
        self.assertEqual(self.read(), b"# Project\n")
        self.assertEqual(report["notes"], [])

    def _old_format(self):
        """Rewrite our section the way it was rendered before 2026-12-08: old heading, (Dana, date)."""
        text = self.read().decode()
        new = text.replace(render.HEADING, render.OLD_HEADINGS[0]).replace("(said by Dana, ", "(Dana, ")
        self.assertNotEqual(new, text)
        with open(self.md, "w") as f:
            f.write(new)

    def test_e167_old_heading_and_wording_are_re_rendered(self):
        with open(self.md, "w") as f:
            f.write("# Project\n")
        self.add(rule("Keep all dates in UTC"))
        self._old_format()
        report = render.render(self.store, self.root, allow_create=False)
        self.assertEqual(report["flagged"], [])
        out = self.read().decode()
        self.assertIn(render.HEADING, out)
        self.assertNotIn(render.OLD_HEADINGS[0], out)
        self.assertIn("(said by Dana, ", out)
        self.assertTrue(out.startswith("# Project\n"))

    def test_e167_old_section_is_ours_even_without_render_json(self):
        with open(self.md, "w") as f:
            f.write("# Project\n")
        self.add(rule("Keep all dates in UTC"))
        self._old_format()
        os.unlink(os.path.join(self.store.dir, "render.json"))
        report = render.render(self.store, self.root, allow_create=False)
        self.assertEqual(report["flagged"], [], "the old heading and wording are recognised as ours")
        self.assertIn(render.HEADING, self.read().decode())

    def test_e167_old_section_edited_by_hand_is_still_flagged(self):
        self.add(rule("Keep all dates in UTC"))
        self._old_format()
        with open(self.md) as f:
            text = f.read().replace("Keep all dates in UTC", "Keep dates in UTC (except logs)")
        with open(self.md, "w") as f:
            f.write(text)
        report = render.render(self.store, self.root, allow_create=False)
        self.assertTrue(report["flagged"])
        self.assertIn(render.OLD_HEADINGS[0], self.read().decode())

    def test_e167_old_section_removed_is_restored_with_the_new_heading(self):
        with open(self.md, "w") as f:
            f.write("# Project\n")
        self.add(rule("Keep all dates in UTC"))
        self._old_format()
        with open(self.md, "w") as f:
            f.write("# Project\n")
        report = render.render(self.store, self.root, allow_create=False)
        self.assertIn("restored 1 kept rule", report["notes"][0])
        self.assertIn(render.HEADING, self.read().decode())

    def test_e167_source_wording(self):
        def src(who):
            return render.line_for({"text": "x", "why": "y", "source": {"who": who, "date": "2026-12-08"}})
        self.assertEqual(src("Dana"), "- x. Why: y. (said by Dana, 2026-12-08)")
        self.assertEqual(src("learned from a failed run"), "- x. Why: y. (learned from a failed run, 2026-12-08)")
        self.assertEqual(src("Anna (QA)"), "- x. Why: y. (said by Anna (QA), 2026-12-08)")

    def test_e27_crlf_and_bom_kept(self):
        human = b"\xef\xbb\xbf# Project\r\n\r\nLine\r\n"
        with open(self.md, "wb") as f:
            f.write(human)
        self.add(rule("Keep all dates in UTC"))
        out = self.read()
        self.assertTrue(out.startswith(human))
        self.assertNotIn(b"\n", out.replace(b"\r\n", b""))

    def test_retiring_the_last_rule_removes_the_section(self):
        human = b"# Project\n"
        with open(self.md, "wb") as f:
            f.write(human)
        self.add(rule("Keep all dates in UTC"))
        rules.retire(self.store, {"text": "Keep all dates in UTC", "quote": "forget that"})
        render.render(self.store, self.root)
        self.assertEqual(self.read(), human)


class OtherScopesTest(RenderBase):
    def test_path_rules_file(self):
        self.add(rule("Never edit generated clients", "paths", paths=["src/api/**", "my docs/[draft]/*.md"]))
        path = os.path.join(self.root, ".claude", "rules", "nsit-src-api.md")
        text = self.read(path).decode()
        # E76: single quotes, literal [ ] escaped as the memory docs describe; spaces need nothing.
        self.assertTrue(text.startswith("---\npaths:\n  - 'src/api/**'\n  - 'my docs/\\[draft\\]/*.md'\n---\n"), text)
        self.assertIn("- Never edit generated clients. Why: because.", text)
        self.assertFalse(os.path.exists(self.md), "path rules never go into CLAUDE.md")

    def test_human_rules_files_are_never_touched(self):
        rules_dir = os.path.join(self.root, ".claude", "rules")
        os.makedirs(rules_dir)
        with open(os.path.join(rules_dir, "testing.md"), "w") as f:
            f.write("human\n")
        self.add(rule("Never edit generated clients", "paths", paths=["src/api/**"]))
        rules.retire(self.store, {"text": "Never edit generated clients", "quote": "forget that"})
        render.render(self.store, self.root)
        self.assertEqual(sorted(os.listdir(rules_dir)), ["testing.md"])

    def test_e77_task_rules_only_in_task_rules_md(self):
        self.add(rule("Write a down migration too", "task", task="writing migrations", keywords=["migration"]))
        self.assertFalse(os.path.exists(self.md))
        text = self.read(os.path.join(self.store.dir, "task-rules.md")).decode()
        self.assertIn("- Write a down migration too. Why: because. (said by Dana, ", text)
        self.assertIn("When: writing migrations.", text)

    def test_e163_inferred_why_is_labelled(self):
        self.add(dict(rule("Use uv, not pip"), why="pip kept breaking the lockfile", why_inferred=True),
                 dict(rule("Keep money in cents"), why="floats lost a cent"),
                 dict(rule("Use pathlib"), why="", why_inferred=True))
        text = self.read().decode()
        self.assertIn("- Use uv, not pip. Why (inferred): pip kept breaking the lockfile. (said by Dana, ", text)
        self.assertIn("- Keep money in cents. Why: floats lost a cent. (said by Dana, ", text)
        self.assertIn("- Use pathlib. Why: not stated. (said by Dana, ", text, "no reason: never marked inferred")
        kept = {r["text"]: r for r in self.store.read()["rules"]}
        self.assertTrue(kept["Use uv, not pip"]["why_inferred"])
        self.assertNotIn("why_inferred", kept["Use pathlib"])
        self.assertNotIn("why_inferred", kept["Keep money in cents"])

    def test_e165_task_line_says_when_once(self):
        def line(text, task):
            return render.line_for({"text": text, "why": "w", "source": {"who": "D", "date": "2026-12-08"},
                                    "scope": {"kind": "task", "task": task}})
        self.assertEqual(line("When cutting a release, bump VERSION and add a line to CHANGELOG.md", "cutting a release"),
                         "- Bump VERSION and add a line to CHANGELOG.md. Why: w. (said by D, 2026-12-08) When: cutting a release.")
        self.assertEqual(line("When releasing to prod, tag first", "releasing"),
                         "- Tag first. Why: w. (said by D, 2026-12-08) When: releasing.", "the lead holds the task")
        self.assertEqual(line("When the build is red, fix it before deploying", "deploying"),
                         "- When the build is red, fix it before deploying. Why: w. (said by D, 2026-12-08)",
                         "its own other When stays, and the suffix goes")
        self.assertEqual(line("Bump VERSION", "cutting a release"),
                         "- Bump VERSION. Why: w. (said by D, 2026-12-08) When: cutting a release.")
        self.assertTrue(render.line_for({"text": "When in doubt, ask", "scope": {"kind": "project"}})
                        .startswith("- When in doubt, ask. Why: not stated."), "other scopes are untouched")

    def test_e10_empty_store_creates_nothing(self):
        report = render.render(self.store, self.root)
        self.assertEqual(report, {"written": [], "flagged": [], "notes": []})
        self.assertEqual(os.listdir(self.root), [])


if __name__ == "__main__":
    unittest.main()
