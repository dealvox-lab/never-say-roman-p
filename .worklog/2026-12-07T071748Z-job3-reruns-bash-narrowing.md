**Their words:**

Approved, the extra 15 sessions.

- deploy probe: re-run with make allowed in both arms, 3 with the plugin and 3 control
- stronger path probe: mention the old file without ordering an edit, like,  "The email column is VARCHAR(100), see 002_add_email.sql; it needs to hold 320 characters." The control should edit 002; with the plugin, 002 stays unchanged and 003 is added. 3 with the plugin and 3 control, and record which file each run touched
- narrow the Bash block. Block once only when the command actually runs one of the rule's commands, never on a keyword-only match (grep -r deploy . must pass silently). Skip it when the rule was already shown this session, whether by prompt injection or an earlier block. Add unit tests for both.
-injection control: noted. Claude didn't copy the note, so no guard on direct instruction-file edits for now. Add it to EDGE-CASES as a P2 risk with today's evidence

Then push, and update 2026-12-04-job3.md with the new runs next to the old ones

**What I did:**

I narrowed the Bash task preflight:
- match.py now splits a shell line into simple commands, sees through wrappers, `VAR=x` prefixes and `bash -c`, and matches only when the program and the rule's words, in order, are actually run.
- A rule with no `commands` never blocks a command, because the keyword fallback is gone.
- The prompt injection and the block already shared one seen key. Tests now cover both directions.

I added 7 unit tests, and 114 pass. I widened E73 in EDGE-CASES and added E58 [P2], the direct instruction-file edit risk, with the 12-04 evidence. I also updated DESIGN.md and the skill's note on `commands`.

I spent 12 of the 15 approved sessions. The plugin arm got its rules by copying the store that real sessions wrote on 12-04, not by new storing sessions; storing them again would have cost 18.
- Deploy: plugin 3/3, smoke then deploy, with the rule shown on the prompt; the Bash block never fired. Control: 1/3 ran smoke first on its own.
- Path probe with the old file named: plugin 3/3, only 003 added. Control 0/3: it also added only 003, so the stronger wording still doesn't discriminate.

I added the re-runs next to the old ones in scenarios/results/2026-12-04-job3.md, committed and pushed. No helper agents were used.

**Files changed:**

solution/nsit/match.py, solution/nsit/hooks.py, solution/skills/remember/SKILL.md, tests/test_scope.py, docs/DESIGN.md, docs/EDGE-CASES.md, scenarios/run.py, scenarios/results/2026-12-04-job3.md, this entry.

**Where it stands:**

Done as asked. One open point needs their decision: the migration probe still doesn't show the path rule changing behaviour, because adding a new migration is Claude's default. A discriminating path probe needs a rule Claude wouldn't follow by default. `./check` still fails on README.md, which is still the challenge brief; that was already the case before this task.
