"""Anchors: what a rule names that can go away (job 2).

A rule's anchors are the paths, package.json scripts and Makefile targets it names that existed when
it was stored, plus a lesson's failure anchor (`"failure": true`: what made the command fail, such as a
make target that didn't exist). Shapes:

    {"kind": "path", "name": "src/checkout"}
    {"kind": "npm_script", "name": "test:unit", "file": "package.json"}
    {"kind": "make_target", "name": "check", "file": "Makefile"}
    {"kind": "command", "name": "pytest", "failure": true}        (lessons only)

check(rule, root) gives a finding when a normal anchor is gone or a failure anchor now exists, with
evidence, the closest match and a proposed update. Bounded: one stat per path, package.json and the
Makefile (256 KB), one listdir of the anchor's own folder, and a few read-only git commands with short
timeouts. Never a tree walk.
"""
import difflib
import os
import re
import shutil

from . import conditions, globs

_TICKS = re.compile(r"`([^`\n]+)`")
_TOKEN = re.compile(r"(?<![\w@./-])(\.?[\w@][\w@.+-]*(?:/[\w@.+-]*[\w@+-])*/?)")
_SCRIPT = re.compile(r"(?<![\w-])(npm|pnpm|yarn|bun)\s+(run(?:-script)?\s+)?([A-Za-z0-9][\w:.-]*)")
_MAKE = re.compile(r"(?<![\w-])(g?make)\s+((?:-\S+\s+)*)([A-Za-z0-9_][\w.-]*)")
NPM_DIRECT = ("test", "start", "stop", "restart")
_URL = re.compile(r"^[a-z]+://", re.I)
MAX_ANCHORS = 10


def _key(a):
    return (a.get("kind"), a.get("name"))


def _path_candidates(text):
    out = []
    for span in _TICKS.findall(text):  # a backticked path may hold spaces
        if "/" in span or re.search(r"\.[A-Za-z0-9]{1,8}$", span):
            out.append(span.strip())
    for span in _TICKS.findall(text) + [text]:
        for m in _TOKEN.finditer(span):
            tok = m.group(1).rstrip(".,;:)")
            if not tok or _URL.match(tok) or tok.startswith(("-", "@")):
                continue
            if "/" in tok or re.search(r"\.[A-Za-z0-9]{1,8}$", tok):
                out.append(tok)
    return out


def script_refs(text):
    """[(tool, has_run, name)] for npm/pnpm/yarn/bun commands in the text."""
    return [(m.group(1), bool(m.group(2)), m.group(3).rstrip(".,;:")) for m in _SCRIPT.finditer(text or "")]


def make_refs(text):
    return [m.group(3).rstrip(".,;:") for m in _MAKE.finditer(text or "")]


def _strings(text, enforce, scope):
    parts = [text or ""]
    if isinstance(enforce, dict):
        parts += [enforce.get(k) for k in ("instead", "example", "glob") if isinstance(enforce.get(k), str)]
    return parts


def extract(text, enforce, scope, root):
    """Anchors named by the rule that exist now. Scope paths count as paths."""
    found = []

    def add(a):
        if _key(a) not in [_key(x) for x in found] and len(found) < MAX_ANCHORS:
            found.append(a)

    scripts = None
    targets = None
    for s in _strings(text, enforce, scope):
        for tool, has_run, name in script_refs(s):
            if tool == "npm" and not has_run and name not in NPM_DIRECT:
                continue  # npm install, npm ci, ...: not scripts
            if scripts is None:
                scripts = conditions.npm_scripts(root) or []
            if name in scripts:
                add({"kind": "npm_script", "name": name, "file": "package.json"})
        for name in make_refs(s):
            if targets is None:
                targets = conditions.make_targets(root) or []
            if name in targets:
                add({"kind": "make_target", "name": name, "file": "Makefile"})
        for tok in _path_candidates(s):
            p = globs.normalise(tok, root)
            if p is None:
                continue
            p = p[:-3] if p.endswith("/**") else p
            if globs.has_glob(p) or p.startswith("/"):
                continue
            if os.path.exists(os.path.join(root, p)):
                add({"kind": "path", "name": p})
    for raw in (scope or {}).get("paths", []) if isinstance(scope, dict) else []:
        p = (raw[:-3] if raw.endswith("/**") else raw).lstrip("/")
        if p and not globs.has_glob(p) and os.path.exists(os.path.join(root, p)):
            add({"kind": "path", "name": p})
    return found


