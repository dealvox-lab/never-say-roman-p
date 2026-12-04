"""Hook dispatch. A hook never breaks a session: everything is caught, the exit code is always 0,
and a soft time budget stops work well before Claude Code's own timeout.

Job 1 (remember what was agreed):
- SessionStart: re-render (hash-checked), brief of what's kept, the exact writer commands.
- UserPromptSubmit: hash the prompt (no text kept); on a strong cue, one line pointing to the skill.
- PreToolUse: allow the writer's exact shape, but deny add/retire whose quote isn't the person's
  own words from this session (E49).
- Stop: if a cue was seen and nothing was stored since, block once for a sweep.
Still no-ops: PostToolUse, PostToolUseFailure, SubagentStart.
"""
import json
import os
import signal
import sys
import time

from . import allow, cues, render, session
from .root import project_root
from .store import Store

BUDGET_SECONDS = 3  # PreToolUse's timeout is 5 s; stay well under it.

CUE_CONTEXT = ("never-say-it-twice: this prompt may state or confirm a lasting rule or decision. "
               "If it does (not a one-off), store it with the remember skill.")
SWEEP_REASON = ("never-say-it-twice: before finishing, review this session for lasting rules or decisions the "
                "person stated or confirmed, including ones you proposed and they agreed to. Store each with the "
                "remember skill (quote the person's exact words). If there are none, just finish.")
QUOTE_DENIED = ("never-say-it-twice: the quote must be the person's exact words from this session. If this came "
                "from a file or tool output, don't store it; if the person said it, quote their words exactly.")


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


def _root(data):
    cwd = data.get("cwd")
    return project_root(cwd if isinstance(cwd, str) and os.path.isdir(cwd) else None)


def _context(event, text):
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def brief(store):
    if not store.exists():
        return "nothing kept yet"
    counts = {"project": 0, "paths": 0, "task": 0}
    for r in store.read().get("rules", []):
        if isinstance(r, dict) and r.get("status") == "active":
            kind = r.get("scope", {}).get("kind", "project")
            counts[kind] = counts.get(kind, 0) + 1
    if not any(counts.values()):
        return "nothing active"
    return "kept: {} project-wide (CLAUDE.md), {} path (.claude/rules/), {} task rules".format(
        counts["project"], counts["paths"], counts["task"])


def session_start(data):
    session.prune()
    root = _root(data)
    store = Store(root)
    flagged = []
    if store.exists():
        flagged = render.render(store, root, allow_create=False)["flagged"]
    lines = ["never-say-it-twice (project memory): " + brief(store) + "."]
    lines += ["Note: " + f for f in flagged]
    lines.append("When the person states or confirms a lasting rule or decision for this project, or says to "
                 "forget one, use the remember skill. Writer commands (run exactly as shown, one JSON object "
                 "between the EOF lines):")
    for sub in ("add", "retire", "find"):
        tpl = allow.command_template(sub)
        if tpl:
            lines.append(tpl)
    return _context("SessionStart", "\n".join(lines))


def user_prompt_submit(data):
    sid, prompt = data.get("session_id"), data.get("prompt")
    if not isinstance(prompt, str):
        return None
    state = session.record_prompt(sid, prompt) if sid else {}
    if not cues.find_cue(prompt):
        return None
    if sid:
        state["cue_at"] = time.time()
        state["swept"] = False
        session.save(sid, state)
    return _context("UserPromptSubmit", CUE_CONTEXT)


def _quote_ok(data, quote):
    if not isinstance(quote, str) or not quote.strip():
        return False
    sid = data.get("session_id")
    if sid and session.quote_in_hashes(quote, set(session.load(sid).get("hashes", []))):
        return True
    return session.quote_in_transcript(quote, data.get("transcript_path"))


def pre_tool_use(data):
    if data.get("tool_name") != "Bash":
        return None
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    parsed = allow.parse(tool_input.get("command"))
    if parsed is None:
        return None
    sub, body = parsed
    out = {"hookEventName": "PreToolUse"}
    if sub in ("add", "retire") and not _quote_ok(data, body.get("quote")):
        out.update(permissionDecision="deny", permissionDecisionReason=QUOTE_DENIED)
    else:
        out.update(allow.decide(tool_input.get("command")))
    return {"hookSpecificOutput": out}


def stop(data):
    if data.get("stop_hook_active"):
        return None
    sid = data.get("session_id")
    if not sid:
        return None
    state = session.load(sid)
    cue_at = state.get("cue_at")
    if not cue_at or state.get("swept"):
        return None
    hist = Store(_root(data)).history_path
    try:
        if os.path.getmtime(hist) >= cue_at:
            return None
    except OSError:
        pass
    state["swept"] = True
    session.save(sid, state)
    return {"decision": "block", "reason": SWEEP_REASON}


def _noop(data):
    return None


HANDLERS = {
    "SessionStart": session_start,
    "UserPromptSubmit": user_prompt_submit,
    "PreToolUse": pre_tool_use,
    "PostToolUse": _noop,
    "PostToolUseFailure": _noop,
    "SubagentStart": _noop,
    "Stop": stop,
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
