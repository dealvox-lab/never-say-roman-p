"""nsit command line.

    nsit.py hook <Event>     hook entry point (stdin: the hook's JSON); always exits 0
    nsit.py status [--json]  what's kept, and whether the plugin is healthy

    nsit.py add | retire | find   JSON on stdin (the remember skill runs these)
    nsit.py lesson                 JSON on stdin: {"action": "list" | "resolve" | "dismiss", "id": ...}
"""
import argparse
import json
import os
import platform
import sys

from . import __version__, allow, hooks, lessons, paths, render, rules
from .root import project_root
from .store import LockTimeout, Store


def status_info(cwd=None):
    reasons = []
    info = {
        "version": __version__,
        "python": platform.python_version(),
        "plugin_root": paths.plugin_root(),
        "disabled": os.environ.get("NSIT_DISABLE") == "1",
    }
    info["wrapper"] = os.path.isfile(paths.wrapper_script())
    if not info["wrapper"]:
        reasons.append("hooks/run.sh is missing")
    if allow.command_template("add") is None:
        reasons.append("the plugin path holds characters the writer command can't quote ($ ` \\ \")")
    root = project_root(cwd)
    info["project_root"] = root
    store = Store(root)
    if not store.exists():
        info["store"] = "nothing kept yet"
    else:
        info["store"] = store.dir
        if store.is_corrupt():
            reasons.append("rules.json doesn't parse (it is moved aside on the next write)")
        counts = {}
        for rule in store.read().get("rules", []):
            st = rule.get("status", "active") if isinstance(rule, dict) else "invalid"
            counts[st] = counts.get(st, 0) + 1
        info["rules"] = counts
        if not os.access(store.dir, os.W_OK):
            reasons.append("the store folder is not writable")
        else:
            try:
                with store.lock(timeout=1.0):
                    pass
                info["lock"] = "ok"
            except LockTimeout:
                reasons.append("the store lock is held by another process for more than 1 s")
    info["healthy"] = not reasons
    info["problems"] = reasons
    return info


def print_status(info, out=sys.stdout):
    out.write("never-say-it-twice {}\n".format(info["version"]))
    out.write("  project root: {}\n".format(info["project_root"]))
    out.write("  plugin root:  {}\n".format(info["plugin_root"]))
    out.write("  python:       {}\n".format(info["python"]))
    out.write("  kill switch:  {}\n".format("on (NSIT_DISABLE=1): hooks do nothing" if info["disabled"] else "off"))
    if "rules" in info:
        parts = ", ".join("{} {}".format(n, s) for s, n in sorted(info["rules"].items())) or "no rules"
        out.write("  store:        {} ({})\n".format(info["store"], parts))
    else:
        out.write("  store:        {}\n".format(info["store"]))
    for p in info["problems"]:
        out.write("  problem:      {}\n".format(p))
    out.write("nsit: healthy\n" if info["healthy"] else "nsit: unhealthy: {}\n".format("; ".join(info["problems"])))


def _read_json_stdin():
    raw = sys.stdin.read()
    try:
        return json.loads(raw) if raw.strip() else None
    except ValueError:
        return None


def run_writer(cmd):
    """add / retire / find: JSON on stdin, one answer on stdout. Exit 0 ok, 1 rejected."""
    data = _read_json_stdin()
    if not isinstance(data, dict):
        sys.stdout.write("rejected: expected one JSON object between the EOF markers\n")
        return 1
    root = project_root()
    store = Store(root)
    if cmd == "find":
        ok, msg = rules.find(store, root, data)
        sys.stdout.write(msg + "\n")
        return 0 if ok else 1
    if cmd == "lesson":
        ok, msg = lessons.handle(store, root, data)
    elif cmd == "add":
        ok, msg = rules.add(store, data, root)
    else:
        ok, msg = rules.retire(store, data)
    sys.stdout.write(msg + "\n")
    if ok:
        report = render.render(store, root, allow_create=True)
        for item in report["flagged"]:
            sys.stdout.write("note: {}\n".format(item))
        if report["written"]:
            sys.stdout.write("updated: {}\n".format(", ".join(report["written"])))
    return 0 if ok else 1


def main(argv):
    # Hook mode never goes through argparse: a usage error there would exit 2,
    # which Claude Code reads as "block".
    if argv[:1] == ["hook"]:
        return hooks.run(argv[1] if len(argv) > 1 else "")
    if argv[:1] in (["add"], ["retire"], ["find"], ["lesson"]) and len(argv) == 1:
        return run_writer(argv[0])
    parser = argparse.ArgumentParser(prog="nsit.py", description="never-say-it-twice project memory")
    sub = parser.add_subparsers(dest="cmd")
    st = sub.add_parser("status", help="what's kept, and whether the plugin is healthy")
    st.add_argument("--json", action="store_true")
    for name, text in (("add", "keep a rule (JSON on stdin)"), ("retire", "end a rule (JSON on stdin)"),
                       ("find", "look for kept rules and instruction lines (JSON on stdin)"),
                       ("lesson", "list, resolve or dismiss pending failure lessons (JSON on stdin)")):
        sub.add_parser(name, help=text)
    args = parser.parse_args(argv)
    if args.cmd == "status":
        info = status_info()
        if args.json:
            sys.stdout.write(json.dumps(info, indent=2) + "\n")
        else:
            print_status(info)
        return 0 if info["healthy"] else 1
    parser.print_help()
    return 2
