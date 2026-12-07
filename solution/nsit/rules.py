"""Rules: add, retire, find. The skill decides content; code stamps the date, fills defaults,
merges exact duplicates and refuses secrets. Every write goes through Store (locked, scrubbed).
"""
import binascii
import math
import os
import re
import subprocess
import time

from . import globs, redact

SCOPES = ("project", "paths", "task")
MAX_TEXT = 300
NOT_STATED = "not stated"


def normalise(text):
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    return t.rstrip(". ")


def today():
    return time.strftime("%Y-%m-%d")


def git_user(root):
    try:
        out = subprocess.run(["git", "config", "user.name"], cwd=root, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=0.5)
    except (OSError, subprocess.SubprocessError):
        return None
    name = out.stdout.decode("utf-8", "replace").strip()
    return name if out.returncode == 0 and name else None


def _new_id(existing):
    while True:
        rid = "r-" + binascii.hexlify(os.urandom(3)).decode()
        if rid not in existing:
            return rid


def _str(v):
    return v.strip() if isinstance(v, str) else ""


def _strs(v):
    if not isinstance(v, list):
        return []
    return [x.strip() for x in v if isinstance(x, str) and x.strip()]


def parse_scope(raw, root=None):
    """(scope dict, None) or (None, reason)."""
    if raw is None:
        raw = {}
    if isinstance(raw, str):
        raw = {"kind": raw}
    if not isinstance(raw, dict):
        return None, "scope must be an object"
    kind = _str(raw.get("kind")) or "project"
    if kind not in SCOPES:
        return None, "scope.kind must be one of: " + ", ".join(SCOPES)
    scope = {"kind": kind}
    if kind == "paths":
        given = _strs(raw.get("paths"))
        if not given:
            return None, "scope.paths needs at least one path or glob"
        paths = []
        for g in given:
            p = globs.normalise(g, root)
            if p is None:
                return None, "scope.paths must be paths inside the project (no '..')"
            if p not in paths:
                paths.append(p)
        scope["paths"] = paths
    if kind == "task":
        task = _str(raw.get("task"))
        if not task:
            return None, "scope.task needs a short description of the task"
        scope["task"] = task
        scope["keywords"] = _strs(raw.get("keywords"))
        scope["commands"] = _strs(raw.get("commands"))
    return scope, None


def dup_key(text, scope):
    return (normalise(text), scope.get("kind"), tuple(sorted(scope.get("paths", []))),
            normalise(scope.get("task", "")))


def add(store, data, root):
    """Returns (ok, message). Message: 'added <id>', 'merged into <id>' or 'rejected: <reason>'."""
    if not isinstance(data, dict):
        return False, "rejected: expected a JSON object"
    quote = _str(data.get("quote"))
    if not quote:
        return False, "rejected: quote (the person's own words) is required"
    who = _str(data.get("who")) or git_user(root) or "the user"
    return _add(store, root, data, {"who": who, "date": today(), "quote": quote})


def add_learned(store, root, data, lesson_id, anchors=None):
    """A rule from a resolved failure lesson: no quote, sourced 'learned from a failed run'."""
    return _add(store, root, data, {"who": LEARNED, "date": today(), "lesson": lesson_id}, anchors)


LEARNED = "learned from a failed run"


