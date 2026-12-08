"""Strong cues that a prompt may state, confirm or end a lasting rule. A bare "don't" is not one:
it is in almost every prompt, and a reminder on every prompt is noise.
"""
import re

CUES = (
    "always", "never", "from now on", "going forward", "we use", "we always", "we never",
    "let's keep", "let's use", "let's always", "let's stick", "stick to", "our convention", "as a rule",
    "until", "remember", "forget that", "no longer true", "no longer applies",
    "don't ever", "do not ever", "stop using",
    "we moved to", "we've moved to", "we switched to", "we've switched to", "we migrated to", "we now use",
    "no longer use",
)


def _pattern(cue):
    parts = [re.escape(w).replace("'", "['’]").replace("\\'", "['’]") for w in cue.split()]
    return r"\b" + r"\s+".join(parts) + r"\b"


_RX = re.compile("|".join(_pattern(c) for c in CUES), re.I)


def find_cue(text):
    """The first cue in text (lowercased), or None."""
    if not isinstance(text, str):
        return None
    m = _RX.search(text)
    return m.group(0).lower() if m else None


# The plugin's own name ("never-say-it-twice-rp", "never say it twice") contains "never".
_OWN_NAME = re.compile(r"never[\s_-]*say[\s_-]*it[\s_-]*twice(?:[\s_-]*rp)?(?::[\w-]+)?", re.I)


def prompt_cue(prompt):
    """find_cue for a person's prompt: a slash command is not a rule, and our own name is not a cue."""
    if not isinstance(prompt, str) or prompt.lstrip().startswith("/"):
        return None
    return find_cue(_OWN_NAME.sub(" ", prompt))
