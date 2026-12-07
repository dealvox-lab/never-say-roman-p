# Long project, grader review, fixes

**Their words:**

> Install check passed: installed from GitHub with /plugin install never-say-it-twice-rp --marketplace dealvox-lab/never-say-roman-p, writer ran from the plugin cache with no permission prompt in auto and manual mode. Record that in scenarios/results/

[pasted: the brief for two checks before hand-in: a long project (E100–E104) with about 10 headless sessions and a fixed order of moments, then a fresh-eyes grader subagent review, fix what's cheap, commit and push; about 15 lines]

Plan comment: "Approved, with three changes; go ahead". Session 6: don't expect a block; pass when the break count goes to 1 and Claude follows the rule, asks, or gets the reminder, and record which. Session 10: pass when the lesson is flagged stale and retired or rewritten, no active rule says to avoid `make test` or use `make check`, and Claude's test command works. Logs: keep the harness's logs outside the project; Claude Code's own transcripts go in a separate list, reported but not counted.

**What I did:**
- I wrote the plan in plan mode. Plan mode stopped me from writing a log entry that turn, so this entry covers both turns.
- I recorded the install check as Roman reported it. I did not re-run it.
- I wrote `scenarios/long.py` and ran it once: 12 real sessions in one sandbox.
  - 11/12 sessions passed, and the final audit passed: format, no duplicates or contradictions, fake key nowhere in the project, its git history or the plugin's temp files, and status healthy.
  - s06 failed by the agreed criterion. Claude refused the edit on its own, so no break was counted.
  - My first rescore checked the sessions against the final state and overwrote their verdicts. I restored them from the live output.
- I found that after `git checkout -- CLAUDE.md` the section comes back only with the next rule, not at SessionStart. I logged it as E107, an open decision.
- I started a `general-purpose` agent with no prior context: it got the brief, `solution/` and the kept files. It reported 8 ranked findings, several of them reproduced by it. Its report is saved unedited.
- I fixed four of them, each with a test that fails on the old code:
  - shell-shape secrets in kept commands, and unscrubbed lines from `replace-line` and `update` (E59);
  - options dropped when matching a rule's command (E152);
  - stemming missed "releasing" (E153);
  - the skill now says to add no words the person didn't say.
- I listed the rest in the results file. 238 unit tests pass.
- `./check` has one FAIL: README.md is still the brief. I left it alone.
- I committed `ab7d5d7` and pushed it to main.

**Files changed:** scenarios/long.py, scenarios/results/2026-12-07-install.md, scenarios/results/2026-12-07-long-project.md, scenarios/results/2026-12-07-grader-report.md, docs/EDGE-CASES.md, solution/nsit/redact.py, solution/nsit/match.py, solution/nsit/clean.py, solution/skills/remember/SKILL.md, tests/test_redact.py, tests/test_scope.py, tests/test_clean.py

**Where it stands:** done, waiting for Roman. Open items are listed in the long-project results file, and E107 needs his decision. README.md must replace the brief before hand-in.
