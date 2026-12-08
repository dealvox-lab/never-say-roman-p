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

One more shape, for the read-only status (the /never-say-it-twice-rp:status skill), with no stdin:

    python3 "<plugin root>/scripts/nsit.py" status

One line, the same path checks, no flags or arguments, at most one trailing newline.

chained() spots our exact writer or status command with something else before it or after the closing
EOF (`... EOF` then `make test`, `<<'EOF' && make test`, `cd x && python3 ...`). The hook denies that
with CHAINED_DENIED, so Claude reruns the writer alone instead of the call dying in a permission check.
A deny grants nothing, so a false positive costs one retry.
"""
import json
import os
import re

from . import paths

ALLOWED_SUBCOMMANDS = ("add", "retire", "find", "replace-line", "lesson", "update")
READ_ONLY_PLAIN = ("status",)

_HEAD = re.compile(r"python3 \"([^\"\n]+)\" ([a-z][a-z-]*) <<'EOF'")
_PLAIN = re.compile(r"python3 \"([^\"\n]+)\" ([a-z][a-z-]*)")
_FIND = re.compile(r"python3 \"([^\"\n]+)\" ([a-z][a-z-]*)")
RUN_ALONE = "Run it alone; don't chain other commands."
CHAINED_DENIED = ("never-say-it-twice: run the writer command on its own, exactly as given, in one Bash call; "
                  "then run the other command separately.")
_UNSAFE_IN_QUOTES = set('$`\\"')


def _quotable(path):
    return not (set(path) & _UNSAFE_IN_QUOTES) and "\n" not in path


def command_template(sub):
    """The exact command Claude is told to run; JSON goes where <JSON> stands."""
    script = paths.nsit_script()
    if not _quotable(script):
        return None
    if sub in READ_ONLY_PLAIN:
        return "python3 \"{}\" {}".format(script, sub)
    if sub not in ALLOWED_SUBCOMMANDS:
        return None
    return "python3 \"{}\" {} <<'EOF'\n<JSON>\nEOF".format(script, sub)


def build_command(sub, obj):
    """A complete allowed command for obj (pretty-printed JSON)."""
    tpl = command_template(sub)
    if tpl is None or sub not in ALLOWED_SUBCOMMANDS:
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


def _own_script(path):
    return (os.path.isabs(path) and _quotable(path)
            and os.path.realpath(path) == os.path.realpath(paths.nsit_script()))


def parse(command):
    """(subcommand, JSON object) for the exact shape, else None."""
    if not isinstance(command, str) or "\r" in command or "\x00" in command:
        return None
    text = command[:-1] if command.endswith("\n") else command
    plain = _PLAIN.fullmatch(text)
    if plain:
        path, sub = plain.group(1), plain.group(2)
        if sub in READ_ONLY_PLAIN and _own_script(path):
            return sub, {}
        return None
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
    if not _own_script(path):
        return None
    try:
        obj = json.loads("\n".join(body))
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    return sub, obj


def chained(command):
    """True when command holds our exact writer (or status) command plus anything else around it."""
    if not isinstance(command, str) or parse(command) is not None:
        return False
    for m in _FIND.finditer(command):
        if not _own_script(m.group(1)):
            continue
        start = m.start()
        head_end = command.find("\n", start)
        head = command[start:] if head_end < 0 else command[start:head_end]
        heredoc = " <<'EOF'"
        at = head.find(heredoc, m.end() - start)
        if at == m.end() - start:  # writer: the body runs to the first line that is exactly EOF
            if head_end < 0:
                continue
            lines = command[head_end + 1:].split("\n")
            if "EOF" not in lines:
                continue
            n = lines.index("EOF")
            exact = "\n".join([head[:at + len(heredoc)]] + lines[:n + 1])
            rest = head[at + len(heredoc):] + "\n".join(lines[n + 1:])
        else:  # status: the command alone on its line
            exact = command[start:m.end()]
            rest = head[m.end() - start:] + ("" if head_end < 0 else command[head_end:])
        if parse(exact) is not None and (command[:start].strip() or rest.strip()):
            return True
    return False
