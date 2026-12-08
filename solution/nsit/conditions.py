"""Until-conditions, checked in code (job 2).

A rule's `until` holds one condition plus `text`, the person's wording for the rendered `Until:`:

    {"date": "2026-12-11"}                  today is on or after the date
    {"file_exists": "docs/v2.md"}           the file or folder exists
    {"file_absent": "legacy/"}              it doesn't
    {"branch_merged": "redesign"}           merged into the default branch, or named by a commit subject there
    {"tag": "v2.0.0"}                       the tag exists
    {"script": "test:e2e"}                  package.json has the script
    {"make_target": "deploy"}               the Makefile has the target

    {"text": "PR 42 lands"}                 text only: code can't check it, so it is never retired
                                            automatically; SessionStart lists it so Claude can ask

until_met(rule, root) is True when met, False when not, None when it can't be checked (no git, a
shallow clone that can't prove it, a timeout). Only True retires a rule: anything else keeps it active.

Bounded: only package.json and the Makefile are read (256 KB cap), and git runs read-only with a short
timeout and GIT_OPTIONAL_LOCKS=0. No tree walk.

Branch merges never retire a rule by mistake:
- a branch counts as merged when its tip is an ancestor of the default branch and is not an ancestor
  of the default branch's head when the rule was stored (`created_at_commit`), so a branch that was
  just created, with no commits of its own, doesn't count;
- the squash-merge fallback reads only commit subjects added to the default branch after the rule
  was stored, and the branch name must appear as a whole name (case-sensitive).
"""
import datetime
import json
import os
import re
import subprocess
import time

from . import globs

GIT_TIMEOUT = 0.5
MAX_FILE = 256 * 1024
MAX_SUBJECTS = 500
KEYS = ("date", "file_exists", "file_absent", "branch_merged", "tag", "script", "make_target")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/+-]{0,199}$")


# git ----------------------------------------------------------------------------------------------

def _git_run(root, args, timeout=GIT_TIMEOUT):
    """(returncode, stdout) or None when git can't run or times out. Read-only commands only."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    try:
        r = subprocess.run(["git", "-C", root] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.returncode, r.stdout.decode("utf-8", "replace")


def git(root, *args):
    """stdout of a read-only git command, or None on any failure."""
    r = _git_run(root, args)
    return r[1] if r and r[0] == 0 else None


def resolve(root, ref):
    out = git(root, "rev-parse", "-q", "--verify", ref + "^{commit}")
    return out.strip() if out and out.strip() else None


def is_ancestor(root, a, b):
    """True, False, or None when git can't tell."""
    r = _git_run(root, ["merge-base", "--is-ancestor", a, b])
    if r is None or r[0] not in (0, 1):
        return None
    return r[0] == 0


def in_git(root):
    out = git(root, "rev-parse", "--is-inside-work-tree")
    return bool(out and out.strip() == "true")


