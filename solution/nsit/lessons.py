"""Job 4: learn from what went wrong.

- PostToolUseFailure Bash: a failure with a clear signature (failures.classify) becomes a pending
  lesson in .claude/nsit/pending.json: the command (scrubbed), the exit code and the error type. The
  error output is never kept. The same failure again (any session) updates the lesson, no duplicate.
- PostToolUse Bash: the next few successful commands in that session are kept as fix candidates. A
  compound line that hid a failure (`make test; echo $?`) still records it, but only when the
  message names the simple command that failed and that command is in the line (failures.name_failure).
  The same naming applies to a failed compound line: the lesson names the simple command, not the line.
- Stop: this session's new lessons block once, listing failure and candidates, and ask Claude to
  resolve each ("Use X, not Y") or dismiss it.
- The writer's `lesson` subcommand settles them. A resolved lesson becomes a rule sourced "learned
  from a failed run", with enforce on the failed command and an anchor for what made it fail.
- A pending lesson lives through its own session and the next one.
"""
import hashlib
import re

from . import allow, failures, match, redact, rules, session, trace
from .store import Store

PENDING = "pending.json"
MAX_CANDIDATES = 3
MAX_LESSONS = 50
MAX_OUTPUT = 64 * 1024  # only the tail of a call's output is read, and none of it is kept
EXPIRE_AFTER = 2  # sessions that started (its own excluded) before a lesson is dropped

ERROR_WORDS = {
    "command_not_found": "command not found",
    "module_missing": "a missing module",
    "no_such_script": "no such script or make target",
    "no_such_file": "no such file",
}

STOP_HEAD = ("never-say-it-twice: before finishing, settle these failed commands from this session. For each, "
             "if a later command fixed it, store the lesson; if nothing fixed it, dismiss it.")
STOP_TAIL = ("Resolve (text must name the failed command): {{\"action\": \"resolve\", \"id\": \"<id>\", "
             "\"text\": \"Use X, not Y\", \"instead\": \"X\"}}; optional \"why\" (default: Y fails with <error>) and "
             "\"enforce\". Dismiss: {{\"action\": \"dismiss\", \"id\": \"<id>\"}}. Run exactly. " + allow.RUN_ALONE
             + "\n{cmd}")


def _norm(command):
    return re.sub(r"\s+", " ", (command or "").strip())


def lesson_id(command, error_type):
    return "l-" + hashlib.sha256((_norm(command) + "\n" + error_type).encode("utf-8")).hexdigest()[:10]


def exit_code(error):
    m = re.match(r"\s*Exit code (\d+)", error or "")
    return int(m.group(1)) if m else None


def _lessons(d):
    ls = d.get("lessons")
    return [l for l in ls if isinstance(l, dict) and l.get("id")] if isinstance(ls, list) else []


def pending(root):
    store = Store(root)
    return _lessons(store.read_json(PENDING)) if store.exists() else []


def exists(root, lid):
    return isinstance(lid, str) and any(l["id"] == lid for l in pending(root))


def _own(command):
    return allow.parse(command) is not None


# Hooks ----------------------------------------------------------------------------------------------

def _call(data):
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    command = ti.get("command")
    if data.get("tool_name") != "Bash" or not isinstance(command, str) or _own(command):
        return None
    return command


def _record(data, root, rec):
    """Keep one failure as a pending lesson (or refresh it), and open it for this session's candidates."""
    sid = data.get("session_id") if isinstance(data.get("session_id"), str) else ""
    lid = lesson_id(rec["command"], rec["error_type"])

    def change(d):
        ls = _lessons(d)
        for l in ls:
            if l["id"] == lid:
                if sid and sid not in l.setdefault("sessions", []):
                    l["sessions"].append(sid)
                l["aged_by"] = []  # fresh evidence: it lives on from this session
                l["last_seen"] = rules.today()
                break
        else:
            ls.append(dict(rec, id=lid, sessions=[sid] if sid else [], aged_by=[], candidates=[],
                           first_seen=rules.today(), last_seen=rules.today()))
        return {"version": 1, "lessons": ls[-MAX_LESSONS:]}

    Store(root).update_json(PENDING, change)
    if sid:
        state = session.load(sid)
        open_ids = state.setdefault("lessons_open", [])
        if lid not in open_ids:
            open_ids.append(lid)
        session.save(sid, state)
    trace.log(data, root, data.get("hook_event_name") or "PostToolUse", "lesson_pending", [lid])


