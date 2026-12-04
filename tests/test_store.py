import json
import os
import subprocess
import sys
import tempfile
import unittest

from _util import SOLUTION

from nsit import root as rootmod
from nsit.store import Store

_INCREMENT = r"""
import sys
sys.path.insert(0, sys.argv[1])
from nsit.store import Store
s = Store(sys.argv[2])
def bump(d):
    d["counter"] = d.get("counter", 0) + 1
    return d
for _ in range(int(sys.argv[3])):
    s.update(bump, timeout=30)
"""


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_two_writers_lose_nothing(self):
        procs = [
            subprocess.Popen([sys.executable, "-c", _INCREMENT, SOLUTION, self.root, "100"])
            for _ in range(2)
        ]
        for p in procs:
            self.assertEqual(p.wait(timeout=120), 0)
        self.assertEqual(Store(self.root).read()["counter"], 200)

    def test_no_temp_files_left(self):
        s = Store(self.root)
        for i in range(5):
            s.update(lambda d: dict(d, n=i))
        leftovers = [f for f in os.listdir(s.dir) if f.startswith(".tmp-")]
        self.assertEqual(leftovers, [])

    def test_empty_project_creates_nothing_until_a_write(self):  # E10
        s = Store(self.root)
        self.assertEqual(s.read()["rules"], [])
        self.assertFalse(s.is_corrupt())
        self.assertEqual(os.listdir(self.root), [])
        s.update(lambda d: d)
        self.assertTrue(os.path.isfile(s.rules_path))

    def test_corrupt_file_is_moved_aside(self):  # E32
        s = Store(self.root)
        os.makedirs(s.dir)
        with open(s.rules_path, "w") as f:
            f.write("{not json")
        self.assertTrue(s.is_corrupt())
        self.assertEqual(s.read()["rules"], [])
        s.update(lambda d: dict(d, ok=True))
        backups = [f for f in os.listdir(s.dir) if f.startswith("rules.json.bak-")]
        self.assertEqual(len(backups), 1)
        with open(s.rules_path) as f:
            self.assertTrue(json.load(f)["ok"])

    def test_every_write_is_scrubbed(self):
        s = Store(self.root)
        secret = "hunter2x"
        s.update(lambda d: dict(d, rules=[{"text": "the staging password is " + secret}]))
        s.append_history({"event": "added", "quote": "PGPASSWORD=" + secret})
        for path in (s.rules_path, s.history_path):
            with open(path) as f:
                self.assertNotIn(secret, f.read())


class RootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_git_top_level_from_a_subfolder(self):  # E15
        subprocess.run(["git", "init", "-q", self.base], check=True)
        sub = os.path.join(self.base, "pkg", "src")
        os.makedirs(sub)
        self.assertEqual(rootmod.project_root(sub), self.base)

    def test_nearest_claude_md_without_git(self):
        proj = os.path.join(self.base, "proj")
        sub = os.path.join(proj, "a", "b")
        os.makedirs(sub)
        open(os.path.join(proj, "CLAUDE.md"), "w").close()
        self.assertEqual(rootmod.project_root(sub), proj)

    def test_falls_back_to_cwd(self):
        sub = os.path.join(self.base, "x")
        os.makedirs(sub)
        self.assertEqual(rootmod.project_root(sub), sub)


if __name__ == "__main__":
    unittest.main()
