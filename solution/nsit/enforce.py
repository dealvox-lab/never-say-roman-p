"""Job 6: stop a rule being broken again.

A rule is enforceable when it has an `enforce` spec (kept rules) or is an enforceable human line
(written.py). PreToolUse checks Bash commands and file writes against them:

- a rule broken before (count >= 1, across sessions) -> deny, with the rule, its source and the instead;
- otherwise the job 3 preflight goes first (a preflighted action didn't run, so nothing counts);
- otherwise a first break -> count 1 and a reminder as context. Never `allow`: the normal permission
  flow still applies, and the reminder arrives with the result.

Counts live in .claude/nsit/breaks.json (ids and numbers only), under the store lock. Stale rules
and rules whose until-condition is met never count. Kept rules win over written ones on the same call.
A Write spec with mode "existing" matches only a file that already exists, so "never edit db/migrations/"
lets a new migration through. A correction in the person's prompt ("I told you", "how many times", "not X, Y", "again") counts as a
break of the rule it names.
"""
import os
import re

from . import conditions, globs, match, redact, render, session, trace, written
from .store import Store

BREAKS = "breaks.json"
MAX_PATTERN = 200
_NESTED = re.compile(r"\((?:[^()\\]|\\.)*[+*}]\)\s*[+*{]")  # (a+)+, (x*)*, (a{2,})+ ...
WRITE_TOOLS = ("Edit", "Write", "MultiEdit")

DENY = ("never-say-it-twice: blocked. This breaks a rule that was already broken {n} before:\n"
        "{rule}\nSource: {source}.{instead}\n"
        "Do it the agreed way. If the person wants an exception, ask them first.")
REMIND = ("never-say-it-twice: this command or edit breaks a rule agreed earlier:\n{rule}\nSource: {source}.{instead}\n"
          "This was recorded as a break; next time it will be blocked. If it was a mistake, use the agreed way now.")
CORRECTED = ("never-say-it-twice: the person is correcting a repeat of a rule agreed earlier:\n{rules}\n"
             "This counts as a break. Follow the rule from now on. If it isn't enforced yet (a line written in an "
             "instruction file, or a kept rule without enforce), use the remember skill to store it with an "
             "`enforce` spec (tool, pattern, instead, example), quoting the person's words.")
CORRECTION_NEW = ("never-say-it-twice: this sounds like a correction of something said before. If it is a lasting "
                  "rule, store it with the remember skill, with an `enforce` spec (tool, pattern, instead, example) "
                  "so a repeat is blocked next time.")

_STRONG = re.compile(r"\bI\s+told\s+you\b|\bhow\s+many\s+times\b", re.I)
_AGAIN = re.compile(r"\bagain\b", re.I)
_NOT_XY = re.compile(r"\bnot\s+`?([^,;`\n]+?)`?\s*[,;]\s*(?:use\s+|but\s+|it'?s\s+)?`?([^,;`.\n]+)`?", re.I)


# Validation ---------------------------------------------------------------------------------------

def validate(raw, root=None):
    """(spec, None) or (None, reason). The spec is the stored form."""
    if not isinstance(raw, dict):
        return None, "enforce must be an object"
    tool = raw.get("tool")
    instead = raw.get("instead") if isinstance(raw.get("instead"), str) else ""
    example = raw.get("example")
    if not isinstance(example, str) or not example.strip():
        return None, "enforce.example is required: a command or path the rule forbids"
    if tool == "Bash":
        pattern = raw.get("pattern")
        if not isinstance(pattern, str) or not pattern.strip():
            return None, "enforce.pattern is required for Bash"
        if len(pattern) > MAX_PATTERN:
            return None, "enforce.pattern is longer than {} characters".format(MAX_PATTERN)
        if _NESTED.search(pattern):
            return None, "enforce.pattern has a nested repeat like (a+)+; write it without one"
        try:
            rx = re.compile(pattern)
        except re.error as e:
            return None, "enforce.pattern doesn't compile ({})".format(e)
        if not _bash_hit(rx, example):
            return None, "enforce.pattern doesn't match its own example"
        return {"tool": "Bash", "pattern": pattern, "instead": instead.strip(), "example": example.strip()}, None
    if tool in ("Write",) + WRITE_TOOLS:
        g = globs.normalise(raw.get("glob") if isinstance(raw.get("glob"), str) else "", root)
        if not g:
            return None, "enforce.glob must be a path or glob inside the project"
        ex = globs.normalise(example, root) or ""
        if not globs.matches(g, ex.rstrip("*").rstrip("/") if ex.endswith("/**") else ex):
            return None, "enforce.glob doesn't match its own example"
        mode = raw.get("mode")
        if mode not in (None, "any", "existing"):
            return None, "enforce.mode must be \"existing\" (only files that already exist) or \"any\""
        spec = {"tool": "Write", "glob": g, "instead": instead.strip(), "example": example.strip()}
        if mode == "existing":
            spec["mode"] = "existing"
        return spec, None
    return None, "enforce.tool must be Bash or Write"


