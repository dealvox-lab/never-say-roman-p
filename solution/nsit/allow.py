"""The allow hook: the plugin's most security-sensitive code.

It returns an "allow" decision for exactly one command shape, the plugin's own
writer, and no decision for anything else (so the normal permission flow applies):

    python3 "<plugin root>/scripts/nsit.py" <sub> <<'EOF'
    <JSON object, one or more lines>
    EOF

- <sub> is on ALLOWED_SUBCOMMANDS (the writer, plus the read-only find).
- The path is absolute and double-quoted, holds none of $ ` \\ ", and its realpath
  is the realpath of paths.nsit_script(). The command template we give Claude
  comes from the same function.
- No body line is exactly EOF (so the heredoc can't end early), the body parses
  with json.loads to an object, and there is no CR or NUL anywhere.
- After the final EOF, at most one newline: nothing else runs.
- The quoted delimiter 'EOF' makes $(...) and backticks in the body inert.
"""
import json
import os
import re

from . import paths

ALLOWED_SUBCOMMANDS = ("add", "retire", "find", "replace-line", "lesson", "update")

_HEAD = re.compile(r"python3 \"([^\"\n]+)\" ([a-z][a-z-]*) <<'EOF'")
_UNSAFE_IN_QUOTES = set('$`\\"')


def _quotable(path):
    return not (set(path) & _UNSAFE_IN_QUOTES) and "\n" not in path


def command_template(sub):
    """The exact command Claude is told to run; JSON goes where <JSON> stands."""
    script = paths.nsit_script()
    if sub not in ALLOWED_SUBCOMMANDS or not _quotable(script):
        return None
    return "python3 \"{}\" {} <<'EOF'\n<JSON>\nEOF".format(script, sub)


def build_command(sub, obj):
    """A complete allowed command for obj (pretty-printed JSON)."""
    tpl = command_template(sub)
    if tpl is None:
        return None
    return tpl.replace("<JSON>", json.dumps(obj, indent=2, ensure_ascii=False))


def decide(command):
    """A PreToolUse decision dict for the exact shape, else None."""
    parsed = parse(command)
    if parsed is None:
        return None
    return {
        "permissionDecision": "allow",
        "permissionDecisionReason": "never-say-it-twice: its own memory writer (nsit.py {})".format(parsed[0]),
    }


def parse(command):
    """(subcommand, JSON object) for the exact shape, else None."""
    if not isinstance(command, str) or "\r" in command or "\x00" in command:
        return None
    text = command[:-1] if command.endswith("\n") else command
    lines = text.split("\n")
    if len(lines) < 3:
        return None
    m = _HEAD.fullmatch(lines[0])
    if not m:
        return None
    path, sub = m.group(1), m.group(2)
    if sub not in ALLOWED_SUBCOMMANDS:
        return None
    if lines[-1] != "EOF":
        return None
    body = lines[1:-1]
    if any(line == "EOF" for line in body):
        return None
    if not os.path.isabs(path) or not _quotable(path):
        return None
    if os.path.realpath(path) != os.path.realpath(paths.nsit_script()):
        return None
    try:
        obj = json.loads("\n".join(body))
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    return sub, obj
