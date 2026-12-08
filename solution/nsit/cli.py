"""nsit command line.

    nsit.py hook <Event>     hook entry point (stdin: the hook's JSON); always exits 0
    nsit.py status [--json]  what's kept, and whether the plugin is healthy

    nsit.py check            dry run: which rules' conditions are met, which are out of date (writes nothing)

    nsit.py add | retire | find | replace-line   JSON on stdin (the remember skill runs these)
    nsit.py update                 JSON on stdin: {"id", "text"} or {"id", "retire": true} for a stale rule
    nsit.py lesson                 JSON on stdin: {"action": "list" | "resolve" | "dismiss", "id": ...}
"""
import argparse
import json
import os
import platform
import sys

from . import __version__, allow, clean, health, hooks, lessons, lifecycle, paths, render, rules, stale_lines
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
    info["git"] = "ok" if health.git_ok(root) else health.GIT_LINE.split(": ", 1)[1]
    errors = health.error_summary(root)
    if errors:
        info["internal_errors"] = errors
    if not health.writable(root):
        reasons.append(health.UNWRITABLE_PROBLEM)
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
        try:
            with open(os.path.join(store.dir, "render.json"), "r", encoding="utf-8") as f:
                over = json.load(f).get("overflow")
        except (OSError, ValueError, AttributeError):
            over = None
        if over:
            info["overflow"] = over
            info["notes"] = ["{} project-wide rules are in .claude/rules/{} (over the CLAUDE.md cap); review the "
                             "least used".format(over, render.OVERFLOW_FILE)]
        if not os.access(store.dir, os.W_OK):
            if health.UNWRITABLE_PROBLEM not in reasons:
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
    out.write("  git:          {}\n".format(info.get("git", "ok")))
    if info.get("internal_errors"):
        out.write("  errors:       {}\n".format(info["internal_errors"]))
    out.write("  kill switch:  {}\n".format("on (NSIT_DISABLE=1): hooks do nothing" if info["disabled"] else "off"))
    if "rules" in info:
        parts = ", ".join("{} {}".format(n, s) for s, n in sorted(info["rules"].items())) or "no rules"
        out.write("  store:        {} ({})\n".format(info["store"], parts))
    else:
        out.write("  store:        {}\n".format(info["store"]))
    for n in info.get("notes", []):
        out.write("  note:         {}\n".format(n))
    for p in info["problems"]:
        out.write("  problem:      {}\n".format(p))
    out.write("nsit: healthy\n" if info["healthy"] else "nsit: unhealthy: {}\n".format("; ".join(info["problems"])))


def print_check(out=sys.stdout):
    root = project_root()
    store = Store(root)
    res = lifecycle.sweep(store, root, write=False, deadline=10)
    for rid, text, reason in res["retired"]:
        out.write("would retire {}: {} ({})\n".format(rid, text, reason))
    for rid, text, f in res["stale"]:
        prop = f.get("proposal") or {}
        out.write("would flag {} out of date: {} ({}){}\n".format(
            rid, text, f["evidence"], "; proposed: " + prop["text"] if prop.get("text") else ""))
    for r in store.read().get("rules", []):
        if isinstance(r, dict) and r.get("status") == "active" and isinstance(r.get("stale"), dict):
            out.write("out of date: {}: {} ({})\n".format(r["id"], r.get("text", ""), r["stale"].get("evidence", "")))
    lines = stale_lines.check(root, deadline=10)
    for f in lines:
        out.write("would flag line {}:{} out of date: {} ({}); proposed: {}\n".format(
            f["file"], f["line"], f["old"], f["evidence"], f["proposal"]))
    if not (res["retired"] or res["stale"] or lines):
        out.write("nothing to retire or flag\n")
    return 0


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
    try:
        return _run_writer(cmd, data, root)
    except OSError as e:
        if not health.is_unwritable_error(e, root):
            raise
        health.mark_told(root, "unwritable")
        sys.stdout.write("rejected: " + health.UNWRITABLE_MESSAGE + " Tell the person.\n")
        return 1


def _run_writer(cmd, data, root):
    store = Store(root)
    if cmd == "find":
        ok, msg = rules.find(store, root, data)
        sys.stdout.write(msg + "\n")
        return 0 if ok else 1
    if cmd == "lesson":
        ok, msg = lessons.handle(store, root, data)
    elif cmd == "add":
        ok, msg = rules.add(store, data, root)
    elif cmd == "replace-line":
        ok, msg = clean.replace_line(store, root, data)
    elif cmd == "update":
        ok, msg = lifecycle.update(store, root, data)
    else:
        ok, msg = rules.retire(store, data)
    sys.stdout.write(msg + "\n")
    if ok:
        report = render.render(store, root, allow_create=True)
        for item in report["flagged"] + report["notes"]:
            sys.stdout.write("note: {}\n".format(item))
        if report["written"]:
            sys.stdout.write("updated: {}\n".format(", ".join(report["written"])))
    return 0 if ok else 1


def main(argv):
    # Hook mode never goes through argparse: a usage error there would exit 2,
    # which Claude Code reads as "block".
    if argv[:1] == ["hook"]:
        return hooks.run(argv[1] if len(argv) > 1 else "")
    if argv[:1] in (["add"], ["retire"], ["find"], ["lesson"], ["replace-line"], ["update"]) and len(argv) == 1:
        return run_writer(argv[0])
    parser = argparse.ArgumentParser(prog="nsit.py", description="never-say-it-twice project memory")
    sub = parser.add_subparsers(dest="cmd")
    st = sub.add_parser("status", help="what's kept, and whether the plugin is healthy")
    st.add_argument("--json", action="store_true")
    for name, text in (("add", "keep a rule (JSON on stdin)"), ("retire", "end a rule (JSON on stdin)"),
                       ("find", "look for kept rules and instruction lines (JSON on stdin)"),
                       ("lesson", "list, resolve or dismiss pending failure lessons (JSON on stdin)"),
                       ("replace-line", "replace one exact line of an instruction file with a rule (JSON on stdin)"),
                       ("update", "apply an out-of-date rule's update, or retire it (JSON on stdin)")):
        sub.add_parser(name, help=text)
    sub.add_parser("check", help="dry run of conditions and anchors; writes nothing")
    args = parser.parse_args(argv)
    if args.cmd == "check":
        return print_check()
    if args.cmd == "status":
        info = status_info()
        if args.json:
            sys.stdout.write(json.dumps(info, indent=2) + "\n")
        else:
            print_status(info)
        return 0 if info["healthy"] else 1
    parser.print_help()
    return 2
