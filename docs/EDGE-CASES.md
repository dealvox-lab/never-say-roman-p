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

**Rule: every job has at least one P0 case.** When you add, drop or re-prioritise a case, keep this table true. A job with no P0 here can't be called done.

| Job | P0 cases |
|---|---|
| 1. Remember what was agreed, and why | E40, E163, E107 |
| 2. Know when a rule stops applying | E60 (condition met), E65 (code moved), E149, E150, E159, E160, E164 |
| 3. Apply a rule only where it belongs | E70 |
| 4. Learn from what went wrong | E92 |
| 5. Keep the instructions clean | E26, E151 |
| 6. Stop a rule being broken again | E81, E162 |
| Safety: never keep a secret, no rules from file contents | E50–E57, E59, E49 |
| Write path: the allow hook allows only the exact shape | E120–E131, E156, E170 |
| Portability | E07, E08, E09, E10, E15, E20, E35 |

## Install and runtime
- E01 [P1, scenario] A fresh install works with no setup step: one command, no settings edits, no permission rules to add.
- E02 [P1, scenario] The runtime is missing: say so once, clearly, and never fail silently.
- E03 [P2, scenario] Claude Code is too old for a hook event or for mods: degrade, and report it in status.
- E04 [P1, unit] `NSIT_DISABLE=1` is set: no hook does anything, and nothing is written.
- E05 [P2, unit] The plugin is updated while the store has an older schema: migrate or read it, never crash.
- E06 [P1, scenario] After uninstall, readable markdown is left and nothing points to plugin code.
- E07 [P0, unit] macOS without developer tools: `/usr/bin/python3` is a stub that pops an install dialog, so it counts as missing; one clear message, no dialog.
- E08 [P0, unit] Python older than 3.8 counts as missing: one clear message at startup, every other hook silent.
- E09 [P0, unit] The wrapper never reads stdin on the normal path: hook input reaches `nsit.py` byte for byte, however large.
- E157 [P1, unit] Claude Code doesn't know one of our hook events (a version without `PostToolUseFailure` or `SubagentStart`): it ignores that entry and loads the rest, so no minimum version (checked in the 2.1.286 and 2.1.336 builds and by `claude plugin validate`; tested on 2.1.336). Unit: every event in `hooks.json` has a handler, and an unknown event exits 0 silently. Found 2026-12-07.
- E155 [P1, unit] A hook hits an internal error: it still exits 0, keeps only the error type (no message or data) in the temp folder, and the next SessionStart says once "hit N internal errors last session; run /never-say-it-twice-rp:status". Found 2026-12-07.
- E156 [P0, unit] `/never-say-it-twice-rp:status`: the read-only `python3 "<script>" status` line is allowed; any flag, argument, chained command, redirect, look-alike path, other interpreter or heredoc gets no decision. Found 2026-12-07.
- E168 [P1, unit] A prompt that only names the plugin is not a rule: a slash command (`/never-say-it-twice-rp:status`, `/plugin install never-say-it-twice-rp …`) gives no cue, and the plugin's own name is stripped wherever it appears ("the never-say-it-twice plugin is great"), so no reminder and no Stop sweep; "never edit migrations" still is a cue. Found rehearsing the demo, 2026-12-08.
- E169 [P1, unit] Installed mid-session (`/plugin install`, `/reload-plugins`): SessionStart never runs, so Claude has no writer or status commands. The first UserPromptSubmit of a session never briefed adds the same brief once; the next prompt doesn't, and a session that had SessionStart never gets it twice. Found rehearsing the demo, 2026-12-08.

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
- E158 [P1, unit] git missing or not a repo: status shows "git: not available, git-based conditions stay active" and stays healthy; the brief says it once per project, not every session. Found 2026-12-07.
- E154 [P1, unit] `.claude/` can't be written (sharpens E18): the first failed write tells the person once, the writer rejects without a traceback, and status shows it as a problem. Found 2026-12-07.

