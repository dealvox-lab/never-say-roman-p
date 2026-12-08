---
name: status
description: Show whether never-say-it-twice is working in this project and what it keeps. Use when the person runs /never-say-it-twice-rp:status, asks whether the project memory plugin is working, or a never-say-it-twice message says to run status. Read-only.
---

# never-say-it-twice status

1. Find the status command in your context: the never-say-it-twice session-start note has a line starting `Status (read-only, ...)` with a command ending in `nsit.py" status`. Run it exactly as shown, with the Bash tool, and nothing added (no flags, pipes or redirects). Run it alone; don't chain other commands. It is read-only and needs no permission prompt.
2. Show the person its output as it is, in a code block.
3. Then add one line: "healthy", or what each `problem:` line means for them and what fixes it. Exit code 1 only means problems are listed; it is not a crash.
   - `.claude/ is not writable here`: nothing will be kept until the folder can be written.
   - `git: not available`: everything works; rules that end when a branch is merged or a tag exists stay active.
   - `errors:`: the plugin skipped some hook work and carried on; only the error type was kept.

If there is no never-say-it-twice session-start note in your context, its hooks did not run. Say so, and point to the Requirements in the plugin's README: python3 3.8 or later (on macOS from the developer tools, `xcode-select --install`), on macOS or Linux, then restart Claude Code. Do not search for or run the plugin's files any other way.
