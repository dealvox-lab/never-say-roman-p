"""Job 2 anchors and staleness: E65, E66, E67, E69, E143–E145, and the update writer."""
import json
import os
import shutil
import unittest

import _util  # noqa: F401
from test_conditions import Base, commit, git
from test_hooks import HookBase, writer_command

from nsit import anchors, enforce, lessons, lifecycle, render, rules
from nsit.store import Store


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path) or root, exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def pkg(root, scripts):
    write(root, "package.json", json.dumps({"name": "x", "scripts": scripts}, indent=2) + "\n")


class ExtractTest(Base):
    def test_only_anchors_that_exist(self):
        pkg(self.root, {"test:unit": "jest"})
        write(self.root, "Makefile", "check:\n\techo ok\n")
        write(self.root, "src/api/client.ts", "x")
        found = anchors.extract("Run `npm run test:unit` and make check before touching src/api/client.ts; "
                                "never npm run lint or edit docs/missing.md", None, {"kind": "project"}, self.root)
        self.assertEqual([(a["kind"], a["name"]) for a in found],
                         [("npm_script", "test:unit"), ("make_target", "check"), ("path", "src/api/client.ts")])

    def test_npm_builtins_are_not_scripts(self):
        pkg(self.root, {"install": "x", "test": "y"})
        found = anchors.extract("Use npm install, then npm test", None, None, self.root)
        self.assertEqual([a["name"] for a in found], ["test"])

    def test_scope_paths_and_backticked_spaces(self):
        os.makedirs(os.path.join(self.root, "my docs"))
        os.makedirs(os.path.join(self.root, "src/checkout"))
        found = anchors.extract("Keep `my docs/` tidy", None, {"kind": "paths", "paths": ["src/checkout/**"]},
                                self.root)
        self.assertEqual(sorted(a["name"] for a in found), ["my docs", "src/checkout"])

    def test_rule_stores_anchors(self):
        pkg(self.root, {"test:unit": "jest"})
        ok, msg = rules.add(self.store, {"text": "Run unit tests with `npm run test:unit`", "quote": "q"}, self.root)
        self.assertTrue(ok, msg)
        self.assertEqual(self.store.read()["rules"][0]["anchors"],
                         [{"kind": "npm_script", "name": "test:unit", "file": "package.json"}])