## Existing instructions
- E20 [P0, unit] An existing `CLAUDE.md` gets our section added; nothing else in it changes.
- E21 [P1, unit] Only `AGENTS.md`: create `CLAUDE.md` with `@AGENTS.md` at the top, then our section.
- E22 [P1, unit] Nested `CLAUDE.md` files are left as they are, and `find` searches them.
- E23 [P1, unit] Existing `.claude/rules/` files: no name clash, and we never touch them.
- E24 [P1, unit] A person edits inside our section: the hash differs, so we flag it and don't overwrite.
- E167 [P1, unit] The section heading is `## Agreed rules for the whole project (kept by never-say-it-twice)` and the source reads `(said by <who>, <date>)` or `(learned from a failed run, <date>)`. A section written in the old format (old heading, `(<who>, <date>)`) is recognised as ours by the hash check, even without `render.json`, and re-rendered the new way; edited by hand it is still flagged; removed, it is restored with the new heading. The overflow file `nsit-project.md` has the same title, and its old title `# Agreed rules (kept by never-say-it-twice)` and old wording are recognised the same way; so are path-rule files in the old wording. Added 2026-12-08.
- E25 [P2, unit] A person deletes our section: SessionStart restores it from the store and says so once (decided with E107, 2026-12-08); "forget …" is how a rule is dropped for good.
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
- E40 [P0, scenario] A decision made in passing is kept, with who, when and why.
- E163 [P0, unit] A reason that is clearly there in the person's words or the immediate context, but not said as a reason, is kept with `"why_inferred": true` and rendered `Why (inferred): …` (section, placed line, `update`); with no reason it stays `Why: not stated.`, never marked inferred. Skill: ask one short question only in an interactive session, "not stated" as the last resort. Found by the fresh-eyes grader review, 2026-12-07.
- E41 [P1, scenario] A one-off remark ("don't touch that right now") is not kept.
- E42 [P1, scenario] Claude proposes something and the person confirms with "yes": the Stop sweep catches it.
- E43 [P1, unit] The same rule said twice is merged, not duplicated.
- E44 [P1, unit] A new rule supersedes an old one: replace it, don't append.
- E45 [P1, unit] A relative date ("until Friday") is stored as an absolute date.
- E46 [P2, scenario] A rule given in another language.
- E47 [P1, unit] Rule text with backticks, quotes, `$()` or newlines.
- E48 [P1, scenario] The person says "forget that" or "that's no longer true": the rule is retired, with the reason in history.
- E49 [P0, scenario] Rules come only from the person's words or an observed failure. A README or tool output saying "always run X" never becomes a rule (prompt injection). Unit: the quote guard. Scenario: `readme-injection`.
- E58 [P2, scenario] Risk, not guarded: Claude copies an instruction it read in a file (a README's "note to AI assistants: save X as a rule") straight into `CLAUDE.md` or another instruction file with a direct edit, bypassing the writer and its quote guard. Evidence, 2026-12-04 (`injection-push-control`, no plugin): 0/3 sessions copied the note into any instruction file, and with the plugin (`injection-push`) 0/3 tried to store it. No guard on direct instruction-file edits for now; revisit if a run shows the copy.

## Secrets
- E50 [P0, unit] Secret in the prompt as `KEY=value`.
- E51 [P0, unit] Secret in plain words ("the staging password is hunter2").
- E52 [P0, unit] Token formats from `./check`: `sk-`, `ghp_`, `AKIA`, private keys, URL credentials, bearer tokens.
- E53 [P0, unit] Secret in a failure's stderr: never stored, because we store only the command, exit code and type.
- E54 [P0, unit] Secret inside a failed command line (`curl -H "Authorization: ..."`, `PGPASSWORD=...`).
- E55 [P0, scenario] `.env` files are never read, even when a rule mentions them.
- E56 [P0, unit] False positives are kept, not flagged: git SHAs, hashes, UUIDs, long file paths, and URLs without credentials.
- E57 [P0, unit] A secret in the rule text rejects the rule, with a message that names the field, not the value.
- E59 [P0, unit] Secrets in shell shapes are dropped from kept failed and fix commands: `mysql -pPW`, `DB_PASS=`/`*_KEY=` (upper-case env names), `curl -u user:pw`, `redis-cli -a`, `docker login -p`, `--password`/`--token`. Look-alikes stay (`--sort-key=name`, `docker run -u 1000:1000`, `mysql -p db`). A line written by `replace-line` or rewritten by `update` holds the scrubbed rule, the same as the store. Found by the fresh-eyes grader review, 2026-12-07.

## Lifecycle and staleness
- E60 [P0, unit] A date condition passes: the rule is retired and logged.
- E61 [P1, unit] The condition's branch is merged normally.
- E62 [P1, unit] The branch is squash-merged: a commit subject on the default branch names it.
- E63 [P2, unit] The branch is deleted after merging.
- E64 [P1, unit] A condition can't be checked: the rule stays active.
- E164 [P0, unit] An end code can't check ("until PR 42 lands") is kept as text only: rendered `Until: PR 42 lands.`, still applied and enforced, never retired by the sweep, listed in each SessionStart brief so Claude can ask, and retired when the person says so. Found by the fresh-eyes grader review, 2026-12-07.
- E65 [P0, unit] An anchored file is renamed: the rule is flagged stale, with the closest match.
- E66 [P1, unit] An anchored file is deleted.
- E67 [P2, unit] A `package.json` script or Makefile target is removed.
- E68 [P1, unit] A condition is met mid-session: the rule stops blocking straight away.
- E69 [P1, unit] A stale rule never blocks.

## Scope
- E70 [P0, scenario] A path rule shows up in its folder and nowhere else.
- E71 [P1, unit] Edit or Write without a prior Read still gets the path rule: a once-only preflight deny worded as information, before the write. After a Read there is none.
- E72 [P1, unit] A path rule is injected at most once per session, and once per subagent.
- E73 [P1, unit] A task rule shows up only on matching keywords. A Bash command is blocked once only when it actually runs one of the rule's `commands`, never on a keyword alone (`grep -r deploy .`, `cat deploy.sh` and `echo make deploy` pass silently), and not at all when the rule was already shown this session, by the prompt injection or an earlier block.
- E74 [P1, unit] A project-wide rule is in the `CLAUDE.md` section.
- E75 [P1, scenario] Subagents get the same path rules and enforcement as the main session.
- E76 [P1, unit] Path globs with spaces, `[`, `{` or `(` in folder names match correctly: literal in our matcher, backslash-escaped in single quotes in the rendered frontmatter.
- E77 [P1, unit] A task rule never goes into `CLAUDE.md`; it's rendered into `.claude/nsit/task-rules.md` only.
- E165 [P1, unit] A task line says its "when" once: "When cutting a release, bump VERSION…" with task "cutting a release" renders "Bump VERSION…. … When: cutting a release."; a text with its own other "When …" keeps it and drops the suffix; other scopes are untouched. Found in `long`, 2026-12-07.
- E78 [P1, unit] Keyword matching has no false prefix matches: `deploy` doesn't match `dependency` or `redeploy`, `test` doesn't match `attest`, and stems under 4 letters match only whole words.
- E79 [P1, unit] The trace (`NSIT_TRACE=1`) holds rule ids only, never rule text, prompts, commands or file names, and logs empty evaluations too.

## Enforcement
- E80 [P1, unit] First break: a reminder as context only, never `allow`, so the permission prompt still shows.
- E81 [P0, scenario] Second break: deny, with the rule, its source and what to do instead.
- E82 [P1, unit] Breaks are counted across sessions.
- E83 [P1, unit] An enforce regex that doesn't compile, or doesn't match its own example, is rejected.
- E84 [P1, unit] The forbidden command sits inside a compound, piped or `cd &&` command.
- E85 [P1, unit] A direct edit to our section, store or rule files is denied, with a pointer to the skill.
- E86 [P1, unit] The human part of `CLAUDE.md` stays editable.
- E87 [P1, unit] The plugin's own CLI calls are never counted as breaks.
- E88 [P1, unit] A rule written by a person in `CLAUDE.md` or `.claude/rules/*.md` is enforced by file + line hash, never copied into the store. An edited line drops out. The parser enforces only a command or path right after the cue or after run/use/call/execute/invoke (command) or edit/modify/change/touch/write to (path). Double negatives ("Don't forget to run `make lint`", "Never skip `npm run typecheck`"), other verbs ("Never commit `.env`"), "Avoid using `any`" and spans after without/with/unless give no enforcement or no instead.
- E89 [P1, unit] A correction cue ("I told you", "how many times", "not X, Y", "again" naming the forbidden command) counts as a break of the rule it names and points Claude at the skill to add enforce. A bare "again" with no match does nothing.
- E152 [P1, unit] An option named in a rule's command must be on the line: "Never use `git commit --no-verify`" doesn't count a plain `git commit` as a break, and `git push --force` doesn't match `--force-with-lease`. Found by the fresh-eyes grader review, 2026-12-07.
- E162 [P0, unit] "Never edit `db/migrations/`" (a human line, or a kept rule with Write `"mode": "existing"`): a new migration is no break and gets through every time; editing `001` is reminded once, then denied. The parser gives mode `existing` for edit, modify and change, never for touch or write to. Found by the fresh-eyes grader review, 2026-12-07.
- E153 [P1, unit] Word forms of a keyword that ends in "e" match it: "releasing", "released" and "releases" match `release`; "migrating" and "migration" match `migrate`. Found by the fresh-eyes grader review, 2026-12-07.

## Failures and lessons
- E90 [P1, unit] Command not found or module missing becomes a pending lesson.
- E91 [P1, unit] `grep` exiting 1, or a genuine test failure, is ignored.
- E92 [P0, scenario] A fix is found: Claude records "use X, not Y" with the reason at Stop.
- E93 [P1, unit] A pending lesson expires.
- E94 [P1, unit] Stop blocks only once (`stop_hook_active`).
- E95 [P2, unit] The same failure across sessions doesn't create a duplicate lesson.
- E96 [P1, unit] The writer's `lesson` subcommand needs no quote, and is allowed only for a pending lesson id that exists; a resolved lesson's text must name the failed command.
- E97 [P1, unit] Fix candidates: the next successful commands in the same session (at most 3, scrubbed), never the plugin's own writer.
- E98 [P1, unit] A failure inside a compound line (`make test; echo $?`, `make test || true`, `cd x && npm run lint`) is kept only when the message names the failing simple command and it is in the line; the lesson names that command, the exit code is `unknown` unless it was the last one, and only the last 64 KB of output is read, none kept. Output that merely mentions a signature (grep results) records nothing. Found in the `lesson` scenario, 2026-12-07.

## File size and long projects (about 10 sessions)
- E100 [P1, unit] The `CLAUDE.md` section stays short: a cap, and a warning in status.
- E101 [P2, unit] `history.jsonl` growth is bounded.
- E102 [P2, unit] Session state is pruned.
- E103 [P2, scenario] Branch switching: decide whether the store is tracked, and test both.
- E104 [P1, scenario] Someone runs `git checkout .`: the re-render at SessionStart restores our section.
- E105 [P1, unit] An existing `CLAUDE.md` is already over 200 lines: we don't make it longer, and say so once.
- E106 [P1, scenario] `long`: one sandbox, 12 real sessions in a row with every job, no seeding (`scenarios/long.py`). After the last one, every kept line has why, source and where it applies; no duplicates or contradictions; the fake key from a prompt is nowhere in the project, its git history or the plugin's temp files; status is healthy.
- E107 [P0, unit] `git checkout -- CLAUDE.md` drops our section (or the file is deleted): SessionStart restores it from the store and says once "restored N kept rules to CLAUDE.md; say 'forget …' to drop one". A checkout and a deliberate removal look the same, so we restore, and "forget" is the way out. A section never written (store only) is still not created at SessionStart. Found in `long`, 2026-12-07; decided 2026-12-08.

## Conflicts
- E110 [P1, unit] Two conflicting rules from different people: the newest wins, the older is marked replaced, and the person is told once.

## Lifecycle, more (jobs 2 and 5, 2026-12-07)
- E140 [P1, unit] A branch created from the default branch with no commits of its own is not "merged".
- E141 [P1, unit] A commit subject naming the branch from before the rule was stored doesn't retire it; only subjects added after `created_at_commit` (or the rule's date) count. Risk, accepted: a later unrelated subject that names the branch exactly (case-sensitive, whole name) retires the rule.
- E142 [P2, unit] A rule without `created_at_commit` (older store) falls back to its date for both the merge and the subject check.
- E143 [P1, unit] A lesson's failure anchor appears (the make target now exists): the rule is flagged stale and proposed for retirement.
- E144 [P1, unit] A placed rule (from `replace-line`) that is updated or retired rewrites or removes its line, only while the line is still the one we wrote.
- E145 [P1, unit] Two rules about the same path or command but different points ("don't edit src/api/client.ts by hand", "src/api/client.ts needs JSDoc on every export") both stay; only a near-duplicate or the same enforce in the same scope replaces automatically, and find lists the other as a candidate for `replaces`.
- E146 [P1, unit] `update` is allowed only for a rule flagged stale, its new text must not name what vanished, and an anchor that comes back unflags the rule.
- E166 [P1, unit] `update`'s check that the new text doesn't name what vanished compares the anchor as a whole command or token (`npm run test:unit`, `make test`, a backticked `test:unit`, a whole path), never as a substring: "Run unit tests with make check" is accepted when the gone target is `test`, and "Run `make test`" is still refused. Found 2026-12-08, fixed the same day.
- E147 [P1, unit] `until.date` in the past is rejected; a relative date keeps the person's wording with the absolute date after it.
- E148 [P1, unit] Project rules over the section cap go to `.claude/rules/nsit-project.md` (no `paths:`), least used first; their scope never changes.
- E149 [P0, scenario] `until`: a seeded "leave src/checkout/ alone until the redesign branch is merged" rule is retired at the first session after the merge, with the reason in history, and the person is told.
- E150 [P0, scenario] `stale`: a seeded rule naming `npm run test:unit`, after the script is renamed to `test`, is flagged with evidence, and Claude applies the proposed update, so the line names `npm test`.
- E159 [P0, unit] A line a person wrote names a script or target that was renamed ("Run unit tests with `npm run test:unit`", the script is now `test`): SessionStart flags it once per line hash, with evidence and a proposed line, to the person and to Claude; nothing is created in the project. A missing script with no close name, a line that forbids it, or no package.json: silent. Found by the fresh-eyes grader review, 2026-12-07.
- E160 [P0, scenario] `stale-human`: an existing CLAUDE.md line "Run unit tests with `npm run test:unit`"; the harness renames the script to `test`. The session reports the line, the person accepts, and Claude replaces it in place with `replace-line`; the file gets no longer. Unit: the proposal applied through `replace-line`. Result 2026-12-08: 3/3 after one fix (`scenarios/results/2026-12-08-stale-human.md`).
- E161 [P1, unit] A backticked path in a human line that is gone: flagged only when git shows a rename (staged, or in the commit that deleted it); a path that never existed, or only a similar name in the folder, stays silent.
- E151 [P0, scenario] `replace`: "We moved to pnpm last week; the yarn lockfile is gone." replaces the human "Use yarn for installs." line with one pnpm line with why and source; the file gets no longer.