def exists(anchor, root):
    """True, False, or None when it can't be told."""
    kind, name = anchor.get("kind"), anchor.get("name")
    if not isinstance(name, str) or not name:
        return None
    if kind == "path":
        return os.path.exists(os.path.join(root, name))
    if kind == "npm_script":
        names = conditions.npm_scripts(root)
        return None if names is None else name in names
    if kind == "make_target":
        names = conditions.make_targets(root)
        return None if names is None else name in names
    if kind == "command":
        return shutil.which(name) is not None
    if kind == "file":  # older lesson anchors
        return os.path.exists(os.path.join(root, name))
    return None


# Closest match ------------------------------------------------------------------------------------

def _renamed_to(old, pairs):
    old = old.rstrip("/")
    for src, dst in pairs:
        if src == old:
            return dst
    for src, dst in pairs:  # a folder renamed: map one of its files back to the new folder
        if src.startswith(old + "/"):
            suffix = src[len(old):]
            if dst.endswith(suffix):
                return dst[:-len(suffix)]
    return None


def _rename_pairs(out):
    pairs = []
    for line in (out or "").splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].startswith("R"):
            pairs.append((parts[1], parts[2]))
    return pairs


def staged_renames(root):
    return _rename_pairs(conditions.git(root, "diff", "--cached", "-M", "--name-status", "--no-color"))


def git_rename(root, name, staged=None):
    """(new path, how) when git shows the path was renamed (staged, or in the commit that deleted it), else (None, None)."""
    new = _renamed_to(name, staged if staged is not None else staged_renames(root))
    if new and os.path.exists(os.path.join(root, new)):
        return new, "renamed (staged)"
    out = conditions.git(root, "log", "-1", "--format=%h%x09%s", "--diff-filter=D", "--", name)
    if out and out.strip():
        sha, _, subject = out.strip().partition("\t")
        shown = conditions.git(root, "show", "-M", "--name-status", "--format=", "--no-color", sha)
        new = _renamed_to(name, _rename_pairs(shown))
        if new and os.path.exists(os.path.join(root, new)):
            return new, "renamed in {} \"{}\"".format(sha, subject[:80])
    return None, None


def closest_path(root, name):
    """(new path, how) for a vanished path, or (None, None)."""
    new, how = git_rename(root, name)
    if new:
        return new, how
    parent, base = os.path.split(name.rstrip("/"))
    try:
        entries = os.listdir(os.path.join(root, parent) if parent else root)
    except OSError:
        return None, None
    match = difflib.get_close_matches(base, [e for e in entries if not e.startswith(".")], n=1, cutoff=0.6)
    if match:
        return (parent + "/" + match[0]) if parent else match[0], "similar name in the same folder"
    return None, None


def _parts(name):
    return [p for p in re.split(r"[:_.-]", name) if p]


def closest_name(name, names, cutoff=0.5):
    """The most similar script or target: one that is a part of the old name (test:unit -> test), or the reverse,
    first; else the closest by spelling, at least `cutoff` similar."""
    names = [n for n in names or [] if n != name]
    parts = _parts(name)
    contained = [n for n in names if n in parts or name in _parts(n)]
    if contained:
        return sorted(contained, key=lambda n: (-difflib.SequenceMatcher(None, name, n).ratio(), n))[0]
    m = difflib.get_close_matches(name, names, n=1, cutoff=cutoff)
    return m[0] if m else None


# Proposals ----------------------------------------------------------------------------------------

def swap_script(text, old, new):
    """Replace commands that run script `old` with ones that run `new` (npm run test -> npm test)."""
    def repl(m):
        tool, run, name = m.group(1), m.group(2), m.group(3)
        if name != old:
            return m.group(0)
        if tool == "npm":
            return "npm test" if new == "test" else ("npm " + new if new in NPM_DIRECT else "npm run " + new)
        return "{} {}{}".format(tool, run or "", new)
    return re.sub(r"(?<![\w-])(npm|pnpm|yarn|bun)\s+(run(?:-script)?\s+)?(" + re.escape(old) + r")(?![\w:.-])",
                  repl, text)


