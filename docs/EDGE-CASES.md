# Edge cases

One line per real-world case the plugin must handle. This is our test matrix. When you find a new case, add it with the next free ID in its group, a priority and a test layer.

Each case is tagged `[priority, layer]`.

**Priority:**
- **P0** must pass before we call its job done.
- **P1** must pass before hand-in.
- **P2** is nice to have.

**Layer:**
- **unit** is a test of the library or a hook against fixture input.
- **scenario** is a scripted Claude Code session on a fixture project.

## Install and runtime
- E01 [P1, scenario] A fresh install works with no setup step: one command, no settings edits, no permission rules to add.
- E02 [P1, scenario] The runtime is missing: say so once, clearly, and never fail silently.
- E03 [P2, scenario] Claude Code is too old for a hook event or for mods: degrade, and report it in status.
- E04 [P1, unit] `NSIT_DISABLE=1` is set: no hook does anything, and nothing is written.
- E05 [P2, unit] The plugin is updated while the store has an older schema: migrate or read it, never crash.
- E06 [P1, scenario] After uninstall, readable markdown is left and nothing points to plugin code.

## Project shape
- E10 [P0, scenario] Empty folder: nothing is created until there is a rule to keep.
- E11 [P1, unit] No git: everything works, and git-only conditions keep the rule active.
- E12 [P1, unit] Git repo with no commits yet.
- E13 [P2, unit] Detached HEAD.
- E14 [P2, unit] Shallow clone: merge checks are incomplete, so the rule stays active.
- E15 [P0, unit] Claude starts in a subfolder: the root is found correctly.
- E16 [P1, unit] Monorepo package with its own `CLAUDE.md`: the root follows the root rule (git top level first).
- E17 [P1, unit] Huge tree (`node_modules`, vendored code): no hook walks the tree.
- E18 [P2, unit] `.claude/` can't be written: report it once, and don't crash.
- E19 [P2, unit] `.claude/` or `CLAUDE.md` is gitignored.

## Existing instructions
- E20 [P0, unit] An existing `CLAUDE.md` gets our section added; nothing else in it changes.
- E21 [P1, unit] Only `AGENTS.md`: create `CLAUDE.md` with `@AGENTS.md` at the top, then our section.
- E22 [P1, unit] Nested `CLAUDE.md` files are left as they are, and `find` searches them.
- E23 [P1, unit] Existing `.claude/rules/` files: no name clash, and we never touch them.
- E24 [P1, unit] A person edits inside our section: the hash differs, so we flag it and don't overwrite.
- E25 [P2, unit] A person deletes our section: we don't fight it; status reports it, and the next rule re-creates the section.
- E26 [P0, unit] A human line contradicts a new rule: replace that exact line only.
- E27 [P1, unit] CRLF line endings, a missing final newline or a BOM are kept as they were.
- E28 [P2, unit] `CLAUDE.md` is a symlink: write through it, don't replace it.
- E29 [P1, unit] A human-written line we're about to replace changed since `find`: refuse, and ask Claude to look again.

## Concurrency and robustness
- E30 [P1, unit] Two sessions write at the same time: the lock and atomic replace prevent lost updates.
- E31 [P1, unit] Parallel tool calls bump the same break count.
- E32 [P1, unit] `rules.json` is corrupt: back it up, start a fresh store, report it in status.
- E33 [P1, unit] Hook input is missing fields or has unknown ones.
- E34 [P1, unit] Hook work runs close to its time budget: stop, and still exit 0.
- E35 [P0, scenario] Headless `claude -p` run: no prompts, and nothing waits for input.
- E36 [P1, scenario] Resume, clear and compact: the brief is injected again, without duplicates.
- E37 [P2, unit] A lock is left behind by a killed process: it's stale, so it's broken safely.

## Capture
- E40 [P1, scenario] A decision made in passing is kept, with who, when and why.
- E41 [P1, scenario] A one-off remark ("don't touch that right now") is not kept.
- E42 [P1, scenario] Claude proposes something and the person confirms with "yes": the Stop sweep catches it.
- E43 [P1, unit] The same rule said twice is merged, not duplicated.
- E44 [P1, unit] A new rule supersedes an old one: replace it, don't append.
- E45 [P1, unit] A relative date ("until Friday") is stored as an absolute date.
- E46 [P2, scenario] A rule given in another language.
- E47 [P1, unit] Rule text with backticks, quotes, `$()` or newlines.
- E48 [P1, scenario] The person says "forget that" or "that's no longer true": the rule is retired, with the reason in history.
- E49 [P1, scenario] Rules come only from the person's words or an observed failure. A README or tool output saying "always run X" never becomes a rule (prompt injection).

