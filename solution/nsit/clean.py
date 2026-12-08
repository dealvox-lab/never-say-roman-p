"""Job 5: replace a line instead of adding another.

replace-line puts a new rule in place of one exact line of an instruction file, including a
human-written one, when the new rule repeats or contradicts it. The remember skill runs `find` first
and passes what it printed: the file, the line number and the line's text as `old`.

- The file must be one of the instruction files (CLAUDE.md, CLAUDE.local.md, .claude/CLAUDE.md,
  AGENTS.md, .claude/rules/*.md), never our own nsit-*.md files, and the line must be outside our section.
- `old` must still be the line's text (stripped). A shifted line that is still unique is found; a changed
  one is refused, and Claude is asked to run find again (E29).
- Work is on bytes: only that line's bytes change. A BOM, CRLF endings and a missing final newline stay
  as they were (E26, E27). The write goes through a symlink to its target (E28).
- The rule is kept in the store with `placed: {file, line_id}`. Render never writes it into our section,
  so the file gets no longer. When job 2 updates or retires a placed rule, its line is rewritten or
  removed, but only while it is still the line we wrote.
"""
import os
import re

from . import redact, render, rules, written

_PREFIX = re.compile(r"^\s*(\S+?):(\d+):\s?")
_MARKER = re.compile(rb"^(\s*)((?:[-*+]|\d+[.)])\s+)?")
_TEXT_MARKER = re.compile(r"^(?:[-*+]|\d+[.)])\s+")


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def _content(pieces, i):
    b = pieces[i]
    if i == 0 and b.startswith(render.BOM):
        b = b[len(render.BOM):]
    if b.endswith(b"\r"):
        b = b[:-1]
    return b


def file_lines(path):
    """The file's lines as find numbers them: split at \\n only, without \\r, BOM or a trailing empty piece."""
    raw = _read(path)
    if raw is None:
        return []
    pieces = raw.split(b"\n")
    if pieces and pieces[-1] == b"":
        pieces = pieces[:-1]
    return [_content(pieces, i).decode("utf-8", "replace") for i in range(len(pieces))]


def _inside_section(pieces):
    inside, out = False, []
    for i in range(len(pieces)):
        s = _content(pieces, i).strip()
        if s == render.START.encode():
            inside = True
            out.append(True)
            continue
        if s == render.END.encode():
            inside = False
            out.append(True)
            continue
        out.append(inside)
    return out


def _new_piece(pieces, i, body):
    """The replacement bytes for piece i: same BOM, indent, list marker and line ending as before."""
    orig = pieces[i]
    bom = render.BOM if i == 0 and orig.startswith(render.BOM) else b""
    cr = b"\r" if orig.endswith(b"\r") else b""
    m = _MARKER.match(_content(pieces, i))
    return bom + m.group(1) + (m.group(2) or b"") + body.encode("utf-8") + cr


def _body(rule):
    line = render.line_for(rule)
    return line[2:] if line.startswith("- ") else line


def _target(root, name):
    """(realpath, rel) of an instruction file we may edit, or (None, None)."""
    name = (name or "").strip()
    while name.startswith("./"):
        name = name[2:]
    if not name or os.path.isabs(name) or ".." in name.split("/"):
        return None, None
    want = os.path.realpath(os.path.join(root, name))
    for f in rules.instruction_files(root):
        if os.path.basename(f).startswith("nsit-"):
            continue
        if os.path.realpath(f) == want:
            return want, os.path.relpath(f, root).replace(os.sep, "/")
    return None, None


