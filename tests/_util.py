"""Shared test helpers. Fixture secrets are assembled at runtime so ./check's scan of the repo stays clean."""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOLUTION = os.path.join(REPO, "solution")
if SOLUTION not in sys.path:
    sys.path.insert(0, SOLUTION)


def fake(prefix, body_char="a", n=32):
    """A token in a real format, built at runtime (never written literally in the repo)."""
    return prefix + (body_char * n)


def mixed(n=40):
    """A high-entropy mixed-class string, deterministic."""
    alphabet = "Q7mZ2pXk9RtB4vNw8YcL3hJf6GsD1aEu5KoP0iT"
    return "".join(alphabet[(i * 7 + 3) % len(alphabet)] for i in range(n))
