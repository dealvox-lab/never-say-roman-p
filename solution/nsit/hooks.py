"""Hook dispatch. A hook never breaks a session: everything is caught, the exit code is always 0,
and a soft time budget stops work well before Claude Code's own timeout.

Only PreToolUse acts so far (the allow hook). The other events are wired, as no-ops,
for the jobs to fill in: SessionStart, UserPromptSubmit, PostToolUse (Bash),
PostToolUseFailure (Bash), SubagentStart, Stop.
"""
import json
import os
import signal
import sys

from . import allow

BUDGET_SECONDS = 3  # PreToolUse's timeout is 5 s; stay well under it.


class _Budget(Exception):
    pass


def _parse(raw):
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    try:
        data = json.loads(raw) if raw and raw.strip() else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def pre_tool_use(data):
    if data.get("tool_name") != "Bash":
        return None
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    decision = allow.decide(tool_input.get("command"))
    if decision is None:
        return None
    out = {"hookEventName": "PreToolUse"}
    out.update(decision)
    return {"hookSpecificOutput": out}


def _noop(data):
    return None


HANDLERS = {
    "SessionStart": _noop,
    "UserPromptSubmit": _noop,
    "PreToolUse": pre_tool_use,
    "PostToolUse": _noop,
    "PostToolUseFailure": _noop,
    "SubagentStart": _noop,
    "Stop": _noop,
}


def _on_alarm(signum, frame):
    raise _Budget()


def run(event, stdin=None, stdout=None):
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    if os.environ.get("NSIT_DISABLE") == "1":
        return 0
    old = None
    try:
        if hasattr(signal, "SIGALRM"):
            old = signal.signal(signal.SIGALRM, _on_alarm)
            signal.alarm(BUDGET_SECONDS)
        raw = stdin.buffer.read() if hasattr(stdin, "buffer") else stdin.read()
        handler = HANDLERS.get(event)
        out = handler(_parse(raw)) if handler else None
        if out:
            stdout.write(json.dumps(out))
            stdout.flush()
    except Exception as e:  # includes _Budget; never let a hook fail the session
        try:
            sys.stderr.write("never-say-it-twice: {} hook skipped: {}\n".format(event, type(e).__name__))
        except Exception:
            pass
    finally:
        if old is not None:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)
    return 0
