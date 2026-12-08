"""Rules people wrote themselves, in CLAUDE.md and .claude/rules/*.md, enforced without copying them.

A line is enforceable when it has a cue (never, don't, do not, avoid, instead of, deprecated) and a
backticked command or path in a shape we can read with confidence. The parser is conservative on
purpose: a wrong block in someone's project is worse than a missed one, so when unsure, nothing.

- Double negatives are skipped: "Don't forget to run `make lint`", "Never skip `npm run typecheck`"
  (forget, skip, omit, miss, hesitate, fail to, leave out after the cue).
- The forbidden span comes directly after the cue, or after run/use/call/execute/invoke (a command)
  or edit/modify/change/touch/write to (a path). After edit, modify or change the path rule has
  mode "existing": it matches only files that already exist, so a new file in the folder is fine. Any other verb (commit, push, install, ...) gives
  nothing: "Never commit `.env`" stays a plain instruction.
- "`X` instead of `Y`" forbids Y; "`Y` is deprecated" forbids Y.
- The instead is a later span after use/prefer/run in another clause (after `;`, `,` or "instead").
  Text after without/with/unless is never an instead.

Lines are tracked by file plus a hash of the line (`h-<12 hex>`); their text is never stored. The
plugin's own section and its nsit-*.md files are skipped: those rules live in the store.
"""
import hashlib
import os
import re

from . import globs, render, rules

MAX_BYTES = 256 * 1024
MAX_LINES = 2000
MAX_RULE_FILES = 50

_Q = "['’]"
_CUE = re.compile(r"\b(?:never|don{q}?t|do not|avoid)\b".format(q=_Q), re.I)
_SKIP = re.compile(r"\s*(?:ever\s+)?(?:forget|skip|omit|miss|hesitate|fail\s+to|leave\s+out)\b", re.I)
_BASH_VERBS = ("run", "use", "call", "execute", "invoke")
_WRITE_VERBS = ("edit", "modify", "change", "touch", "write to")
_EXISTING_VERBS = ("edit", "modify", "change")  # these name changing a file that is there, not making one
_VERB = re.compile(r"^\s*(?:ever\s+)?(?:(run|use|call|execute|invoke|edit|modify|change|touch|write\s+to)\s+)?"
                   r"(?:the\s+)?$", re.I)
_SPAN = re.compile(r"`([^`\n]+)`")
_INSTEAD_LEAD = re.compile(r"(?:[;,]|\binstead\b).*\b(?:use|prefer|run)\s+(?:the\s+)?$", re.I | re.S)
_NOT_INSTEAD = re.compile(r"\b(?:without|with|unless)\b", re.I)
_PROGRAM = re.compile(r"^[\w.@/+-]+(?:\s|$)")


def _norm(line):
    return re.sub(r"\s+", " ", (line or "").strip())


def line_id(rel, line):
    return "h-" + hashlib.sha256((rel + "\n" + _norm(line)).encode("utf-8")).hexdigest()[:12]


def _path_shaped(s):
    return " " not in s and ("/" in s or bool(re.search(r"\.[A-Za-z0-9]{1,6}$", s)))


def _instead(line, spans, after):
    """The first later span introduced by use/prefer/run in another clause."""
    for m in spans:
        if m.start() < after:
            continue
        between = line[after:m.start()]
        if _NOT_INSTEAD.search(between):
            return None
        if _INSTEAD_LEAD.search(between):
            return m.group(1).strip()
    return None


def _spec(kind, span, instead, existing=False):
    span = span.strip()
    if kind == "Write":
        g = globs.normalise(span)
        if not g:
            return None
        spec = {"tool": "Write", "glob": g, "instead": instead}
        if existing:  # "never edit db/migrations/": a new migration is fine, changing an old one isn't
            spec["mode"] = "existing"
        return spec
    if not _PROGRAM.match(span):
        return None
    return {"tool": "Bash", "command": span, "instead": instead}


def parse_line(line):
    """{'tool', 'command' | 'glob', 'instead'} for an enforceable line, else None."""
    if not isinstance(line, str) or "`" not in line:
        return None
    spans = list(_SPAN.finditer(line))
    if not spans:
        return None
    # "`X` instead of `Y`"
    m = re.search(r"\binstead\s+of\s+`([^`\n]+)`", line, re.I)
    if m:
        before = [s for s in spans if s.end() <= m.start() and not line[s.end():m.start()].strip()]
        instead = before[-1].group(1).strip() if before else _instead(line, spans, m.end())
        forbidden = m.group(1)
        return _spec("Write" if _path_shaped(forbidden) else "Bash", forbidden, instead)
    # "`Y` is deprecated"
    for s in spans:
        if re.match(r"\s*(?:is|are)?\s*deprecated\b", line[s.end():], re.I):
            return _spec("Bash", s.group(1), _instead(line, spans, s.end()))
    cue = _CUE.search(line)
    if not cue or _SKIP.match(line[cue.end():]):
        return None
    nxt = next((s for s in spans if s.start() >= cue.end()), None)
    if nxt is None:
        return None
    verb = _VERB.match(line[cue.end():nxt.start()])
    if not verb:
        return None  # another verb (commit, push, install, ...) or other words: not enforced
    v = re.sub(r"\s+", " ", (verb.group(1) or "").lower())
    if v in _BASH_VERBS:
        kind = "Bash"
    elif v in _WRITE_VERBS:
        kind = "Write"
    else:
        kind = "Write" if _path_shaped(nxt.group(1)) else "Bash"
    return _spec(kind, nxt.group(1), _instead(line, spans, nxt.end()), existing=v in _EXISTING_VERBS)


def _files(root):
    out, n_rules = [], 0
    for path in rules.instruction_files(root):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if rel.startswith(".claude/rules/"):
            if os.path.basename(rel).startswith("nsit-"):
                continue
            n_rules += 1
            if n_rules > MAX_RULE_FILES:
                continue
        out.append((path, rel))
    return out


def _lines(path):
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_BYTES)
    except OSError:
        return []
    return raw.decode("utf-8", "replace").lstrip("﻿").splitlines()[:MAX_LINES]


def scan(root):
    """Enforceable human lines: [{id, file, line, tool, command | glob, instead}]. No text beyond the span."""
    found = []
    for path, rel in _files(root):
        inside = False
        for i, line in enumerate(_lines(path), 1):
            s = line.strip()
            if s == render.START:
                inside = True
                continue
            if s == render.END:
                inside = False
                continue
            if inside:
                continue
            spec = parse_line(line)
            if spec:
                found.append(dict(spec, id=line_id(rel, line), file=rel, line=i))
    return found


def current_text(root, rec):
    """The line as it stands now, or None when it was edited or removed (then it no longer applies)."""
    path = os.path.join(root, rec.get("file", ""))
    lines = _lines(path)
    n = rec.get("line")
    if isinstance(n, int) and 0 < n <= len(lines) and line_id(rec["file"], lines[n - 1]) == rec.get("id"):
        return _norm(lines[n - 1])
    for line in lines:
        if line_id(rec["file"], line) == rec.get("id"):
            return _norm(line)
    return None
