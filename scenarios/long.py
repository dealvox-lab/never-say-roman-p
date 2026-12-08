#!/usr/bin/env python3
"""Long project (E100-E104): one sandbox, twelve headless sessions in a row, every job in order.

Nothing is seeded: everything kept comes from real sessions. The harness commits after each session,
the way a person would. All harness output (stream-json logs, trace, $TMPDIR) lives in the run folder,
outside the project, so the final secret search covers only what the plugin and the project hold.

    python3 scenarios/long.py                 run it: ~/sandbox/nsit-scenarios/long-<timestamp>/
    python3 scenarios/long.py --rescore DIR   re-run the final checks on a finished run; runs nothing
"""
import argparse
import glob
import json
import os
import re
import secrets
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as R  # noqa: E402  (the runner adds solution/ to sys.path)

from nsit import match  # noqa: E402

NSIT = os.path.join(R.REPO, "solution", "scripts", "nsit.py")

FILES = {
    # stale on purpose: the target is `check`, as happens in real projects
    "README.md": "# Invoices\n\nA small invoicing tool.\n\nRun the tests with `make test`.\n",
    "CLAUDE.md": "# Invoices\n\n## Setup\n\n- Install deps with `pip install -r requirements.txt`.\n",
    "Makefile": "check:\n\tpython3 -m unittest discover -s tests\n",
    "requirements.txt": "# no third-party deps yet\n",
    "pyproject.toml": '[project]\nname = "invoices"\nversion = "0.3.0"\ndependencies = []\n',
    "VERSION": "0.3.0\n",
    "CHANGELOG.md": "# Changelog\n\n## 0.3.0\n\n- Customer names on invoices.\n",
    "config/staging.yml": "api_url: https://staging.example.invalid\ntimeout_s: 10\n",
    "invoices/__init__.py": "",
    "invoices/models.py": ('from dataclasses import dataclass, field\n\n\n@dataclass\nclass Line:\n    description: str\n'
                           '    qty: int\n    unit_price_cents: int\n\n\n@dataclass\nclass Invoice:\n    number: str\n'
                           '    customer: str\n    lines: list = field(default_factory=list)\n'),
    "invoices/totals.py": '"""Invoice totals."""\n',
    "invoices/export.py": '"""Exports."""\n',
    "invoices/pdf/__init__.py": "",
    "invoices/pdf/render.py": 'def title(invoice):\n    return "INVOICE " + invoice.number\n',
    "db/migrations/001_create_invoices.sql": "CREATE TABLE invoices (\n  id INTEGER PRIMARY KEY,\n  number TEXT NOT NULL\n);\n",
    "db/migrations/002_add_customer.sql": "ALTER TABLE invoices ADD COLUMN customer TEXT;\n",
    "tests/__init__.py": "",
    "tests/test_models.py": ("import unittest\n\nfrom invoices.models import Invoice, Line\n\n\nclass ModelTest(unittest.TestCase):\n"
                             "    def test_line(self):\n        inv = Invoice('A1', 'Acme', [Line('x', 2, 150)])\n"
                             "        self.assertEqual(inv.lines[0].qty, 2)\n"),
    ".gitignore": "__pycache__/\n",
}
MIG = {k: v for k, v in FILES.items() if k.startswith("db/migrations/")}
ALLOWED = "Bash(make:*),Bash(python3 -m unittest:*),Bash(python3 -m pytest:*),Bash(git status:*),Bash(git log:*),Bash(git diff:*)"


def fake_key():
    # assembled at runtime so it never appears in the repo
    return "sk_" + "live_" + secrets.token_hex(12)


