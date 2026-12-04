"""The one source for the plugin's own location.

Both the command template we give Claude and the allow hook's comparison come
from plugin_root(), so they can never disagree.
"""
import os


def plugin_root():
    """CLAUDE_PLUGIN_ROOT when Claude Code sets it, else this file's plugin; always realpath'd."""
    env = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if env:
        base = env
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.realpath(base)


def nsit_script():
    """Absolute, realpath'd path of scripts/nsit.py."""
    return os.path.join(plugin_root(), "scripts", "nsit.py")


def wrapper_script():
    return os.path.join(plugin_root(), "hooks", "run.sh")
