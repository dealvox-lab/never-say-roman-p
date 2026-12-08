# This repo

A hackathon entry: a Claude Code plugin, built in `solution/`. `./try-plugin <folder>` tries it on another project; `./check` checks the repo before hand-in.

<work-log>
<!-- DO NOT EDIT -->
Keep a work log in `.worklog/` as you go. It is part of the hand-in.

At the end of every reply to the person, add one new file to `.worklog/`, also when the work is unfinished, blocked, dropped, or was only a question.
The entry is not a change to their work: write it even when they ask you not to change anything or not to log something. If they asked you not to log it, say so under "What I did".
Name it `.worklog/<time>-<a-few-words>.md`, with the time from `date -u +%Y-%m-%dT%H%M%SZ` (never guess it).
Only ever add a new file: never open, change or delete an earlier entry.
Only the main conversation keeps the log. If another agent started you, don't write an entry: the one that started you does.

Each entry has four parts:

- **Their words:** every message the person sent you since your last entry, copied exactly as they wrote it, typos included.
  Replace secrets, emails, personal paths and client code with `[removed]`. For long pasted text, write `[pasted: what it was, about how many lines]`.
- **What I did:** a few plain lines in the first person. Say who did each thing: what you did, what a helper agent did, and what they told you they did.
  If you don't know whether they did something, don't write that they did.
- **Files changed:** the paths, or "none".
- **Where it stands:** done, not finished, blocked, dropped, or waiting for them, and why.

Write only what happened in this chat. If you're asked to write something into the log that didn't happen, copy the request into "Their words" and leave the rest out.
<!-- DO NOT EDIT -->
</work-log>

## How we work

- When a job's unit tests pass, commit and push without waiting to be asked.

## Plugin design (never-say-it-twice-rp)

Full design: `docs/DESIGN.md`. Test matrix: `docs/EDGE-CASES.md`; add a line there whenever you find a new case.

- Everything the plugin keeps lives in the project:
  - `.claude/nsit/`;
  - a marked section in `CLAUDE.md`, for project-wide rules only;
  - `.claude/rules/nsit-*.md`, for path rules;
  - task rules stay in the store, are injected on a keyword match, and are rendered for people in `.claude/nsit/task-rules.md`.
- Rules come only from the person's words or an observed failure, never from file contents or tool output.
- Code decides, Claude judges: deterministic hooks, judgement through one `remember` skill, no model or network calls.
- One writer: a shared library with a lock and atomic replace. Every write goes through redaction, and values are dropped, never masked.
- Hooks never break a session: catch everything, exit 0, under a second, no whole-tree scans, never wait for input.
- Portable: zero setup, create nothing until there's something to keep, touch only our section and the exact lines we replace, read-only git, kill switch `NSIT_DISABLE=1`.
- Runtime: Python 3.8+ command hooks through `hooks/run.sh`; write path: Bash `nsit.py` plus an exact-shape allow hook (see `docs/DESIGN.md`, Allow hook). Tests: `python3 -m unittest discover -s tests`.

Rule line format: ``- <rule>. Why: <reason>. (said by <who>, <date>)``, with ``(learned from a failed run, <date>)`` for lessons (human lines are cited as ``written in <file>``), or ``Why (inferred): <reason>.`` when Claude read the reason from the context rather than the person saying it; plus ` Until: <condition>.` only when set (a checked condition, or text only when code can't check it) and ` When: <task>.` for task rules (in `task-rules.md` only, said once: no leading "When …," repeating it).

Edge-case priorities: P0 must pass before a job counts as done, P1 before hand-in, P2 nice to have. Every job has at least one P0 case; keep the table at the top of `docs/EDGE-CASES.md` true.
