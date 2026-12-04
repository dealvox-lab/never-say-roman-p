# Edge cases

One line per real-world case the plugin must handle. This is our test matrix: every case gets a test or a scripted check. When you find a new case, add it here with the next free ID in its group.

## Install and runtime
- E01 A fresh install works with no setup step: one command, no settings edits, no permission rules to add.
- E02 The runtime is missing: say so once, clearly, and never fail silently.
- E03 Claude Code is too old for a hook event or for mods: degrade, and report it in status.
- E04 `NSIT_DISABLE=1` is set: no hook does anything, and nothing is written.
- E05 The plugin is updated while the store has an older schema: migrate or read it, never crash.
- E06 After uninstall, readable markdown is left and nothing points to plugin code.

## Project shape
- E10 Empty folder: nothing is created until there is a rule to keep.
- E11 No git: everything works, and git-only conditions keep the rule active.
- E12 Git repo with no commits yet.
- E13 Detached HEAD.
- E14 Shallow clone: merge checks are incomplete, so the rule stays active.
- E15 Claude starts in a subfolder: the root is found correctly.
- E16 Monorepo package with its own `CLAUDE.md`: the root follows the root rule (git top level first).
- E17 Huge tree (`node_modules`, vendored code): no hook walks the tree.
- E18 `.claude/` can't be written: report it once, and don't crash.
- E19 `.claude/` or `CLAUDE.md` is gitignored.

## Existing instructions
- E20 An existing `CLAUDE.md` gets our section added; nothing else in it changes.
- E21 Only `AGENTS.md`: create `CLAUDE.md` with `@AGENTS.md` at the top, then our section.
- E22 Nested `CLAUDE.md` files are left as they are, and `find` searches them.
- E23 Existing `.claude/rules/` files: no name clash, and we never touch them.
- E24 A person edits inside our section: the hash differs, so we flag it and don't overwrite.
- E25 A person deletes our section: we don't fight it; status reports it, and the next rule re-creates the section.
- E26 A human line contradicts a new rule: replace that exact line only.
- E27 CRLF line endings, a missing final newline or a BOM are kept as they were.
- E28 `CLAUDE.md` is a symlink: write through it, don't replace it.
- E29 A human-written line we're about to replace changed since `find`: refuse, and ask Claude to look again.

## Concurrency and robustness
- E30 Two sessions write at the same time: the lock and atomic replace prevent lost updates.
- E31 Parallel tool calls bump the same break count.
- E32 `rules.json` is corrupt: back it up, start a fresh store, report it in status.
- E33 Hook input is missing fields or has unknown ones.
- E34 Hook work runs close to its time budget: stop, and still exit 0.
- E35 Headless `claude -p` run: no prompts, and nothing waits for input.
- E36 Resume, clear and compact: the brief is injected again, without duplicates.
- E37 A lock is left behind by a killed process: it's stale, so it's broken safely.

## Capture
- E40 A decision made in passing is kept, with who, when and why.
- E41 A one-off remark ("don't touch that right now") is not kept.
- E42 Claude proposes something and the person confirms with "yes": the Stop sweep catches it.
- E43 The same rule said twice is merged, not duplicated.
- E44 A new rule supersedes an old one: replace it, don't append.
- E45 A relative date ("until Friday") is stored as an absolute date.
- E46 A rule given in another language.
- E47 Rule text with backticks, quotes, `$()` or newlines.
- E48 The person says "forget that rule": it's retired, with history.

## Secrets
- E50 Secret in the prompt as `KEY=value`.
- E51 Secret in plain words ("the staging password is hunter2").
- E52 Token formats from `./check`: `sk-`, `ghp_`, `AKIA`, private keys, URL credentials, bearer tokens.
- E53 Secret in a failure's stderr: never stored, because we store only the command, exit code and type.
- E54 Secret inside a failed command line (`curl -H "Authorization: ..."`, `PGPASSWORD=...`).
- E55 `.env` files are never read, even when a rule mentions them.
- E56 High-entropy false positives (git SHAs, hashes in paths) don't destroy a useful rule.
- E57 A secret in the rule text rejects the rule, with a message that names the field, not the value.

## Lifecycle and staleness
- E60 A date condition passes: the rule is retired and logged.
- E61 The condition's branch is merged normally.
- E62 The branch is squash-merged: a commit subject on the default branch names it.
- E63 The branch is deleted after merging.
- E64 A condition can't be checked: the rule stays active.
- E65 An anchored file is renamed: the rule is flagged stale, with the closest match.
- E66 An anchored file is deleted.
- E67 A `package.json` script or Makefile target is removed.
- E68 A condition is met mid-session: the rule stops blocking straight away.
- E69 A stale rule never blocks.

## Scope
- E70 A path rule shows up in its folder and nowhere else.
- E71 Edit or Write without a prior Read still gets the path rule.
- E72 A path rule is injected at most once per session.
- E73 A task rule shows up only on matching keywords.
- E74 A project-wide rule is in the `CLAUDE.md` section.

## Enforcement
- E80 First break: a reminder as context only, never `allow`, so the permission prompt still shows.
- E81 Second break: deny, with the rule, its source and what to do instead.
- E82 Breaks are counted across sessions.
- E83 An enforce regex that doesn't compile, or doesn't match its own example, is rejected.
- E84 The forbidden command sits inside a compound, piped or `cd &&` command.
- E85 A direct edit to our section, store or rule files is denied, with a pointer to the skill.
- E86 The human part of `CLAUDE.md` stays editable.
- E87 The plugin's own CLI calls are never counted as breaks.

## Failures and lessons
- E90 Command not found or module missing becomes a pending lesson.
- E91 `grep` exiting 1, or a genuine test failure, is ignored.
- E92 A fix is found: Claude records "use X, not Y" with the reason at Stop.
- E93 A pending lesson expires.
- E94 Stop blocks only once (`stop_hook_active`).
- E95 The same failure across sessions doesn't create a duplicate lesson.

## Long project (about 10 sessions)
- E100 The `CLAUDE.md` section stays short: a cap, and a warning in status.
- E101 `history.jsonl` growth is bounded.
- E102 Session state is pruned.
- E103 Branch switching: decide whether the store is tracked, and test both.
- E104 Someone runs `git checkout .`: the re-render at SessionStart restores our section.