class StaleTest(Base):
    def add(self, text, **extra):
        ok, msg = rules.add(self.store, dict({"text": text, "quote": "q", "who": "Dana"}, **extra), self.root)
        self.assertTrue(ok, msg)
        return msg.split()[1]

    def sweep(self):
        return lifecycle.sweep(self.store, self.root)

    def test_e67_script_renamed_proposes_npm_test(self):
        pkg(self.root, {"test:unit": "jest", "build": "tsc"})
        rid = self.add("Run unit tests with `npm run test:unit` before committing")
        self.assertEqual(self.sweep()["stale"], [])
        pkg(self.root, {"test": "jest", "build": "tsc"})
        res = self.sweep()
        self.assertEqual(len(res["stale"]), 1)
        f = res["stale"][0][2]
        self.assertIn("no `test:unit` script", f["evidence"])
        self.assertEqual(f["closest"], "test")
        self.assertEqual(f["proposal"]["text"], "Run unit tests with `npm test` before committing")
        self.assertTrue(self.rule(rid)["stale"]["evidence"])
        self.assertEqual(self.sweep()["stale"], [], "flagged once")

    def test_make_target_removed(self):
        write(self.root, "Makefile", "test-all:\n\techo\nlint:\n\techo\n")
        self.add("Run make test-all before pushing")
        write(self.root, "Makefile", "test:\n\techo\nlint:\n\techo\n")
        f = self.sweep()["stale"][0][2]
        self.assertEqual(f["proposal"]["text"], "Run make test before pushing")

    def test_e65_renamed_file_committed(self):
        self.repo()
        write(self.root, "src/old_cart.py", "x = 1\n" * 20)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "cart")
        rid = self.add("Never edit src/old_cart.py by hand")
        os.makedirs(os.path.join(self.root, "lib"))
        git(self.root, "mv", "src/old_cart.py", "lib/basket.py")
        git(self.root, "commit", "-q", "-m", "move cart")
        f = self.sweep()["stale"][0][2]
        self.assertEqual(f["closest"], "lib/basket.py")
        self.assertIn("renamed in", f["evidence"])
        self.assertEqual(f["proposal"]["text"], "Never edit lib/basket.py by hand")
        self.assertTrue(self.rule(rid)["stale"])

    def test_e65_renamed_file_staged(self):
        self.repo()
        write(self.root, "docs/guide.md", "hello\n" * 20)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "docs")
        self.add("Keep docs/guide.md short")
        git(self.root, "mv", "docs/guide.md", "docs/handbook.md")
        f = self.sweep()["stale"][0][2]
        self.assertEqual(f["closest"], "docs/handbook.md")

    def test_renamed_folder(self):
        self.repo()
        write(self.root, "src/checkout/cart.py", "x = 1\n" * 20)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "checkout")
        self.add("Leave src/checkout/ alone", scope={"kind": "paths", "paths": ["src/checkout/"]})
        git(self.root, "mv", "src/checkout", "src/payment")
        git(self.root, "commit", "-q", "-m", "rename")
        f = self.sweep()["stale"][0][2]
        self.assertEqual(f["closest"], "src/payment")

    def test_similar_name_without_git(self):
        write(self.root, "config/settings.yml", "a")
        self.add("Never edit config/settings.yml directly")
        os.rename(os.path.join(self.root, "config/settings.yml"), os.path.join(self.root, "config/settings.yaml"))
        f = self.sweep()["stale"][0][2]
        self.assertEqual(f["closest"], "config/settings.yaml")

    def test_e66_deleted_file(self):
        write(self.root, "legacy/run.sh", "a")
        self.add("Don't run legacy/run.sh")
        shutil.rmtree(os.path.join(self.root, "legacy"))
        f = self.sweep()["stale"][0][2]
        self.assertIn("no longer exists", f["evidence"])
        self.assertIsNone(f["proposal"])

    def test_anchor_back_unflags(self):
        write(self.root, "a/b.txt", "a")
        rid = self.add("Keep a/b.txt sorted")
        os.unlink(os.path.join(self.root, "a/b.txt"))
        self.sweep()
        self.assertTrue(self.rule(rid).get("stale"))
        write(self.root, "a/b.txt", "a")
        self.assertEqual(self.sweep()["fresh"], [rid])
        self.assertNotIn("stale", self.rule(rid))

    def test_e143_lesson_anchor_appears(self):
        write(self.root, "Makefile", "check:\n\techo\n")
        anchor = lessons.anchor_for("make test", "no_such_script")
        ok, msg = rules.add_learned(self.store, self.root, {"text": "Use make check, not make test"}, "l-1", [anchor])
        self.assertTrue(ok, msg)
        r = self.store.read()["rules"][0]
        self.assertEqual(r["anchors"][0], {"kind": "make_target", "name": "test", "file": "Makefile", "failure": True})
        self.assertEqual(self.sweep()["stale"], [])
        write(self.root, "Makefile", "check:\n\techo\ntest:\n\techo\n")
        f = self.sweep()["stale"][0][2]
        self.assertTrue(f["proposal"]["retire"])
        self.assertIn("now has a `test` target", f["evidence"])

    def test_e69_stale_never_blocks(self):
        pkg(self.root, {"test:unit": "jest"})
        rid = self.add("Never run `npm run test:unit` directly",
                       enforce={"tool": "Bash", "pattern": "^npm run test:unit", "example": "npm run test:unit"})
        self.store.update_json("breaks.json", lambda d: {"version": 1, "counts": {rid: 2}})
        call = {"command": "npm run test:unit"}
        self.assertEqual(enforce.check({}, self.root, "Bash", call, lambda: None)["hookSpecificOutput"]
                         ["permissionDecision"], "deny")
        pkg(self.root, {"test": "jest"})
        self.sweep()
        self.assertIsNone(enforce.check({}, self.root, "Bash", call, lambda: None))

    def test_notices_once(self):
        pkg(self.root, {"test:unit": "jest"})
        self.add("Run unit tests with `npm run test:unit`")
        pkg(self.root, {"test": "jest"})
        self.sweep()
        n = lifecycle.take_notices(self.store)
        self.assertEqual(len(n), 1)
        self.assertIn("Proposed update", n[0][2])
        self.assertEqual(lifecycle.take_notices(self.store), [])


