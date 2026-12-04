"""Render the store into files people and Claude read. Idempotent.

- Project-wide rules: a marked section in CLAUDE.md. Created lazily (with @AGENTS.md first when only
  AGENTS.md exists). Bytes outside the markers never change; BOM and line endings are kept.
  A hand-edited section (hash differs from our last render) is flagged and left alone.
- Path rules: .claude/rules/nsit-<slug>.md with `paths:` frontmatter, one file per path list.
- Task rules: .claude/nsit/task-rules.md, for people only (Claude Code doesn't load it).

render(store, root, allow_create) takes the store lock itself; call it outside Store.update.
"""
import hashlib
import json
import os
import re
import tempfile

from . import globs

START = "<!-- nsit:start -->"
END = "<!-- nsit:end -->"
HEADING = "## Agreed rules (kept by never-say-it-twice)"
NOTE = "<!-- Kept by the never-say-it-twice plugin; edits here are flagged, not overwritten. -->"
BOM = b"\xef\xbb\xbf"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def line_for(rule):
    text = rule.get("text", "").strip().rstrip(".")
    why = (rule.get("why") or "not stated").strip().rstrip(".")
    src = rule.get("source", {})
    out = "- {}. Why: {}. ({}, {})".format(text, why, src.get("who", "the user"), src.get("date", "?"))
    task = rule.get("scope", {}).get("task")
    if rule.get("scope", {}).get("kind") == "task" and task:
        out += " When: {}.".format(task.strip().rstrip("."))
    return out


def atomic_write_bytes(path, data):
    """Replace path atomically, writing through a symlink to its target."""
    target = os.path.realpath(path)
    d = os.path.dirname(target)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".nsit-tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, os.stat(target).st_mode & 0o777)
        except OSError:
            os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def _decode(raw):
    bom = raw.startswith(BOM)
    text = raw[3:].decode("utf-8", "replace") if bom else raw.decode("utf-8", "replace")
    nl = "\r\n" if "\r\n" in text else "\n"
    return bom, nl, text


def _encode(bom, nl, text):
    data = text.replace("\r\n", "\n").replace("\n", nl).encode("utf-8")
    return (BOM + data) if bom else data


def section_body(rules):
    return "\n".join([HEADING, NOTE, ""] + [line_for(r) for r in rules])


def _render_claude_md(root, rules, state, allow_create, report):
    path = os.path.join(root, "CLAUDE.md")
    raw = _read(path)
    body = section_body(rules) if rules else None
    if raw is None:
        if body is None or not allow_create:
            return
        prefix = "@AGENTS.md\n\n" if os.path.isfile(os.path.join(root, "AGENTS.md")) else ""
        atomic_write_bytes(path, (prefix + START + "\n" + body + "\n" + END + "\n").encode("utf-8"))
        state["claude_md"] = _sha(body)
        report["written"].append("CLAUDE.md")
        return
    bom, nl, text = _decode(raw)
    norm = text.replace("\r\n", "\n")
    s, e = norm.find(START), norm.find(END)
    if s != -1 and e > s:
        current = norm[s + len(START):e].strip("\n")
        if state.get("claude_md") != _sha(current) and current != (body or ""):
            report["flagged"].append("CLAUDE.md (our section was edited by hand; not overwritten)")
            return
        if body is None:
            after = norm[e + len(END):]
            before = norm[:s]
            if after.startswith("\n"):
                after = after[1:]
            if not after and before.endswith("\n\n"):
                before = before[:-1]
            new = before + after
            state["claude_md"] = None
        else:
            new = norm[:s + len(START)] + "\n" + body + "\n" + norm[e:]
            state["claude_md"] = _sha(body)
        if new != norm:
            atomic_write_bytes(path, _encode(bom, nl, new))
            report["written"].append("CLAUDE.md")
        return
    if body is None:
        return
    if state.get("claude_md") and not allow_create:
        report["flagged"].append("CLAUDE.md (our section was removed by hand; it returns with the next rule)")
        return
    if not allow_create:
        return
    if not norm or norm.endswith("\n\n"):
        sep = ""
    elif norm.endswith("\n"):
        sep = "\n"
    else:
        sep = "\n\n"
    new = norm + sep + START + "\n" + body + "\n" + END + "\n"
    atomic_write_bytes(path, _encode(bom, nl, new))
    state["claude_md"] = _sha(body)
    report["written"].append("CLAUDE.md")


