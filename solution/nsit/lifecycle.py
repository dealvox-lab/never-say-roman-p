"""Job 2: know when a rule stops applying.

- sweep (SessionStart, and `check` as a dry run): active rules whose until-condition is met are retired,
  with the reason in history. Rules whose anchors went away (or, for a lesson, appeared) are flagged
  stale with evidence, the closest match and a proposed update. A stale rule whose anchors are all back
  is unflagged. Bounded: a deadline and a cap on the number of rules checked; what isn't reached is
  checked next time, and anything that can't be checked leaves the rule as it is.
- retire_met: the same retirement just before a rule would block (enforce), so a condition met
  mid-session stops it straight away (E68).
- take_notices: what the person hasn't been told yet (retired by a condition, flagged stale). Each is
  marked notified, so it is said once.
- update (writer subcommand): Claude applies a stale rule's proposal, or retires it. No quote is needed,
  because the evidence comes from code; the allow hook lets it through only for a rule that is active
  and stale, and the new text must not name what vanished.
- stop_reason: if this session reported stale rules that are still unsettled, Stop asks once to settle them.
"""
import time

from . import allow, anchors, clean, conditions, redact, rules, session
from .store import Store

DEADLINE = 1.5
MAX_CHECKS = 30

UPDATE_HELP = ("Apply a proposal: {{\"id\": \"<id>\", \"text\": \"<new rule text>\"}} (leave text out to take the "
               "proposed text as is), or end the rule: {{\"id\": \"<id>\", \"retire\": true}}. Run exactly (one call "
               "per rule). " + allow.RUN_ALONE + "\n{cmd}")
STOP_HEAD = ("never-say-it-twice: before finishing, settle these out-of-date rules reported at the start of this "
             "session (they don't apply until then):")


def _proposal_text(rule):
    st = rule.get("stale") or {}
    p = st.get("proposal") or {}
    return p.get("text") if isinstance(p.get("text"), str) else None


def sweep(store, root, write=True, deadline=DEADLINE):
    """{"retired": [(id, text, reason)], "stale": [(id, text, finding)], "fresh": [id]}; writes unless write=False."""
    out = {"retired": [], "stale": [], "fresh": []}
    if not store.exists():
        return out
    end = time.monotonic() + deadline
    checked = 0
    for r in store.read().get("rules", []):
        if not isinstance(r, dict) or r.get("status") != "active" or not r.get("id"):
            continue
        if checked >= MAX_CHECKS or time.monotonic() > end:
            break
        if not r.get("until") and not r.get("anchors"):
            continue
        checked += 1
        if r.get("until") and conditions.until_met(r, root) is True:
            out["retired"].append((r["id"], r.get("text", ""), "until met: " + r["until"].get("text", "")))
            continue
        if not r.get("anchors"):
            continue
        findings = anchors.check(r, root)
        if findings and not r.get("stale"):
            out["stale"].append((r["id"], r.get("text", ""), findings[0]))
        elif not findings and r.get("stale"):
            out["fresh"].append(r["id"])
    if write and (out["retired"] or out["stale"] or out["fresh"]):
        _apply(store, root, out)
    return out


def _apply(store, root, out):
    retired = {rid: reason for rid, _, reason in out["retired"]}
    stale = {rid: f for rid, _, f in out["stale"]}
    fresh = set(out["fresh"])

    def change(d):
        for r in d.get("rules", []):
            if not isinstance(r, dict) or r.get("status") != "active":
                continue
            rid = r.get("id")
            if rid in retired:
                _retire(root, r, retired[rid], by="condition")
            elif rid in stale:
                f = stale[rid]
                r["stale"] = {"evidence": f["evidence"], "anchor": f["anchor"], "closest": f["closest"],
                              "proposal": f["proposal"], "at": rules.today(), "notified": False}
            elif rid in fresh:
                r.pop("stale", None)
        return d

    store.update(change)
    for rid, reason in retired.items():
        store.append_history({"event": "retired", "id": rid, "reason": reason, "by": "condition"})
    for rid, f in stale.items():
        store.append_history({"event": "flagged_stale", "id": rid, "evidence": f["evidence"],
                              "closest": f["closest"], "proposal": f["proposal"]})
    for rid in fresh:
        store.append_history({"event": "unflagged_stale", "id": rid, "evidence": "its anchors exist again"})