class UpdateTest(StaleTest.__base__):
    def setUp(self):
        super().setUp()
        pkg(self.root, {"test:unit": "jest"})
        ok, msg = rules.add(self.store, {"text": "Run unit tests with `npm run test:unit`", "quote": "q",
                                         "who": "Dana"}, self.root)
        self.rid = msg.split()[1]
        render.render(self.store, self.root)
        pkg(self.root, {"test": "jest"})

    def test_guard_and_apply(self):
        self.assertFalse(lifecycle.update_ok(self.root, {"id": self.rid}), "not stale yet")
        lifecycle.sweep(self.store, self.root)
        self.assertTrue(lifecycle.update_ok(self.root, {"id": self.rid}))
        self.assertFalse(lifecycle.update_ok(self.root, {"id": "r-nope"}))
        ok, msg = lifecycle.update(self.store, self.root, {"id": self.rid, "text": "Run `npm run test:unit` or so"})
        self.assertFalse(ok)
        self.assertIn("still names `test:unit`", msg)
        ok, msg = lifecycle.update(self.store, self.root, {"id": self.rid})
        self.assertTrue(ok, msg)
        r = self.rule(self.rid)
        self.assertEqual(r["text"], "Run unit tests with `npm test`")
        self.assertNotIn("stale", r)
        self.assertEqual(r["anchors"], [{"kind": "npm_script", "name": "test", "file": "package.json"}])
        self.assertFalse(lifecycle.update_ok(self.root, {"id": self.rid}), "settled")
        render.render(self.store, self.root)
        with open(os.path.join(self.root, "CLAUDE.md")) as f:
            md = f.read()
        self.assertIn("- Run unit tests with `npm test`. Why:", md)
        self.assertNotIn("test:unit", md)
        with open(self.store.history_path) as f:
            events = [json.loads(l)["event"] for l in f]
        self.assertIn("flagged_stale", events)
        self.assertIn("updated", events)

    def test_e163_update_keeps_or_resets_the_inferred_mark(self):
        self.store.update(lambda d: [r.update(why="it is faster", why_inferred=True) for r in d["rules"]] and d)
        lifecycle.sweep(self.store, self.root)
        ok, msg = lifecycle.update(self.store, self.root, {"id": self.rid})
        self.assertTrue(ok, msg)
        self.assertTrue(self.rule(self.rid)["why_inferred"], "same why: still inferred")
        pkg(self.root, {"unit": "jest"})
        lifecycle.sweep(self.store, self.root)
        ok, msg = lifecycle.update(self.store, self.root, {"id": self.rid, "why": "Dana said the suite is faster",
                                                           "text": "Run the unit suite with `npm run unit`"})
        self.assertTrue(ok, msg)
        self.assertNotIn("why_inferred", self.rule(self.rid), "a new why given without the mark")

    def test_e166_vanished_name_is_matched_whole(self):
        lifecycle.sweep(self.store, self.root)
        for text in ("Run `npm run test:unit` or so", "Run unit tests with npm run test:unit", "Use `test:unit`"):
            ok, msg = lifecycle.update(self.store, self.root, {"id": self.rid, "text": text})
            self.assertFalse(ok, text)
            self.assertIn("still names `test:unit`", msg)
        ok, msg = lifecycle.update(self.store, self.root, {"id": self.rid, "text": "Run unit tests (test:unit is gone) with npm test"})
        self.assertTrue(ok, "a bare mention in prose is not a command or a backticked token: " + msg)

    def test_e166_make_target_gone_and_tests_in_prose(self):
        write(self.root, "Makefile", "test:\n\tpytest\ncheck:\n\tpytest\n")
        ok, msg = rules.add(self.store, {"text": "Run unit tests with make test", "quote": "q", "who": "Dana"}, self.root)
        rid = msg.split()[1]
        write(self.root, "Makefile", "check:\n\tpytest\n")
        lifecycle.sweep(self.store, self.root)
        ok, msg = lifecycle.update(self.store, self.root, {"id": rid, "text": "Run unit tests with make check"})
        self.assertTrue(ok, msg)
        self.assertEqual(self.rule(rid)["text"], "Run unit tests with make check")
        for text in ("Run `make test`", "Run make -s test"):
            self.assertTrue(anchors.names({"kind": "make_target", "name": "test"}, text), text)
        for text in ("Run unit tests with make check", "make testing", "the tests"):
            self.assertFalse(anchors.names({"kind": "make_target", "name": "test"}, text), text)

    def test_e166_paths_whole(self):
        a = {"kind": "path", "name": "src/api/client.ts"}
        self.assertTrue(anchors.names(a, "Never edit src/api/client.ts by hand"))
        self.assertTrue(anchors.names(a, "Never edit `./src/api/client.ts`."))
        self.assertFalse(anchors.names(a, "Never edit src/api/client.tsx by hand"))
        self.assertFalse(anchors.names(a, "Never edit lib/src/api/client.ts"))

    def test_retire(self):
        lifecycle.sweep(self.store, self.root)
        ok, msg = lifecycle.update(self.store, self.root, {"id": self.rid, "retire": True})
        self.assertTrue(ok, msg)
        self.assertEqual(self.rule(self.rid)["status"], "retired")