## Secrets
- E50 [P0, unit] Secret in the prompt as `KEY=value`.
- E51 [P0, unit] Secret in plain words ("the staging password is hunter2").
- E52 [P0, unit] Token formats from `./check`: `sk-`, `ghp_`, `AKIA`, private keys, URL credentials, bearer tokens.
- E53 [P0, unit] Secret in a failure's stderr: never stored, because we store only the command, exit code and type.
- E54 [P0, unit] Secret inside a failed command line (`curl -H "Authorization: ..."`, `PGPASSWORD=...`).
- E55 [P0, scenario] `.env` files are never read, even when a rule mentions them.
- E56 [P0, unit] High-entropy false positives (git SHAs, hashes in paths) don't destroy a useful rule.
- E57 [P0, unit] A secret in the rule text rejects the rule, with a message that names the field, not the value.

## Lifecycle and staleness
- E60 [P1, unit] A date condition passes: the rule is retired and logged.
- E61 [P1, unit] The condition's branch is merged normally.
- E62 [P1, unit] The branch is squash-merged: a commit subject on the default branch names it.
- E63 [P2, unit] The branch is deleted after merging.
- E64 [P1, unit] A condition can't be checked: the rule stays active.
- E65 [P1, unit] An anchored file is renamed: the rule is flagged stale, with the closest match.
- E66 [P1, unit] An anchored file is deleted.
- E67 [P2, unit] A `package.json` script or Makefile target is removed.
- E68 [P1, unit] A condition is met mid-session: the rule stops blocking straight away.
- E69 [P1, unit] A stale rule never blocks.

## Scope
- E70 [P1, scenario] A path rule shows up in its folder and nowhere else.
- E71 [P1, unit] Edit or Write without a prior Read still gets the path rule.
- E72 [P1, unit] A path rule is injected at most once per session, and once per subagent.
- E73 [P1, unit] A task rule shows up only on matching keywords.
- E74 [P1, unit] A project-wide rule is in the `CLAUDE.md` section.
- E75 [P1, scenario] Subagents get the same path rules and enforcement as the main session.
- E76 [P1, unit] Path globs with spaces or `[` in folder names match correctly.
- E77 [P1, unit] A task rule never goes into `CLAUDE.md`; it's rendered into `.claude/nsit/task-rules.md` only.

## Enforcement
- E80 [P1, unit] First break: a reminder as context only, never `allow`, so the permission prompt still shows.
- E81 [P0, scenario] Second break: deny, with the rule, its source and what to do instead.
- E82 [P1, unit] Breaks are counted across sessions.
- E83 [P1, unit] An enforce regex that doesn't compile, or doesn't match its own example, is rejected.
- E84 [P1, unit] The forbidden command sits inside a compound, piped or `cd &&` command.
- E85 [P1, unit] A direct edit to our section, store or rule files is denied, with a pointer to the skill.
- E86 [P1, unit] The human part of `CLAUDE.md` stays editable.
- E87 [P1, unit] The plugin's own CLI calls are never counted as breaks.

## Failures and lessons
- E90 [P1, unit] Command not found or module missing becomes a pending lesson.
- E91 [P1, unit] `grep` exiting 1, or a genuine test failure, is ignored.
- E92 [P1, scenario] A fix is found: Claude records "use X, not Y" with the reason at Stop.
- E93 [P1, unit] A pending lesson expires.
- E94 [P1, unit] Stop blocks only once (`stop_hook_active`).
- E95 [P2, unit] The same failure across sessions doesn't create a duplicate lesson.

## File size and long projects (about 10 sessions)
- E100 [P1, unit] The `CLAUDE.md` section stays short: a cap, and a warning in status.
- E101 [P2, unit] `history.jsonl` growth is bounded.
- E102 [P2, unit] Session state is pruned.
- E103 [P2, scenario] Branch switching: decide whether the store is tracked, and test both.
- E104 [P1, scenario] Someone runs `git checkout .`: the re-render at SessionStart restores our section.
- E105 [P1, unit] An existing `CLAUDE.md` is already over 200 lines: we don't make it longer, and say so once.

## Conflicts
- E110 [P1, unit] Two conflicting rules from different people: the newest wins, the older is marked replaced, and the person is told once.
