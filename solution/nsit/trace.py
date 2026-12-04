"""Test observability: with NSIT_TRACE=1, one JSON line per evaluation to $TMPDIR/nsit-<uid>/trace.jsonl.

Rule ids only, never rule text, prompts or commands. Every evaluation is logged, also when nothing
matched (ids: []), so a scenario can prove a rule was absent and not just that a line is missing.
"""
import json
import os
import time

from . import session


def enabled():
    return os.environ.get("NSIT_TRACE") == "1"


def path():
    return os.path.join(session._dir(), "trace.jsonl")


def log(data, root, hook, kind, ids, seen=()):
    if not enabled():
        return
    rec = {
        "t": round(time.time(), 3),
        "root": root,
        "session": data.get("session_id") if isinstance(data.get("session_id"), str) else None,
        "agent": data.get("agent_id") if isinstance(data.get("agent_id"), str) else None,
        "hook": hook,
        "tool": data.get("tool_name") if isinstance(data.get("tool_name"), str) else None,
        "kind": kind,
        "ids": sorted(ids),
        "seen": sorted(seen),
    }
    try:
        fd = os.open(path(), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass
