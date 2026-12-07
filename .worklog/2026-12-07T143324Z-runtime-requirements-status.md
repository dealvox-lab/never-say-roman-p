**Their words:**

Also,  list the runtime requirements in the README's "How to install" section, and catch missing requirements in hooks so the plugin fails gracefully:

Claude Code version: find out what Claude Code does with a hook event it doesn't know (an older version without PostToolUseFailure or SubagentStart). Check the docs or the installed bundle; don't guess. If an unknown event could stop the plugin from loading, say so, and we'll state a minimum version. Either way, record the version we tested on (2.1.336).
git missing or not a repo: status shows "git: not available, git-based conditions stay active", and the brief says it once per project, not every session.
Unwritable .claude/: the first failed write tells the person once ("never-say-it-twice can't write to .claude/ here, so nothing will be kept"). status shows it.
Internal errors: still exit 0, but write the error type (no data) to the temp folder. The next SessionStart says once "never-say-it-twice hit N internal errors last session; run /never-say-it-twice-rp:status".
A status command: /never-say-it-twice-rp:status, a small skill or command that runs nsit.py status and shows the result. Read-only, so it goes through the allow hook.
A Requirements block for the README's install section: Claude Code (tested version, minimum if any), macOS or Linux, python3 3.8+ (on macOS, from the developer tools that git needs), git optional, and what happens when each is missing.

Unit tests for 2–5, plus an edge-case line each. Commit and push.

**What I did:**

- The session was in plan mode, so I planned first and they approved the plan. I couldn't write a log entry during planning; this entry covers both turns.
- **Unknown hook events (checked in the installed Claude Code bundles, not guessed):**
  - 2.1.286 and 2.1.336 both already know PostToolUseFailure and SubagentStart.
  - Both ignore an unknown event key one entry at a time ("unknown hook event; entry ignored") and load the rest.
  - `claude plugin validate` (2.1.337), run on a copy with a made-up event, warns "entry ignored at runtime" and passes.
  - So no minimum version is needed. I couldn't check builds older than 2.1.286. The README records 2.1.336 as the tested version.
- **health.py:** I added it. It keeps once-per-project notices and internal error counts (exception type only) in the temp folder, and the session prune now leaves that file alone.
- **No git:** status shows the git line, and the brief says it once per project.
- **Unwritable `.claude/`:** the first failed hook write tells the person once, the writer rejects it without a traceback, and status lists it as a problem.
- **Internal errors:** a hook still exits 0 and records only the error type. The next SessionStart says once how many there were. The script also exits 0 in hook mode if its import fails.
- **Status command:** I added a `status` skill (/never-say-it-twice-rp:status). The allow hook now accepts the exact read-only `python3 "<script>" status` line, and the brief gives that line.
- **Docs:** I added a "How to install" section with a Requirements table to the README; the rest is still the challenge brief. Notes went into DESIGN.md, plus edge cases E152–E156 (E156 is P0, in the write-path row).
- **Tests:** I wrote them. All 253 pass, and I also ran status by hand in a non-git folder and a read-only one.
- **./check:** one FAIL, "README.md: still the challenge brief". It was already failing before this change.
- **Commit:** committed as ec395ef and pushed.

**Files changed:**

- README.md
- docs/DESIGN.md
- docs/EDGE-CASES.md
- solution/nsit/health.py (new)
- solution/nsit/allow.py
- solution/nsit/cli.py
- solution/nsit/hooks.py
- solution/nsit/session.py
- solution/scripts/nsit.py
- solution/skills/status/SKILL.md (new)
- tests/test_allow.py
- tests/test_health.py (new)
- .worklog/2026-12-07T143324Z-runtime-requirements-status.md

**Where it stands:**

Done and pushed. The README beyond the install section is still the challenge brief, so ./check still fails on it until the README is rewritten.