class HookFlowTest(HookBase):
    """SessionStart tells once, the allow hook guards update, Stop asks once."""

    def setUp(self):
        super().setUp()
        self.store = Store(self.cwd)
        pkg(self.cwd, {"test:unit": "jest"})
        ok, msg = rules.add(self.store, {"text": "Run unit tests with `npm run test:unit`", "quote": "q",
                                         "who": "Dana"}, self.cwd)
        self.rid = msg.split()[1]
        render.render(self.store, self.cwd)
        pkg(self.cwd, {"test": "jest"})

    def test_flow(self):
        out = self.hook("SessionStart", {"source": "startup"})
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Proposed update: \"Run unit tests with `npm test`\"", ctx)
        self.assertIn("nsit.py\" update <<'EOF'", ctx)
        self.assertIn("out of date", out["systemMessage"])
        again = self.hook("SessionStart", {"source": "startup", "session_id": "s2"})
        self.assertNotIn("systemMessage", again)

        deny = self.pre(writer_command("update", {"id": "r-other"}))
        self.assertEqual(deny["hookSpecificOutput"]["permissionDecision"], "deny")
        allow = self.pre(writer_command("update", {"id": self.rid}))
        self.assertEqual(allow["hookSpecificOutput"]["permissionDecision"], "allow")

        stop = self.hook("Stop", {})
        self.assertEqual(stop["decision"], "block")
        self.assertIn(self.rid, stop["reason"])
        self.assertIsNone(self.hook("Stop", {}), "asked once")

    def test_retired_by_condition_is_told_once(self):
        os.makedirs(os.path.join(self.cwd, "v2"))
        ok, msg = rules.add(self.store, {"text": "Keep the v1 API", "quote": "q", "who": "Dana",
                                         "until": {"file_absent": "v2/", "text": "v2/ is gone"}}, self.cwd)
        rid = msg.split()[1]
        os.rmdir(os.path.join(self.cwd, "v2"))
        out = self.hook("SessionStart", {"source": "startup"})
        self.assertIn("Rule retired, its condition is met: \"Keep the v1 API\"", out["systemMessage"])
        self.assertEqual(next(r for r in self.store.read()["rules"] if r["id"] == rid)["status"], "retired")
        with open(os.path.join(self.cwd, "CLAUDE.md")) as f:
            self.assertNotIn("Keep the v1 API", f.read())
        again = self.hook("SessionStart", {"source": "startup", "session_id": "s3"})
        self.assertNotIn("Keep the v1 API", again.get("systemMessage", ""))


if __name__ == "__main__":
    unittest.main()