def _add(store, root, data, source, anchors=None):
    from . import enforce  # enforce imports written, which imports this module
    text = _str(data.get("text"))
    if not text or "\n" in text:
        return False, "rejected: text must be one non-empty line"
    if len(text) > MAX_TEXT:
        return False, "rejected: text is longer than {} characters; make it one short imperative line".format(MAX_TEXT)
    problem = redact.check_record({"text": text, "enforce": data.get("enforce")})
    if problem:
        return False, problem
    scope, err = parse_scope(data.get("scope"), root)
    if err:
        return False, "rejected: " + err
    spec = None
    if data.get("enforce") is not None:
        spec, err = enforce.validate(data.get("enforce"), root)
        if err:
            return False, "rejected: " + err
    why = _str(data.get("why")) or NOT_STATED
    key = dup_key(text, scope)
    result = {}

    def change(d):
        rules = d.setdefault("rules", [])
        for r in rules:
            if r.get("status") == "active" and dup_key(r.get("text", ""), r.get("scope", {})) == key:
                result["merged"] = r["id"]
                if spec and not r.get("enforce"):
                    r["enforce"] = spec
                    result["enforce_added"] = True
                return d
        rid = _new_id({r.get("id") for r in rules})
        rule = {"id": rid, "text": text, "why": why, "scope": scope, "status": "active", "source": source}
        if spec:
            rule["enforce"] = spec
        if anchors:
            rule["anchors"] = anchors
        rules.append(rule)
        result["added"] = rid
        return d

    store.update(change)
    if "merged" in result:
        store.append_history({"event": "merged", "id": result["merged"], "text": text})
        return True, "merged into " + result["merged"] + ("; enforce added" if result.get("enforce_added") else "")
    store.append_history({"event": "added", "id": result["added"], "text": text, "who": source["who"]})
    return True, "added " + result["added"]


def retire(store, data):
    if not isinstance(data, dict):
        return False, "rejected: expected a JSON object"
    rid, text = _str(data.get("id")), _str(data.get("text"))
    reason = _str(data.get("reason")) or NOT_STATED
    if not _str(data.get("quote")):
        return False, "rejected: quote (the person's own words) is required"
    if not rid and not text:
        return False, "rejected: give the rule's id or its text"
    result = {}

    def change(d):
        for r in d.get("rules", []):
            if r.get("status") != "active":
                continue
            if (rid and r.get("id") == rid) or (text and normalise(r.get("text", "")) == normalise(text)):
                r["status"] = "retired"
                r["retired"] = {"date": today(), "reason": reason}
                result["id"] = r["id"]
                return d
        return d

    store.update(change)
    if "id" not in result:
        return False, "rejected: no active rule matches; run find to see what is kept"
    store.append_history({"event": "retired", "id": result["id"], "reason": reason})
    return True, "retired " + result["id"]


INSTRUCTION_FILES = ("CLAUDE.md", "CLAUDE.local.md", os.path.join(".claude", "CLAUDE.md"), "AGENTS.md")


def instruction_files(root):
    files = [os.path.join(root, f) for f in INSTRUCTION_FILES]
    rules_dir = os.path.join(root, ".claude", "rules")
    try:
        files += sorted(os.path.join(rules_dir, n) for n in os.listdir(rules_dir) if n.endswith(".md"))
    except OSError:
        pass
    return [f for f in files if os.path.isfile(f)]


def find(store, root, data):
    words = [w for w in re.findall(r"\w+", (data or {}).get("words", "") if isinstance(data, dict) else "", re.U)
             if len(w) > 1]
    if not words:
        return False, "rejected: give some words to look for"
    lw = [w.lower() for w in words]
    need = max(1, int(math.ceil(len(lw) / 2.0)))
    hits = []

    def score(line):
        low = line.lower()
        return sum(1 for w in lw if w in low)

    for r in store.read().get("rules", []):
        if r.get("status") == "active":
            s = score(r.get("text", ""))
            if s >= need:
                hits.append((s, "nsit {} ({}): {}".format(r["id"], r.get("scope", {}).get("kind", "project"), r["text"])))
    for path in instruction_files(root):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()[:2000]
        except OSError:
            continue
        rel = os.path.relpath(path, root)
        for i, line in enumerate(lines, 1):
            s = score(line)
            if s >= need and line.strip():
                hits.append((s, "{}:{}: {}".format(rel, i, line.strip())))
    hits.sort(key=lambda h: -h[0])
    if not hits:
        return True, "nothing found"
    return True, "\n".join(h[1] for h in hits[:20])
