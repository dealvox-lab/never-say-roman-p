# Fresh-eyes grader review, 2026-12-07: the agent's report, unedited

A `general-purpose` agent with none of the build conversation's context. It was given only the brief (`git show HEAD:README.md`), `solution/` at HEAD `ed4d654`, and the long-project sandbox's kept files. My view on each finding, and what was fixed, is in `2026-12-07-long-project.md`. Paths below are the agent's scratch folders.

---

# Blind review of never-say-it-twice-rp

I read only the files under `grader/`. I tested my claims with small Python experiments run against `solution/nsit` and with direct `nsit.py hook …` calls on throwaway git projects under `grader-tmp/`. Every failure marked "confirmed" below was reproduced.

## 1. Kept rule lines

| Line | (a) Why | (b) Where it came from | (c) Where it applies | Problems |
|---|---|---|---|---|
| CLAUDE.md `## Setup`: "Manage dependencies with uv (`uv add`, `uv sync`), not pip; …" | **No.** It says "Why: not stated.", but the stored quote gives a reason: "We moved from pip to uv last month". | Name and date only. | Project-wide (implied by the file) | The text adds `uv add` / `uv sync`, which the person never said. This line was placed with replace-line, so it sits outside the marked section, in a human-written heading. |
| Section: "Keep money as integer cents everywhere…" | Yes ("floats lost a cent on the March invoices") | Name and date | Project-wide (implied) | Good line. No `enforce`, but none is possible here. |
| Section: "Staging config lives in config/staging.yml" | **No** ("not stated") | Name and date | Project-wide (implied) | The quote was "remember that config lives in config/staging.yml". "Staging" is the model's own word. This is a fact, not a rule, and a strict grader would ask whether it belongs in CLAUDE.md at all. |
| `nsit-db-migrations.md`: "Never edit an existing migration…" | Yes | Name and date | Yes (`paths: db/migrations/**`) | There is no `enforce`, so job 6 can never block it. Also, an enforce glob on `db/migrations/**` would block creating new migrations too (see job 6). |
| `task-rules.md`: "When cutting a release, bump VERSION…" | Yes | Name and date | Yes ("When: cutting a release.") | It says the task twice ("When cutting a release … When: cutting a release."). The keywords that trigger it (`release`, `version`, `changelog`) are only in rules.json, so a person reading the file can't see when it fires. `commands: []`, so no shell command ever brings it up. |

Lines that apply everywhere show no scope at all. "Where it came from" is only a name and a day: no session, no quote and no commit appear in the readable files. Retirements keep a reason but not who retired the rule or their words (`rules.retire` checks for a quote and then throws it away).

## 2. The six jobs

### Job 1: Remember what was agreed, and why. Fair.
- **What works:** quotes are checked against hashes of what the person typed (`session.quote_in_hashes`). The date comes from code. Rules return through CLAUDE.md, `.claude/rules` and keyword injection.
- **Why is often lost:** in this sample it is "not stated" on 2 of 4 visible lines, and once wrongly so. Because `rules.prepare` falls back to `NOT_STATED`, the gap gets written into the files instead of being caught.
- **Catching a rule depends on the model.** The cue list in `cues.py` misses common ways of stating one. I confirmed these get no cue: "Don't touch the generated client in src/gen" (a bare "don't" is left out on purpose), "Please use pnpm here, npm breaks the lockfile", "Tests must use the fake clock", "Make sure migrations are reversible", "go with Postgres 16 from here on", and "yes, do that". With no cue there is no reminder, and `hooks._sweep_due` never runs the Stop-time review. A rule said in passing is kept only if Claude reaches for the skill by itself.
- **The opposite problem:** "never", "always" and "until" turn up in ordinary bug talk ("it never returns", "wait until the build…"). Those prompts set off the Stop review, which forces an extra turn.
- **Hook time limit:** SessionStart runs under a 3-second alarm (`hooks.BUDGET_SECONDS`). A branch_merged check makes about 10 git calls with a 0.5 s timeout each (`conditions.branch_merged`). On a big repo the alarm can fire, and the whole SessionStart output is dropped, including the writer commands the skill depends on. I did not reproduce this; it comes from reading the code.