def swap_target(text, old, new):
    return re.sub(r"(?<![\w-])(g?make\s+(?:-\S+\s+)*)" + re.escape(old) + r"(?![\w.-])",
                  lambda m: m.group(1) + new, text)


def swap_path(text, old, new):
    old, new = old.rstrip("/"), new.rstrip("/")
    return re.sub(r"(?<![\w./-])(\./)?" + re.escape(old) + r"(?=/|[^\w.-]|\.(?:\s|$)|$)", lambda m: (m.group(1) or "") + new, text)


def swap(text, anchor, new):
    kind, old = anchor.get("kind"), anchor.get("name")
    if kind == "npm_script":
        return swap_script(text, old, new)
    if kind == "make_target":
        return swap_target(text, old, new)
    if kind == "path":
        return swap_path(text, old, new)
    return text


def check(rule, root):
    """Findings for this rule: [{anchor, evidence, closest, proposal}], [] when all is well."""
    findings = []
    for a in rule.get("anchors") or []:
        if not isinstance(a, dict):
            continue
        there = exists(a, root)
        if there is None:
            continue
        if a.get("failure"):
            if there:
                findings.append({"anchor": a, "evidence": _appeared(a), "closest": None,
                                 "proposal": {"retire": True}})
            continue
        if there:
            continue
        new, how = None, None
        if a.get("kind") == "path":
            new, how = closest_path(root, a["name"])
        elif a.get("kind") == "npm_script":
            new = closest_name(a["name"], conditions.npm_scripts(root))
            how = "similar script in package.json" if new else None
        elif a.get("kind") == "make_target":
            new = closest_name(a["name"], conditions.make_targets(root))
            how = "similar Makefile target" if new else None
        evidence = _gone(a)
        proposal = None
        if new:
            text = swap(rule.get("text", ""), a, new)
            if text != rule.get("text"):
                proposal = {"text": text}
            evidence += "; closest: `{}` ({})".format(new, how)
        findings.append({"anchor": a, "evidence": evidence, "closest": new, "proposal": proposal})
    return findings


def _gone(a):
    kind, name = a.get("kind"), a.get("name")
    if kind == "npm_script":
        return "package.json has no `{}` script any more".format(name)
    if kind == "make_target":
        return "the Makefile has no `{}` target any more".format(name)
    return "`{}` no longer exists".format(name)


def _appeared(a):
    kind, name = a.get("kind"), a.get("name")
    if kind == "npm_script":
        what = "package.json now has a `{}` script".format(name)
    elif kind == "make_target":
        what = "the Makefile now has a `{}` target".format(name)
    elif kind == "command":
        what = "`{}` is now installed".format(name)
    else:
        what = "`{}` now exists".format(name)
    return what + ", so the failure this lesson came from may be gone"


def vanished(rule, root):
    """Normal anchors that are gone now (an update's new text must not name them)."""
    return [a for a in rule.get("anchors") or []
            if isinstance(a, dict) and not a.get("failure") and isinstance(a.get("name"), str)
            and exists(a, root) is False]


def vanished_names(rule, root):
    return [a["name"] for a in vanished(rule, root)]


def names(anchor, text):
    """Does text still name this anchor, as a whole command or token? Never a substring: with the target
    `test` gone, "Run unit tests with make check" doesn't name it, "make test" and `test` do."""
    kind, name = anchor.get("kind"), anchor.get("name")
    text = text or ""
    if not name:
        return False
    if any(span.strip() == name for span in _TICKS.findall(text)):
        return True
    if kind == "npm_script":
        return any(n == name and (tool != "npm" or run or n in NPM_DIRECT) for tool, run, n in script_refs(text))
    if kind == "make_target":
        return name in make_refs(text)
    if kind == "path":
        old = name.rstrip("/")
        return bool(re.search(r"(?<![\w./-])(\./)?" + re.escape(old) + r"(?=/|[^\w.-]|\.(?:\s|$)|$)", text))
    return bool(re.search(r"(?<![\w./:-])" + re.escape(name) + r"(?![\w:-])", text))