def _named(command, text, code):
    """A failure record for the simple command the message names, or None."""
    named = failures.name_failure(command, text)
    if named is None:
        return None
    kind, simple = named
    cmds = match.simple_commands(command)
    last = " ".join(cmds[-1]) if cmds else ""
    return {"command": redact.scrub(simple)[0], "error_type": kind,
            "exit_code": code if code is not None and simple == last else "unknown"}


def record_failure(data, root):
    command = _call(data)
    if command is None or data.get("is_interrupt"):
        return None
    error = data.get("error") if isinstance(data.get("error"), str) else ""
    code = exit_code(error)  # "Exit code N" opens the message: read it before keeping only the tail
    error = error[-MAX_OUTPUT:]
    if len(match.simple_commands(command)) > 1:
        rec = _named(command, error, code)  # compound: only when the message names the command that failed
    else:
        rec = failures.failure_record(command, code, error)
    if rec is not None:
        _record(data, root, rec)
    return None


def _output(resp):
    if isinstance(resp, str):
        return resp[-MAX_OUTPUT:]
    if isinstance(resp, dict):
        text = "\n".join(v for v in (resp.get("stderr"), resp.get("stdout")) if isinstance(v, str))
        return text[-MAX_OUTPUT:]
    return ""


def record_success(data, root):
    """A failure the line hid (`make test; echo $?`) becomes a lesson; any other success may be a fix candidate."""
    command = _call(data)
    if command is None:
        return None
    rec = _named(command, _output(data.get("tool_response")), None)
    if rec is not None:
        _record(data, root, rec)
        return None  # a call that names a failure is never a candidate
    sid = data.get("session_id")
    if not sid:
        return None
    state = session.load(sid)
    open_ids = state.get("lessons_open") or []
    if not open_ids:
        return None
    cmd = redact.scrub(_norm(command))[0][:300]
    full = []

    def change(d):
        ls = _lessons(d)
        for l in ls:
            if l["id"] in open_ids:
                cands = l.setdefault("candidates", [])
                if len(cands) < MAX_CANDIDATES:
                    cands.append(cmd)
                if len(cands) >= MAX_CANDIDATES:
                    full.append(l["id"])
        return {"version": 1, "lessons": ls}

    Store(root).update_json(PENDING, change)
    trace.log(data, root, "PostToolUse", "lesson_candidate", open_ids)
    if full:
        state["lessons_open"] = [i for i in open_ids if i not in full]
        session.save(sid, state)
    return None


def expire(data, root):
    """At SessionStart: age lessons from other sessions; drop one once EXPIRE_AFTER sessions have started."""
    sid = data.get("session_id")
    store = Store(root)
    if not sid or not store.exists() or not store.read_json(PENDING):
        return
    dropped = []

    def change(d):
        keep = []
        for l in _lessons(d):
            if sid not in l.get("sessions", []) and sid not in l.setdefault("aged_by", []):
                l["aged_by"].append(sid)
            if len(l["aged_by"]) >= EXPIRE_AFTER:
                dropped.append(l["id"])
                continue
            keep.append(l)
        return {"version": 1, "lessons": keep}

    store.update_json(PENDING, change)
    for lid in dropped:
        store.append_history({"event": "lesson_expired", "id": lid})


def stop_reason(data, root):
    """The Stop text for this session's lessons not asked about yet, or None. Marks them asked."""
    sid = data.get("session_id")
    if not sid:
        return None
    state = session.load(sid)
    asked = state.get("lessons_asked") or []
    todo = [l for l in pending(root) if sid in l.get("sessions", []) and l["id"] not in asked]
    if not todo:
        return None
    lines = [STOP_HEAD]
    for l in todo:
        lines.append("- {id}: `{cmd}` failed (exit {code}, {kind}). Commands that ran after it: {cands}.".format(
            id=l["id"], cmd=l.get("command", ""), code=l.get("exit_code"),
            kind=ERROR_WORDS.get(l.get("error_type"), l.get("error_type")),
            cands=", ".join("`{}`".format(c) for c in l.get("candidates", [])) or "none"))
    lines.append(STOP_TAIL.format(cmd=allow.command_template("lesson") or "(writer unavailable)"))
    state["lessons_asked"] = asked + [l["id"] for l in todo]
    session.save(sid, state)
    trace.log(data, root, "Stop", "lesson_stop", [l["id"] for l in todo])
    return "\n".join(lines)


