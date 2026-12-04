"""Find the project root: git top level, else the nearest folder with CLAUDE.md or .claude/, else cwd.

Read-only, bounded: one git call with a short timeout, then a walk up the parents
(never down the tree). The walk stops before the home folder, whose .claude/ is
the user's own config, not a project.
"""
import os
import subprocess

GIT_TIMEOUT = 0.5


def git_toplevel(cwd):
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    top = out.stdout.decode("utf-8", "replace").strip()
    return os.path.realpath(top) if top else None


def project_root(cwd=None):
    cwd = os.path.realpath(cwd or os.getcwd())
    top = git_toplevel(cwd)
    if top:
        return top
    home = os.path.realpath(os.path.expanduser("~"))
    d = cwd
    while True:
        if d == home:
            break
        if os.path.isfile(os.path.join(d, "CLAUDE.md")) or os.path.isdir(os.path.join(d, ".claude")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return cwd