def _retire(root, r, reason, by):
    r["status"] = "retired"
    r["retired"] = {"date": rules.today(), "reason": reason, "by": by, "notified": False}
    if r.get("placed"):
        clean.rewrite_placed(root, r, None)


def retire_met(root, ids):
    """Retire rules whose condition was found met just before they would block (E68)."""
    store = Store(root)
    done = []

    def change(d):
        for r in d.get("rules", []):
            if isinstance(r, dict) and r.get("id") in ids and r.get("status") == "active" and r.get("until"):
                _retire(root, r, "until met: " + r["until"].get("text", ""), by="condition")
                done.append(r["id"])
        return d

    store.update(change)
    for rid in done:
        store.append_history({"event": "retired", "id": rid, "reason": "until met (checked before a block)",
                              "by": "condition"})
    return done


def take_notices(store):
    """[(kind, id, message)] the person hasn't been told yet; marks them told."""
    if not store.exists():
        return []
    notices = []
    pending = [r for r in store.read().get("rules", []) if isinstance(r, dict) and (
        (r.get("status") == "retired" and (r.get("retired") or {}).get("notified") is False)
        or (r.get("status") == "active" and isinstance(r.get("stale"), dict) and not r["stale"].get("notified")))]
    if not pending:
        return []
    ids = {r["id"] for r in pending}

    def change(d):
        for r in d.get("rules", []):
            if not isinstance(r, dict) or r.get("id") not in ids:
                continue
            if r.get("status") == "retired" and isinstance(r.get("retired"), dict):
                r["retired"]["notified"] = True
                notices.append(("retired", r["id"], "Rule retired, its condition is met: \"{}\" ({}).".format(
                    r.get("text", ""), r["retired"].get("reason", ""))))
            elif isinstance(r.get("stale"), dict):
                r["stale"]["notified"] = True
                st = r["stale"]
                msg = "Rule may be out of date ({}): \"{}\". Evidence: {}.".format(r["id"], r.get("text", ""),
                                                                                    st.get("evidence", ""))
                prop = st.get("proposal") or {}
                if prop.get("retire"):
                    msg += " Proposed: retire it."
                elif prop.get("text"):
                    msg += " Proposed update: \"{}\".".format(prop["text"])
                else:
                    msg += " No clear replacement: update its text or retire it."
                notices.append(("stale", r["id"], msg))
        return d

    store.update(change)
    for kind, rid, _ in notices:
        store.append_history({"event": "notified", "id": rid, "what": kind})
    return notices


def update_help():
    return UPDATE_HELP.format(cmd=allow.command_template("update") or "(writer unavailable)")


def update_ok(root, body):
    """The allow-hook guard: an id of a rule that is active and flagged stale."""
    rid = body.get("id") if isinstance(body, dict) else None
    if not isinstance(rid, str):
        return False
    store = Store(root)
    if not store.exists():
        return False
    return any(isinstance(r, dict) and r.get("id") == rid and r.get("status") == "active"
               and isinstance(r.get("stale"), dict) for r in store.read().get("rules", []))


