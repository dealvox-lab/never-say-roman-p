"""Render the store into files people and Claude read. Idempotent.

- Project-wide rules: a marked section in CLAUDE.md. Created lazily (with @AGENTS.md first when only
  AGENTS.md exists). Bytes outside the markers never change; BOM and line endings are kept.
  A hand-edited section (hash differs from our last render) is flagged and left alone. A section we wrote
  that is gone (a `git checkout`, a deletion) is restored from the store, and that is said once.
- Path rules: .claude/rules/nsit-<slug>.md with `paths:` frontmatter, one file per path list.
- Task rules: .claude/nsit/task-rules.md, for people only (Claude Code doesn't load it).
- Placed rules (put in place of a line by replace-line) live in that file's line, never in our section.
- Size (job 5): our section holds at most SECTION_CAP rule lines. When the rest of CLAUDE.md is already
  over LONG_FILE lines, the cap is the section's current size (0 when there is none), so we never make
  the file longer. Overflowing project rules, the least used first (fewest breaks, then oldest), are
  written to .claude/rules/nsit-project.md, which has no `paths:` and so loads everywhere: overflow
  changes where a rule is written, never where it applies. Both are said once (report "notes").

render(store, root, allow_create) takes the store lock itself; call it outside Store.update.
"""
import hashlib
import json
import os
import re
import tempfile

from . import globs
from .rules import LEARNED

START = "<!-- nsit:start -->"
END = "<!-- nsit:end -->"
HEADING = "## Agreed rules for the whole project (kept by never-say-it-twice)"
OLD_HEADINGS = ("## Agreed rules (kept by never-say-it-twice)",)  # sections written before 2026-12-08
NOTE = "<!-- Kept by the never-say-it-twice plugin; edits here are flagged, not overwritten. -->"
BOM = b"\xef\xbb\xbf"
SECTION_CAP = 30
LONG_FILE = 200
OVERFLOW_FILE = "nsit-project.md"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_WHEN_LEAD = re.compile(r"^when\s+([^,;]+)[,;]\s*(\S.*)$", re.I)


def _words(s):
    return " ".join(re.findall(r"\w+", (s or "").lower()))


def _task_text(text, task):
    """(text, show the When: suffix): a task line says its "when" once. A leading "When <task>," that
    repeats the task is dropped from the text; a text that starts with its own other "When ..." keeps it,
    and the suffix goes."""
    m = _WHEN_LEAD.match(text)
    if m:
        lead, rest = _words(m.group(1)), _words(task)
        if lead and rest and (lead == rest or rest in lead or lead in rest):
            body = m.group(2)
            return body[:1].upper() + body[1:], True
        return text, False
    if re.match(r"^when\b", text, re.I):
        return text, False
    return text, True


def source_text(src, legacy=False):
    """(said by Dana, 2026-12-08) for the person's rules, (learned from a failed run, 2026-12-08) for lessons.
    legacy: the format before 2026-12-08, (Dana, 2026-12-08), only to recognise a section we wrote then."""
    who = src.get("who") or "the user"
    date = src.get("date", "?")
    if legacy or who == LEARNED:
        return "{}, {}".format(who, date)
    return "said by {}, {}".format(who, date)


def line_for(rule, legacy=False):
    text = rule.get("text", "").strip().rstrip(".")
    scope = rule.get("scope") if isinstance(rule.get("scope"), dict) else {}
    task = scope.get("task") if scope.get("kind") == "task" and isinstance(scope.get("task"), str) else None
    show_when = False
    if task and task.strip():
        text, show_when = _task_text(text, task.strip())
    why = (rule.get("why") or "not stated").strip().rstrip(".")
    src = rule.get("source", {})
    label = "Why (inferred)" if rule.get("why_inferred") and why != "not stated" else "Why"
    out = "- {}. {}: {}. ({})".format(text, label, why, source_text(src, legacy))
    until = rule.get("until")
    if isinstance(until, dict) and isinstance(until.get("text"), str) and until["text"].strip():
        out += " Until: {}.".format(until["text"].strip().rstrip("."))
    if show_when:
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


def _legacy_bodies(rules):
    """What we would have written for these rules before the heading and source wording changed."""
    out = []
    for h in OLD_HEADINGS:
        for legacy in (True, False):
            out.append("\n".join([h, NOTE, ""] + [line_for(r, legacy=legacy) for r in rules]))
    return out


def _restored(report, n):
    report["notes"].append("restored {} kept rule{} to CLAUDE.md; say 'forget …' to drop one".format(
        n, "" if n == 1 else "s"))


def _render_claude_md(root, rules, state, allow_create, report):
    path = os.path.join(root, "CLAUDE.md")
    raw = _read(path)
    body = section_body(rules) if rules else None
    # We wrote the section before and it's gone (a `git checkout`, a hand edit): put it back from the store,
    # and say so once. A checkout and a deliberate removal look the same; "forget" drops a rule for good.
    restore = bool(body is not None and state.get("claude_md"))
    if raw is None:
        if body is None or not (allow_create or restore):
            return
        if restore:
            _restored(report, len(rules))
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
        ours = state.get("claude_md") == _sha(current) or current == (body or "") or (
            rules and current in _legacy_bodies(rules))  # our old heading or wording: still ours, re-rendered
        if not ours:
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
    if not (allow_create or restore):
        return
    if restore:
        _restored(report, len(rules))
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


def path_rules_file(paths, rules, legacy=False):
    lines = ["---", "paths:"] + ["  - " + globs.render(p) for p in paths] + ["---"]
    lines += ["# Agreed rules for {} (kept by never-say-it-twice)".format(", ".join(paths)), ""]
    lines += [line_for(r, legacy=legacy) for r in rules]
    return "\n".join(lines) + "\n"


