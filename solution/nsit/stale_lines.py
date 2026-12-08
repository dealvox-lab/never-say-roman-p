"""Job 2 for lines people wrote: a line in CLAUDE.md or .claude/rules/*.md that names something now gone.

At SessionStart, bounded, the human lines of CLAUDE.md, .claude/CLAUDE.md and .claude/rules/*.md are read
(not our section, not our nsit-*.md files, not a line we placed with replace-line: those are store rules,
checked by lifecycle.sweep). A backticked span counts when it names:
- a path (a `/` or a file extension, no spaces or wildcards) that doesn't exist now;
- a package.json script (`npm run x`, `npm test`, `pnpm|yarn|bun run x`; an unbackticked `... run x`
  counts too) that package.json doesn't have;
- a Makefile target (`make x`) that the Makefile doesn't have.

A line is flagged only with a strong closest match: for a path, a git rename (staged, or in the commit that
deleted it); for a script or target, a name that is a part of the old one (test:unit -> test) or spelled
almost the same. With no match we say nothing: it may be a file still to be created. A script or target in
a line that forbids something (never, don't, avoid, ...) is left alone, since naming a missing one there
can be the point.

Each line is reported once per line hash; the marker lives in the temp health file, never in the project.
The report has evidence and a proposed line. Claude asks the person, and applies it with replace-line.
"""
import os
import re
import time

from . import allow, anchors, conditions, health, render, rules, written

DEADLINE = 0.75
MAX_GIT_LOOKUPS = 4
MAX_FINDINGS = 5
STRONG = 0.8
_PATH = re.compile(r"^(?:\./)?[\w.+-]+(?:/[\w.+-]+)*/?$")
_EXT = re.compile(r"[^/.]\.[A-Za-z][A-Za-z0-9]{0,5}$")
_NEGATIVE = re.compile(r"\b(?:never|don['’]?t|do not|avoid|instead of|deprecated)\b", re.I)
_SPAN = re.compile(r"`([^`\n]+)`")
_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
TOLD_PREFIX = "stale-line:"


def _files(root):
    out, n_rules = [], 0
    for path in rules.instruction_files(root):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if rel in ("CLAUDE.md", ".claude/CLAUDE.md"):
            out.append((path, rel))
        elif rel.startswith(".claude/rules/") and not os.path.basename(rel).startswith("nsit-"):
            n_rules += 1
            if n_rules <= written.MAX_RULE_FILES:
                out.append((path, rel))
    return out


def _placed_ids(root):
    from .store import Store
    store = Store(root)
    if not store.exists():
        return set()
    return {(r.get("placed") or {}).get("line_id") for r in store.read().get("rules", [])
            if isinstance(r, dict) and r.get("status") == "active" and isinstance(r.get("placed"), dict)}


def human_lines(root):
    """[(rel, line number, line)] outside our section, skipping lines we placed."""
    placed = _placed_ids(root)
    out = []
    for path, rel in _files(root):
        inside = False
        for i, line in enumerate(written._lines(path), 1):
            s = line.strip()
            if s == render.START:
                inside = True
                continue
            if s == render.END:
                inside = False
                continue
            if inside or ("`" not in line and " run " not in line):
                continue
            if written.line_id(rel, line) in placed:
                continue
            out.append((rel, i, line))
    return out


def path_shaped(span):
    s = span.strip()
    if not s or not _PATH.match(s) or ".." in s.split("/") or s.startswith(("-", "/")):
        return False
    return "/" in s.rstrip("/") or bool(_EXT.search(s))


def _script_refs(line, negative):
    if negative:
        return []
    out = []
    spans = _SPAN.findall(line)
    for tool, has_run, name in [r for s in spans for r in anchors.script_refs(s)] + [
            r for r in anchors.script_refs(_SPAN.sub(" ", line)) if r[1]]:
        if tool == "npm" and not has_run and name not in anchors.NPM_DIRECT:
            continue  # npm install, npm ci, ...
        if tool != "npm" and not has_run:
            continue  # pnpm add, yarn install, ...: builtins, not scripts
        if name not in out:
            out.append(name)
    return out


def _make_refs(line, negative):
    if negative:
        return []
    out = []
    for s in _SPAN.findall(line):
        for name in anchors.make_refs(s):
            if name not in out:
                out.append(name)
    return out


