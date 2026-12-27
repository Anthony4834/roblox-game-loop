"""Frozen release proposal. Only the owner command can reopen a reviewed private stop."""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta

from contracts import Fault, _clean, _require, _sha, canonical, safe


def active_run(run, state):
    # Owner time and stopped time are excluded from elapsed time.
    from journal import _time
    start = datetime.fromisoformat(run["start"]) + timedelta(microseconds=state.get("pausedUs") or 0)
    # A run lasts until it is finished or cancelled. The recorded deadline no longer ends it.
    return {**run, "start": _time(start), "deadline": _time(start + timedelta(days=3650))}


def harness(events, read):
    """The loop files this run is on now. A repair moves it to newer commissioned ones."""
    return next((read("Repair", e["body"])["harness"] for e in reversed(events) if e["type"] == "Repaired"),
                None) or read("Run", events[0]["body"])["harness"]


def questions(answers):
    return canonical([a["question"] for a in answers])


def binding(v, subject):
    proof = v.r("Verification", v.s["latest"])
    return dict(run=v.s["run"], build=v.build, target=v.s["target"], version=proof["version"],
                verification=v.s["latest"], dossier=subject, previous=v.s["draft"])


def approval(d, draft_hash, owner):
    return dict({k: val for k, val in d.items() if k != "previous"},
                draft=draft_hash, owner=owner, permission="owner_authorized")


def _text(value):
    value = " ".join(value.split())
    _require(value, "draft_empty")
    return re.sub(r"([\\*_\x60\[\]#|~!])", r"\\\1", html.escape(value, quote=False))


def _link(h, name=None):
    return f"[{name or h[:12]}](objects/{h[:2]}/{h})"


def _basis(anchors):
    return ", ".join(_link(a["file"]) + " " + _text(a["locator"]) +
                     (f" at {a['atMs']} ms" if a["atMs"] is not None else "") for a in anchors)


def _files(v, b):
    return {f["path"]: f["sha"] for f in v.r("Manifest", b["source"])["files"]}


