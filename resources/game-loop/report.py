"""Disposable projections of the authenticated event stream. Never parsed as authority."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import draft
from contracts import Doc, Read, _clean, _require, _sha, canonical, safe
from journal import _BODY, _atomic


def _pacific(t: datetime) -> datetime:
    # Modern US Pacific rules (2007 onwards), including the repeated November hour.
    def sunday(month: int, start: int, hour: int) -> datetime:
        first = datetime(t.year, month, start, hour, tzinfo=UTC)
        return first + timedelta(days=(6-first.weekday()) % 7)
    summer = sunday(3, 8, 10) <= t < sunday(11, 1, 9)
    return t.astimezone(timezone(timedelta(hours=-7 if summer else -8)))


def _link(h: str) -> str:
    return f"[{h[:12]}](objects/{h[:2]}/{h})"


def _status(state: Doc, events: tuple[Doc, ...], read: Read) -> str:
    run = read("Run", events[0]["body"])
    last = datetime.fromisoformat(events[-1]["at"])
    stop = read("Stop", state["stop"]) if state["stop"] else None
    wait = read("Wait", state["wait"]) if state["wait"] else None
    decision = next((read("Decision", e["body"]) for e in reversed(events) if e["type"] == "Decided"), None)
    cursor = state["cursor"]
    checks = [read("Check", e["body"]) for e in events if e["type"] == "Measured"]
    checks = [c for c in checks if c["build"] == state["candidate"]]
    target = read("Target", state["target"]) if state["target"] else {}
    verified = read("Verification", state["latest"]) if state["latest"] else None
    lines = [f"# {run['game']} · {cursor['phase']}", "", run["pitch"], "",
             f"Recorded {last.isoformat()} UTC / {_pacific(last).isoformat()} Pacific",
             f"Run {state['run']} · event {state['sequence']}",
             f"Segment {cursor['segment'] or 'none'} · {cursor['step'] or cursor['milestone']}",
             "Decision " + (decision["action"] + " — " + decision["reason"] if decision else "pending"),
             f"Checks passed {sum(c['result']=='pass' for c in checks)}/{len(checks)} recorded",
             f"Segments closed {sum(p['status']=='closed' for p in state['segments'])}/{len(state['segments'])}",
             "Pending effects " + (", ".join(state["pending"]) or "none"),
             "Open issues " + (", ".join(read("Issue", h)["id"] for h in state["openIssues"]) or "none")]
    for c in checks:
        if c["result"] != "pass":
            lines.append(f"{c['id']} · {c['result']} · {c['reason']}")
    import machine
    view = machine._View(state, events, read)
    said = machine.heard(view, view.last_seq("Verified") or len(events))
    if said:
        lines += ["What the tester and the judge said about this version. It goes into the next one.", said]
    if stop:
        lines.extend(stop["reasons"])
        lines.append("Next " + stop["next"])
    elif wait:
        lines.append("Wake " + wait["wake"] + " · " + wait["reason"])
    else:
        lines.append("Next " + (cursor["step"] or cursor["phase"]))
    used = state["used"]
    lines += ["Used " + ", ".join(f"{k} {n}" for k, n in used.items()),
              f"U {target.get('universe')} / P {target.get('root')} · observed V {target.get('version')}",
              f"Current {state['disposition']} · {target.get('visibility','unknown')} · "
              f"audience {target.get('audience')} · rating {target.get('rating')}"]
    if state["catalog"]:
        for item in read("Catalog", state["catalog"])["items"]:
            lines.append(f"{item['key']} · {item['kind']} {item['hosted']} · {item['defaultRobux']} Robux · "
                         + ("on sale" if item["forSale"] else "off sale"))
    else:
        lines.append("Commerce unverified")
    if verified:
        bound = read("Target", verified["target"])
        if (verified["result"] == "pass" and bound["version"] == verified["version"]
                and bound["root"] == target.get("root") and bound["universe"] == target.get("universe")):
            lines.extend(verified["limitations"])
            lines.append("Last verified " + _link(state["latest"]))
            lines.append(f"[Roblox V{verified['version']} · {bound['visibility']} · "
                         f"{bound['audience'] or 'unassigned'}](https://www.roblox.com/games/{bound['root']})")
    if state["approval"]:
        owner = read("OwnerApproval", state["approval"])
        lines += [f"Owner authorized draft {owner['digest']} for V{owner['version']} only."]
        if stop and stop["outcome"] != "RELEASED_PUBLIC":
            lines += ["Re-review required. Check the remote disposition and pending effects before recovery."]
    elif state["revision"]:
        lines += ["Owner requested changes · " + draft._text(read("OwnerRevision", state["revision"])["notes"])]
    if cursor["phase"] == "AWAITING_APPROVAL":
        frozen = read("ReleaseDraft", state["draft"])
        lines += ["[Open RELEASE_DRAFT.md](RELEASE_DRAFT.md)", draft.document(frozen, read.log.raw).decode()]
    text = "\n\n".join(lines) + "\n"
    _clean(text)
    return text


def render(game: Path, state: Doc, events: tuple[Doc, ...], read: Read) -> None:
    root = safe(game, "loop")
    _require(len(events) == state["sequence"] and _sha(canonical(events[-1])) == state["head"], "render_head")

    def write(name: str, data: bytes) -> None:
        dest = safe(root, name, write=True)
        dest.parent.mkdir(exist_ok=True, parents=True)
        if not dest.exists() or dest.read_bytes() != data:
            _atomic(dest, data)

    if state["draft"] and state["cursor"]["phase"] == "PUBLIC_CHECK" and not state["approval"]:
        frozen = read("ReleaseDraft", state["draft"])
        if frozen["verification"] == state["latest"]:
            for path, h in draft.images(frozen, read):
                write(path, read.log.raw(h))
            write("RELEASE_DRAFT.md", draft.document(frozen, read.log.raw))
    status = _status(state, events, read)
    write("state.json", canonical(state))
    write("STATUS.md", status.encode())
    day = _pacific(datetime.fromisoformat(events[-1]["at"])).date().isoformat()
    changes = ["## Evidence and measurements"]
    for event in events:
        if _pacific(datetime.fromisoformat(event["at"])).date().isoformat() != day:
            continue
        if event["type"] in ("Decided", "Captured", "Measured", "Verified", "IssueChanged", "Closed", "Drafted", "OwnerApproved", "OwnerRevised", "Repaired"):
            h = event["body"]
            doc = read(_BODY[event["type"]], h)
            detail = doc.get("reason", doc.get("actual", ""))
            measurements = ", ".join(f"{m['name']} {m['value']} {m['unit']} (n={m['n']})"
                                     for m in doc.get("metrics", []))
            changes.append(f"- {event['type']} {_link(h)} {detail} {measurements}")
    digest = "\n".join(changes) + "\n\n" + status
    write("digest/" + day + ".md", digest.replace("](objects/", "](../objects/").replace(
        "](releases/", "](../releases/").replace("](RELEASE_DRAFT.md)", "](../RELEASE_DRAFT.md)").encode())
    run = read("Run", events[0]["body"])
    design = ["# Game design", run["pitch"]]
    if state["plan"]:
        plan = read("Plan", state["plan"])
        design.extend([_link(state["plan"]), *plan["pillars"]])
        for k in ("audience", "core", "meta", "feel", "recovery", "free", "monetization",
                  "accessibility", "art", "music", "safety", "saves"):
            design.extend(["## " + k.title(), plan[k]])
        for p in plan["segments"]:
            design.append(f"- {p['id']} · {p['outcome']} · {p['risk']}")
    write("GDD.md", ("\n\n".join(design)+"\n").encode())
    if state["target"]:
        write("target.json", canonical(read("Target", state["target"])))
    for e in events:
        if e["type"] != "Verified":
            continue
        proof = read("Verification", e["body"])
        if proof["result"] != "pass":
            continue
        folder = f"releases/{proof['version']}/"
        if state["cursor"]["phase"] == "AWAITING_APPROVAL":
            # Never repair an edited RC on a repeated resume. The owner must see drift.
            continue
        build = read("Build", proof["build"])
        archive = read("Manifest", build["archive"])
        source = next((f for f in archive["files"] if f["path"].endswith("source.zip")), None)
        for name, f in (("game.rbxl", build["clean"]), ("source.zip", source)):
            if f:
                data = safe(root, f"objects/{f['sha'][:2]}/{f['sha']}").read_bytes()
                _require(_sha(data) == f["sha"], "release_bytes")
                write(folder + name, data)
        write(folder + "verification.json", canonical(proof))
        write(folder + "RECOVERY.md", ("# Recovery\n\nCheck head and save compatibility before recovery. "
              "Rebuild and retest the archived source. A new deployment requires new approval.\n\n"
              + "Clean SHA-256 " + build["clean"]["sha"] + "\n").encode())

