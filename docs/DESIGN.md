# Design

A Claude Code plugin that gives Claude a project memory: it keeps what was agreed, ends rules when they stop applying, brings each rule up only where it belongs, learns from failures, keeps the instruction files clean, and blocks a rule that keeps getting broken. **It never keeps a secret.**

Status: agreed design, nothing built yet. Items marked **pending experiment** are open until we've tested them.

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
| `rules.json` | Source of truth. Each rule has: `id`, `text`, `why`, `source {who, when, quote}`, `scope {paths, commands, keywords}`, `until`, `anchors`, `enforce {tool, pattern or glob, instead, example}`, `status`, `breaks`, `replaces`, `created_at_commit` |
| `history.jsonl` | Append-only events: added, replaced, retired, flagged stale, broken, blocked, line replaced |
| `pending.json` | Failure lessons (command, exit code and error type only, with an expiry) and session cue flags |
| `sessions/<id>.json` | Markers for what was injected once (which path rules), kept per session **and per subagent**, so a subagent with a fresh context gets its path rules too. Pruned |
| `task-rules.md` | Task rules rendered for people to read. Claude Code doesn't load it on its own |

Rendered from `rules.json`, with a stored hash of each render:
- **Project-wide rules** go to a marked section in `CLAUDE.md`. `CLAUDE.md` holds project-wide rules **only**.
  - No `CLAUDE.md`: create one.
  - Only `AGENTS.md`: create `CLAUDE.md` with `@AGENTS.md` at the top, then our section.
  - An existing `CLAUDE.md` already over 200 lines: we don't make it longer. Our section doesn't grow past its current size, and we say so once.
- **Path rules** go to `.claude/rules/nsit-<path-scope>.md` with `paths:` frontmatter. The file name comes from the path scope, never from a topic, and globs with spaces or `[` are escaped.
- **Task rules** never go into `CLAUDE.md`. They live in the store, are injected when the prompt's keywords match, and are rendered into `.claude/nsit/task-rules.md` for people.

## Line format

```
- <rule>. Why: <reason>. (<who>, <date>)[ Until: <condition>.][ When: <task>.]
```

`Until:` appears only when a condition is set. `When:` appears only for task rules, so only in `task-rules.md`. The full quote stays in the store.

Example: ``- Run tests with `uv run pytest`, not `pytest`. Why: dependencies live in the uv env. (learned from a failed run, 2026-12-04)``

## Hooks to jobs

| Hook | Does | Job |
|---|---|---|
| SessionStart (startup, resume, clear, compact) | Re-renders if our section's hash matches; if it doesn't, flags the change and leaves the section alone. Evaluates conditions and anchors: retires rules whose condition is met, flags stale ones with evidence and the closest match. Injects a short brief | 2, 5 |
| UserPromptSubmit | Strong cues (always, never, from now on, we use, until, remember) flag the session for a sweep and point to the skill. Injects task rules whose keywords match | 1, 3 |
| PreToolUse Bash/Edit/Write | Re-checks `until` first; stale rules never block. **First break:** a reminder as context only, never `allow`. **Second break:** deny, with the rule, its source and what to do instead | 6 |
| PreToolUse Edit/Write | Injects matching path rules, once per session per rule. Denies direct edits to our section, store and rule files, with a pointer to the skill. The human part of `CLAUDE.md` stays editable | 3, 5 |
| PostToolUseFailure Bash | Only failures with a clear signature (command not found, module missing, no such file or script) become a pending lesson | 4 |
| Stop | If the session had a cue or a pending lesson: blocks once (respecting `stop_hook_active`) so Claude can do two things. (1) Pair each failure with its fix ("use X, not Y", with the reason). (2) Sweep for agreements, including ones Claude proposed and the person confirmed | 1, 4 |

PreToolUse fires for subagents' tool calls as well, so subagents get the same path rules and enforcement as the main session.

The `remember` skill searches the instruction files for an existing line on the same topic, human-written lines included, and passes it as a replacement target. The CLI can replace one exact human-written line (job 5).

**Retiring and conflicts:**
- The person says "forget that" or "that's no longer true": the rule is retired, with the reason in history.
- Two conflicting rules from different people: the newest wins, the older is marked replaced, and the person is told once.

## Conditions and anchors

**Conditions are checked in code:**
- a date;
- a branch merged, or named in a commit subject on the default branch (this catches squash merges);
- a file existing or absent;
- a tag;
- a script existing.

If a condition can't be checked (say, no git), the rule stays active. Relative dates are stored as absolute ones.

**Anchors** are the paths, scripts and commands a rule mentions. Only ones that exist when the rule is written are recorded.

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
| `find <words>` | Lines on the same topic, from our rules and from human lines in every instruction file |
| `replace-line` | Replaces one exact line in a named instruction file |
| `retire <id>` | Ends a rule |
| `lesson list/resolve/dismiss` | Settles pending failures |
| `check` | Dry run of conditions and anchors |
| `render` | Rewrites our section and rule files (idempotent) |
| `list` | Shows the rules |
| `status` | What's kept and whether the plugin is healthy |
| `hook <event>` | Hook entry point |

## Pending experiment

- **Runtime:** Python 3 command hooks (standard library only), or a mod (JavaScript hooks inside Claude Code 2.1.287 or later).
- **Write path:** how the skill reaches the writer without a permission prompt, in interactive and headless runs.
- **Reminder effect:** whether a context-only reminder at the first break changes Claude's next move.

## Decided

Task rules never go into `CLAUDE.md` (see Storage). This keeps job 3 honest: a task rule is in context only when the task matches.