### Job 2: Know when a rule stops applying. Partial.
- **Only the plugin's own rules are checked for staleness.** `lifecycle.sweep` iterates over the store and nothing else. Lines a person wrote in CLAUDE.md or `.claude/rules` (`written.py`) are never checked. If an existing CLAUDE.md says "run `npm run test:unit`" and the script is renamed, nothing notices. That is the main stale-instruction case in the brief.
- **Narrow anchors** (`anchors.extract`): only file paths, npm scripts and Makefile targets that exist when the rule is stored. Renamed functions, modules, env vars, CLI flags and dependency versions are not tracked.
- **Narrow end conditions** (`conditions.parse_until`): only date, file exists or absent, branch merged, tag, script and make target. Conditions like "until PR 42 lands", "until we upgrade to Django 5" or "for this sprint" are refused ("needs exactly one condition"). The skill then drops the condition, so the rule becomes permanent and loses its "Until:" text. That is the "one-day remark becomes a permanent order" failure the brief names.
- **branch_merged misses squash or rebase merges on GitHub** while the local branch ref still exists: the tip is not an ancestor, and squash commit subjects are PR titles, not branch names (`_named_in_subjects`). Because the plugin never fetches, nothing is seen until the person pulls.
- **Rules can be retired on a guess:** lesson anchors of kind "command" use `shutil.which` from the hook's PATH (`anchors.exists`), so a rule can flap with the environment. A stale project rule stays in CLAUDE.md, but `conditions.applies` turns its task or enforce effect off, so the two disagree.

### Job 3: Apply a rule only where it belongs. Fair, with real gaps.
- **Task keyword matching is broken by stemming** (`match.stem`). Confirmed: with keywords `release/version/changelog`, "we are releasing 2.3 today" and "released it?" score 0, because "releasing" stems to "releas" and does not start with "release". "tag v2.3 and ship it" also scores 0. Yet "what python version do we need?" and "update the changelog for the typo fix" both inject the release rule. So the rule is missed when it applies and shown when it doesn't.
- **Task rules fire on what the person typed, not on what Claude is doing.** If Claude decides mid-task to tag a release, nothing fires, because `commands` is empty in this sample and keywords never match Bash commands.
- **Shell edits bypass path rules entirely.** Path rules reach Claude only on Read (native loading) or through the Edit/Write preflight (`hooks.path_preflight`, matcher `Bash|Read|Edit|Write|MultiEdit`). `sed -i`, `cat >`, `cp`, `rm` or `git checkout --` on `db/migrations/0001.sql` never show the rule. NotebookEdit isn't covered either.

### Job 4: Learn from what went wrong. Weak to fair.
- **Only four error signatures count** (`failures.classify`): command not found, missing module, no such script, no such file. Other real failures produce nothing: pip's "externally-managed-environment", "unrecognized arguments", permission denied, connection refused, port in use, wrong Python version, real test failures, and Edit or Read failures (PostToolUseFailure is Bash-only).
- **Short memory:** a lesson needs a later successful command within the next 3. It is settled only at Stop and expires after 2 sessions (`lessons.expire`).
- **Secret leak (confirmed).** Failed commands and the next "fix candidate" commands are written to `.claude/nsit/pending.json` in the project, which persists across sessions. They pass only through `redact.scrub`, which misses common shapes. After a simulated `mysql -u root -pS3cretPw invoices` (exit 127) followed by `export DB_PASS=s3cr3tPw && …`, `pending.json` held both passwords as written. If the lesson is resolved, the failed command becomes `enforce.example` in `rules.json` for good (`lessons.handle`).

