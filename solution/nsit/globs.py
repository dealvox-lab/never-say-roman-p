"""Path globs for path rules: one meaning in the store, in the rendered frontmatter and in our matcher.

Store syntax (what the remember skill writes in scope.paths):
- `*` matches within one path segment, `?` one character, `**` any number of whole segments.
- Every other character is literal, including spaces, `[`, `]`, `{`, `}`, `(` and `)`: folder names
  like `photos [2024]` or `my docs` are common, bracket classes from a person's sentence are not.
- A pattern with no `/` (or only a leading one) matches the file name at any depth, unless it starts
  with `/`, which anchors it to the project root (`/*.md`: only top-level .md files).
- A plain folder (`db/migrations`, `db/migrations/`) is normalised to `db/migrations/**` when stored.

Rendering (frontmatter Claude Code reads): each pattern in YAML single quotes, with the glob
metacharacters that are literal for us escaped by a backslash, as the memory docs describe
(`'photos \\[2024/**'`).
"""
import os
import re

GLOB_CHARS = set("*?")
_RENDER_ESCAPE = set("\\[]{}()!")


def has_glob(pattern):
    return bool(set(pattern) & GLOB_CHARS)


def normalise(pattern, root=None):
    """Store form of a pattern, or None when it can't be a project path."""
    p = (pattern or "").strip().replace("\\", "/")
    if not p or "\n" in p:
        return None
    if root and os.path.isabs(p):
        r = os.path.realpath(root).rstrip("/") + "/"
        if not p.startswith(r):
            return None
        p = p[len(r):]
    while p.startswith("./"):
        p = p[2:]
    p = re.sub(r"/{2,}", "/", p)
    segs = [s for s in p.strip("/").split("/")]
    if not p.strip("/") or any(s in ("..", ".") for s in segs):
        return None
    if p.endswith("/"):
        p = p.rstrip("/") + "/**"
    elif not has_glob(p):
        last = p.rsplit("/", 1)[-1]
        is_dir = root and os.path.isdir(os.path.join(root, p.lstrip("/")))
        if is_dir or (root and not os.path.exists(os.path.join(root, p.lstrip("/"))) and "." not in last):
            p = p + "/**"
    return p


def _seg_regex(seg):
    out = []
    for ch in seg:
        if ch == "*":
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(ch))
    return "".join(out)


def to_regex(pattern):
    p = pattern
    anchored = p.startswith("/") or "/" in p.strip("/")
    p = p.strip("/")
    parts = []
    segs = p.split("/")
    for i, seg in enumerate(segs):
        last = i == len(segs) - 1
        if seg == "**":
            parts.append(".*" if last else "(?:[^/]+/)*")
        else:
            parts.append(_seg_regex(seg) + ("" if last else "/"))
    body = "".join(parts)
    return re.compile(("^" if anchored else "^(?:.*/)?") + body + "$", re.S)


def matches(pattern, relpath):
    """relpath: '/'-separated, relative to the project root."""
    try:
        return bool(to_regex(pattern).match(relpath))
    except re.error:
        return False


def render(pattern):
    """Single-quoted YAML scalar for the frontmatter, literal metacharacters backslash-escaped."""
    esc = "".join("\\" + c if c in _RENDER_ESCAPE else c for c in pattern)
    return "'" + esc.replace("'", "''") + "'"


def relpath(root, file_path):
    """'/'-separated path of file_path under root, or None when it's outside."""
    if not isinstance(file_path, str) or not file_path:
        return None
    root_r = os.path.realpath(root)
    full = file_path if os.path.isabs(file_path) else os.path.join(root_r, file_path)
    full = os.path.realpath(full)
    if full != root_r and not full.startswith(root_r.rstrip("/") + "/"):
        return None
    rel = os.path.relpath(full, root_r)
    return None if rel == "." else rel.replace(os.sep, "/")
