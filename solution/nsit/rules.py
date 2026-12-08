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
    """A rule from a resolved failure lesson: no quote, sourced 'learned from a failed run'.
    The lesson's anchors are failure anchors: job 2 flags the rule stale once they exist."""
    return _add(store, root, data, {"who": LEARNED, "date": today(), "lesson": lesson_id}, anchors)


LEARNED = "learned from a failed run"


NEAR_DUP = 0.8
_STOPWORDS = {"a", "an", "the", "to", "for", "of", "in", "on", "and", "or", "with", "by", "is", "are", "be",
              "it", "this", "that", "we", "our", "all", "always", "use", "do"}


def topic_words(text):
    return {w for w in re.findall(r"[\w./:@-]+", (text or "").lower(), re.U) if w not in _STOPWORDS}


def near_duplicate(a, b):
    """Word overlap (Jaccard) of two rule texts, ignoring filler words."""
    wa, wb = topic_words(a), topic_words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / float(len(wa | wb)) >= NEAR_DUP


def _same_enforce(a, b):
    if not isinstance(a, dict) or not isinstance(b, dict) or a.get("tool") != b.get("tool"):
        return False
    key = "pattern" if a.get("tool") == "Bash" else "glob"
    return bool(a.get(key)) and a.get(key) == b.get(key)


def _scope_key(scope):
    return dup_key("", scope)[1:]


def prepare(data, root, source, anchors=None):
    """Validate the rule fields every writer shares. (rule dict without id, None) or (None, 'rejected: ...')."""
    from . import anchors as anchor_mod, conditions, enforce  # enforce imports written, which imports this module
    text = _str(data.get("text"))
    if not text or "\n" in text:
        return None, "rejected: text must be one non-empty line"
    if len(text) > MAX_TEXT:
        return None, "rejected: text is longer than {} characters; make it one short imperative line".format(MAX_TEXT)
    problem = redact.check_record({"text": text, "enforce": data.get("enforce"), "until": data.get("until")},
                                  ("text", "enforce", "until"))
    if problem:
        return None, problem
    scope, err = parse_scope(data.get("scope"), root)
    if err:
        return None, "rejected: " + err
    spec = None
    if data.get("enforce") is not None:
        spec, err = enforce.validate(data.get("enforce"), root)
        if err:
            return None, "rejected: " + err
    until, err = conditions.parse_until(data.get("until"), root)
    if err:
        return None, "rejected: " + err
    why = _str(data.get("why"))
    rule = {"text": text, "why": why or NOT_STATED, "scope": scope, "status": "active", "source": source}
    if why and data.get("why_inferred") is True:  # Claude's reading of the context, not the person's words
        rule["why_inferred"] = True
    if spec:
        rule["enforce"] = spec
    if until:
        rule["until"] = until
    found = [dict(a, failure=True) for a in anchors or [] if isinstance(a, dict)]
    for a in anchor_mod.extract(text, spec, scope, root):
        if (a["kind"], a["name"]) not in [(x.get("kind"), x.get("name")) for x in found]:
            found.append(a)
    if found:
        rule["anchors"] = found
    commit = conditions.head_commit(root)
    if commit:
        rule["created_at_commit"] = commit
    return rule, None


def _replaces(data):
    r = data.get("replaces")
    if isinstance(r, str) and r.strip():
        return [r.strip()]
    return [x.strip() for x in r if isinstance(x, str) and x.strip()] if isinstance(r, list) else []


def _add(store, root, data, source, anchors=None, placed=None):
    rule, err = prepare(data, root, source, anchors)
    if err:
        return False, err
    if placed:
        rule["placed"] = placed
    text, scope, spec = rule["text"], rule["scope"], rule.get("enforce")
    key = dup_key(text, scope)
    explicit = _replaces(data)
    result = {"replaced": []}

    def change(d):
        rules = d.setdefault("rules", [])
        active = [r for r in rules if isinstance(r, dict) and r.get("status") == "active"]
        missing = [i for i in explicit if i not in [r.get("id") for r in active]]
        if missing:
            result["missing"] = missing
            return None
        if not placed:
            for r in active:
                if r.get("id") not in explicit and dup_key(r.get("text", ""), r.get("scope", {})) == key:
                    result["merged"] = r["id"]
                    if spec and not r.get("enforce"):
                        r["enforce"] = spec
                        result["enforce_added"] = True
                    return d
        rid = _new_id({r.get("id") for r in rules})
        old = [r for r in active if r.get("id") in explicit]
        for r in active:  # automatic only within one scope, for a near-duplicate or the same enforce
            if r in old or r.get("placed") or _scope_key(r.get("scope", {})) != _scope_key(scope):
                continue
            if near_duplicate(r.get("text", ""), text) or _same_enforce(r.get("enforce"), spec):
                old.append(r)
        for r in old:
            r["status"] = "replaced"
            r["replaced"] = {"by": rid, "date": today()}
            result["replaced"].append((r["id"], r.get("source", {}).get("who"), r.get("text", "")))
        rule["id"] = rid
        rules.append(rule)
        result["added"] = rid
        return d

    store.update(change)
    if result.get("missing"):
        return False, "rejected: no active rule {}; run find to see what is kept".format(", ".join(result["missing"]))
    if "merged" in result:
        store.append_history({"event": "merged", "id": result["merged"], "text": text})
        return True, "merged into " + result["merged"] + ("; enforce added" if result.get("enforce_added") else "")
    store.append_history({"event": "added", "id": result["added"], "text": text, "who": source["who"]})
    msg = "added " + result["added"]
    for oid, who, otext in result["replaced"]:
        store.append_history({"event": "replaced", "id": oid, "by": result["added"]})
        msg += "\nreplaced {}: {}".format(oid, otext)
        if who and who != source["who"]:  # E110: tell the person once, here
            msg += "\nnote: that rule came from {}; tell the person it was replaced by this newer one".format(who)
    return True, msg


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


FIND_HINT = ("(If one of these says the same thing or the opposite: for a kept rule, run add with "
             "\"replaces\": \"<id>\"; for a line in a file, run replace-line with that file, line number and text "
             "as \"old\". Otherwise add a new rule.)")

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
            if s >= need and not r.get("placed"):  # a placed rule shows up as its file line
                hits.append((s, "nsit {} ({}): {}".format(r["id"], r.get("scope", {}).get("kind", "project"), r["text"])))
    for path in instruction_files(root):
        from . import clean
        lines = clean.file_lines(path)[:2000]
        rel = os.path.relpath(path, root)
        for i, line in enumerate(lines, 1):
            s = score(line)
            if s >= need and line.strip():
                hits.append((s, "{}:{}: {}".format(rel, i, line.strip())))
    hits.sort(key=lambda h: -h[0])
    if not hits:
        return True, "nothing found"
    return True, "\n".join(h[1] for h in hits[:20]) + "\n" + FIND_HINT