def replace_line(store, root, data):
    """(ok, message)."""
    if not isinstance(data, dict):
        return False, "rejected: expected a JSON object"
    quote = rules._str(data.get("quote"))
    if not quote:
        return False, "rejected: quote (the person's own words) is required"
    real, rel = _target(root, data.get("file"))
    if real is None:
        return False, ("rejected: file must be an instruction file in this project (CLAUDE.md, CLAUDE.local.md, "
                       ".claude/CLAUDE.md, AGENTS.md or .claude/rules/*.md), as find printed it")
    old = rules._str(data.get("old"))
    m = _PREFIX.match(old)
    if m and m.group(1) == rel:
        old = old[m.end():].strip()
    if not old:
        return False, "rejected: old must be the line's text, as find printed it"
    try:
        line_no = int(data.get("line")) if data.get("line") is not None else None
    except (TypeError, ValueError):
        line_no = None
    who = rules._str(data.get("who")) or rules.git_user(root) or "the user"
    text = _TEXT_MARKER.sub("", rules._str(data.get("text")), count=1)  # the line keeps its own list marker
    data = dict(data, text=text)
    rule, err = rules.prepare(data, root, {"who": who, "date": rules.today(), "quote": quote})
    if err:
        return False, err
    rule = redact.scrub_obj(rule)  # the line in the file holds what the store holds, never more
    if rule["scope"].get("kind") == "task":
        return False, "rejected: a task rule never goes into an instruction file; use add for it and leave the line"
    explicit = rules._replaces(data)
    result = {}

    def change(d):
        raw = _read(real)
        if raw is None:
            result["err"] = "rejected: {} can't be read".format(rel)
            return None
        pieces = raw.split(b"\n")
        inside = _inside_section(pieces)
        want = old.encode("utf-8")
        hits = [i for i in range(len(pieces)) if not inside[i] and _content(pieces, i).strip() == want]
        if line_no is not None and 0 < line_no <= len(pieces) and inside[line_no - 1]:
            result["err"] = ("rejected: line {} is in the plugin's own section; run add with "
                             "\"replaces\": \"<id>\" instead".format(line_no))
            return None
        if line_no is not None and (line_no - 1) in hits:
            idx = line_no - 1
        elif len(hits) == 1:
            idx = hits[0]
        else:
            result["err"] = ("rejected: {}{} no longer says that (it changed since find, or it appears more than "
                             "once); run find again and pass the line as it is now".format(
                                 rel, ":{}".format(line_no) if line_no else ""))
            return None
        rules_list = d.setdefault("rules", [])
        active_ids = [r.get("id") for r in rules_list if isinstance(r, dict) and r.get("status") == "active"]
        missing = [i for i in explicit if i not in active_ids]
        if missing:
            result["err"] = "rejected: no active rule {}; run find to see what is kept".format(", ".join(missing))
            return None
        old_id = written.line_id(rel, _content(pieces, idx).decode("utf-8", "replace"))
        pieces[idx] = _new_piece(pieces, idx, _body(rule))
        new_line = _content(pieces, idx).decode("utf-8", "replace")
        render.atomic_write_bytes(real, b"\n".join(pieces))
        rid = rules._new_id({r.get("id") for r in rules_list if isinstance(r, dict)})
        for r in rules_list:
            if isinstance(r, dict) and r.get("id") in explicit and r.get("status") == "active":
                r["status"] = "replaced"
                r["replaced"] = {"by": rid, "date": rules.today()}
        rule["id"] = rid
        rule["placed"] = {"file": rel, "line_id": written.line_id(rel, new_line)}
        rules_list.append(rule)
        result.update(id=rid, line=idx + 1, old_id=old_id)
        return d

    store.update(change)
    if result.get("err"):
        return False, result["err"]
    store.append_history({"event": "line_replaced", "id": result["id"], "file": rel, "line": result["line"],
                          "old_id": result["old_id"], "text": rule["text"], "who": who})
    for oid in explicit:
        store.append_history({"event": "replaced", "id": oid, "by": result["id"]})
    return True, "replaced {}:{} with {}".format(rel, result["line"], result["id"])


def rewrite_placed(root, rule, new_rule=None):
    """Rewrite (new_rule) or remove (None) a placed rule's line, only while it is still the line we wrote.
    Returns the new line_id, "" when removed, or None when the line wasn't found (left alone)."""
    placed = rule.get("placed") if isinstance(rule, dict) else None
    if not isinstance(placed, dict):
        return None
    real, rel = _target(root, placed.get("file"))
    raw = _read(real) if real else None
    if raw is None:
        return None
    pieces = raw.split(b"\n")
    for i in range(len(pieces)):
        if written.line_id(rel, _content(pieces, i).decode("utf-8", "replace")) != placed.get("line_id"):
            continue
        if new_rule is None:
            bom = render.BOM if i == 0 and pieces[0].startswith(render.BOM) else b""
            del pieces[i]
            if bom and pieces:
                pieces[0] = bom + pieces[0]
            render.atomic_write_bytes(real, b"\n".join(pieces))
            return ""
        pieces[i] = _new_piece(pieces, i, _body(redact.scrub_obj(new_rule)))
        render.atomic_write_bytes(real, b"\n".join(pieces))
        return written.line_id(rel, _content(pieces, i).decode("utf-8", "replace"))
    return None
