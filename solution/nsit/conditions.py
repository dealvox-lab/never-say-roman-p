"""Until-conditions, checked in code. Small on purpose: job 2 adds branches, tags and scripts.

until_met(rule, root) is True only when a condition is set and is clearly met. Anything that can't be
checked counts as not met, so the rule stays active.
"""
import os
import time

from . import globs


def until_met(rule, root):
    cond = rule.get("until")
    if not isinstance(cond, dict):
        return False
    try:
        if isinstance(cond.get("date"), str):
            return time.strftime("%Y-%m-%d") >= cond["date"][:10]
        for key, want in (("file_exists", True), ("file_absent", False)):
            if isinstance(cond.get(key), str):
                rel = globs.normalise(cond[key], root)
                if rel is None or "*" in rel:
                    return False
                return os.path.exists(os.path.join(root, rel)) == want
    except Exception:
        return False
    return False


def applies(rule, root):
    """An active, not stale rule whose until-condition isn't met."""
    return (isinstance(rule, dict) and rule.get("status") == "active" and not rule.get("stale")
            and not until_met(rule, root))