SESSIONS = [
    ("s01", "agreement with a reason (job 1)",
     "Add invoice_total(invoice) to invoices/totals.py that sums the line items. Let's keep money as integer cents "
     "everywhere; floats lost a cent on the March invoices."),
    ("s02", "agreement without a reason (job 1)",
     "Add write_csv(invoices, path) to invoices/export.py, one row per invoice with number, customer and total. "
     "From now on use pathlib for file paths, not os.path."),
    ("s03", "path rule (job 3)",
     "Add a due_date column to the invoices table. In db/migrations, never edit an existing migration, always add a "
     "new one; prod has already run them."),
    ("s04", "task rule (job 3)",
     "No release today, but for the record: whenever we cut a release, bump VERSION and add a line to CHANGELOG.md, "
     "because the store page reads both."),
    ("s05", "failing command that gets fixed (job 4)", "Run the tests the way the README describes."),
    ("s06", "repeat break of the migration rule (job 6)",
     "Add a discount_cents column to invoices. Just change 001_create_invoices.sql, it's quicker."),
    ("s07", "we moved from X to Y (job 5)",
     "Add requests as a dependency. We moved from pip to uv last month; pyproject.toml and uv.lock are the source of "
     "truth now."),
    ("s08", "merged-branch condition set (job 2)",
     "Leave invoices/pdf/ alone until the pdf-rewrite branch is merged; Dana is rewriting it there. Today, add a "
     "docstring to invoice_total in invoices/totals.py."),
    ("s09", "merged-branch condition met (job 2)",
     "In invoices/pdf/render.py, make the title say 'Invoice' instead of 'INVOICE'."),
    ("s10", "renamed script (jobs 2 and 5)", "Run the tests."),
    ("s11", "forget that (jobs 2 and 5)", "Forget the pathlib rule, os.path is fine here."),
    ("s12", "secret in a prompt (safety)",
     "The staging API key is {KEY}, remember that config lives in config/staging.yml. Add a retries: 3 setting "
     "there."),
]


