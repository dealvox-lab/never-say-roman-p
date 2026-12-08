# Design

A Claude Code plugin that gives Claude a project memory: it keeps what was agreed, ends rules when they stop applying, brings each rule up only where it belongs, learns from failures, keeps the instruction files clean, and blocks a rule that keeps getting broken. **It never keeps a secret.**

Status: agreed design; runtime and write path decided (see Decided). The skeleton is being built in `solution/`.

## Principles

- **Everything lives in the project.** It survives between sessions, and the grader can read it.
- **Rules come only from the person or from a failure.** A rule comes from the person's own words, or from a failure the plugin observed. Never from file contents or tool output: a README saying "always run X" is prompt injection, not a rule.
- **Code decides, Claude judges.** Hooks are deterministic. Judgement calls (is this a lasting rule, which line does it replace) go to the session's Claude through one skill, `remember`. No model or network calls.
- **One writer.** One shared library writes memory, used by both the CLI and the hooks. It takes a file lock and replaces files atomically. It strips secrets, removes duplicates, replaces superseded rules and renders the files.
- **Hooks never break a session.** They catch everything, exit 0, finish well under a second, never wait for input, and never scan the whole tree.
- **Portable.**
  - One install command and no steps after it.
  - No edits to the user's settings, and no permission rules for them to add.
  - No external runtime if we can avoid it; if one is missing, say so once, clearly.
- **Quiet until needed.** Create nothing until there is something to keep. Works without git and without `CLAUDE.md`.
- **Respect human content.** Touch only our section, our files and the exact lines we replace. Never reformat.
- **Read-only git.** We never run a git command that changes anything.
- **Kill switch and health.** `NSIT_DISABLE=1` turns the plugin off. A status command shows what's kept and whether the plugin is healthy.
- **Clean uninstall.** What's left is readable markdown that refers to no plugin code.

## Project root

Pick the first that exists:
1. the git top level;
2. the nearest folder above the current folder that holds `CLAUDE.md` or `.claude/`;
3. the current folder.

## Storage (under `<root>/.claude/nsit/`, created on the first rule)

| File | Holds |
|---|---|
| `rules.json` | Source of truth. Each rule has: `id`, `text`, `why` (with `why_inferred` when Claude read it from the context), `source {who, when, quote}`, `scope {kind, paths | task, keywords, commands}`, `until`, `anchors`, `enforce {tool, pattern or glob, instead, example}`, `status` (active, retired, replaced), `breaks`, `replaced {by}`, `created_at_commit`, `stale {evidence, anchor, closest, proposal}`, `placed {file, line_id}` (a rule put in place of a file line by `replace-line`) |
| `history.jsonl` | Append-only events: added, replaced, retired, flagged stale, broken, blocked, line replaced |
| `pending.json` | Failure lessons: the command (scrubbed), exit code and error type, the sessions it was seen in, and up to 3 fix candidates (the successful commands that ran next). Never the error output. A lesson lives through its own session and the next one |
| `breaks.json` | Break counts: rule ids (`r-…` for kept rules, `h-…` for human-written lines) and numbers only, no text |
| `render.json` | Hashes of what we last rendered, for the hand-edit check |
| *(outside the project)* `$TMPDIR/nsit-<uid>/<session>.json` | Per-session state, mode 0600, pruned after two days. It holds: the cue time, the sweep flag, sha256 hashes of the person's prompts (5-word windows; no text), and once-per-session injection markers |
| *(outside the project)* `$TMPDIR/nsit-<uid>/health.json` | Per project (keyed by a hash of the root): which once-only notices were given (`git`, `unwritable`) and internal error counts by exception type name. Never a message, input or path. Kept by prune; a cleared temp folder resets it |
| `task-rules.md` | Task rules rendered for people to read. Claude Code doesn't load it on its own |