def slug_for(paths):
    first = paths[0] if paths else ""
    s = re.sub(r"\*+", "", first)
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s or "root"


def path_rules_file(paths, rules):
    lines = ["---", "paths:"] + ["  - " + globs.render(p) for p in paths] + ["---"]
    lines += ["# Agreed rules for {} (kept by never-say-it-twice)".format(", ".join(paths)), ""]
    lines += [line_for(r) for r in rules]
    return "\n".join(lines) + "\n"


def _render_path_rules(root, rules, state, report):
    rules_dir = os.path.join(root, ".claude", "rules")
    groups = {}
    for r in rules:
        groups.setdefault(tuple(r["scope"]["paths"]), []).append(r)
    wanted, used = {}, set()
    for paths in sorted(groups):
        slug = slug_for(list(paths))
        name, n = "nsit-{}.md".format(slug), 2
        while name in used:
            name, n = "nsit-{}-{}.md".format(slug, n), n + 1
        used.add(name)
        wanted[name] = path_rules_file(list(paths), groups[paths])
    hashes = state.setdefault("rule_files", {})
    existing = []
    try:
        existing = [n for n in os.listdir(rules_dir) if n.startswith("nsit-") and n.endswith(".md")]
    except OSError:
        pass
    for name in sorted(set(existing) | set(wanted)):
        path = os.path.join(rules_dir, name)
        raw = _read(path)
        current = raw.decode("utf-8", "replace") if raw is not None else None
        content = wanted.get(name)
        if current is not None and current != content and hashes.get(name) != _sha(current):
            report["flagged"].append(".claude/rules/{} (edited by hand; not overwritten)".format(name))
            continue
        if content is None:
            if current is not None:
                os.unlink(path)
                report["written"].append(".claude/rules/{} (removed)".format(name))
            hashes.pop(name, None)
        elif current != content:
            atomic_write_bytes(path, content.encode("utf-8"))
            hashes[name] = _sha(content)
            report["written"].append(".claude/rules/" + name)
        else:
            hashes[name] = _sha(content)


def _render_task_rules(store, rules, report):
    path = os.path.join(store.dir, "task-rules.md")
    if not rules and not os.path.exists(path):
        return
    lines = ["# Task rules (kept by never-say-it-twice)", "",
             "Injected into a session when a prompt matches the task; not loaded otherwise.", ""]
    lines += [line_for(r) for r in rules] or ["(none active)"]
    content = "\n".join(lines) + "\n"
    if _read(path) != content.encode("utf-8"):
        atomic_write_bytes(path, content.encode("utf-8"))
        report["written"].append(".claude/nsit/task-rules.md")


def render(store, root, allow_create=True):
    """Returns {"written": [...], "flagged": [...]}. Does nothing when no store exists."""
    report = {"written": [], "flagged": []}
    if not store.exists():
        return report
    with store.lock():
        data = store.read()
        active = [r for r in data.get("rules", []) if isinstance(r, dict) and r.get("status") == "active"]
        by_kind = {k: [r for r in active if r.get("scope", {}).get("kind", "project") == k] for k in ("project", "paths", "task")}
        state_path = os.path.join(store.dir, "render.json")
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
            if not isinstance(state, dict):
                state = {}
        except (OSError, ValueError):
            state = {}
        _render_claude_md(root, by_kind["project"], state, allow_create, report)
        _render_path_rules(root, by_kind["paths"], state, report)
        _render_task_rules(store, by_kind["task"], report)
        atomic_write_bytes(state_path, (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    for item in report["flagged"]:
        store.append_history({"event": "flagged", "file": item})
    return report