def body(v, bind):
    """Recomputed by the reducer before accepting Drafted. Never parse owner Markdown."""
    from machine import _commerce, unproven
    r, s = v.r, v.s
    subject = bind["dossier"]
    _require(bind == binding(v, subject), "draft_scope")
    t, b = r("Target", s["target"]), r("Build", v.build)
    proof = r("Verification", s["latest"])
    d = r("Dossier", subject)
    plan = r("Plan", s["plan"])
    _require(v.phase == "PUBLIC_CHECK" and v.rc and not s["approval"] and not s["pending"]
             and s["disposition"] == proof["remote"] == "verified_private" and proof["result"] == "pass"
             and proof["target"] == d["target"] == s["target"] and proof["version"] == t["version"]
             and t["visibility"] == "private" and proof["build"] == d["build"] == v.build
             and proof["catalog"] == b["catalog"] == s["catalog"] and d["devices"] == plan["devices"]
             and d["eligibility"] == v.last("Probed", v.start)[0], "draft_scope")
    review_hash, review = next(v.result("Review", v.start), (None, None))
    original = dict(d, answers=[dict(a, reviewer=None) for a in d["answers"]])
    _require(review and review["build"] == v.build and review["kind"] == "release"
             and review["subject"] == _sha(canonical(original))
             and (review["subject"], original) in v.result("Dossier", v.start)
             and all(a["reviewer"] == review_hash and a["response"] and a["response"].strip()
                     for a in d["answers"]) and d["form"] == _sha(questions(d["answers"]))
             and len({a["question"].strip().casefold() for a in d["answers"]}) == len(d["answers"]),
             "draft_answers")
    from provision import words
    listing = r("Listing", d["listing"])
    files = _files(v, b)
    thumbs = [files[p] for p in sorted(files) if p.startswith("listing/thumb-")]
    _require(listing["icon"] and thumbs and len(thumbs) == len(listing["alt"]) and
             listing == words(plan["listing"], files, v.r.log.raw),
             "draft_listing")
    cat = r("Catalog", d["commerce"]) if d["commerce"] else None
    _require(cat and cat["universe"] == t["universe"] and all(x["hosted"] and not x["forSale"]
             for x in cat["items"]) and (_commerce(v, d["commerce"]) if cat["items"]
             else d["commerce"] == s["catalog"]), "draft_catalog")
    plays = list(reversed(list(v.result("Play", v.epoch))))
    reviews = list(v.result("Review", v.epoch))
    mixes = [(h, row) for h, row in reviews if row["kind"] == "mix"]
    _require(mixes and {"newcomer", "grinder", "mobile"} <= {p["persona"] for _, p in plays}
             and all(x["build"] == v.build for _, x in plays + mixes), "draft_panel")
    version, slug = t["version"], v.run["game"]
    folder = f"releases/{version}/"
    lines = [f"# Release draft for {slug}", "",
             f"[Play the verified private version {version}](https://www.roblox.com/games/{t['root']})",
             "", f"Owner {t['owner']} / universe {t['universe']} / root {t['root']} / run {s['run']}",
             "", f"RC build SHA-256 {v.build}", "", f"Clean place SHA-256 {b['clean']['sha']}",
             "", f"Verified {proof['time']} · {_link(s['latest'], 'private proof')} · "
             f"{_link(subject, 'reviewed dossier')} · {_link(review_hash, 'independent review')}",
             "", "## How to play", "",
             "Sign in as the owner and open the private link above. Select Play. " + _text(plan["core"])]
    for _, p in plays:
        lines.append(f"- {p['profile']} / {p['persona']} · {_text(p['controls'])}. Goal · {_text(p['goal'])}")
    lines += ["", "## Changes since the last draft", ""]
    if bind["previous"]:
        prev = r("ReleaseDraft", bind["previous"])
        before = _files(v, r("Build", prev["build"]))
        delta = [("Added" if k not in before else "Removed" if k not in files else "Updated") + " " + _text(k)
                 for k in sorted(set(before) | set(files)) if before.get(k) != files.get(k)]
        lines += [f"Previous version {prev['version']} · {_link(prev['digest'], 'previous draft')}",
                  "", "Owner feedback · " + _text(r("OwnerRevision", s["revision"])["notes"]), "",
                  *["- " + row for row in delta], ""]
    else:
        lines += ["First release candidate.", ""]
    lines += [_text(d["changes"]), "", "## Listing", "", _text(listing["title"]), "",
              *["    " + line for line in listing["description"].splitlines()], "",
              f"[Icon]({folder}icon.png)"]
    for i, alt in enumerate(listing["alt"], 1):
        lines += ["", f"[Thumbnail {i}]({folder}thumb-{i}.png) · {_text(alt)}"]
    lines += ["", "## Proposed audience and questionnaire", "",
              f"{_text(d['audience'])} · {_text(d['reach'])} · {', '.join(d['devices'])}", "",
              f"Proposed maturity **{d['maturity']}**. Roblox assigns the actual rating. {_text(d['ratingBasis'])}",
              "", "The signed-in form and eligibility must still be checked before submission.",
              "", f"{_link(d['inventory'], 'Content inventory')} · {_link(d['form'], 'question set')}", ""]
    for a in d["answers"]:
        lines += [f"- {_text(a['question'])} · **{_text(a['response'])}**. Evidence · {_basis(a['basis'])}"]
    lines += ["", "## Free path and off-sale catalog", "", _text(plan["free"]), ""]
    if not cat["items"]:
        lines.append("No game passes or developer products.")
    for x in cat["items"]:
        kind = "Game pass" if x["kind"] == "pass" else "Developer product"
        lines += [f"### {kind} {x['hosted']} · {_text(x['name'])} · {x['defaultRobux']} Robux · off sale",
                  "", _text(x["description"]), "", "Benefit · " + _text(x["benefit"]),
                  "", "Free alternative · " + _text(x["freePath"]),
                  "", "Price rationale · " + _text(x["priceRationale"]) + ". " + _basis(x["priceBasis"]),
                  "", _link(x["receiptTests"], "Receipt tests"), ""]
    lines += ["## Playtest and listening verdicts", ""]
    for h, p in plays:
        lines.append(f"- {_link(h, p['persona'])} · {p['verdict']}, smoothness {p['smooth']}/4, "
                     f"engagement {p['engaging']}/4. {_text(p['motive'])} "
                     f"First payoff {p['payoffMs']} ms. {_text(p['change'])}")
    for h, mix in mixes:
        findings = [f["observed"] for f in mix["findings"] if not re.fullmatch("[a-f0-9]{32}", f["criterion"])]
        lines.append(f"- {_link(h, 'Listening')} · {mix['verdict']}. " +
                     " ".join(_text(x) for x in findings or [mix["findings"][0]["observed"]]))
    code = [(h, row) for h, row in v.result("Review") if row["subject"] == b["source"]][:1]
    issues = [i["actual"] for _, row in plays + reviews + code for i in row["issues"] if i["status"] != "closed"]
    gaps = [g for _, row in plays + reviews for g in row["gaps"]]
    gaps += ["No passing evidence for " + x for x in unproven(v)]
    shown = [r("Effect", i["payload"]) for _, x in v.rows("Reconciled") if x["status"] == "applied"
             and (i := r("Intent", x["intent"]))["op"] == "listing"]
    gaps += [f"The store {name} is not set on Roblox. Add it in Creator Hub before release"
             for field, name in (("icon", "icon"), ("previews", "picture"))
             if not any(e["field"] == field and e["listing"] == d["listing"] for e in shown)]
    lines += ["", "## Known issues", "", *["- " + _text(i) for i in issues or ["None reported for this RC."]],
              "", "## Untested areas and limitations", "",
              *["- " + _text(x) for x in dict.fromkeys([*proof["limitations"], *gaps, *d["untested"],
                "Automated play does not establish human retention, physical phone behavior or real purchases."])],
              "", "## Actions on approval", "",
              "1. Recheck this private version, owner, build, permissions, listing, catalog and hosted tests.",
              "2. Check eligibility and compare the signed-in Creator Hub form with all answers above. "
              "Obtain the Director's decision on the exact steps. Fill unsaved answers as listed and submit.",
              f"3. Enable public access for {_text(d['audience'])} on {', '.join(d['devices'])} "
              "unless already exposed by submission. Wait five minutes and verify rating, reach and health."]
    for j, x in enumerate(cat["items"], 4):
        lines.append(f"{j}. After Director approval enable {_text(x['name'])} ({x['kind']} {x['hosted']}) "
                     f"at {x['defaultRobux']} Robux. Verify price, sale state and public version.")
    lines += [f"{4 + len(cat['items'])}. Confirm public read-back and record the release. "
              "Stop on drift or uncertainty. No spending or personal verification.",
              "", f"Recovery evidence · {_link(d['recovery'])}", "", "## Owner commands", "",
              f"    python -B loop.py approve {slug}", f'    python -B loop.py revise {slug} "Your playtest notes"', ""]
    text = "\n".join(lines)
    _clean(text)
    return text.encode()