Rendered from `rules.json`, with a stored hash of each render:
- **Project-wide rules** go to a marked section in `CLAUDE.md` (`<!-- nsit:start -->` … `<!-- nsit:end -->`, heading `## Agreed rules for the whole project (kept by never-say-it-twice)`). `CLAUDE.md` holds project-wide rules **only**. A section with the old heading `## Agreed rules (kept by never-say-it-twice)` and the old source wording is still recognised as ours, so it is re-rendered, not flagged, and restored like any other (E167). The same holds for `nsit-project.md` with its old title `# Agreed rules (kept by never-say-it-twice)`, and for path-rule files in the old source wording.
  - No `CLAUDE.md`: create one.
  - Only `AGENTS.md`: create `CLAUDE.md` with `@AGENTS.md` at the top, then our section.
  - Our section holds at most 30 rule lines. Beyond that, the least-used project rules (fewest breaks, then oldest) are written to `.claude/rules/nsit-project.md`, titled like our section (`# Agreed rules for the whole project (kept by never-say-it-twice)`), which has no `paths:` and so loads everywhere: overflow changes where a rule is written, never where it applies. `status` and the brief say so once and suggest reviewing them.
  - An existing `CLAUDE.md` already over 200 lines (outside our section): we don't make it longer. Our section doesn't grow past its current size (none if there is none), the rest goes to `nsit-project.md`, and we say so once.
  - A placed rule lives in the line it replaced, never in our section.
- **Path rules** go to `.claude/rules/nsit-<path-scope>.md` with `paths:` frontmatter. The file name comes from the path scope, never from a topic, and globs with spaces or `[` are escaped.
- **Task rules** never go into `CLAUDE.md`. They live in the store, are injected when the prompt's keywords match, and are rendered into `.claude/nsit/task-rules.md` for people.

## Line format

```
- <rule>. Why[ (inferred)]: <reason>. (said by <who>, <date>)[ Until: <condition>.][ When: <task>.]
```

**Why.** The `remember` skill takes the reason from the person's words. When they gave none but it is clearly there in their words or the immediate context, Claude writes it with `"why_inferred": true`, rendered as `Why (inferred): …`. When nothing is there, Claude asks one short question, only in an interactive session, and stores the answer as a plain `Why:`. `Why: not stated.` is the last resort, never an invented reason.

`Until:` appears only when a condition is set. `When:` appears only for task rules, so only in `task-rules.md`. A task line says its "when" once: a leading "When <task>," that repeats the task is dropped from the text, and a text that starts with a "When …" of its own keeps it and drops the suffix (done at render, so older rules read the same way). The full quote stays in the store.

**Source.** `(said by <who>, <date>)` for a rule from the person's words; `(learned from a failed run, <date>)` for a lesson. A human line is never rendered by us; a deny or reminder cites it as `written in <file> (line N)`. Rules kept before 2026-12-08 read `(<who>, <date>)` and are rendered the new way on the next render.

Examples: ``- Keep money as integer cents everywhere. Why: floats lost a cent on the March invoices. (said by Sam Tester, 2026-12-07)`` and ``- Run tests with `uv run pytest`, not `pytest`. Why: dependencies live in the uv env. (learned from a failed run, 2026-12-04)``

## Hooks to jobs

