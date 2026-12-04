# Experiment: runtime and write path

**Decision: P-A**: Python command hooks, with a Bash `nsit.py` writer and an exact-shape allow hook.

Date: 2026-12-04. Claude Code 2.1.336, Linux.

## Setup

- **Two throwaway plugins**, kept outside this repo and never in `solution/`:
  - **P:** Python command hooks, with a Bash writer (path A) and a stdio MCP server (path B).
  - **M:** a mod (TypeScript hooks running inside Claude Code), with a tool it registers itself (path C). Its API was taken from the plugin-authoring skill's type declarations and reference.
- **Lab:** a throwaway git repo with only a README.
- **Flags:** the same as `try-plugin` (`--setting-sources project,local`, auto memory off, claude.ai connectors off), plus `--plugin-dir` pointing at the throwaway plugin.
- **Runs:** 19 headless runs (`claude -p`, `--max-turns` 3 or 4, short prompts). Each cell below is one observed run.
- **Canary tokens** in the injected context proved that Claude really saw the text.
- **Deny and reminder test:** a made-up rule, "print files with `head -n 50`, never `cat`".

## Results

| Capability | P-A | P-B | M-C |
|---|---|---|---|
| Context at SessionStart: canary repeated | yes | yes | yes (via `prompt.context`; mods have no SessionStart context) |
| Context after `/compact` | yes (SessionStart `source=compact`) | yes | yes (`prompt.context` fires again) |
| Context at UserPromptSubmit | yes | yes | yes (`prompt.submit` context) |
| Read-only git from a hook | yes | yes | yes (`$.process.run`) |
| Deny with a reason: switches to the suggested command, no retry | yes | yes (same hook) | yes |
| Context-only reminder changes the next move | yes | yes (same hook) | yes (the reminder arrives after the tool ran) |
| Write path, headless, no prompt | yes with the allow hook. Without it: refused (the heredoc trips "expansion obfuscation") | yes with an allow hook; refused without. +1 turn (ToolSearch) | yes, even with no allow. +1 turn (ToolSearch) |
| Write path, interactive (checked by hand) | **yes, in auto and default mode, no prompt**, stored via bash-A | not tested | not tested |
| Time per hook | ~41–47 ms wall each, interpreter start-up included (0.1–3 ms inside the script) | same, plus a server process | `prompt.submit` ~1 ms, `prompt.context` 12–200 ms, `session.start` 89–97 ms, tool call 22 ms |
| Headless terminal with try-plugin's flags | yes | yes | yes |
| VS Code panel | not tested | not tested | not tested |
| Runtime missing or off | silent: with python3 off PATH, hooks did nothing and the user saw nothing | silent | with `disableAllHooks`: one clear stderr line. `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=0` did not turn it off |
| Easy to read | plain Python | Python plus a JSON-RPC server | TypeScript, a strict validator, an API marked "early access, may change without notice" |

## Why P-A

We weighed three things, in this order: works on a stock machine with zero setup, reliable, simple to read.

- **P-A is the simplest.** It worked headless and interactive with no permission prompt, and it uses no early-access API.
- **M-C's write path is cleaner,** since it needs no permission plumbing. But:
  - the API may change between releases;
  - its file API has no locking or append, which two sessions at once need;
  - it needs Claude Code 2.1.287 or later, and we don't know the graders' version.
- **P-B does what P-A does,** with an extra server process and an extra turn.

## Conditions on P-A (now in DESIGN.md)

- **The allow hook accepts only the exact shape.** It has adversarial unit tests: EDGE-CASES E120–E131.
- **Every hook runs through a POSIX sh wrapper.** On macOS, `/usr/bin/python3` without developer tools counts as missing. Python 3.8 or later is required. When Python is missing, SessionStart shows one clear message and every other hook stays silent (E07–E09).
- **Mods stay out of the core.** An optional mod pane showing what's kept is listed as a later extension.
