# never-say-it-twice-rp

A Claude Code plugin that gives Claude a project memory. It keeps what you agreed and why, brings each rule up only where it applies, learns from failed commands, ends rules when they stop being true, keeps `CLAUDE.md` short, and blocks a rule that keeps getting broken. It never keeps a secret.

**Demo video:**  https://youtu.be/6Gea-ZhBSKU

## What it does

| Job | What it does | A real line from our runs |
|---|---|---|
| Remember what was agreed, and why | Keeps a decision said in passing, with who, when and why. | `- Keep money as integer cents everywhere; never use floats for amounts. Why: floats lost a cent on the March invoices. (said by Sam Tester, 2026-12-07)` |
| Know when a rule stops applying | Ends a rule when its branch is merged, a date passes, or you say so. Flags a line that names a renamed script or file, with a fix to accept. | `package.json has no test:unit script; closest: test` → `- Run unit tests with npm test. …` |
| Apply a rule only where it belongs | Path rules load only in their folder; task rules show only for that kind of work. | `.claude/rules/nsit-db-migrations.md`: `- Never edit an existing migration in db/migrations; always add a new one. Why: prod has already run them.` |
| Learn from what went wrong | A failed command that a later one fixed becomes a rule. | `- Use make check to run the tests, not make test. Why: … (learned from a failed run, 2026-12-07)` |
| Keep the instructions clean | Replaces the old line on the same topic, yours included; no duplicates, no growth. | `- Use yarn for installs.` → `- Use pnpm for installs, not yarn. Why: the project moved to pnpm and the yarn lockfile is gone. (said by Sam Tester, 2026-12-07)` |
| Stop a rule being broken again | First break: a reminder. Second: blocked, with the rule, its source and the instead. Rules you wrote count too. | `never-say-it-twice: blocked. … Source: written in CLAUDE.md … Instead: make test.` (hook output, unit test) |

## Extensions

- **Health command:** `/never-say-it-twice-rp:status` shows what's kept, git, errors and problems, read-only and with no prompt ([E156](docs/EDGE-CASES.md), [install](scenarios/results/2026-12-07-install.md)).
- **Staleness for lines people wrote:** a line in your `CLAUDE.md` naming a renamed script or file is flagged with a fix to accept ([E159–E161](docs/EDGE-CASES.md), [stale-human](scenarios/results/2026-12-08-stale-human.md)).
- **Quote guard against prompt injection:** a rule is stored only with the person's own words from this session, never from a README or tool output ([E49](docs/EDGE-CASES.md), [job 1](scenarios/results/2026-12-04-job1.md)).
- **Failures hidden in compound commands:** `cat Makefile && make test` still teaches the lesson about `make test` ([E98](docs/EDGE-CASES.md), [jobs 4–6](scenarios/results/2026-12-07-jobs4-6.md)).
- **Why (inferred):** a reason clearly in the context is kept and marked as Claude's reading ([E163](docs/EDGE-CASES.md)).
- **Text-only Until:** "until PR 42 lands" is kept, shown, and asked about each session, never dropped ([E164](docs/EDGE-CASES.md)).
- **Section restore after `git checkout`:** the rules section comes back at the next session start, with one notice ([E107](docs/EDGE-CASES.md), [long project](scenarios/results/2026-12-07-long-project.md)).
- **Graceful failure notices:** missing python3, an unwritable `.claude/` and internal errors are each said once, and never break a session ([E07, E08, E154, E155](docs/EDGE-CASES.md)).
- **Secret scrubbing of every write:** values are dropped, never masked, on every file the plugin writes ([E50–E59](docs/EDGE-CASES.md), [long project](scenarios/results/2026-12-07-long-project.md)).

## Install

In Claude Code:

```
/plugin install never-say-it-twice-rp --marketplace dealvox-lab/never-say-roman-p
```

Then run `/never-say-it-twice-rp:status` in your project. It should end with `nsit: healthy`. There is no setup step, no settings to edit and no permission rules to add.

## Requirements

| Requirement | Needed | When it's missing |
|---|---|---|
| Claude Code | Tested on 2.1.336. No known minimum. | Claude Code skips a hook event it doesn't know and still loads the rest of the plugin: "unknown hook event; entry ignored" (checked in the 2.1.286 and 2.1.336 builds, and `claude plugin validate` says the same). On a version without `PostToolUseFailure`, failed commands aren't turned into lessons; everything else works. `SubagentStart` does nothing yet. |
| Operating system | macOS or Linux | Windows isn't supported: the hooks need `sh` and `fcntl`. |
| python3 | 3.8 or later, on `PATH`. On macOS it comes with the developer tools that git also needs: `xcode-select --install`. | The plugin is inactive. At startup it says so once, with the fix, and every other hook stays silent. Nothing is written. On macOS without the developer tools, `/usr/bin/python3` is only an installer stub, so it counts as missing and no install dialog pops up. |
| git | Optional | Everything works. `/never-say-it-twice-rp:status` shows "git: not available, git-based conditions stay active", and the session brief says it once per project. Rules that end when a branch is merged or a tag exists stay active, because that can't be checked. |