def write_hit(spec, root, rel):
    """A write to rel breaks a Write spec: the glob matches, and with mode "existing" the file is already there."""
    if not rel or not globs.matches(spec.get("glob", ""), rel):
        return False
    return spec.get("mode") != "existing" or os.path.lexists(os.path.join(root, rel))


def _bash_hit(rx, command):
    try:
        return any(rx.search(" ".join(argv)) for argv in match.simple_commands(command))
    except re.error:
        return False


# Matching -----------------------------------------------------------------------------------------

def _kept(root, tool, command, rel):
    """Active kept rules with enforce that this call breaks."""
    store = Store(root)
    if not store.exists():
        return []
    hits, met = [], []
    for r in store.read().get("rules", []):
        e = r.get("enforce") if isinstance(r, dict) else None
        if not isinstance(e, dict) or not r.get("id") or r.get("status") != "active" or r.get("stale"):
            continue
        if r.get("until") and conditions.until_met(r, root) is True:
            met.append(r["id"])
            continue
        try:
            if tool == "Bash" and e.get("tool") == "Bash" and _bash_hit(re.compile(e.get("pattern", "")), command):
                hits.append(r)
            elif tool == "Write" and e.get("tool") == "Write" and write_hit(e, root, rel):
                hits.append(r)
        except re.error:
            continue
    if met:  # a condition met mid-session: the rule ends now instead of blocking (E68)
        from . import lifecycle
        lifecycle.retire_met(root, met)
    return hits


def written_rules(data, root):
    """Human lines from the session cache (filled at SessionStart), or a fresh scan."""
    sid = data.get("session_id")
    state = session.load(sid) if sid else {}
    cache = state.get("written")
    if isinstance(cache, dict) and cache.get("root") == root and isinstance(cache.get("rules"), list):
        return cache["rules"]
    found = written.scan(root)
    if sid:
        state["written"] = {"root": root, "rules": redact.scrub_obj(found)}
        session.save(sid, state)
    return found


def cache_written(data, root):
    sid = data.get("session_id")
    if not sid:
        return
    state = session.load(sid)
    state["written"] = {"root": root, "rules": redact.scrub_obj(written.scan(root))}
    session.save(sid, state)


def _written_hits(data, root, tool, command, rel):
    hits = []
    for rec in written_rules(data, root):
        if not isinstance(rec, dict) or rec.get("tool") != tool:
            continue
        if tool == "Bash" and not match.runs(rec.get("command", ""), command):
            continue
        if tool == "Write" and not write_hit(rec, root, rel):
            continue
        text = written.current_text(root, rec)
        if text is None:
            continue  # the line was edited or removed: it no longer applies
        hits.append(dict(rec, text=text))
    return hits


def _view(hit):
    """(id, rule line, source, instead) for a kept rule or a written line."""
    if "text" in hit and "file" in hit:
        return hit["id"], hit["text"], "written in {} (line {})".format(hit["file"], hit.get("line")), hit.get("instead")
    src = hit.get("source", {})
    return (hit["id"], render.line_for(hit), "{}, {}".format(src.get("who", "the user"), src.get("date", "?")),
            (hit.get("enforce") or {}).get("instead"))


def _views(hits):
    return [_view(h) for h in hits]


def _bump(root, ids):
    store = Store(root)

    def change(d):
        counts = d.get("counts") if isinstance(d.get("counts"), dict) else {}
        for i in ids:
            counts[i] = int(counts.get(i, 0) or 0) + 1
        return {"version": 1, "counts": counts}
    return store.update_json(BREAKS, change)["counts"]


def counts(root):
    store = Store(root)
    if not store.exists():
        return {}
    c = store.read_json(BREAKS).get("counts")
    return c if isinstance(c, dict) else {}