def update(store, root, data):
    """`update` writer: (ok, message)."""
    if not isinstance(data, dict):
        return False, "rejected: expected a JSON object"
    rid = rules._str(data.get("id"))
    rule = next((r for r in store.read().get("rules", []) if isinstance(r, dict) and r.get("id") == rid
                 and r.get("status") == "active"), None)
    if rule is None or not isinstance(rule.get("stale"), dict):
        return False, "rejected: {} is not an active rule flagged out of date; nothing to update".format(rid or "(no id)")
    evidence = rule["stale"].get("evidence", "")
    if data.get("retire") is True:
        def retire_it(d):
            for r in d.get("rules", []):
                if isinstance(r, dict) and r.get("id") == rid:
                    _retire(root, r, "out of date: " + evidence, by="update")
                    r["retired"]["notified"] = True
            return d
        store.update(retire_it)
        store.append_history({"event": "retired", "id": rid, "reason": "out of date: " + evidence, "by": "update"})
        return True, "retired " + rid
    text = rules._str(data.get("text")) or _proposal_text(rule) or ""
    if not text or "\n" in text or len(text) > rules.MAX_TEXT:
        return False, "rejected: give the new rule text (one short line), or \"retire\": true"
    gone = [a["name"] for a in anchors.vanished(rule, root) if anchors.names(a, text)]  # whole names only (E166)
    if gone:
        return False, "rejected: the new text still names `{}`, which no longer exists".format(gone[0])
    problem = redact.check_record({"text": text})
    if problem:
        return False, problem
    new_why = rules._str(data.get("why"))
    why = new_why or rule.get("why")
    inferred = (data.get("why_inferred") is True) if new_why else bool(rule.get("why_inferred"))
    enforce = rule.get("enforce")
    stale_anchor = rule["stale"].get("anchor") or {}
    closest = rule["stale"].get("closest")
    if isinstance(enforce, dict) and closest and isinstance(enforce.get("instead"), str):
        enforce = dict(enforce, instead=anchors.swap(enforce["instead"], stale_anchor, closest))
    failure = [a for a in rule.get("anchors") or [] if isinstance(a, dict) and a.get("failure")]
    fresh = failure + [a for a in anchors.extract(text, enforce, rule.get("scope"), root)
                       if (a["kind"], a["name"]) not in [(f.get("kind"), f.get("name")) for f in failure]]
    old_text = rule.get("text", "")

    def change(d):
        for r in d.get("rules", []):
            if isinstance(r, dict) and r.get("id") == rid:
                r["text"], r["why"] = text, why
                if inferred:
                    r["why_inferred"] = True
                else:
                    r.pop("why_inferred", None)
                if isinstance(enforce, dict):
                    r["enforce"] = enforce
                if fresh:
                    r["anchors"] = fresh
                else:
                    r.pop("anchors", None)
                r.pop("stale", None)
                r["updated"] = {"date": rules.today(), "from": old_text, "evidence": evidence}
                if r.get("placed"):
                    new_id = clean.rewrite_placed(root, dict(r, text=old_text), r)
                    if new_id:
                        r["placed"]["line_id"] = new_id
        return d

    store.update(change)
    store.append_history({"event": "updated", "id": rid, "from": old_text, "text": text, "evidence": evidence})
    return True, "updated {}: {}".format(rid, text)


def stop_reason(data, root):
    """The Stop text for stale rules this session reported and nobody settled, once per session."""
    sid = data.get("session_id")
    if not sid:
        return None
    state = session.load(sid)
    reported = state.get("stale_reported") or []
    asked = state.get("stale_asked") or []
    todo_ids = [i for i in reported if i not in asked]
    if not todo_ids:
        return None
    store = Store(root)
    todo = [r for r in store.read().get("rules", []) if isinstance(r, dict) and r.get("id") in todo_ids
            and r.get("status") == "active" and isinstance(r.get("stale"), dict)]
    state["stale_asked"] = asked + todo_ids
    session.save(sid, state)
    if not todo:
        return None
    lines = [STOP_HEAD]
    for r in todo:
        prop = r["stale"].get("proposal") or {}
        hint = "proposed: retire it" if prop.get("retire") else (
            "proposed text: \"{}\"".format(prop["text"]) if prop.get("text") else "no clear replacement")
        lines.append("- {}: \"{}\". {}; {}.".format(r["id"], r.get("text", ""), r["stale"].get("evidence", ""), hint))
    lines.append(update_help())
    return "\n".join(lines)
