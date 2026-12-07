"""Redaction: every write the plugin makes goes through here.

Values are dropped, never masked: what is kept between sessions never holds any
part of a secret. This module only looks at text it is handed; it never reads
files (and never an .env file).

    find(text)          -> [(kind, start, end)]  spans of secret values
    scrub(text)         -> (clean_text, kinds)   the values removed
    check_record(rec)   -> None, or a rejection naming the field (never the value)
    scrub_obj(obj)      -> obj with every string scrubbed
"""
import math
import re

# Token formats, the same as ./check looks for. Each pattern's span is the secret.
_TOKENS = [
    ("anthropic or openai key", re.compile(r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}")),
    ("github token", re.compile(r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}")),
    ("github token", re.compile(r"github_pat_[A-Za-z0-9_]{30,}")),
    ("npm token", re.compile(r"npm_[A-Za-z0-9]{30,}")),
    ("aws key id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("slack token", re.compile(r"xox[abprs]-[A-Za-z0-9-]{10,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
]

# A URL with a user and password before the host: the password is the secret (group 1).
_URL_CREDS = re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:@]+:([^/\s@]+)@", re.I)

# Authorization schemes: "Bearer <token>", "Basic <b64>", "token <x>" -> group 1.
_AUTH_SCHEME = re.compile(r"\b(?:bearer|basic|token)\s+([A-Za-z0-9._~+/=-]{8,})", re.I)

_SECRET_WORDS = (
    r"password|passwd|passphrase|passcode|pwd|secret|token|api[_-]?key|apikey|"
    r"access[_-]?key|private[_-]?key|client[_-]?secret|credentials?|dsn|cookie|authorization"
)
# KEY=value / key: value where the key names a secret -> group 1 is the value.
_KEY_VALUE = re.compile(
    r"\b[\w.-]*?(?:" + _SECRET_WORDS + r")[\w.-]*\s*[=:]\s*(\"[^\"]*\"|'[^']*'|[^\s,;&\"'`)]+)", re.I
)
# Shell shapes a secret-named KEY=value misses -> group 1 is the value.
_SHELL_CREDS = [
    # DB_PASS=x, MY_APP_KEY=x, export PW=x: short names that end in pass/pw/key
    re.compile(r"\b(?:[A-Z0-9]+_)*(?:PASS|PW|KEY)=(\"[^\"]*\"|'[^']*'|[^\s;&|\"'`)]+)"),
    # mysql -pS3cret, mysqldump -pS3cret (the password is glued to -p)
    re.compile(r"\bmysql(?:dump|admin)?\b[^\n;&|]*?\s-p([^\s;&|]+)"),
    # curl -u user:pw, curl --user user:pw
    re.compile(r"\bcurl\b[^\n;&|]*?(?:\s-u|\s--user)[\s=]+[^\s:;&|]+:([^\s;&|]+)"),
    # redis-cli -a pw
    re.compile(r"\bredis-cli\b[^\n;&|]*?\s-a\s+([^\s;&|]+)"),
    # docker login -p pw / --password pw
    re.compile(r"\b(?:docker|podman) login\b[^\n;&|]*?\s(?:-p|--password)[\s=]+([^\s;&|]+)"),
    # --password pw, --password=pw, --token x, --api-key x on any command
    re.compile(r"\s--(?:password|passwd|token|api-key|apikey|secret)[\s=]+([^\s;&|]+)", re.I),
]
# Plain words: "the staging password is hunter2", "api key for prod: abc" -> group 1.
_NATURAL = re.compile(
    r"\b(?:password|passphrase|passcode|pin|token|api key|secret key|secret|access key|private key|credentials?)"
    r"(?:\s+for\s+[\w.-]+)?\s+(?:is|was|are|=|:)\s+[\"'`]?([^\s\"'`,;]+)",
    re.I,
)
# Words that follow "is" without being a secret ("the token is in the vault").
_NOT_A_VALUE = {
    "a", "an", "the", "in", "at", "on", "not", "set", "from", "stored", "kept", "located", "available",
    "required", "needed", "missing", "empty", "rotated", "expired", "managed", "defined", "provided",
    "read", "loaded", "passed", "never", "always", "only", "now", "there", "here", "below", "above",
}

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_HEX = re.compile(r"^[0-9a-fA-F]+$")
_CANDIDATE = re.compile(r"[A-Za-z0-9+/=_-]{24,}")
_PLAIN_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"'`<>]+", re.I)


def _entropy(s):
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = float(len(s))
    return -sum(c / n * math.log(c / n, 2) for c in counts.values())


def _looks_random(seg):
    """A long high-entropy string with mixed character classes; SHAs, hashes and UUIDs pass."""
    if len(seg) < 24:
        return False
    if _UUID.match(seg) or _HEX.match(seg.replace("-", "")):
        return False
    has_lower = any(c.islower() for c in seg)
    has_upper = any(c.isupper() for c in seg)
    has_digit = any(c.isdigit() for c in seg)
    if not (has_lower and has_upper and has_digit):
        return False
    return _entropy(seg) >= 4.0


def _is_placeholder(value):
    v = value.strip("\"'")
    return (not v) or v.startswith(("$", "<", "{{", "%")) or set(v) <= set("*x.X-_")


def find(text):
    """Spans (kind, start, end) of secret values in text. Overlaps are allowed; scrub merges them."""
    if not isinstance(text, str) or not text:
        return []
    spans = []
    for kind, rx in _TOKENS:
        for m in rx.finditer(text):
            spans.append((kind, m.start(), m.end()))
    for m in _URL_CREDS.finditer(text):
        spans.append(("password in url", m.start(1), m.end(1)))
    for m in _AUTH_SCHEME.finditer(text):
        spans.append(("authorization value", m.start(1), m.end(1)))
    for m in _KEY_VALUE.finditer(text):
        if not _is_placeholder(m.group(1)):
            spans.append(("secret-named value", m.start(1), m.end(1)))
    for rx in _SHELL_CREDS:
        for m in rx.finditer(text):
            if not _is_placeholder(m.group(1)):
                spans.append(("password in a command", m.start(1), m.end(1)))
    for m in _NATURAL.finditer(text):
        word = m.group(1).rstrip(".!?")
        if word.lower() not in _NOT_A_VALUE and not _is_placeholder(word):
            spans.append(("secret in plain words", m.start(1), m.start(1) + len(word)))
    # High entropy, outside plain URLs (whose credentials are caught above).
    url_spans = [(m.start(), m.end()) for m in _PLAIN_URL.finditer(text) if not _URL_CREDS.match(m.group(0))]
    for m in _CANDIDATE.finditer(text):
        if any(a <= m.start() and m.end() <= b for a, b in url_spans):
            continue
        tok, base = m.group(0), m.start()
        offset = 0
        for seg in tok.split("/"):
            if _looks_random(seg):
                spans.append(("high-entropy string", base + offset, base + offset + len(seg)))
            offset += len(seg) + 1
    return spans


def has_secret(text):
    return bool(find(text))


def scrub(text):
    """Remove every secret value. Returns (clean_text, sorted kinds found)."""
    spans = find(text)
    if not spans:
        return text, []
    kinds = sorted({k for k, _, _ in spans})
    merged = []
    for _, a, b in sorted(spans, key=lambda s: (s[1], s[2])):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out, pos = [], 0
    for a, b in merged:
        out.append(text[pos:a])
        pos = b
    out.append(text[pos:])
    clean = re.sub(r"[ \t]{2,}", " ", "".join(out))
    return clean, kinds


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            for s in _strings(v):
                yield s
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            for s in _strings(v):
                yield s


def check_record(rec, reject_fields=("text", "enforce")):
    """None when the record may be kept; else a message naming the field and kind, never the value."""
    if not isinstance(rec, dict):
        return None
    for field in reject_fields:
        for s in _strings(rec.get(field)):
            spans = find(s)
            if spans:
                return "rejected: {} contains a secret ({}); restate it without the value".format(field, spans[0][0])
    return None


def scrub_obj(obj):
    if isinstance(obj, str):
        return scrub(obj)[0]
    if isinstance(obj, dict):
        return {k: scrub_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(scrub_obj(v) for v in obj)
    return obj