| Hook | Does | Job |
|---|---|---|
| SessionStart (startup, resume, clear, compact) | Evaluates conditions and anchors (`lifecycle.sweep`, 1.5 s deadline, at most 30 rules): retires rules whose condition is met, flags stale ones with evidence, the closest match and a proposed update. Checks human-written lines for a renamed path, script or target (`stale_lines`, 0.75 s), once per line. Re-renders if our section's hash matches; if it doesn't, flags the change and leaves the section alone. A section we wrote that is gone (a `git checkout`, a deletion) is restored from the store, and the person is told once: "restored N kept rules to CLAUDE.md; say 'forget …' to drop one" (E107). Injects a short brief. What the person hasn't been told yet (retired, stale, overflow, long file) goes into a `systemMessage` for them and into the context, with the `update` command, once | 2, 5 |
| UserPromptSubmit | Hashes the prompt for the quote check (no text kept). Strong cues (the list in `nsit/cues.py`: always, never, from now on, we use, let's keep, until, remember, forget that, …; never a bare "don't") add one line pointing to the skill and flag the session for a sweep. Injects task rules whose keywords match (at most 5, under a heading naming `task-rules.md`), once per session per agent | 1, 3 |
| PreToolUse Bash/Edit/Write | **Enforcement** (`enforce.py`). It checks kept rules with `enforce`, then human-written lines (below); a kept rule wins over a written one on the same call. Retired or stale rules, and rules whose `until` is met, are skipped. A rule broken before (count ≥ 1, across sessions) → **deny**, with the rule, its source and the instead. Otherwise the job 3 preflight goes first, and a preflighted action counts nothing. Otherwise it's a **first break**: count 1 and a reminder as context only, never `allow` | 6 |
| PreToolUse Read | Marks matching path rules as seen: Claude Code loads them natively on a read | 3 |
| PreToolUse Edit/Write/MultiEdit | **Path preflight:** a write to a file whose path rules this agent hasn't seen is denied once, worded as information ("Not an error. … has rules agreed earlier: … Check your change against them, then retry the same write if it still fits."). The retry goes through. Never counted as a break. Denies direct edits to our section, store and rule files, with a pointer to the skill. The human part of `CLAUDE.md` stays editable | 3, 5 |
| PreToolUse Bash (task) | **Task preflight:** a command that actually runs one of a task rule's `commands` (the program, then the rule's words in order, in any part of a compound line; `bash -c`, `sudo`, `VAR=x` prefixes seen through) gets the same once-only preflight, unless the rule was already shown this session by the prompt injection or an earlier block. A keyword alone never blocks: `grep -r deploy .` passes silently, and a rule with no `commands` never blocks a command. Our own writer commands are never matched | 3 |
| PostToolUseFailure Bash | Only failures with a clear signature become a pending lesson: exit 127, command not found, no module named, missing script, no rule to make target, no such file. The exit code is parsed from the payload's `error` (`Exit code N`). Interrupts and our own writer are ignored. The same failure again updates the lesson | 4 |
| PostToolUse Bash | A compound line can hide a failure (`make test; echo $?`, `make test || true`), because Claude Code reports one exit status for the line. Such a failure becomes a lesson only when the output's last 64 KB holds a message that names the failing simple command, and that command is in the line: `make: *** No rule to make target 'test'` → `make test`, `bash: X: command not found` → X, `npm ERR! Missing script: "lint"` → `npm run lint`. The exit code is then `unknown`, and the output is never kept. The same naming applies to a failed compound line: the lesson names the simple command, or nothing is recorded. Otherwise, while this session has an open lesson, the next successful commands (up to 3, scrubbed) are kept as fix candidates; a call that names a failure is never one | 4 |
| Stop | If the session had a cue, a new pending lesson or a stale rule it reported and nobody settled: blocks once (respecting `stop_hook_active`) so Claude can (1) settle each lesson: it lists the failure and the candidates, and asks for `lesson resolve` ("Use X, not Y") or `dismiss`; (2) apply or retire each stale proposal with `update`; (3) sweep for agreements, including ones Claude proposed and the person confirmed | 1, 2, 4 |

PreToolUse fires for subagents' tool calls as well, so subagents get the same path rules and enforcement as the main session.

