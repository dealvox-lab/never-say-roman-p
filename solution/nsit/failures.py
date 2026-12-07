"""Turn a failed command into something safe to keep.

Only failures with a clear signature count. What is kept is the command (scrubbed),
the exit code and an error type. The error output itself is never kept: it is
where secrets leak (connection strings, env dumps).
"""
import re

from . import redact

_SIGNATURES = [
    ("command_not_found", re.compile(r"command not found|: not found\b|is not recognized as", re.I)),
    ("module_missing", re.compile(r"ModuleNotFoundError|No module named|Cannot find module|cannot find package", re.I)),
    ("no_such_script", re.compile(r"missing script|No rule to make target|no such command|unknown command|Unknown script", re.I)),
    ("no_such_file", re.compile(r"No such file or directory|ENOENT|can't open file", re.I)),
]


def classify(exit_code, stderr):
    """An error type, or None when the failure has no clear signature (grep finding nothing, a real test failure)."""
    if exit_code == 127:
        return "command_not_found"
    text = stderr or ""
    for kind, rx in _SIGNATURES:
        if rx.search(text):
            return kind
    return None


def failure_record(command, exit_code, stderr):
    kind = classify(exit_code, stderr)
    if kind is None:
        return None
    try:
        code = int(exit_code)
    except (TypeError, ValueError):
        code = None
    return {"command": redact.scrub(command or "")[0], "exit_code": code, "error_type": kind}


# Naming the failing simple command ---------------------------------------------------------------
# A compound line (`make test; echo $?`, `cd x && npm run lint`) reports one exit status for the whole
# line. A failure inside it is kept only when the message itself names the command that failed, and
# that command is one of the line's simple commands. The output is only read here, never kept.

_Q = "[`'‘’\"]"
_NAMERS = [
    ("no_such_script", re.compile(r"^\s*g?make(?:\[\d+\])?: \*\*\* No rule to make target " + _Q + r"([^`'‘’\"]+)" + _Q, re.M),
     lambda argv, name: _prog(argv) in ("make", "gmake") and name in _args(argv)),
    ("no_such_script", re.compile(r"^\s*npm (?:ERR!|error) Missing script: " + _Q + r"?([\w:.@/-]+)", re.M),
     lambda argv, name: _prog(argv) in ("npm", "pnpm", "yarn") and name in _args(argv)),
    ("command_not_found", re.compile(r"^\s*(?:[\w/.-]+: )?(?:line \d+: )?([\w.+/-]+): command not found\s*$", re.M),
     lambda argv, name: _prog(argv) == name.rsplit("/", 1)[-1]),
    ("command_not_found", re.compile(r"^\s*[\w/.-]*sh: \d+: ([\w.+/-]+): not found\s*$", re.M),
     lambda argv, name: _prog(argv) == name.rsplit("/", 1)[-1]),
    ("command_not_found", re.compile(r"^\s*zsh: command not found: ([\w.+/-]+)\s*$", re.M),
     lambda argv, name: _prog(argv) == name.rsplit("/", 1)[-1]),
]


def _prog(argv):
    return argv[0].rsplit("/", 1)[-1] if argv else ""


def _args(argv):
    return [a for a in argv[1:] if not a.startswith("-")]


def name_failure(command, text):
    """(error_type, simple command) when the message names a simple command of this line that failed."""
    from . import match
    cmds = match.simple_commands(command or "")
    for kind, rx, fits in _NAMERS:
        for m in rx.finditer(text or ""):
            for argv in cmds:
                if fits(argv, m.group(1)):
                    return kind, " ".join(argv)
    return None