def document(d, raw):
    content = raw(d["digest"])
    _require(_sha(content) == d["digest"], "draft_digest")
    return content + f"\nDraft SHA-256 (all bytes above this blank line) {d['digest']}\n".encode()


def images(d, read):
    listing = read("Listing", read("Dossier", d["dossier"])["listing"])
    prefix = "releases/" + d["version"] + "/"
    yield prefix + "icon.png", listing["icon"]
    for i, h in enumerate(listing["thumbnails"], 1):
        yield prefix + f"thumb-{i}.png", h


def unchanged(game, d, read, raw):
    """Compare all local review material before doing any render, owner commit or release."""
    import build
    try:
        root = safe(game, "loop")
        b = read("Build", d["build"])
        _require(safe(root, "RELEASE_DRAFT.md").read_bytes() == document(d, raw), "draft_changed")
        for path, h in images(d, read):
            _require(safe(root, path).read_bytes() == raw(h), "image_changed")
        prefix = "releases/" + d["version"] + "/"
        _require(_sha(safe(root, prefix + "game.rbxl").read_bytes()) == b["clean"]["sha"], "rc_changed")
        for item in read("Manifest", b["archive"])["files"]:
            if item["path"].endswith("source.zip"):
                _require(_sha(safe(root, prefix + "source.zip").read_bytes()) == item["sha"], "archive_changed")
        tree = build._scan(safe(game, "work/Game"))
        _require({k: _sha(data) for k, data in tree.items()} ==
                 {f["path"]: f["sha"] for f in read("Manifest", b["source"])["files"]}, "source_changed")
    except (OSError, Fault, ValueError, KeyError):
        raise Fault("draft_changed", "Re-review required") from None
