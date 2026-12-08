**Their words:**

First, check docs/EDGE-CASES.md and the results files for duplicate IDs. The grader fixes used E152 and E153, and the requirements work added E152–E156. Renumber the later ones to the next free numbers, and update every reference (the results files, DESIGN.md, test names and comments)

Then, read CLAUDE.md, docs/DESIGN.md and scenarios/results/2026-12-07-long-project.md (open list) plus 2026-12-07-grader-report.md. Fix these below, in this order, with unit tests. Commit and push

1. Staleness for human-written lines (open item 2, the brief's main stale case). At SessionStart, bounded as now, check the backticked spans in human lines of CLAUDE.md and .claude/rules/*.md that look like a path, a package.json script or a Makefile target, and that don't exist now. Flag a line only when there's a strong closest match (a git rename, or a similar script or target name). With no match, stay silent: it may be a file still to be created. Report it once per line hash, with evidence and a proposed new line. Claude applies it with replace-line (the person accepts every proposal). One scenario: an existing CLAUDE.md line "Run unit tests with npm run test:unit"; the harness renames the script to test. Pass: flagged, replaced in place, the file no longer. 3 runs.
2. Write enforce for existing files only (open item 1). Add a mode to the Write enforce spec: "existing" matches only files that already exist. The written-rule parser uses it for edit, modify and change. The skill uses it for "never edit…" rules. Unit tests: "Never edit db/migrations/" allows a new migration and denies editing 001 on the second break.
3. Why: the skill takes the reason from the person's words or the immediate context when one is clearly there, written as Why (inferred): …. It asks a one-line question only in an interactive session when nothing is there, and writes Why: not stated only as a last resort. Update the line format in DESIGN.md.

4. Text-only until (open item 3): accept until as text when it can't be checked in code. Render it (Until: PR 42 lands.), never retire it automatically, and list such rules once in the SessionStart brief, so Claude can ask whether the condition is met. Retire when the person says so.

5. E107: SessionStart restores a missing section from the store, and says once "restored N kept rules to CLAUDE.md; say 'forget …' to drop one".

Also: task lines don't repeat their When (strip a leading "When …," from the text, or drop the suffix if the text already starts with it). Session 6 of the long project: record it as "pass, rule followed without the plugin's reminder; reminder path covered by unit tests", so 12/12.

Put the rest of the open list into a "Known limits" section of DESIGN.md: shell writes and sh -c, squash merges with PR titles, the cue coverage, the four failure signatures, the SessionStart budget on very large repos.

**What I did:**

- I renamed the duplicate IDs. The requirements work's E152 is now E157 and its E153 is now E158, in EDGE-CASES, DESIGN and the test names and docstring in test_health. The grader IDs keep E152 and E153, and the results files only referred to those. E154–E156 didn't clash, so I left them as they were.
- Item 1: I added `nsit/stale_lines.py` and hooked it into SessionStart (0.75 s, at most 4 git lookups) and into the `check` dry run. It flags a line only on a git rename or a strong script or target match. It reports each line once per line hash; the marker is in the temp health file, so nothing is created in the project. Unit tests are E159–E161. I added a `stale-human` scenario that runs two turns, with the second turn accepting the proposal.
- I ran that scenario 3 times. The first checker said 3/3, but in 2 runs Claude had chained a `sed` after EOF, the writer was blocked, and Claude edited the line by hand. Re-scored strictly, that was 1/3. I fixed it: SessionStart now gives a ready replace-line command, replace-line drops a list marker in `text`, and the checker requires a `line_replaced` event. A fresh set of 3 runs passed 3/3. Results are in scenarios/results/2026-12-08-stale-human.md.
- Item 2: I added Write enforce `"mode": "existing"`. The parser uses it after edit, modify and change, and the skill uses it for never-edit rules. Unit tests are E162, for a human line and for a kept rule.
- Item 3: I added a `why_inferred` flag, rendered as "Why (inferred): …", and kept through replace-line and update. I updated the skill's why steps and the DESIGN line format (E163). I did not touch the line-format line in CLAUDE.md.
- Item 4: I added text-only `until`. It is rendered, never retired by code, listed in every SessionStart brief (context only, at most 10), and ended through retire. The skill no longer drops such ends (E164).
- Item 5: render now restores a section we wrote when it is gone, and says once "restored N kept rule(s)…". E25 and E107 are updated (E107 is now P0, unit).
- A task line now says its "When" only once, done at render time (E165). Long project s06 is recorded as a pass, so 12/12, and I updated the open list's status. I wrote the Known limits section in DESIGN and added retire keeping no quote to it.
- While testing I found that `update` checks for the vanished name as a substring ("tests" contains `test`). I logged it as E166 and did not fix it.
- I committed and pushed after each item: 07e6104, 068f41e, 1eff945, 93ac820, c71a49a, 4ec8d87, 5a3632f, plus the commit with the results. 281 unit tests pass. `./check` passes everything except README, which still starts as the challenge brief, as it did before.

**Files changed:** solution/nsit/{stale_lines.py (new), anchors.py, hooks.py, cli.py, enforce.py, written.py, rules.py, render.py, lifecycle.py, conditions.py, clean.py}, solution/skills/remember/SKILL.md, tests/{test_stale_lines.py (new), test_enforce.py, test_render.py, test_clean.py, test_stale.py, test_conditions.py, test_hooks.py, test_health.py}, scenarios/run.py, scenarios/results/2026-12-07-long-project.md, scenarios/results/2026-12-08-stale-human.md (new), docs/DESIGN.md, docs/EDGE-CASES.md

**Where it stands:** Done. Everything is pushed to main. Still open: E166, and the README FAIL in `./check`, which came before this work.