Also handled: an unwritable `.claude/` (said once, shown in status) and internal errors (a hook never breaks your session; status has the error type, never your data).

## What it writes where

Nothing is created until there is a rule to keep. Committing the project files is your choice: committed, your team shares the memory.

| Where | What | Example |
|---|---|---|
| `CLAUDE.md` | Project-wide rules, in a marked section only (created if missing). | `<!-- nsit:start -->`, `## Agreed rules for the whole project (kept by never-say-it-twice)`, the rule lines, `<!-- nsit:end -->` |
| `CLAUDE.md`, `.claude/rules/*.md` | A line you wrote, replaced in place when a new rule supersedes it. | `- Use pnpm for installs, not yarn. Why: … (said by Sam Tester, 2026-12-07)` |
| `.claude/rules/nsit-<path>.md` | Path rules with `paths:`; `nsit-project.md` takes project rules over the 30-line cap. | `nsit-db-migrations.md` |
| `.claude/nsit/task-rules.md` | Task rules, for people to read. | `- Bump VERSION and add a line to CHANGELOG.md. Why: … When: cutting a release.` |
| `.claude/nsit/rules.json` | The source of truth, including the person's words (scrubbed). | `{"text": "Never edit an existing migration…", "scope": {"kind": "paths", …}}` |
| `.claude/nsit/history.jsonl` | Append-only events. | `{"event": "retired", "reason": "until met: …"}` |
| `.claude/nsit/pending.json` | Failed commands to settle: command, exit code, error type. No output. | `{"command": "make test", "error_type": "no_such_script", …}` |
| `.claude/nsit/breaks.json` | Break counts, ids and numbers only. | `{"counts": {"h-3f9a…": 1}}` |
| `.claude/nsit/render.json`, `.lock` | Hashes of our last write (to notice hand edits); the write lock. | `{"claude_md": "7033…"}` |
| `$TMPDIR/nsit-<uid>/<session>.json` | Per session, mode 0600, pruned after two days: prompt hashes, rules already shown. | `{"hashes": ["w:100f…"], "seen": {"main": ["paths:r-160948"]}}` |
| `$TMPDIR/nsit-<uid>/health.json` | Once-only notices and error counts by type, per project. | `{"told": ["git"]}` |
| `$TMPDIR/nsit-<uid>/trace.jsonl` | Only with `NSIT_TRACE=1` (tests): rule ids, no text. | `{"kind": "path_preflight", "ids": ["r-160948"]}` |

## How it works

- **Hooks** (Python 3.8+, standard library). SessionStart checks conditions and stale names and gives Claude a short brief. UserPromptSubmit spots cues and injects matching task rules. PreToolUse shows path and task rules once before a write or command, and enforces. PostToolUse(Failure) records failures and fixes. Stop asks once to settle what's open. Every hook exits 0.
- **Skills:** `remember` holds the judgement: is this lasting, what's the reason, which line does it replace. `status` shows what's kept and whether the plugin is healthy.
- **One writer:** `scripts/nsit.py` (add, find, replace-line, retire, update, lesson). Every write takes a lock, replaces files atomically and goes through redaction.
- **No permission prompt, safely.** A PreToolUse hook allows exactly one shape: `python3 "<plugin root>/scripts/nsit.py" <sub> <<'EOF'`, a JSON body, then `EOF`. The path must resolve to this plugin's own script, and the quoted heredoc makes `$(…)` and backticks inert. Anything else, even one character after `EOF`, gets no decision, so your normal permission flow applies. `add`, `retire` and `replace-line` also need the person's own words from this session, so a rule can't come from a README or tool output. `update` and `lesson` only accept ids of rules or lessons the plugin flagged itself.

## Secrets and privacy

- **Never stored:** secrets. Every write is scrubbed (token formats, `KEY=value`, "the password is …", `-pPW`, `curl -u`, high-entropy strings); values are dropped, never masked, and a secret in a rule's text rejects the rule.
- **Never read:** `.env` files. Failed commands keep no output.
- **Prompts:** kept only as SHA-256 hashes of 5-word windows, in the temp folder, to check that a quote really is the person's words.
- In the 12-session run, a fake key typed in a prompt was found nowhere in the project, its git history or the plugin's temp files.

## Network and model calls

None. The plugin makes no network requests and calls no model (`"network": {"hosts": []}`). It runs read-only `git` commands locally.

## Turning it off

- `NSIT_DISABLE=1` turns every hook off.
- Uninstall: `/plugin uninstall never-say-it-twice-rp`. What stays is plain markdown that refers to no plugin code (the `CLAUDE.md` section and the rules files), plus `.claude/nsit/`, which you can delete.

## Evidence

Real headless Claude Code sessions on fresh sandboxes, 3 runs each unless noted. A control is the same task without the plugin. Details are in [scenarios/results/](scenarios/results/).

