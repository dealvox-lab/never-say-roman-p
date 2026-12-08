# Stale scenario after the chained-writer fix (E170), 2026-12-08

`python3 scenarios/run.py stale --runs 3`, plugin at 5ed79e3: **3/3 PASS**.

In every run Claude ran `cat package.json`, then `npm test`, then the `update` writer on its own in a separate
Bash call. The rule was updated to "Run the unit tests with `npm test`" through the writer, and the CLAUDE.md line
was re-rendered. No run chained the writer with another command, so the new deny was never hit in these runs.

Note: the harness runs with `--permission-mode acceptEdits`, not auto mode, so it doesn't reproduce the
auto-mode denial seen in the demo recording; E170's unit tests cover the deny itself.