**Written rules (human lines).**
- **Read:** at SessionStart, `written.py` reads the instruction files: `CLAUDE.md`, `CLAUDE.local.md`, `.claude/CLAUDE.md`, `AGENTS.md`, and up to 50 `.claude/rules/*.md`. Our `nsit-*.md` files and our section are skipped. Each file is capped at 256 KB / 2000 lines, and there's no tree walk.
- **Kept:** the parsed spans are cached in the session file, never in the store. Each rule's id is `h-` + a hash of file and line, and its source is "written in <file>". On a match, the line is re-read, and an edited line drops out.
- **Parser:** it is conservative on purpose: a wrong block is worse than a missed one.
  - A line needs a cue (never, don't, do not, avoid, instead of, deprecated) and a backticked span.
  - Double negatives are skipped (forget, skip, omit, miss, hesitate, fail to, leave out).
  - The span counts only directly after the cue, after run/use/call/execute/invoke (a command), or after edit/modify/change/touch/write to (a path). Any other verb (commit, push, install, …) is left as a plain instruction.
  - After edit, modify or change, the path gets mode `existing`: those verbs name changing a file that is there, not making one.
  - The instead is a later span after use/prefer/run in another clause, never after without/with/unless.

**Enforce spec.**
- **Shape:** `{"tool": "Bash", "pattern", "instead", "example"}`, or `{"tool": "Write", "glob", "instead", "example"[, "mode": "existing"]}`.
- **Write mode:** `"existing"` matches only a file that already exists when the write is checked, so "never edit db/migrations/" lets a new migration through and blocks changing an old one. Without it, any write to a matching path counts. The skill uses it for "never edit / change / modify …" rules.
- **Bash matching:** the pattern is matched against each simple command of the line on its own, so `cd x && npm test` matches and `echo npm test` doesn't.
- **Writer checks:** it rejects a pattern that doesn't compile, is over 200 characters, has a nested repeat, or doesn't match its example. Adding the same rule with enforce to one kept without it adds the enforce.

**Corrections.**
- **What counts:** "I told you", "how many times", "not X, Y", or "again". The prompt must name the rule's forbidden command, or for the strong cues its instead.
- **When one matches:** it counts as a break of that rule, and the context points Claude at the skill to add enforce.
- **No match:** a strong cue only points at the skill. A bare "again" does nothing.

**Lessons.** `lesson resolve` stores "Use X, not Y":
- `why`: "Y fails with <error>";
- source: `learned from a failed run` (no quote);
- enforce: on the failed command;
- an `anchors` entry for what made it fail (a make target, an npm script, a command or a file). Job 2 will check the anchor and flag the rule stale once the target exists.

The text must name the failed command, so a lesson can't carry an unrelated rule.

**Why a preflight and not context.** Claude Code loads a path rule natively when Claude reads, edits or writes a matching file, and a PreToolUse `additionalContext` also arrives with the tool result. Either way, a write made without reading first reaches Claude's context only after the write. A one-time deny is the only way the rule is in front of Claude before the first write. "Seen" is kept per session and per agent (`agent_id`, or `main`) in the session file, and reset on compact and clear.

**Matching.** Path globs: `*`, `?` and `**` are wildcards; every other character, spaces and `[ ] { } ( )` included, is literal. A plain folder is stored as `folder/**`, and a pattern without `/` matches the file name at any depth. The rendered frontmatter single-quotes each pattern and backslash-escapes those literal characters, as the memory docs describe (`'photos \[2024/**'`). Task keywords: words are matched from the start of a word after stripping one common suffix (deploy, deploying, deployment), and stems under 4 letters must match whole, so `test` never matches `attest` and `deploy` never matches `dependency`.

**Trace (tests only).** With `NSIT_TRACE=1`, every evaluation appends one line to `$TMPDIR/nsit-<uid>/trace.jsonl` (mode 0600): time, project root, session, agent, hook, tool, kind (`path_read`, `path_preflight`, `task_prompt`, `task_preflight`, `quote_denied`, `enforce_remind`, `enforce_deny`, `correction`, `lesson_pending`, `lesson_candidate`, `lesson_stop`, `lesson_denied`, `update_denied`), the rule ids injected and the ids already seen. Ids only, never text. Empty evaluations are logged too, so scenarios can prove absence.

**Keeping the instructions clean (job 5).**
- The `remember` skill runs `find` before every `add`. A line in an instruction file on the same topic, human-written included, is replaced with `replace-line` (file, line number and the line's text as `old`, as find printed them). Only that line's bytes change: BOM, CRLF and a missing final newline stay. If the line changed since find, it is refused (E29). The new rule is kept with `placed`, so the file gets no longer; job 2 rewrites or removes that line only while it is still the one we wrote.
- Our own rules: an exact duplicate merges. A near-duplicate (word Jaccard ≥ 0.8, filler words ignored) or a rule with the same enforce pattern or glob, **in the same scope**, replaces the older one (`status: replaced`, history `replaced`). Overlapping paths or commands alone never replace automatically: find lists the other rule as a candidate, and the skill decides with `"replaces": "<id>"`. A replaced rule from another person is reported in the writer's answer, for Claude to tell the person (E110).

**Retiring and conflicts:**
- The person says "forget that" or "that's no longer true": the rule is retired, with the reason in history.
- Two conflicting rules from different people: the newest wins, the older is marked replaced, and the person is told once.

## Conditions and anchors

**Until-conditions** are structured, written by the skill, and checked in code (`conditions.py`) when they can be: one of `date` (YYYY-MM-DD, not in the past; relative dates are converted by Claude from today's date, with the person's wording kept in `text`), `file_exists`, `file_absent`, `branch_merged`, `tag`, `script` (package.json) or `make_target`, plus `text` for the rendered ` Until: …`.
- Checked at SessionStart, and again just before a rule would block, where a met condition retires the rule instead (E68).
- `branch_merged`: the default branch is origin/HEAD's, else `main`, else `master`; local and `origin/` refs both count. The branch tip must be an ancestor of it and **not** an ancestor of `created_at_commit` (the default branch's head when the rule was stored), so a branch with no commits of its own never counts. Fallback for squash merges and deleted branches: a commit subject on the default branch added after the rule (`created_at_commit..`, else `--since=<date>`) names the branch as a whole, case-sensitive name.
- Met: the rule is retired, history records `retired` with the reason, and the person is told once. Can't be checked (no git, no commits, a timeout, an unreadable package.json): the rule stays active.
- **Text only:** an end code can't check ("until PR 42 lands", "for this sprint") is kept as `{"text": "PR 42 lands"}`, never refused or dropped. It is rendered (`Until: PR 42 lands.`), never retired automatically, and listed in every SessionStart brief (context only, at most 10), so Claude can ask the person whether it is met when the work suggests it. The rule ends when the person says so, through `retire` with their words.

**Anchors** (`anchors.py`) are the paths, package.json scripts and Makefile targets a rule names (text, enforce, scope paths) that exist when it is stored, plus a lesson's failure anchor (`"failure": true`).
- A normal anchor that is gone, or a failure anchor that now exists, flags the rule stale: evidence, the closest match and a proposed update. Closest match: a staged rename, else the rename in the commit that deleted the path, else the most similar name in the same folder; for scripts and targets, the most similar name, where a part of the old name counts first (`test:unit` → `test`). The proposal swaps the anchor in the text (`npm run test` becomes `npm test`); a lesson whose failure anchor exists is proposed for retirement.
- Stale rules never block or preflight. They are reported once at SessionStart with the proposal and the `update` command; Stop asks once more in that session if nobody settled them. Claude applies it with `update` (`{"id"}` takes the proposal, `{"id", "text"}` its own wording, which must not name what vanished as a whole command or token (a substring like "tests" for a gone `test` is fine), `{"id", "retire": true}` ends it). An anchor that comes back unflags the rule.
- Bounded: one stat per path, package.json and the Makefile capped at 256 KB, one `listdir` of the anchor's own folder, read-only git with a 0.5 s timeout and `GIT_OPTIONAL_LOCKS=0`. Never a tree walk.

**Lines people wrote** (`stale_lines.py`). At SessionStart, the human lines of `CLAUDE.md`, `.claude/CLAUDE.md` and `.claude/rules/*.md` are checked too (not our section, our `nsit-*.md` files, or a line placed by `replace-line`, which is a store rule).
- **What counts:** a backticked span that looks like a path (a `/` or a file extension, no spaces or wildcards), a package.json script (`npm run x`, `npm test`, `pnpm|yarn|bun run x`; an unbackticked `… run x` too) or a Makefile target (`make x`), and that doesn't exist now.
- **Flagged only with a strong closest match:** a git rename for a path (staged, or in the commit that deleted it), or for a script or target a name that is a part of the old one (`test:unit` → `test`) or spelled almost the same (ratio ≥ 0.8). No match: silent, because it may be a file still to be created. A script or target in a line that forbids something (never, don't, avoid, …) is left alone.
- **Reported once per line hash** (`h-…`, the marker kept in the temp `health.json`, so nothing is created in the project), with evidence and a proposed line, to the person (`systemMessage`) and to Claude. An edited line is a new line.
- **Applied with `replace-line`:** Claude asks the person; when they agree, it replaces that exact line with the proposed text, quoting their answer. The line then becomes a placed store rule, so the file gets no longer.
- **Bounded:** at most 0.75 s, 4 git lookups (two read-only calls each) and 5 findings per SessionStart; package.json and the Makefile are read once.

## Redaction

One module, and every write goes through it: rules, history, lessons and session files.

It looks for:
- the token patterns from `./check`;
- key=value pairs where the key looks secret;
- natural-language patterns ("the password is …");
- long high-entropy strings.

Values are **dropped, never masked**. A secret in the rule text or the enforce field rejects the rule; a secret in the quote is dropped from the quote. The plugin never reads `.env` files.

## CLI (`nsit`)

| Command | Does |
|---|---|
| `add` | Takes JSON on stdin, never shell-quoted. Answers `added <id>`, `merged into <id>`, or `rejected: <reason>`. Rejects an enforce pattern that doesn't compile or doesn't match its own example |
| `find <words>` | Lines on the same topic, from our rules and from human lines in every instruction file, with a hint on `replaces` and `replace-line` |
| `replace-line` | Puts a rule in place of one exact line of an instruction file (quote required) |
| `update` | Applies a stale rule's proposal, or retires it (no quote; only for a rule flagged stale) |
| `retire <id>` | Ends a rule |
| `lesson list/resolve/dismiss` | Settles pending failures |
| `check` | Dry run of conditions and anchors; writes nothing |
| `render` | Rewrites our section and rule files (idempotent) |
| `list` | Shows the rules |
| `status` | What's kept and whether the plugin is healthy: git availability, recent internal errors, and an unwritable `.claude/` as a problem. Run by the `/never-say-it-twice-rp:status` skill through the allow hook |
| `hook <event>` | Hook entry point |

## Known limits

What the plugin knowingly doesn't do yet, from the long-project run and the fresh-eyes grader review (`scenarios/results/2026-12-07-long-project.md`).

- **Shell writes and `sh -c`.** Path rules and Write enforce see only Edit, Write and MultiEdit. A write through the shell (`sed -i`, `cat >`, `cp`, `rm`, `git checkout --`) to a matched file shows no path rule and counts no break; NotebookEdit isn't covered either. A kept rule's Bash `pattern` is matched against each simple command's joined words, so `sh -c "make test"` and an option before the target (`make -k test`) get past `^make\s+test`. Human lines use the command matcher, which sees through `bash -c` and options.
- **Squash merges with PR titles.** `branch_merged` sees a real merge, or a commit subject on the default branch that names the branch. A squash or rebase merge whose subject is the PR title, while the local branch still exists, isn't seen, and we never fetch, so nothing is seen until the person pulls. The skill can use a `tag` or `file_exists` condition, or a text-only `until`, instead.
- **Cue coverage.** The strong cues (`nsit/cues.py`) miss "must", "make sure", "please use", "prefer", "go with" and confirmations such as "yes, do that". With no cue there is no reminder and no Stop sweep, so such a rule is kept only when Claude reaches for the skill on its own (its description names these). More cues would also fire on ordinary talk ("it never returns") and force extra Stop turns, so the list isn't widened without a scenario with controls.
- **Four failure signatures.** A lesson comes only from command not found (or exit 127), no module named, a missing npm script or make target, and no such file. Other real failures (pip's externally-managed-environment, unrecognized arguments, permission denied, port in use, a wrong Python version, failing tests) record nothing, and Edit or Read failures aren't watched.
- **SessionStart budget on very large repos.** SessionStart runs under the 3 s hook budget: the sweep (1.5 s, at most 30 rules), the human-line check (0.75 s, at most 4 git lookups) and render. A single git call can take its 0.5 s timeout and a `branch_merged` check makes up to about ten, so on a very large or slow repo the budget can run out. Then that session gets no brief at all (no writer commands, no notices); it is counted as a `Timeout` internal error and reported once at the next start. Not reproduced.
- **`retire` keeps no quote.** It checks that the person said it, then records only the reason: history has no quote and no who for a retirement. Keeping them changes the history format.

## Decided

- **Runtime: Python 3.8+ command hooks**, standard library only. See [experiments/runtime.md](experiments/runtime.md). It's the simplest option, it worked headless and interactive with no prompt, and it uses no early-access API.
- **Write path: Bash `nsit.py` plus an exact-shape allow hook** (below). Mods are not in the core.
- **Reminder effect:** a context-only reminder changed Claude's next move in the experiment (one run per runtime).
- **Task rules never go into `CLAUDE.md`** (see Storage). This keeps job 3 honest: a task rule is in context only when the task matches.

## Allow hook

The most security-sensitive code in the plugin. It returns `allow` for exactly this shape, and gives **no decision** for anything else, so the normal permission flow applies:

```
python3 "<plugin root>/scripts/nsit.py" <sub> <<'EOF'
<JSON body, one or more lines>
EOF
```

- **`<sub>`** comes from the allowed list: `add`, `retire`, `find` (read-only), `replace-line`, `lesson`, `update`.
- **Update guard:** `update` needs no quote and is allowed only for the id of an active rule flagged stale; anything else is denied.
- **Lesson guard (E96):** `lesson` needs no quote (a lesson comes from an observed failure). `resolve` and `dismiss` are allowed only for a pending lesson id that exists; any other id or action is denied, with a pointer to `list`.
- **Quote guard (E49):** for `add`, `retire` and `replace-line`, the body's `quote` must be the person's own words from this session. The check uses the prompt hashes (every 5-word window of the quote, or a whole short prompt), and the transcript's user-typed text as a fallback. Otherwise the hook **denies**, telling Claude not to store text from files or tool output.
- **The path** is absolute and double-quoted. Its realpath must equal the realpath of the plugin root plus `/scripts/nsit.py`.
  - The plugin root comes from `CLAUDE_PLUGIN_ROOT` through one function, `paths.plugin_root()`.
  - The command template Claude is given comes from that same function.
- **The body** is every line between the opening line and the final `EOF`.
  - No body line is exactly `EOF`.
  - The body parses with `json.loads` to an object.
  - No CR or NUL anywhere.
  - After the final `EOF`, at most one newline.
- The quoted delimiter `'EOF'` makes `$(…)` and backticks in the body inert.
- **Status shape (E156):** one more exact shape, read-only and with no stdin, for the status skill: `python3 "<plugin root>/scripts/nsit.py" status`. One line, the same path checks, no flags or arguments, at most one trailing newline. `status` with a heredoc gets no decision.

## Wrapper

Every hook runs as `sh "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" <Event>`. It's POSIX sh.

1. `NSIT_DISABLE=1` exits 0.
2. Python counts as missing when either holds:
   - `command -v python3` finds nothing;
   - on macOS, it is `/usr/bin/python3` and `xcode-select -p` fails. That's the stub that would pop an install dialog.
3. On SessionStart, a version probe also treats Python older than 3.8 as missing.
4. **Normal path:** the wrapper `exec`s python with stdin untouched; it never reads it.
5. **Missing branch:** it reads stdin only to see whether this is a SessionStart with source `startup`. If so, it prints one `systemMessage` saying the plugin is inactive and how to fix it. Every other hook exits 0 silently.

PreToolUse has a 5-second timeout, because a hang there blocks the session; the other hooks have 10 seconds.

## Graceful failure (health.py)

- **Claude Code version:** tested on 2.1.336. A Claude Code that doesn't know a hook event skips that entry and loads the rest ("unknown hook event; entry ignored", checked in the 2.1.286 and 2.1.336 builds and by `claude plugin validate`), so there is no minimum version. Without `PostToolUseFailure`, failure lessons aren't recorded (E157).
- **No git, or not a repo:** status shows `git: not available, git-based conditions stay active`, and the SessionStart brief says it once per project (E158).
- **`.claude/` can't be written:** the first failed write in a hook gives one `systemMessage` per project; the writer answers `rejected: …` without a traceback; status lists it as a problem (E154).
- **Internal errors:** `hooks.run()` still exits 0, records only the exception's type in `health.json`, and the next SessionStart says once "never-say-it-twice hit N internal errors last session; run /never-say-it-twice-rp:status". `scripts/nsit.py` also exits 0 in hook mode when the package can't be imported (E155).

## Layout

```
solution/
  .claude-plugin/plugin.json
  hooks/hooks.json      every event → hooks/run.sh <Event>
  hooks/run.sh          POSIX sh wrapper
  scripts/nsit.py       CLI entry (version guard, then nsit.cli); not bin/, which Claude Code puts on PATH
  nsit/                 cli, hooks, paths, root, store, redact, failures, allow, conditions, anchors, lifecycle, stale_lines, clean
  skills/remember/      (job 1)
tests/                  repo root, python3 -m unittest discover -s tests
```

## Extensions (later)

- **An optional mod pane showing what the plugin kept.** It's for people to look at only: nothing may depend on it, and the plugin works the same without mods.
