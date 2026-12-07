"""Health bookkeeping, kept outside the project in $TMPDIR/nsit-<uid>/health.json (mode 0600).

Per project (keyed by a hash of its root, never the path itself) it holds only:
- "told": which one-time notices the person or Claude has had ("git", "unwritable");
- "errors": how many internal errors the hooks caught since the last report, by exception type name.
  Never the message, the input or a traceback: those can carry data.

Every function catches everything: health bookkeeping must never be the thing that breaks a hook.
session.prune() leaves this file alone, so "once per project" survives idle days; a reboot that
clears the temp folder resets it.
"""
import contextlib
import errno
import fcntl
import hashlib
import json
import os
import tempfile
import time

from . import session

FILE = "health.json"
MAX_PROJECTS = 200
UNWRITABLE_ERRNOS = (errno.EACCES, errno.EPERM, errno.EROFS)
GIT_LINE = "git: not available, git-based conditions stay active"
UNWRITABLE_MESSAGE = "never-say-it-twice can't write to .claude/ here, so nothing will be kept."
UNWRITABLE_PROBLEM = ".claude/ is not writable here, so nothing will be kept"
STATUS_COMMAND = "/never-say-it-twice-rp:status"


def _path():
    return os.path.join(session._dir(), FILE)


def _key(root):
    return hashlib.sha256(os.path.realpath(root or "").encode("utf-8", "replace")).hexdigest()[:16]


def _read():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@contextlib.contextmanager
def _locked(timeout=0.2):
    fd = os.open(os.path.join(session._dir(), ".health.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
        yield
    finally:
        os.close(fd)


def _update(root, fn):
    """Locked read-modify-write of this project's entry. fn(entry) changes it in place; returns fn's result."""
    try:
        with _locked():
            data = _read()
            projects = data.get("projects") if isinstance(data.get("projects"), dict) else {}
            key = _key(root)
            entry = projects.get(key) if isinstance(projects.get(key), dict) else {}
            result = fn(entry)
            entry["at"] = time.time()
            projects[key] = entry
            if len(projects) > MAX_PROJECTS:
                keep = sorted(projects, key=lambda k: projects[k].get("at", 0) if isinstance(projects[k], dict)
                              else 0)[-MAX_PROJECTS:]
                projects = {k: projects[k] for k in keep}
            fd, tmp = tempfile.mkstemp(dir=session._dir(), prefix=".tmp-")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump({"projects": projects}, f)
                os.chmod(tmp, 0o600)
                os.replace(tmp, _path())
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            return result
    except Exception:
        return None


def entry(root):
    try:
        projects = _read().get("projects") or {}
        e = projects.get(_key(root))
        return e if isinstance(e, dict) else {}
    except Exception:
        return {}


# One-time notices ------------------------------------------------------------------------------

def told(root, what):
    return what in (entry(root).get("told") or [])


def mark_told(root, what):
    """True when this call is the first to mark it (so the caller tells), False when already told or on failure."""
    def fn(e):
        cur = e.get("told") if isinstance(e.get("told"), list) else []
        if what in cur:
            return False
        e["told"] = sorted(set(cur) | {what})
        return True
    return _update(root, fn) is True


def clear_told(root, what):
    if told(root, what):
        _update(root, lambda e: e.__setitem__("told", [t for t in (e.get("told") or []) if t != what]))


# Internal errors -------------------------------------------------------------------------------

def record_error(root, exc):
    name = type(exc).__name__
    if name == "_Budget":
        name = "Timeout"
    name = name[:60]

    def fn(e):
        errs = e.get("errors") if isinstance(e.get("errors"), dict) else {}
        if errs.get("reported"):
            errs = {}
        types = errs.get("types") if isinstance(errs.get("types"), dict) else {}
        types[name] = int(types.get(name, 0)) + 1
        e["errors"] = {"n": int(errs.get("n", 0)) + 1, "types": types, "reported": False}
    _update(root, fn)


def take_error_report(root):
    """The once-only SessionStart message for errors not reported yet, else None. Keeps the counts for status."""
    def fn(e):
        errs = e.get("errors") if isinstance(e.get("errors"), dict) else {}
        n = int(errs.get("n", 0) or 0)
        if not n or errs.get("reported"):
            return None
        errs["reported"] = True
        e["errors"] = errs
        return n
    n = _update(root, fn)
    if not n:
        return None
    return "never-say-it-twice hit {} internal error{} last session; run {}".format(
        n, "" if n == 1 else "s", STATUS_COMMAND)


def error_summary(root):
    """A status note, or None: '2 internal errors (KeyError x2)'."""
    errs = entry(root).get("errors")
    if not isinstance(errs, dict) or not errs.get("n"):
        return None
    types = errs.get("types") if isinstance(errs.get("types"), dict) else {}
    parts = ", ".join("{} x{}".format(k, v) for k, v in sorted(types.items()))
    n = int(errs["n"])
    return "{} internal error{} in recent hooks ({}); details are not kept, only the type".format(
        n, "" if n == 1 else "s", parts)


# Environment -----------------------------------------------------------------------------------

def git_ok(root):
    from . import conditions
    try:
        return bool(conditions.in_git(root))
    except Exception:
        return False


def writable(root):
    """Can the store folder be created or written? Checks the nearest folder that exists."""
    d = os.path.join(root, ".claude", "nsit")
    try:
        while not os.path.exists(d):
            parent = os.path.dirname(d)
            if parent == d:
                return False
            d = parent
        return os.path.isdir(d) and os.access(d, os.W_OK | os.X_OK)
    except Exception:
        return True


def is_unwritable_error(exc, root):
    if not isinstance(exc, OSError) or exc.errno not in UNWRITABLE_ERRNOS:
        return False
    name = getattr(exc, "filename", None)
    if not isinstance(name, str) or not root:
        return True
    try:
        real, base = os.path.realpath(name), os.path.realpath(root)
        return real == base or real.startswith(base.rstrip(os.sep) + os.sep)
    except Exception:
        return True