def default_branch(root):
    """The default branch's name: origin/HEAD, then main, then master. None when there is none."""
    out = git(root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    if out and out.strip().startswith("refs/remotes/origin/"):
        return out.strip()[len("refs/remotes/origin/"):]
    for name in ("main", "master"):
        if resolve(root, "refs/heads/" + name) or resolve(root, "refs/remotes/origin/" + name):
            return name
    return None


def default_refs(root):
    """Commits the default branch points to, locally and on origin (a local merge may not be pushed yet)."""
    name = default_branch(root)
    if not name:
        return []
    out = []
    for ref in ("refs/heads/" + name, "refs/remotes/origin/" + name):
        sha = resolve(root, ref)
        if sha and sha not in out:
            out.append(sha)
    return out


def head_commit(root):
    """The default branch's head now (stored with a rule as created_at_commit), else HEAD, else None."""
    refs = default_refs(root)
    return refs[0] if refs else resolve(root, "HEAD")


def _shallow(root):
    out = git(root, "rev-parse", "--is-shallow-repository")
    return bool(out and out.strip() == "true")


def branch_merged(root, branch, since_commit=None, since_date=None):
    if not isinstance(branch, str) or not _REF.match(branch) or ".." in branch:
        return None
    targets = default_refs(root)
    if not targets:
        return None
    unknown = False
    tip = resolve(root, "refs/heads/" + branch) or resolve(root, "refs/remotes/origin/" + branch)
    if tip:
        for t in targets:
            if tip == t:
                continue  # the default branch itself, or a branch with nothing of its own
            anc = is_ancestor(root, tip, t)
            if anc is None:
                unknown = True
                continue
            if not anc:
                continue
            if since_commit:
                before = is_ancestor(root, tip, since_commit)
                if before is None:
                    unknown = True
                    continue
                if before:
                    continue  # already in the default branch when the rule was stored
            elif since_date and not _committed_since(root, tip, since_date):
                continue
            return True
    named = _named_in_subjects(root, branch, targets, since_commit, since_date)
    if named:
        return True
    if named is None or unknown or _shallow(root):
        return None
    return False


def _committed_since(root, sha, date):
    out = git(root, "log", "-1", "--format=%ct", sha)
    try:
        return int(out.strip()) >= _day_start(date)
    except (AttributeError, ValueError, TypeError):
        return False


def _day_start(date):
    return int(time.mktime(time.strptime(date[:10], "%Y-%m-%d")))


def _named_in_subjects(root, branch, targets, since_commit, since_date):
    """True when a subject added after the rule names the branch; None when that can't be read."""
    if not since_commit and not since_date:
        return False  # no bound: an old subject must never retire a new rule
    rx = re.compile(r"(?<![\w./-])" + re.escape(branch) + r"(?![\w/-]|\.\w)")
    for t in targets:
        if since_commit and resolve(root, since_commit):
            args = ["log", "--format=%s", "-n", str(MAX_SUBJECTS), since_commit + ".." + t]
        elif since_date:
            args = ["log", "--format=%s", "-n", str(MAX_SUBJECTS), "--since=" + since_date[:10] + " 00:00", t]
        else:
            return None
        out = git(root, *args)
        if out is None:
            return None
        if any(rx.search(line) for line in out.splitlines()):
            return True
    return False


# package.json scripts and Makefile targets --------------------------------------------------------

def _read_small(path):
    try:
        with open(path, "rb") as f:
            return f.read(MAX_FILE).decode("utf-8", "replace")
    except OSError:
        return None


def npm_scripts(root):
    """Script names from package.json: a list, [] when the file is absent, None when it can't be read."""
    path = os.path.join(root, "package.json")
    if not os.path.exists(path):
        return []
    raw = _read_small(path)
    try:
        data = json.loads(raw) if raw is not None else None
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    scripts = data.get("scripts")
    return [k for k in scripts if isinstance(k, str)] if isinstance(scripts, dict) else []


_TARGET = re.compile(r"^([^\s#:=\t][^:=#]*?)\s*::?(?![=])")


def make_targets(root):
    """Target names from the Makefile (or makefile, GNUmakefile): [] when there is none."""
    for name in ("GNUmakefile", "makefile", "Makefile"):
        path = os.path.join(root, name)
        if os.path.exists(path):
            raw = _read_small(path)
            if raw is None:
                return None
            out = []
            for line in raw.splitlines():
                m = _TARGET.match(line)
                if m:
                    for t in m.group(1).split():
                        if not t.startswith(".") and "%" not in t and "$" not in t and t not in out:
                            out.append(t)
            return out
    return []


# Conditions ----------------------------------------------------------------------------------------

def today():
    return time.strftime("%Y-%m-%d")


def describe(cond):
    """Default wording for the rendered Until:."""
    for key, words in (("date", "{}"), ("file_exists", "`{}` exists"), ("file_absent", "`{}` is gone"),
                       ("branch_merged", "the {} branch is merged"), ("tag", "tag `{}` exists"),
                       ("script", "package.json has a `{}` script"), ("make_target", "the Makefile has a `{}` target")):
        if isinstance(cond.get(key), str):
            return words.format(cond[key])
    return "a condition"


def parse_until(raw, root=None):
    """(until dict, None), (None, None) when unset, or (None, reason)."""
    if raw is None or raw == {}:
        return None, None
    if not isinstance(raw, dict):
        return None, "until must be an object with one condition, e.g. {\"branch_merged\": \"redesign\"}"
    unknown = [k for k in raw if k not in KEYS and k != "text"]
    if unknown:
        return None, "until has unknown keys ({}); use one of: {}".format(", ".join(sorted(unknown)), ", ".join(KEYS))
    keys = [k for k in KEYS if k in raw]
    if not keys:  # a condition code can't check ("until PR 42 lands"): kept as text, never retired by code
        text = raw.get("text").strip().rstrip(".") if isinstance(raw.get("text"), str) else ""
        if not text:
            return None, "until needs one condition ({}) or, when code can't check it, just text".format(
                ", ".join(KEYS))
        if "\n" in text or len(text) > 200:
            return None, "until.text must be one short line"
        return {"text": text}, None
    if len(keys) != 1:
        return None, "until needs exactly one condition, one of: " + ", ".join(KEYS)
    key = keys[0]
    val = raw[key].strip() if isinstance(raw[key], str) else ""
    if not val or "\n" in val or len(val) > 200:
        return None, "until.{} must be a short, non-empty string".format(key)
    if key == "date":
        if not _DATE.match(val):
            return None, "until.date must be an absolute date, YYYY-MM-DD (work out relative dates from today)"
        try:
            datetime.date(*map(int, val.split("-")))
        except ValueError:
            return None, "until.date is not a real date"
        if val < today():
            return None, "until.date {} is in the past (today is {})".format(val, today())
    elif key in ("file_exists", "file_absent"):
        p = globs.normalise(val, root)
        if p is None or globs.has_glob(p.replace("/**", "")):
            return None, "until.{} must be one path inside the project, without wildcards".format(key)
        val = p
    elif key in ("branch_merged", "tag"):
        if not _REF.match(val) or ".." in val:
            return None, "until.{} must be a plain branch or tag name".format(key)
    elif " " in val:
        return None, "until.{} must be one name".format(key)
    until = {key: val}
    text = raw.get("text").strip().rstrip(".") if isinstance(raw.get("text"), str) else ""
    if "\n" in text or len(text) > 200:
        return None, "until.text must be one short line"
    text = text or describe(until)
    if key == "date" and val not in text:
        text = "{} ({})".format(text, val)  # keep relative wording checkable by a reader
    until["text"] = text
    return until, None


def text_only(cond):
    """An until that code can't check: only the person's words, such as "PR 42 lands"."""
    return isinstance(cond, dict) and not any(k in cond for k in KEYS) and bool(cond.get("text"))


def until_met(rule, root):
    """True, False, or None (can't be checked: the rule stays active)."""
    cond = rule.get("until") if isinstance(rule, dict) else None
    if not isinstance(cond, dict):
        return False
    if text_only(cond):
        return None  # only the person can say it's met; they retire it
    try:
        if isinstance(cond.get("date"), str):
            return today() >= cond["date"][:10]
        for key, want in (("file_exists", True), ("file_absent", False)):
            if isinstance(cond.get(key), str):
                rel = globs.normalise(cond[key], root)
                if rel is None:
                    return None
                rel = rel[:-3] if rel.endswith("/**") else rel
                if globs.has_glob(rel):
                    return None
                return os.path.exists(os.path.join(root, rel)) == want
        src = rule.get("source") if isinstance(rule.get("source"), dict) else {}
        if isinstance(cond.get("branch_merged"), str):
            return branch_merged(root, cond["branch_merged"], rule.get("created_at_commit"), src.get("date"))
        if isinstance(cond.get("tag"), str):
            if not in_git(root):
                return None
            if not _REF.match(cond["tag"]):
                return None
            return resolve(root, "refs/tags/" + cond["tag"]) is not None
        if isinstance(cond.get("script"), str):
            names = npm_scripts(root)
            return None if names is None else cond["script"] in names
        if isinstance(cond.get("make_target"), str):
            names = make_targets(root)
            return None if names is None else cond["make_target"] in names
    except Exception:
        return None
    return None


def applies(rule, root):
    """An active, not stale rule whose until-condition isn't met."""
    return (isinstance(rule, dict) and rule.get("status") == "active" and not rule.get("stale")
            and until_met(rule, root) is not True)