def _message(tpl, views, n=None):
    v = views[0]
    instead = "\nInstead: {}.".format(v[3].rstrip(".")) if v[3] else ""
    rule = "\n".join(x[1] for x in views)
    times = "once" if n == 1 else "{} times".format(n)
    return tpl.format(rule=rule, source=v[2], instead=instead, n=times)


def check(data, root, tool, tool_input, preflight):
    """The PreToolUse output for a Bash command or a file write; preflight() is the job 3 check."""
    command = tool_input.get("command") if tool == "Bash" else None
    rel = None
    if tool == "Write":
        rel = globs.relpath(root, tool_input.get("file_path"))
        if rel is None:
            return preflight()
    hits = _kept(root, tool, command, rel) or _written_hits(data, root, tool, command, rel)
    if not hits:
        return preflight()
    views = _views(hits)
    ids = [v[0] for v in views]
    before = counts(root)
    if max(int(before.get(i, 0) or 0) for i in ids) >= 1:
        after = _bump(root, ids)
        store = Store(root)
        for i in ids:
            store.append_history({"event": "blocked", "id": i})
        trace.log(data, root, "PreToolUse", "enforce_deny", ids)
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": _message(DENY, views, max(after[i] for i in ids) - 1)}}
    pre = preflight()
    if pre:
        return pre  # the action didn't run; the retry is what counts
    _bump(root, ids)
    store = Store(root)
    for i in ids:
        store.append_history({"event": "broken", "id": i})
    trace.log(data, root, "PreToolUse", "enforce_remind", ids)
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": _message(REMIND, views)}}


# Corrections in the person's prompt ---------------------------------------------------------------

def _mentions(text, view_hit, allow_instead):
    low = text.lower()
    if isinstance(view_hit.get("enforce"), dict):  # a kept rule
        e = view_hit["enforce"]
        forbidden, instead = e.get("example") or "", e.get("instead") or ""
    else:  # a written line
        forbidden = view_hit.get("command") or view_hit.get("glob") or ""
        instead = view_hit.get("instead") or ""
    if forbidden and forbidden.lower() in low:
        return True
    return bool(allow_instead and instead and instead.lower() in low)


def _not_x_hits(prompt, kept, written_recs):
    out = []
    for m in _NOT_XY.finditer(prompt):
        x = m.group(1).strip()
        for r in kept:
            try:
                if _bash_hit(re.compile(r["enforce"].get("pattern", "")), x):
                    out.append(r)
            except re.error:
                pass
        for rec in written_recs:
            if rec.get("tool") == "Bash" and match.runs(rec.get("command", ""), x):
                out.append(rec)
    return out


def correction(data, root, prompt):
    """(context text, is_correction) for a prompt that corrects a repeat; (None, False) otherwise."""
    strong = bool(_STRONG.search(prompt))
    not_xy = bool(_NOT_XY.search(prompt))
    again = bool(_AGAIN.search(prompt))
    if not (strong or not_xy or again):
        return None, False
    store = Store(root)
    kept = [r for r in (store.read().get("rules", []) if store.exists() else [])
            if isinstance(r, dict) and isinstance(r.get("enforce"), dict) and r.get("id") and conditions.applies(r, root)]
    recs = [r for r in written_rules(data, root) if isinstance(r, dict)]
    hits = _not_x_hits(prompt, kept, recs) if not_xy else []
    for r in kept + recs:  # a bare "again" counts only when the forbidden thing itself is named
        if r not in hits and _mentions(prompt, r, allow_instead=strong or not_xy):
            hits.append(r)
    live = []
    for h in hits:
        if "file" in h and "enforce" not in h:
            text = written.current_text(root, h)
            if text is None:
                continue
            h = dict(h, text=text)
        if h["id"] not in [x["id"] for x in live]:
            live.append(h)
    if live:
        ids = [h["id"] for h in live]
        _bump(root, ids)
        for i in ids:
            store.append_history({"event": "corrected", "id": i})
        trace.log(data, root, "UserPromptSubmit", "correction", ids)
        lines = []
        for v in _views(live):
            lines.append("{} (source: {}{})".format(v[1], v[2], "; instead: " + v[3] if v[3] else ""))
        return CORRECTED.format(rules="\n".join(lines)), True
    if strong:
        trace.log(data, root, "UserPromptSubmit", "correction", [])
        return CORRECTION_NEW, True
    return None, False
