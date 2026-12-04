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
