"""The store: <project>/.claude/nsit/. The only code that writes memory.

- Nothing is created until something is written (empty projects stay empty).
- Every write holds an exclusive fcntl lock on .claude/nsit/.lock. The kernel
  releases it when a process dies, so a killed session never leaves it stuck.
- Files are replaced atomically: temp file in the same folder, fsync, os.replace.
- Everything written passes through redact.scrub_obj first.
- A rules.json that doesn't parse is moved aside to rules.json.bak-<time>, and a
  fresh store starts, so a bad file never breaks a session.
"""
import contextlib
import errno
import fcntl
import json
import os
import tempfile
import time

from . import redact

SCHEMA_VERSION = 1


class LockTimeout(Exception):
    pass


def _empty():
    return {"version": SCHEMA_VERSION, "rules": []}


class Store(object):
    def __init__(self, root):
        self.root = root
        self.dir = os.path.join(root, ".claude", "nsit")
        self.rules_path = os.path.join(self.dir, "rules.json")
        self.history_path = os.path.join(self.dir, "history.jsonl")
        self.lock_path = os.path.join(self.dir, ".lock")

    def exists(self):
        return os.path.isdir(self.dir)

    @contextlib.contextmanager
    def lock(self, timeout=2.0):
        os.makedirs(self.dir, exist_ok=True)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as e:
                    if e.errno not in (errno.EAGAIN, errno.EACCES):
                        raise
                    if time.monotonic() >= deadline:
                        raise LockTimeout(self.lock_path)
                    time.sleep(0.01)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    # Reading -----------------------------------------------------------------

    def read(self):
        """Rules as stored, without locking or writing. A corrupt file reads as empty."""
        data, _ = self._load()
        return data

    def is_corrupt(self):
        return self._load()[1]

    def _load(self):
        try:
            with open(self.rules_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return _empty(), False
        except (OSError, ValueError, UnicodeDecodeError):
            return _empty(), True
        if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
            return _empty(), True
        return data, False

    # Writing (always under the lock) ----------------------------------------

    def update(self, fn, timeout=2.0):
        """Locked read-modify-write of rules.json. fn(data) returns the new data (or None to keep it)."""
        with self.lock(timeout):
            data, corrupt = self._load()
            if corrupt:
                self._move_aside(self.rules_path)
            new = fn(data)
            if new is None:
                new = data
            self._atomic_write(self.rules_path, json.dumps(redact.scrub_obj(new), indent=2, ensure_ascii=False) + "\n")
            return new

    def read_json(self, name):
        """A small JSON object kept next to rules.json (breaks.json, pending.json). Missing or bad reads as {}."""
        try:
            with open(os.path.join(self.dir, name), "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def update_json(self, name, fn, timeout=2.0):
        """Locked read-modify-write of one of those files. fn(data) returns the new data (None keeps it)."""
        with self.lock(timeout):
            data = self.read_json(name)
            new = fn(data)
            if new is None:
                return data
            self._atomic_write(os.path.join(self.dir, name),
                               json.dumps(redact.scrub_obj(new), indent=2, ensure_ascii=False) + "\n")
            return new

    def append_history(self, event, timeout=2.0):
        rec = dict(event)
        rec.setdefault("at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        line = json.dumps(redact.scrub_obj(rec), ensure_ascii=False) + "\n"
        with self.lock(timeout):
            with open(self.history_path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())

    def write_text(self, name, text, timeout=2.0):
        """Atomically replace one file in the store (scrubbed)."""
        with self.lock(timeout):
            self._atomic_write(os.path.join(self.dir, name), redact.scrub(text)[0])

    def _move_aside(self, path):
        try:
            os.replace(path, "{}.bak-{}".format(path, time.strftime("%Y%m%dT%H%M%S")))
        except OSError:
            pass

    def _atomic_write(self, path, text):
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