# Writer ---------------------------------------------------------------------------------------------

def _argv(command):
    cmds = match.simple_commands(command or "")
    return cmds[0] if cmds else []


def anchor_for(command, error_type):
    """What made the command fail, for job 2 to check later. None when there's nothing to anchor."""
    argv = _argv(command)
    if not argv:
        return None
    args = [a for a in argv[1:] if not a.startswith("-") and "=" not in a]
    prog = argv[0].rsplit("/", 1)[-1]
    if error_type == "no_such_script":
        if prog in ("make", "gmake") and args:
            return {"kind": "make_target", "name": args[0], "file": "Makefile"}
        if prog in ("npm", "pnpm", "yarn") and args:
            name = args[1] if args[0] in ("run", "run-script") and len(args) > 1 else args[0]
            return {"kind": "npm_script", "name": name, "file": "package.json"}
        return None
    if error_type == "command_not_found":
        return {"kind": "command", "name": prog}
    if error_type == "no_such_file":
        paths = [a for a in args if "/" in a or "." in a]
        return {"kind": "file", "name": paths[0]} if paths else None
    return None


def _default_pattern(command):
    words = _argv(command)[:2]
    return "^" + r"\s+".join(re.escape(w) for w in words) + r"(?:\s|$)" if words else None


def handle(store, root, body):
    """`lesson` writer: (ok, message)."""
    action = body.get("action")
    if action == "list":
        ls = pending(root)
        if not ls:
            return True, "no pending lessons"
        return True, "\n".join("{}: `{}` (exit {}, {}); candidates: {}".format(
            l["id"], l.get("command"), l.get("exit_code"), ERROR_WORDS.get(l.get("error_type"), l.get("error_type")),
            ", ".join(l.get("candidates", [])) or "none") for l in ls)
    lid = body.get("id")
    lesson = next((l for l in pending(root) if l["id"] == lid), None)
    if lesson is None:
        return False, "rejected: no pending lesson {}; run lesson list".format(lid)
    if action == "dismiss":
        _remove(store, lid)
        store.append_history({"event": "lesson_dismissed", "id": lid})
        return True, "dismissed " + lid
    if action != "resolve":
        return False, "rejected: action must be list, resolve or dismiss"
    failed = lesson.get("command", "")
    key = " ".join(_argv(failed)[:2])
    text = body.get("text") if isinstance(body.get("text"), str) else ""
    if not key or key.lower() not in re.sub(r"\s+", " ", text.lower()):
        return False, "rejected: text must name the failed command (`{}`), e.g. \"Use X, not {}\"".format(key, key)
    instead = body.get("instead") if isinstance(body.get("instead"), str) else ""
    why = body.get("why") if isinstance(body.get("why"), str) and body.get("why").strip() else \
        "`{}` fails with {}".format(key, ERROR_WORDS.get(lesson.get("error_type"), lesson.get("error_type")))
    enforce = body.get("enforce")
    if enforce is None and _default_pattern(failed):
        enforce = {"tool": "Bash", "pattern": _default_pattern(failed), "instead": instead, "example": failed}
    data = {"text": text, "why": why, "scope": body.get("scope"), "enforce": enforce}
    anchor = anchor_for(failed, lesson.get("error_type"))
    ok, msg = rules.add_learned(store, root, data, lid, [anchor] if anchor else None)
    if ok:
        _remove(store, lid)
        store.append_history({"event": "lesson_resolved", "id": lid})
    return ok, msg


def _remove(store, lid):
    store.update_json(PENDING, lambda d: {"version": 1, "lessons": [l for l in _lessons(d) if l["id"] != lid]})