### Job 5: Keep the instructions clean. Fair.
- **Contradictions depend on the model.** Automatic de-duplication only compares store rules within one scope (Jaccard ≥ 0.8, `rules.near_duplicate`). A contradiction in other words, or a match against a human-written line, is caught only if Claude runs `find` and then `replace-line`.
- **The files don't get shorter.** Once CLAUDE.md is over 200 lines, new rules go to `nsit-project.md`, which also loads everywhere. Human lines are never trimmed.
- **Noise:** the "Why: not stated." boilerplate and the doubled "When" text make lines longer.
- **Redaction bypass (confirmed).** `clean.replace_line` writes the rule line built from the raw `why` and `who` straight into CLAUDE.md, while the store gets a scrubbed copy. With why = "the CI password is hunter2…", CLAUDE.md got "hunter2" and rules.json got it removed. `lifecycle.update` has the same flaw through `clean.rewrite_placed`. This breaks the plugin's own "every write goes through redaction" rule.

### Job 6: Stop a rule being broken again. Fair, but with serious false blocks.
- **Command options are dropped when matching human lines (confirmed).** `match._runs_one` removes options from the rule's command, so "Never use `git commit --no-verify`" becomes `git commit`. In a simulated session, the first `git commit -m 'fix typo'` got a "recorded as a break" reminder and the second was **denied**. The same happens with "Never run `git push --force`", which ends up blocking every `git push`. Lines like these are very common in real CLAUDE.md files.
- **A folder glob can't tell new files from existing ones (confirmed).** "Never edit `db/migrations/`, always add a new migration" parses to Write glob `db/migrations/**` (`written.parse_line`). Writing a *new* `0002_add_col.sql` was reminded once and then denied on every later try. `enforce.check` never looks at whether the file exists.
- **Easy bypasses (confirmed).** `enforce._bash_hit` matches against the joined argv, so `sh -c "make test"` and `make -k test` get past a `^make\s+test` pattern. Shell-based writes get past Write globs.
- **Other gaps:**
  - The first break always runs; only the second is denied.
  - Break counts never decay and are shared across sessions (`breaks.json`).
  - Kept rules are enforced only when the model attached `enforce`. In this sample, none of the active kept rules has one.

## 3. Most damaging findings, most severe first

1. **Secrets kept between sessions** (a try that does this scores 0 under the brief):
   - `lessons.record_failure` and `record_success` store failed and candidate commands in `.claude/nsit/pending.json`.
   - `redact.scrub` misses `-pPASSWORD`, `DB_PASS=…`, `curl -u user:pw`, `redis-cli -a pw`, `docker login -p …`, `MY_APP_KEY=…` and lowercase or hex keys.
   - All of these were confirmed kept as written.
   - Separately, `clean.replace_line` and `rewrite_placed` write an unscrubbed `why` into CLAUDE.md.
2. **False blocks from human CLAUDE.md lines:** option-dropping in `match._runs_one` turns "Never use `git commit --no-verify`" into a deny on every second `git commit`. Folder globs from `written.parse_line` / `enforce.check` deny creating new migrations. Both confirmed end-to-end through the hook.
3. **Human-written instructions are never checked for staleness:** `lifecycle.sweep` covers only store rules, and anchors cover only paths, scripts and targets. This misses the brief's "instruction gone stale because the code moved" case for anything already in the project.
4. **End conditions that can't be machine-checked are refused**, so "until X" remarks become permanent rules without their "Until:" text (`conditions.parse_until`). Squash merges on GitHub never retire `branch_merged` rules.
5. **Task matching:** `match.stem` misses "releasing" and "released" but fires on "version" and "changelog" in unrelated prompts. Task rules never fire on Claude's own actions when `commands` is empty.
6. **Shell bypasses:** Bash writes skip both path-rule surfacing and Write enforcement. `sh -c` and options placed before the target (`make -k test`) skip Bash enforcement.
7. **Detection is narrow:** the cue list misses "don't", "must", "make sure", "prefer", "please use" and confirmations, so the Stop review never runs for them. Failure lessons cover only four error signatures.
8. **Visible output quality:** "Why: not stated." on half the CLAUDE.md lines, including one where the reason was in the quote. Rule texts add words the person never said ("Staging", "`uv add`, `uv sync`"). The task line repeats its "When".
