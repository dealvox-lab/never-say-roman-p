**Their words:**

Two bugs found while rehearsing the demo. Fix with unit tests, then ./check, commit, push.

- Cue detection fires on our own command. /never-say-it-twice-rp:status contains "never", so UserPromptSubmit flags a cue and Stop forces a sweep. Fix: ignore prompts that start with / (slash commands), and strip the plugin's own name wherever it appears in a prompt. Unit tests: our status command, /plugin install never-say-it-twice-rp …, and "the never-say-it-twice plugin is great" give no cue; "never edit migrations" still does.
- No brief after a mid-session install. After /plugin install and /reload-plugins, SessionStart never runs in that session, so Claude has no writer or status commands and /never-say-it-twice-rp:status fails. Fix: if UserPromptSubmit sees a session that never got a SessionStart brief (no session file yet), it adds the same brief to its context once. Unit test: the first UserPromptSubmit in a fresh session gives the brief; the second doesn't; a session that had SessionStart doesn't get it twice.

**What I did:**

- I added `cues.prompt_cue`: a prompt starting with `/` gives no cue, and the plugin's own name (any spelling of never-say-it-twice, with or without -rp and a :command) is stripped before cue matching. UserPromptSubmit uses it.
- For the brief I used a `briefed` flag in the session file instead of "no session file yet", because other hooks can create the file first. SessionStart sets the flag. A UserPromptSubmit in a session without it runs the SessionStart brief once and adds it to its context, keeping any systemMessage. With no session id it does nothing, because it can't remember "once".
- I added unit tests for both bugs, covering every case they asked for. The shared test base now marks session s1 as briefed, so existing prompt tests still behave as before.
- I added E168 and E169 (P1, unit) to docs/EDGE-CASES.md. E167 was already taken.
- All 300 tests and ./check pass. I committed and pushed (1acf925).

**Files changed:** solution/nsit/cues.py, solution/nsit/hooks.py, tests/test_cues.py, tests/test_hooks.py, docs/EDGE-CASES.md

**Where it stands:** done; committed and pushed.