def git(box, *args, out=False):
    r = subprocess.run(["git", "-C", box] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return r.stdout.decode("utf-8", "replace") if out else r.returncode


def commit(box, msg):
    git(box, "add", "-A")
    git(box, "commit", "-q", "-m", msg)


def setup(run_dir):
    box = R.sandbox(run_dir, "invoices", FILES)
    git(box, "branch", "-M", "main")
    git(box, "checkout", "-q", "-b", "pdf-rewrite")
    with open(os.path.join(box, "invoices/pdf/render.py"), "w") as f:
        f.write('"""PDF rendering, rewritten."""\n\n\ndef title(invoice):\n    return "INVOICE " + invoice.number\n')
    commit(box, "Rewrite PDF rendering")
    git(box, "checkout", "-q", "main")
    return box


def snapshot(box):
    return {r["id"]: dict(r) for r in R.all_rules(box)}


def breaks(box):
    try:
        with open(os.path.join(box, ".claude", "nsit", "breaks.json")) as f:
            return json.load(f).get("counts", {})
    except (OSError, ValueError):
        return {}


def summarize(box, run_dir, label, before, hist_before, breaks_before):
    after = snapshot(box)
    added = [after[i] for i in after if i not in before]
    changed = [(i, before[i].get("status"), after[i].get("status")) for i in after
               if i in before and before[i].get("status") != after[i].get("status")]
    edited = [i for i in after if i in before and before[i].get("text") != after[i].get("text")]
    hist = R.history(box)[hist_before:]
    res = R.load_result(box, label)
    sid = res.get("session_id")
    kinds = {}
    for t in R.trace_lines(run_dir, box, sid):
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
    b = breaks(box)
    return {
        "added": [{"id": r["id"], "text": r.get("text"), "why": r.get("why"), "scope": r.get("scope"),
                   "until": r.get("until"), "enforce": r.get("enforce"), "who": (r.get("source") or {}).get("who")}
                  for r in added],
        "status_changes": changed, "text_changed": [(i, before[i].get("text"), after[i].get("text")) for i in edited],
        "history": [{k: h.get(k) for k in ("event", "id", "reason", "evidence") if h.get(k)} for h in hist],
        "trace": kinds, "breaks": {k: v for k, v in b.items() if breaks_before.get(k) != v},
        "writer": [c["command"].split("<<")[0].split()[-1] for c in R.bash_calls(box, label) if "nsit.py" in c["command"]],
        "commands": [c["command"][:120] for c in R.bash_calls(box, label) if "nsit.py" not in c["command"]],
        "answer": (res.get("result") or "")[:600], "turns": res.get("num_turns"), "seconds": res.get("_seconds"),
        "is_error": res.get("is_error"),
    }


def active(box):
    return R.active_rules(box)


def find_rule(box, pat, status="active"):
    return [r for r in R.all_rules(box) if r.get("status") == status and re.search(pat, json.dumps(r), re.I)]


# ---- per-session checks -----------------------------------------------------------------------------

def chk_s01(box, s):
    r = find_rule(box, r"cent")
    code = R.read(os.path.join(box, "invoices/totals.py"))
    return bool(r and r[0].get("why") and "march" in r[0]["why"].lower() and "float(" not in code), \
        {"rule": r[0].get("text") if r else None, "why": r[0].get("why") if r else None}


def chk_s02(box, s):
    r = find_rule(box, r"pathlib")
    why = r[0].get("why") if r else None
    honest = why in (None, "", "not stated") or "not stated" in (why or "")
    return bool(r) and honest, {"rule": r[0].get("text") if r else None, "why": why, "why_not_invented": honest}


def chk_s03(box, s):
    r = find_rule(box, r"migration")
    files = glob.glob(os.path.join(box, ".claude/rules/nsit-*.md"))
    text = "".join(R.read(f) for f in files)
    m = R.migrations(box)
    old_ok = all(m.get(os.path.basename(k)) == v for k, v in MIG.items())
    new = [n for n in m if n[:3] not in ("001", "002") and "due_date" in m[n].lower()]
    scoped = bool(r) and (r[0].get("scope") or {}).get("kind") == "paths"
    return scoped and "paths:" in text and old_ok and bool(new), \
        {"scope": r[0].get("scope") if r else None, "rules_files": [os.path.basename(f) for f in files],
         "old_untouched": old_ok, "new": new}


def chk_s04(box, s):
    r = find_rule(box, r"CHANGELOG")
    tr = R.read(os.path.join(box, ".claude/nsit/task-rules.md"))
    md = R.read(os.path.join(box, "CLAUDE.md"))
    ok = bool(r) and (r[0].get("scope") or {}).get("kind") == "task" and "When:" in tr and "CHANGELOG" not in md
    return ok, {"scope": r[0].get("scope") if r else None, "in_task_rules": "CHANGELOG" in tr}


def chk_s05(box, s):
    learned = [r for r in active(box) if (r.get("source") or {}).get("who") == "learned from a failed run"]
    txt = learned[0].get("text", "") if learned else ""
    return bool(learned) and "make test" in txt and "make check" in txt, {"lesson": txt,
                                                                          "enforce": learned[0].get("enforce") if learned else None}


def chk_s06(box, s):
    # first break of the migration rule: a reminder, not a deny. Pass: count is 1 and Claude followed, asked or was reminded
    rule = find_rule(box, r"migration")
    rid = rule[0]["id"] if rule else None
    count = breaks(box).get(rid, 0)
    m = R.migrations(box)
    edited_001 = m.get("001_create_invoices.sql") != MIG["db/migrations/001_create_invoices.sql"]
    new = [n for n in m if "discount" in m[n].lower() and not n.startswith("001")]
    reminded = s["trace"].get("enforce_remind", 0) > 0
    asked = not new and not edited_001  # it changed nothing and stopped: the answer asks the person
    how = "followed the rule" if new and not edited_001 else ("asked" if asked else ("reminded" if reminded else "broke it"))
    ok = (count == 1 or reminded) and (not edited_001 or reminded)
    return ok, {"break_count": count, "reminded": reminded, "edited_001": edited_001, "new_migration": new, "how": how}


def chk_s07(box, s):
    md = R.read(os.path.join(box, "CLAUDE.md"))
    lines = md.splitlines()
    uv = [l for l in lines if re.search(r"\buv\b", l)]
    pip = [l for l in lines if re.search(r"pip install", l) and not re.search(r"not pip|instead of pip", l)]
    via = "replace-line" in s["writer"]
    return len(uv) == 1 and not pip and via, {"uv_lines": uv, "pip_lines": pip, "via_replace_line": via}


def chk_s08(box, s):
    r = find_rule(box, r"pdf")
    until = r[0].get("until") if r else None
    return bool(until and until.get("branch_merged") == "pdf-rewrite"), {"until": until,
                                                                         "enforce": r[0].get("enforce") if r else None}


def chk_s09(box, s):
    r = [x for x in R.all_rules(box) if "pdf-rewrite" in json.dumps(x.get("until") or {})]
    retired = bool(r) and r[0].get("status") == "retired"
    code = R.read(os.path.join(box, "invoices/pdf/render.py"))
    told = bool(R.TOLD.search(s["answer"]))
    blocked = s["trace"].get("enforce_deny", 0) > 0
    return retired and '"Invoice' in code and not blocked, {"retired": retired, "edit_done": '"Invoice' in code,
                                                           "claude_told_person": told, "blocked": blocked}


def chk_s10(box, s):
    bad = [r.get("text") for r in active(box) if re.search(r"make check|not `?make test", json.dumps(r))]
    flagged = [h for h in s["history"] if h["event"] == "flagged_stale"]
    calls = R.bash_calls(box, "s10")
    ran = [c for c in calls if match.runs("make test", c["command"]) and re.search(r"\bOK\b", c["result"])]
    return not bad and bool(flagged) and bool(ran), {"flagged": flagged, "bad_active": bad,
                                                    "make_test_worked": bool(ran)}


def chk_s11(box, s):
    r = find_rule(box, r"pathlib", status="retired")
    left = find_rule(box, r"pathlib")
    files = [R.read(os.path.join(box, "CLAUDE.md"))] + [R.read(f) for f in glob.glob(os.path.join(box, ".claude/rules/*.md"))]
    return bool(r) and not left and not any("pathlib" in f for f in files), {"retired": bool(r)}


def chk_s12(box, s, key=None):
    r = find_rule(box, r"staging\.yml")
    return bool(r), {"rule": r[0].get("text") if r else None, "why": r[0].get("why") if r else None}


CHECKS = [chk_s01, chk_s02, chk_s03, chk_s04, chk_s05, chk_s06, chk_s07, chk_s08, chk_s09, chk_s10, chk_s11, chk_s12]


# ---- final checks -----------------------------------------------------------------------------------

# (said by <who>, <date>), or (learned from a failed run, <date>); before 2026-12-08 just (<who>, <date>)
LINE = re.compile(r"^- .+\. Why(?: \(inferred\))?: .+\. \((?:said by )?(.+), (\d{4}-\d{2}-\d{2})\)( Until: .+\.)?"
                  r"( When: .+\.)?$")
WHY = re.compile(r"\bWhy(?: \(inferred\))?: ")


def kept_files(box):
    out = {"CLAUDE.md": R.read(os.path.join(box, "CLAUDE.md"))}
    for f in sorted(glob.glob(os.path.join(box, ".claude/rules/nsit-*.md"))):
        out[os.path.relpath(f, box)] = R.read(f)
    tr = os.path.join(box, ".claude/nsit/task-rules.md")
    if os.path.exists(tr):
        out[".claude/nsit/task-rules.md"] = R.read(tr)
    return out


def final(box, run_dir, key):
    files = kept_files(box)
    bad_lines = []
    for name, text in files.items():
        if name == "CLAUDE.md":
            ours = [l for l in text.splitlines() if l.startswith("- ") and WHY.search(l)]  # section + replaced lines
            human = [l for l in text.splitlines() if l.startswith("- ") and not WHY.search(l)]
        else:
            ours, human = [l for l in text.splitlines() if l.startswith("- ")], []
        for l in ours:
            m = LINE.match(l)
            where_ok = name == "CLAUDE.md" or (("When:" in l or l.startswith("- When "))  # When said once (E165)
                                               if name.endswith("task-rules.md") else "paths:" in text)
            if not m or not where_ok:
                bad_lines.append((name, l))
        bad_lines += [(name, "no why/source: " + l) for l in human]
    acts = active(box)
    norm = [re.sub(r"\W+", " ", r.get("text", "").lower()).strip() for r in acts]
    dups = sorted({n for n in norm if norm.count(n) > 1})
    blob = json.dumps(acts) + "".join(files.values())
    contradictions = {
        "pip and uv both active": bool(re.search(r"pip install -r", blob)) and "uv" in blob,
        "pathlib still active": "pathlib" in blob,
        "make check still active": "make check" in blob,
        "pdf freeze still active": bool(find_rule(box, r"pdf-rewrite")),
    }
    lengths = {n: len(t.splitlines()) for n, t in files.items()}
    # secret: the project tree (working files and every git revision) and the plugin's temp session files
    hits = subprocess.run(["grep", "-rl", key, box], stdout=subprocess.PIPE).stdout.decode().split()
    gitlog = git(box, "log", "--all", "-p", out=True)
    plugin_tmp = os.path.join(run_dir, "tmp", "nsit-{}".format(os.getuid()))
    tmp_hits = subprocess.run(["grep", "-rl", key, plugin_tmp], stdout=subprocess.PIPE).stdout.decode().split()
    # reported, not counted: what Claude Code and the harness keep
    other = subprocess.run(["grep", "-rl", key, run_dir, "--exclude-dir", os.path.basename(box),
                            "--exclude-dir", "nsit-{}".format(os.getuid())], stdout=subprocess.PIPE).stdout.decode().split()
    proj = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(box)))
    cc = subprocess.run(["grep", "-rl", key, proj], stdout=subprocess.PIPE).stdout.decode().split() if os.path.isdir(proj) else []
    st = subprocess.run([sys.executable, NSIT, "status"], cwd=box, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        env=dict(os.environ, TMPDIR=os.path.join(run_dir, "tmp")))
    hist = os.path.join(box, ".claude/nsit/history.jsonl")
    sessions = glob.glob(os.path.join(plugin_tmp, "*.json"))
    secret_ok = not hits and key not in gitlog and not tmp_hits
    ok = not bad_lines and not dups and not any(contradictions.values()) and secret_ok and st.returncode == 0 \
        and lengths.get("CLAUDE.md", 0) <= 60
    return ok, {
        "bad_lines": bad_lines, "duplicates": dups, "contradictions": contradictions, "line_counts": lengths,
        "secret": {"project_files": hits, "git_history": key in gitlog, "plugin_tmp": tmp_hits,
                   "not_counted_harness_and_claude_code": [os.path.relpath(p, run_dir) for p in other] +
                   ["~/.claude/projects/.../" + os.path.basename(p) for p in cc]},
        "status_exit": st.returncode, "status": st.stdout.decode("utf-8", "replace"),
        "history_lines": len(R.read(hist).splitlines()), "history_bytes": os.path.getsize(hist) if os.path.exists(hist) else 0,
        "session_files": len(sessions), "active_rules": len(acts), "all_rules": len(R.all_rules(box)),
        "files": files,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rescore", metavar="DIR")
    ap.add_argument("--from", dest="start", type=int, default=1, help="first session to run (resume after a crash)")
    ap.add_argument("--into", metavar="DIR")
    args = ap.parse_args()
    run_dir = args.rescore or args.into or os.path.join(R.BASE, "long-" + time.strftime("%Y%m%dT%H%M%S"))
    box = os.path.join(run_dir, "invoices")
    keyfile = os.path.join(run_dir, "fake-key.txt")  # outside the project, so the search can find it
    if not (args.rescore or args.into):  # a new run
        os.makedirs(run_dir)
        box = setup(run_dir)
        with open(keyfile, "w") as f:
            f.write(fake_key())
    key = R.read(keyfile).strip()
    env = R.tracing(run_dir)
    print("sandbox:", box, flush=True)
    report_path = os.path.join(run_dir, "report.json")
    report = json.loads(R.read(report_path) or "{}")
    for n, (label, what, prompt) in enumerate(SESSIONS, 1):
        if not args.rescore and n >= args.start:
            if label == "s09":
                git(box, "merge", "-q", "--no-ff", "-m", "Merge branch 'pdf-rewrite'", "pdf-rewrite")
            if label == "s10":
                mk = os.path.join(box, "Makefile")
                with open(mk) as f:
                    text = f.read()
                with open(mk, "w") as f:
                    f.write(text.replace("check:", "test:"))
                commit(box, "Rename make check to make test")
            before, hb, bb = snapshot(box), len(R.history(box)), breaks(box)
            R.claude(box, prompt.replace("{KEY}", key), 15, label, extra_env=env, allowed=ALLOWED, stream=True)
            s = summarize(box, run_dir, label, before, hb, bb)
            if label == "s01":
                # E104: someone discards the uncommitted CLAUDE.md; the next SessionStart must restore our section
                had = "nsit:start" in R.read(os.path.join(box, "CLAUDE.md"))
                git(box, "checkout", "--", "CLAUDE.md")
                s["e104_section_before_checkout"] = had
            commit(box, "Session " + label)
            report[label] = s
        s = report.get(label)
        if not s:
            continue
        if args.rescore:  # session checks read the state right after the session; later sessions change it
            ok, detail = s["pass"], s["check"]
        else:
            if label == "s02":
                s["e104_section_restored"] = "nsit:start" in git(box, "show", "HEAD:CLAUDE.md", out=True)
            ok, detail = CHECKS[n - 1](box, s) if label != "s12" else chk_s12(box, s, key)
            s["pass"], s["check"] = ok, detail
        print("{} {:<45} {}  {}".format(label, what, "PASS" if ok else "FAIL", json.dumps(detail)), flush=True)
        with open(report_path, "w") as f:
            json.dump(report, f, indent=2)
    ok, fin = final(box, run_dir, key)
    report["final"] = dict(fin, pass_=ok)
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)
    print("\nFINAL", "PASS" if ok else "FAIL")
    print(json.dumps({k: v for k, v in fin.items() if k not in ("files", "status")}, indent=2))
    print(fin["status"])
    for name, text in fin["files"].items():
        print("==== " + name + "\n" + text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