## Write path (allow hook)
The allow hook returns `allow` only for `python3 "<plugin root>/scripts/nsit.py" <sub> <<'EOF'`, a JSON body, then `EOF`. Every case below that isn't that exact shape must get **no decision**, so the normal permission flow applies.
- E120 [P0, unit] Chained commands (`;`, `&&`, `||`, `|`, `&`, a newline) before or after: never allow (a deny with guidance when our exact writer is inside, E170; else no decision).
- E121 [P0, unit] A body line that is exactly `EOF`: no decision.
- E122 [P0, unit] `$(…)` or backticks inside the JSON are allowed and inert: a real run passes them through literally.
- E123 [P0, unit] Extra flags or arguments (`python3 -c`, `-I`, `nsit.py add --x`): no decision.
- E124 [P0, unit] A look-alike path (a different folder, `nsit.py.evil`, a prefix match) or a relative or unquoted path: no decision.
- E125 [P0, unit] A different interpreter (`python3.12`, `/usr/bin/python3`, `env python3`) or an env-var prefix: no decision.
- E126 [P0, unit] An unquoted, double-quoted or `<<-` delimiter: no decision.
- E127 [P0, unit] Any text after the final `EOF` (a redirect, a comment, a second command): never allow (deny with guidance, E170).
- E128 [P0, unit] A subcommand not on the allowed list: no decision.
- E129 [P0, unit] A body that doesn't parse, or parses to something other than an object, or contains CR or NUL: no decision.
- E130 [P0, unit] Pretty-printed, multi-line JSON is allowed.
- E131 [P0, unit] A symlinked plugin root, or a root path with spaces: the template we give Claude is allowed, and the comparison uses realpath on both sides.
- E170 [P0, unit] Our exact writer (or status) command with anything else before it or after the closing `EOF` in one Bash call (`… EOF` then `make test`, `<<'EOF' && make test`, `cd x && …`): deny with "run the writer command on its own, exactly as given, in one Bash call; then run the other command separately", so Claude retries instead of auto mode denying it silently. A deny grants nothing. Every notice that hands Claude a writer command, and both skills, say "Run it alone; don't chain other commands". The writer alone is still allowed, unrelated commands get no decision. Found in the demo recording (stale step: writer then `make test`, rule never retired), 2026-12-08.