OVERFLOW_HEADING = "# " + HEADING[3:]  # the same words as the CLAUDE.md section, as the file's title
OLD_OVERFLOW_HEADINGS = ("# Agreed rules (kept by never-say-it-twice)",)
OVERFLOW_NOTE = "Project-wide rules that didn't fit in CLAUDE.md. They apply everywhere, like the ones there."


def overflow_file(rules, heading=OVERFLOW_HEADING, legacy=False):
    lines = [heading, "", OVERFLOW_NOTE, ""]
    return "\n".join(lines + [line_for(r, legacy=legacy) for r in rules]) + "\n"


def _legacy_files(name, paths, rules):
    """What we wrote for this file before 2026-12-08 (old heading, old source wording), to recognise it as ours."""
    if name == OVERFLOW_FILE:
        return [overflow_file(rules, h, legacy) for h in OLD_OVERFLOW_HEADINGS + (OVERFLOW_HEADING,)
                for legacy in (True, False)]
    return [path_rules_file(list(paths), rules, legacy=True)] if paths else []


def _render_path_rules(root, rules, state, report, overflow=()):
    rules_dir = os.path.join(root, ".claude", "rules")
    groups = {}
    for r in rules:
        groups.setdefault(tuple(r["scope"]["paths"]), []).append(r)
    wanted, used = {}, {OVERFLOW_FILE}
    legacy = {}
    if overflow:
        wanted[OVERFLOW_FILE] = overflow_file(overflow)
        legacy[OVERFLOW_FILE] = _legacy_files(OVERFLOW_FILE, None, overflow)
    for paths in sorted(groups):
        slug = slug_for(list(paths))
        name, n = "nsit-{}.md".format(slug), 2
        while name in used:
            name, n = "nsit-{}-{}.md".format(slug, n), n + 1
        used.add(name)
        wanted[name] = path_rules_file(list(paths), groups[paths])
        legacy[name] = _legacy_files(name, paths, groups[paths])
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
        if current is not None and current != content and hashes.get(name) != _sha(current) \
                and current not in legacy.get(name, []):  # our old heading or wording is still ours (E167)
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


def _usage_order(rules, counts):
    """Least used first: fewest breaks, then oldest (earlier in the store)."""
    return [r for _, _, r in sorted((int(counts.get(r.get("id"), 0) or 0), i, r) for i, r in enumerate(rules))]


def split_project(root, rules, counts, state, report):
    """(rules for our CLAUDE.md section, overflow rules) with the cap applied; says each limit once."""
    cap = SECTION_CAP
    raw = _read(os.path.join(root, "CLAUDE.md"))
    long_file = False
    if raw is not None:
        norm = _decode(raw)[2].replace("\r\n", "\n")
        s, e = norm.find(START), norm.find(END)
        has_section = s != -1 and e > s
        outside = (norm[:s] + norm[e + len(END):]) if has_section else norm
        if len(outside.splitlines()) > LONG_FILE:
            long_file = True
            current = norm[s + len(START):e].splitlines() if has_section else []
            cap = min(cap, len([l for l in current if l.startswith("- ")]))
    told = state.setdefault("told", {})
    if long_file and not told.get("long_file"):
        report["notes"].append("CLAUDE.md is already over {} lines, so never-say-it-twice won't make it longer; "
                               "new project-wide rules go to .claude/rules/{}".format(LONG_FILE, OVERFLOW_FILE))
        told["long_file"] = True
    elif not long_file:
        told.pop("long_file", None)
    if len(rules) <= cap:
        told.pop("overflow", None)
        return rules, []
    out_ids = {r.get("id") for r in _usage_order(rules, counts)[:len(rules) - cap]}
    keep = [r for r in rules if r.get("id") not in out_ids]
    over = [r for r in rules if r.get("id") in out_ids]
    if not told.get("overflow") and not long_file:
        report["notes"].append("{} project-wide rules are over the {}-line cap for CLAUDE.md; the least used {} are in "
                               ".claude/rules/{} (they still apply everywhere). Consider reviewing them.".format(
                                   len(rules), cap, len(over), OVERFLOW_FILE))
        told["overflow"] = True
    state["overflow"] = len(over)
    return keep, over


def render(store, root, allow_create=True):
    """Returns {"written": [...], "flagged": [...], "notes": [...]}. Does nothing when no store exists."""
    report = {"written": [], "flagged": [], "notes": []}
    if not store.exists():
        return report
    with store.lock():
        data = store.read()
        active = [r for r in data.get("rules", []) if isinstance(r, dict) and r.get("status") == "active"
                  and not r.get("placed")]
        by_kind = {k: [r for r in active if r.get("scope", {}).get("kind", "project") == k] for k in ("project", "paths", "task")}
        state_path = os.path.join(store.dir, "render.json")
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
            if not isinstance(state, dict):
                state = {}
        except (OSError, ValueError):
            state = {}
        state.pop("overflow", None)
        counts = store.read_json("breaks.json").get("counts") or {}
        section, overflow = split_project(root, by_kind["project"], counts if isinstance(counts, dict) else {},
                                          state, report)
        _render_claude_md(root, section, state, allow_create, report)
        _render_path_rules(root, by_kind["paths"], state, report, overflow)
        _render_task_rules(store, by_kind["task"], report)
        atomic_write_bytes(state_path, (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    for item in report["flagged"]:
        store.append_history({"event": "flagged", "file": item})
    return report
