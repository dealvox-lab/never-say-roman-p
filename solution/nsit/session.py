"""Per-session state, kept outside the project in $TMPDIR/nsit-<uid>/<session_id>.json (mode 0600).

It holds only: when a cue was seen, whether the Stop sweep ran for it, and sha256 hashes of the
person's prompts (normalised 5-word windows; a prompt under 5 words is hashed whole). No prompt
text is kept, so no secret is either. The hashes let the allow hook check that a rule's quote is
the person's own words (E49) without trusting the transcript, which can lag the current turn.
"""
import hashlib
import json
import os
import re
import string
import tempfile
import time

WINDOW = 5
MAX_HASHES = 20000
MAX_AGE = 2 * 24 * 3600
KEEP = ("health.json", ".health.lock")  # health.py: once-per-project notices outlive sessions
_EDGE = string.punctuation + "“”‘’…«»"


def _dir():
    d = os.path.join(tempfile.gettempdir(), "nsit-{}".format(os.getuid()))
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def _path(session_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "")[:100].strip(".")
    return os.path.join(_dir(), safe + ".json") if safe else None


def load(session_id):
    path = _path(session_id)
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(session_id, data):
    path = _path(session_id)
    if not path:
        return
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def prune(now=None):
    now = now or time.time()
    try:
        d = _dir()
        names = os.listdir(d)
    except OSError:
        return
    for name in names:
        if name in KEEP:
            continue
        p = os.path.join(d, name)
        try:
            if os.path.isfile(p) and now - os.path.getmtime(p) > MAX_AGE:
                os.unlink(p)
        except OSError:
            pass


def words(text):
    out = []
    for w in (text or "").lower().split():
        w = w.strip(_EDGE)
        if w:
            out.append(w)
    return out


def _sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def prompt_hashes(text):
    ws = words(text)
    if not ws:
        return set()
    if len(ws) < WINDOW:
        return {"s:" + _sha(" ".join(ws))}
    return {"w:" + _sha(" ".join(ws[i:i + WINDOW])) for i in range(len(ws) - WINDOW + 1)}


def quote_in_hashes(quote, hashes):
    ws = words(quote)
    if not ws or not hashes:
        return False
    if len(ws) < WINDOW:
        return ("s:" + _sha(" ".join(ws))) in hashes
    return all(("w:" + _sha(" ".join(ws[i:i + WINDOW]))) in hashes for i in range(len(ws) - WINDOW + 1))


def record_prompt(session_id, text):
    data = load(session_id)
    hashes = set(data.get("hashes", []))
    hashes |= prompt_hashes(text)
    data["hashes"] = sorted(hashes)[-MAX_HASHES:]
    save(session_id, data)
    return data


def quote_in_transcript(quote, transcript_path, tail_bytes=5 * 1024 * 1024):
    """Fallback: the quote is a run of words in something the person typed (tool results excluded)."""
    target = " ".join(words(quote))
    if not target or not transcript_path:
        return False
    try:
        size = os.path.getsize(transcript_path)
        with open(transcript_path, "rb") as f:
            if size > tail_bytes:
                f.seek(size - tail_bytes)
                f.readline()
            raw = f.read()
    except OSError:
        return False
    for line in raw.decode("utf-8", "replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "user" or entry.get("isMeta"):
            continue
        msg = entry.get("message") or {}
        content = msg.get("content")
        texts = []
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            texts += [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
        for t in texts:
            if " {} ".format(target) in " {} ".format(" ".join(words(t))):
                return True
    return False
