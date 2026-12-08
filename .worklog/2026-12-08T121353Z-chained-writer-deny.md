**Their words:**

The demo recording found a job-2 failure. In the stale step, Claude ran the writer and make test in one Bash call: the heredoc writer command, then make test after the closing EOF. The allow hook gave no decision (correct), auto mode denied the call, Claude didn't retry, and the stale rule was never retired. 

Fix: when a Bash command contains our exact writer shape but has anything else before it or after the closing EOF, deny with a reason that tells Claude what to do: "never-say-it-twice: run the writer command on its own, exactly as given, in one Bash call; then run the other command separately." A deny grants nothing, so it's safe. Also add "Run it alone; don't chain other commands" to the skill and to every notice that hands Claude a writer command.

Unit tests: writer plus make test on the next line → deny with that guidance; writer plus && make test → deny; the plain writer alone → allow; unrelated commands → no decision. Then re-run the stale scenario 3 times if usage allows. Commit and push

**What I did:**

- I added `allow.chained()`, which finds our exact writer or status command (own script path, allowed subcommand, a body that parses, closing EOF) with anything else before it, on its head line, or after the closing EOF. When it finds one, PreToolUse denies with the guidance they gave, word for word. Exact writer calls are still allowed, and other commands still get no decision.
- I added "Run it alone; don't chain other commands" to the SessionStart writer and status lines, the stale-rule update help, the lesson Stop notice, the stale-line apply help, and both skills (remember and status).
- I added unit tests for the cases they listed, plus a prefix (`cd x && …`), chained status, look-alike paths, and a check that every notice carries the phrase. I updated one existing status-line test to the new wording. All 305 tests and ./check passed. I committed and pushed (5ed79e3).
- I added E170 (P0, unit) to docs/EDGE-CASES.md and the write-path P0 row, and updated E120/E127 from "no decision" to "never allow".
- I ran the stale scenario 3 times: 3/3 passed. Claude ran the writer alone each time, so the deny never fired there. The harness uses acceptEdits, not auto mode. I recorded this in scenarios/results/2026-12-08-stale-chained.md.

**Files changed:** solution/nsit/allow.py, solution/nsit/hooks.py, solution/nsit/lifecycle.py, solution/nsit/lessons.py, solution/nsit/stale_lines.py, solution/skills/remember/SKILL.md, solution/skills/status/SKILL.md, tests/test_allow.py, tests/test_hooks.py, tests/test_health.py, docs/EDGE-CASES.md, scenarios/results/2026-12-08-stale-chained.md

**Where it stands:** done; committed and pushed. The scenario runs don't reproduce the auto-mode denial itself, so a re-recorded demo is the real check.