def _path_refs(line):
    out = []
    for s in _SPAN.findall(line):
        if path_shaped(s):
            p = s.strip()
            p = p[2:] if p.startswith("./") else p
            p = p.rstrip("/")
            if p and p not in out:
                out.append(p)
    return out


class _Ctx(object):
    def __init__(self, root, end):
        self.root, self.end = root, end
        self.scripts = self.targets = self.staged = None
        self.git_left = MAX_GIT_LOOKUPS

    def npm(self):
        if self.scripts is None:
            self.scripts = conditions.npm_scripts(self.root)
        return self.scripts

    def make(self):
        if self.targets is None:
            self.targets = conditions.make_targets(self.root)
        return self.targets

    def rename(self, name):
        if self.git_left <= 0 or time.monotonic() > self.end:
            return None, None
        self.git_left -= 1
        if self.staged is None:
            self.staged = anchors.staged_renames(self.root)
        return anchors.git_rename(self.root, name, self.staged)


def _line_findings(ctx, line):
    """[(anchor, new name, evidence)] for one line."""
    negative = bool(_NEGATIVE.search(line))
    found = []
    for name in _script_refs(line, negative):
        names = ctx.npm()
        if not names or name in names:
            continue  # no package.json (or no scripts): nothing to compare with
        new = anchors.closest_name(name, names, cutoff=STRONG)
        if new:
            a = {"kind": "npm_script", "name": name}
            found.append((a, new, "package.json has no `{}` script; closest: `{}`".format(name, new)))
    for name in _make_refs(line, negative):
        names = ctx.make()
        if not names or name in names:
            continue
        new = anchors.closest_name(name, names, cutoff=STRONG)
        if new:
            a = {"kind": "make_target", "name": name}
            found.append((a, new, "the Makefile has no `{}` target; closest: `{}`".format(name, new)))
    for p in _path_refs(line):
        if os.path.exists(os.path.join(ctx.root, p)) or time.monotonic() > ctx.end:
            continue
        new, how = ctx.rename(p)
        if new:
            found.append(({"kind": "path", "name": p}, new, "`{}` no longer exists; {} to `{}`".format(p, how, new)))
    return found


def _content(line):
    """The line without its list marker and final period: what replace-line takes as `text`."""
    return _MARKER.sub("", line.strip(), count=1).rstrip().rstrip(".")


def check(root, deadline=DEADLINE):
    """[{file, line, id, old, evidence, proposal}] for human lines that name something renamed. Writes nothing."""
    end = time.monotonic() + deadline
    ctx = _Ctx(root, end)
    out = []
    for rel, n, line in human_lines(root):
        if time.monotonic() > end or len(out) >= MAX_FINDINGS:
            break
        found = _line_findings(ctx, line)
        if not found:
            continue
        text = _content(line)
        for a, new, _ in found:
            text = anchors.swap(text, a, new)
        if text == _content(line):
            continue
        out.append({"file": rel, "line": n, "id": written.line_id(rel, line), "old": line.strip(),
                    "evidence": "; ".join(f[2] for f in found), "proposal": text})
    return out


def message(f):
    return ("Line {}:{} may be out of date: \"{}\". Evidence: {}. Proposed line: \"{}\".".format(
        f["file"], f["line"], f["old"], f["evidence"], f["proposal"]))


APPLY_HELP = ("For each out-of-date line, tell the person the evidence and the proposed line in one line and ask "
              "whether to apply it. When they agree, run its replace-line command below on its own, exactly as "
              "shown, with nothing before it or after the closing EOF, putting their answer word for word in "
              "\"quote\". " + allow.RUN_ALONE + " Never edit the line by hand. If they don't agree, leave the line as "
              "it is.")
QUOTE_SLOT = "<the person's answer, word for word>"


def apply_command(f):
    """The complete writer command for one finding; only the quote is left for Claude to fill in."""
    return allow.build_command("replace-line", {"file": f["file"], "line": f["line"], "old": f["old"],
                                                "text": f["proposal"], "quote": QUOTE_SLOT})


def take_notices(root, deadline=DEADLINE):
    """Findings not reported before (once per line hash); marks them told."""
    out = []
    for f in check(root, deadline):
        if health.mark_told(root, TOLD_PREFIX + f["id"]):
            out.append(f)
    return out