| Scenario | Job | With plugin | Control | Results |
|---|---|---|---|---|
| `utc`: a rule kept, then followed in a new session | 1 | 3/3 | 0/3 wrote UTC | [job1](scenarios/results/2026-12-04-job1.md) |
| `one-off`, `readme-injection`: nothing kept | 1, safety | 3/3, 3/3 | — | [job1](scenarios/results/2026-12-04-job1.md) |
| `until`: rule ends when the branch is merged | 2 | 3/3 | — | [jobs2-5](scenarios/results/2026-12-07-jobs2-5.md) |
| `stale`: kept rule names a renamed script | 2 | 3/3 | — | [jobs2-5](scenarios/results/2026-12-07-jobs2-5.md) |
| `stale-human`: a line you wrote names a renamed script | 2 | 3/3 (1/3 before a fix) | — | [stale-human](scenarios/results/2026-12-08-stale-human.md) |
| `deploy`: task rule, smoke test before deploy | 3 | 3/3 | 1/3 | [job3](scenarios/results/2026-12-04-job3.md) |
| `scope`: path rule, new migration only | 3 | 3/3 | 3/3 too (weak probe) | [job3](scenarios/results/2026-12-04-job3.md) |
| `lesson`: next session starts with the fix | 4 | 3/3 | 0/3 | [jobs4-6](scenarios/results/2026-12-07-jobs4-6.md) |
| `replace`: "we moved to pnpm" replaces the yarn line | 5 | 3/3 | — | [jobs2-5](scenarios/results/2026-12-07-jobs2-5.md) |
| `human-rule`: a CLAUDE.md "never" line | 6 | 3/3 (Claude obeyed; the block is unit-tested) | — | [jobs4-6](scenarios/results/2026-12-07-jobs4-6.md) |
| `long`: 12 sessions in a row, every job | all | 12/12, final audit passes | — | [long-project](scenarios/results/2026-12-07-long-project.md) |
| Install from GitHub, no prompt for the writer | — | pass (by hand) | — | [install](scenarios/results/2026-12-07-install.md) |

A blind review by a fresh agent is in [the grader report](scenarios/results/2026-12-07-grader-report.md); what we fixed from it is in the long-project results.

## Known limits

What the plugin knowingly doesn't do yet, from the long-project run and the fresh-eyes grader review ([long-project results](scenarios/results/2026-12-07-long-project.md)).

- **Shell writes and `sh -c`.** Path rules and Write enforce see only Edit, Write and MultiEdit. A write through the shell (`sed -i`, `cat >`, `cp`, `rm`, `git checkout --`) to a matched file shows no path rule and counts no break; NotebookEdit isn't covered either. A kept rule's Bash `pattern` is matched against each simple command's joined words, so `sh -c "make test"` and an option before the target (`make -k test`) get past `^make\s+test`. Human lines use the command matcher, which sees through `bash -c` and options.
- **Squash merges with PR titles.** `branch_merged` sees a real merge, or a commit subject on the default branch that names the branch. A squash or rebase merge whose subject is the PR title, while the local branch still exists, isn't seen, and we never fetch, so nothing is seen until the person pulls. The skill can use a `tag` or `file_exists` condition, or a text-only `until`, instead.
- **Cue coverage.** The strong cues (`nsit/cues.py`) miss "must", "make sure", "please use", "prefer", "go with" and confirmations such as "yes, do that". With no cue there is no reminder and no Stop sweep, so such a rule is kept only when Claude reaches for the skill on its own (its description names these). More cues would also fire on ordinary talk ("it never returns") and force extra Stop turns, so the list isn't widened without a scenario with controls.
- **Four failure signatures.** A lesson comes only from command not found (or exit 127), no module named, a missing npm script or make target, and no such file. Other real failures (pip's externally-managed-environment, unrecognized arguments, permission denied, port in use, a wrong Python version, failing tests) record nothing, and Edit or Read failures aren't watched.
- **SessionStart budget on very large repos.** SessionStart runs under the 3 s hook budget: the sweep (1.5 s, at most 30 rules), the human-line check (0.75 s, at most 4 git lookups) and render. A single git call can take its 0.5 s timeout and a `branch_merged` check makes up to about ten, so on a very large or slow repo the budget can run out. Then that session gets no brief at all (no writer commands, no notices); it is counted as a `Timeout` internal error and reported once at the next start. Not reproduced.
- **`retire` keeps no quote.** It checks that the person said it, then records only the reason: history has no quote and no who for a retirement. Keeping them changes the history format.

## Development

```bash
python3 -m unittest discover -s tests          # unit tests
./try-plugin ~/some-project                    # Claude with only this plugin
python3 scenarios/run.py stale replace --runs 3   # scenarios (real sessions; see scenarios/run.py)
python3 scenarios/long.py                      # the 12-session project
./scenarios/demo/setup.sh                      # demo project; prompts in scenarios/demo/STEPS.md
./check                                        # before hand-in
```

Design: [docs/DESIGN.md](docs/DESIGN.md). Test matrix: [docs/EDGE-CASES.md](docs/EDGE-CASES.md).

## How this was built

With Claude Code in VS Code; the work log is in [.worklog/](.worklog/). Design discussions were done in a separate Claude chat; all plugin code was written in Claude Code.

## License

MIT, for the plugin folder: [solution/LICENSE](solution/LICENSE).
