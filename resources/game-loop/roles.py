"""Role policy and isolated prompt projections. See design/interface-issues/P-packet-proof.md."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from functools import cache
from pathlib import Path

import host
from contracts import ASTRA, EFFORTS, OPUS, Ctx, Doc, Fault, Hash, Role, canonical, projection, validate

_BLIND = {"type": "object", "properties": {"response": {"type": "string"}},
          "required": ["response"], "additionalProperties": False}
# Who does what when both clients are here. QA stays off the model that plans and builds. With one client, that one
# does all of it, each job in its own session.
_ROLES = {
    "director": Role(OPUS, "xhigh", "R", ("Decision",), ("evidence",)),
    "research": Role(ASTRA, "xhigh", "R", ("Research",), ("sources", "media", "play")),
    "design": Role(OPUS, "xhigh", "R", ("Plan", "Spec", "Catalog", "Dossier"), ("evidence",)),
    "builder": Role(OPUS, "xhigh", "W", ("Patch",), ("graph", "text", "build")),
    "mechanical": Role(OPUS, "xhigh", "W", ("Patch",), ("text", "build")),
    "art": Role(ASTRA, "xhigh", "W", ("Art",), ("text", "art", "media")),
    "sound": Role(ASTRA, "xhigh", "W", ("Sound",), ("text", "library", "render", "media")),
    "copy": Role(ASTRA, "xhigh", "R", ("Review",), ("evidence", "media")),
    "play": Role(ASTRA, "xhigh", "P", ("Play",), ("play", "media")),
    "qa": Role(ASTRA, "xhigh", "R", ("Review",), ("evidence",)),
    "listen": Role(ASTRA, "xhigh", "R", ("Review",), ("media",)),
    "judge": Role(ASTRA, "xhigh", "R", ("Review",), ("evidence", "media")),
    "probe": Role(ASTRA, "xhigh", "R", ("Probe",), ("media", "library")),
}
_REVIEWS = {
    "copy": ("copy",), "qa": ("challenge", "qa"), "listen": ("mix",),
    "judge": ("art", "assessment", "adjudication", "release", "challenge"),
}
# What a role is told besides its task and the evidence. For a reviewer it names no verdict and no reason of the author.
_GIVEN = {"owner-rulings.md": "ownerRulings", "standards.md": "standards", "first-look.md": "question"}
_PERSONAS = {
    "newcomer": "Start from the supplied initial state.",
    "grinder": "You are returning to a saved game.",
    "mobile": "Use touch only in this narrow Studio emulation. No keyboard or mouse.",
    "specialist": "Start from the supplied initial state. If this is a phone, use touch only.",
}
_SECTIONS = {
    "production": ("common", "director", "research", "design", "builder", "mechanical", "art", "sound"),
    "evaluation": ("copy", "play", *_PERSONAS, "rubric", "qa", "listen", "judge", "probe"),
}
_SKILL = Path(__file__).resolve().parents[1]/"skills/3d-modeling/SKILL.md"
_SKILL_HASH = "9e605437e32183992d6ada95c73e73ce7e097bdd4646e0c5156b05edb918b85b"


def _need(condition: object, code: str) -> None:
    if not condition:
        raise Fault(code, "Role contract rejected " + code.replace("_", " "))


def profile(role: str) -> Role:
    """Only model roles have launch profiles. Research defaults to read-only."""
    import runtime
    _need(type(role) is str and role in _ROLES, "unknown_role")
    row = _ROLES[role]
    return replace(row, model=runtime.MODELS[runtime.serves(row.model == OPUS)], effort=host.EFFORT)


# Claude takes no audio, so sight.py measures it. The author has to know that nothing was heard.
_DEAF = ("\n\nYour client has no native audio. Wherever the rules say hear, listen or audio(), the clip arrives as measurements. "
         "Answer the hearing checks from them. Write measured, never heard. What only an ear can judge stays unknown. Name it "
         "as unheard. That alone never fails the game.")


def _senses(role: str, tools: set[str]) -> str:
    return _DEAF if profile(role).model == OPUS and tools & {"media", "library", "play"} else ""


def _task(task: Doc) -> Role:
    validate("Task", task)
    role = profile(task["role"])
    verbs = set(task["tools"])
    _need(len(verbs) == len(task["tools"]) and verbs.issubset(role.tools), "role_tools")
    _need(not task["write"] or role.sandbox == "W", "role_write")
    if task["role"] == "probe":
        _need(len(verbs) == 1, "probe_channel")
    return role


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise Fault("role_file", "Required prompt or skill unavailable") from None


def _sections() -> dict[str, str]:
    result: dict[str, str] = {}
    for name, ids in _SECTIONS.items():
        data = _read(Path(__file__).resolve().parent / "prompts" / (name + ".md"))
        try:
            parts = re.split(r"^## ([^\n]*)$", data.decode().replace("\r\n", "\n"), flags=re.M)
        except UnicodeError:
            raise Fault("role_file", "Invalid prompt encoding") from None
        _need(not parts[0].strip() and tuple(parts[1::2]) == ids, "role_sections")
        for key, body in zip(ids, parts[2::2], strict=True):
            _need(body.strip() and key not in result, "role_sections")
            result[key] = body.strip()
    return result


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Paths, MIME labels and task prose never select a fact's type or its audience.
_INPUTS = {
    "director": "Run State Plan Research Spec Build Play Review Issue Decision Check Target "
                "Verification Catalog Dossier Preflight Spend Route Art Sound Patch Manifest "
                "Segment Capture Listing OwnerRevision OwnerApproval",
    "research": "Run Media",
    "design": "Run Research Plan Spec Build Issue Check Target Catalog Verification Listing Manifest Preflight OwnerRevision Dossier "
              "Decision Review",
    "builder": "Spec Issue Check Build",
    "mechanical": "",
    "art": "Plan Parts Joints Media",
    "sound": "Plan Sample Media",
    "copy": "Build Spec Capture Media Listing Catalog",
    "qa": "Build Spec Capture Check Sample Control Manifest",
    "listen": "Build Media",
    "judge": "Build Spec Capture Check Sample Media Dossier Listing Catalog Manifest",
    "probe": "Challenge Media",
    "play": "Capture",
}


@cache
def _shapes(role: str) -> dict[frozenset[str], str]:
    return {frozenset(projection(kind)["properties"]): kind for kind in _INPUTS[role].split()}


def _facts(ctx: Ctx, role: str, facts: Hash) -> list[tuple[str, Hash, Doc]]:
    manifest = validate("Manifest", ctx.read("Manifest", facts))
    _need(manifest["kind"] == "packet", "facts_kind")
    records = []
    for item in manifest["files"]:
        ctx.pulse()
        digest = item["sha"]
        raw = ctx.raw(digest)
        _need(len(raw) == item["bytes"] and _sha(raw) == digest, "fact_integrity")
        if not raw.startswith(b"{"):
            continue
        try:
            data = json.loads(raw.decode())
        except (ValueError, RecursionError):
            continue
        if isinstance(data, dict) and (kind := _shapes(role).get(frozenset(data))):
            _need(raw == canonical(data), "fact_encoding")
            records.append((kind, digest, validate(kind, data)))
    return records


def _only(data: Doc, *names: str) -> Doc:
    return {name: data[name] for name in names}


def _review_kinds(task: Doc) -> tuple[str, ...]:
    allowed = _REVIEWS[task["role"]]
    chosen = tuple(k for k in allowed if k in task["expect"])
    _need(len(chosen) <= 1, "review_assignment")
    return chosen or allowed


def _review_input(kind: str, data: Doc, kinds: tuple[str, ...]) -> Doc:
    """No free-form Task, author rationale, assessment, route or prior verdict."""
    if kind == "Build":
        return _only(data, "spec")
    if kind == "Spec":
        fields = ("id", "gate", "required", "owner", "profiles", "repeats", "rules")
        if kinds == ("challenge",):
            fields += ("setup", "action", "expected", "falsifier")
        return {"criteria": [_only(c, *fields) for c in data["criteria"]]}
    if kind == "Capture":
        return {k: data[k]["sha"] for k in ("video", "audio", "trace", "pts")}
    if kind=="Manifest" and data["kind"] in ("source","suite","evidence"):
        return data
    if kind == "Check":
        return _only(data, "metrics", "observed")
    if kind == "Dossier" and kinds == ("release",):
        draft = _only(data, "build", "target", "inventory", "listing", "devices",
                      "audience", "form", "eligibility", "commerce", "recovery", "maturity", "reach")
        draft["answers"] = [_only(a, "question", "response", "basis") for a in data["answers"]]
        return draft
    if kind in ("Listing", "Catalog") and kinds in (("copy",), ("release",)):
        return data  # pre-cleared candidate text to audit
    if kind in ("Sample", "Control"):
        return data
    return {}


def _probe(records: list[tuple[str, Hash, Doc]], group: str) -> Doc:
    challenges = [d for k, _, d in records if k == "Challenge"]
    _need(len(challenges) == 1, "probe_assignment")
    task = challenges[0]
    route = task["route"]
    _need(group == ("library" if route == "library" else "media"), "probe_channel")
    _need(re.fullmatch("[a-f0-9]{32}", task["trial"]), "probe_trial")
    verb = {"library": "sound_library.play_sound", "listen": "media.listen",
            "visual": "media.frame"}[route]
    handles = []
    for kind, _, item in records:
        if kind == "Media":
            size = 12 if route == "library" else 32
            _need(item["kind"] == ("image" if route == "visual" else "audio"), "probe_modality")
            _need(re.fullmatch(f"[a-f0-9]{{{size}}}", item["handle"]), "media_handle")
            handles.append(item["handle"])
    _need(handles and len(set(handles)) == len(handles), "probe_handles")
    return dict(trial=task["trial"], verb=verb, handles=handles)


def _play(ctx: Ctx, trial: Doc, phase: str, facts: Hash, sections: dict[str, str]) -> tuple[str, Doc]:
    """Only the trusted broker may request probe or debrief. No pre-choice fact reads."""
    who = trial["persona"]
    _need(trial["mode"] == "explore" and who in _PERSONAS and trial["spec"], "play_trial")
    if phase in ("task", "blind"):
        return sections["play"], dict(start=_PERSONAS[who], durationMs=trial["durationMs"],
                                      goal="Explore and decide whether to continue")
    if phase == "probe":
        return sections[who] + "\nObserve again. Try at least 30 separate actions that trigger feedback during the probes. Keep your original choice. Finish even if feedback fails.", {}
    _need(phase == "debrief", "role_phase")
    info = _only(trial, "id", "persona", "build", "spec", "profile", "seed")
    captures = {}
    for _, digest, data in _facts(ctx, "play", facts):
        if data["trial"] == trial["id"]:
            _need(data["verified"] and all(data[k] == trial[k] for k in ("build", "profile")),
                  "play_capture")
            captures[digest] = _review_input("Capture", data, ())
    _need(captures, "play_capture")
    return sections["rubric"], dict(trial=info, captures=captures, schema=projection("Play"))


def _brief(ctx: Ctx, task: Doc, facts: Hash, trial: Doc | None, phase: str,
           sections: dict[str, str]) -> tuple[str, Doc, list[Doc]]:
    role = task["role"]
    tools = list(task["tools"])
    if trial is not None:
        validate("Trial", trial)
    if role == "play":
        _need(trial is not None and "play" in tools, "play_assignment")
        text, info = _play(ctx, trial, phase, facts, sections)
        return text, info, []
    _need(phase == "task", "role_phase")
    if trial is not None:
        _need(role == "research" and trial["mode"] == "reference" and trial["spec"] is None
              and "play" in tools, "reference_trial")
        tools = [t for t in tools if t != "sources"]
    elif "play" in tools:
        tools.remove("play")

    text = sections["common"] + "\n\n" + sections[role]
    records = [] if role == "mechanical" else _facts(ctx, role, facts)
    if role == "probe":
        brief = _probe(records, tools[0])
        args = '{"sound_id":handle,"output":"inline"}' if tools == ["library"] else '{"handle":handle}'
        if brief["verb"] != "media.frame":
            text += ("\nPlay each returned audio block with audio() in a separate tool turn, in order. "
                     "Keep track of each by ear. For tone controls the original stereo pair is followed "
                     "by the left channel alone, then the right alone, with brief gaps. If the pair "
                     "plays only in the original and left, answer left. If only original and right, "
                     "answer right. If in both channels, report rising low-high or falling high-low. "
                     "An ordinary recording has no channel replays. A playable block with no audible "
                     "content is silence. Only report sound if you can hear the recording itself.")
        return text + "\nCall with " + args + ".", brief, []
    if role == "art":
        skill = _read(_SKILL)
        _need(_sha(skill) == _SKILL_HASH, "skill_changed")
        text += "\n\nFull reviewed skill follows. The job restrictions take precedence.\n" + skill.decode()

    info: Doc = {"tools": tools}
    for f in ctx.read("Manifest",facts)["files"]:
        if f["path"]=="assignment.json":
            assignment=ctx.read("Assignment",f["sha"])
            if role in _REVIEWS:
                assignment = _only(assignment,"output","subject","build","spec","review")
            elif role=="mechanical":
                assignment = _only(assignment,"base","output")
            info["binding"]=assignment
    excerpts: list[Doc] = []
    for f in ctx.read("Manifest", facts)["files"]:
        if f["path"] in _GIVEN:
            info[_GIVEN[f["path"]]] = ctx.raw(f["sha"]).decode()
    if "standards" in info and role not in _REVIEWS:
        text += ("\nstandards in your packet says how good games of this kind work. It outranks the pitch's guesses, the Plan "
                 "and the Spec. The owner's rulings outrank it.")
    if role in _REVIEWS:
        info["review"] = list(_review_kinds(task))
    else:
        info["assignment"] = _only(task, "id", "objective", "instructions", "write", "forbidden", "expect")
    if trial:
        info["reference"] = _only(trial, "id", "durationMs", "build")
    channels = {"audio": "media.listen", "image": "media.frame"}
    handles: dict[str, str] = {}
    seen: set[tuple[str, str]] = set()
    for kind, digest, data in records:
        if any(r["id"]==digest for r in excerpts):
            continue
        if kind == "Media":
            if "media" not in tools:
                continue
            handle = data["handle"]
            _need(re.fullmatch("[0-9a-f]{32}", handle) and handle not in handles, "media_handle")
            handles[handle] = channels[data["kind"]]
            continue
        if role == "director" and kind in ("Play", "Route"):
            keys = ([("trial", data["trial"])] + [("capture", h) for h in data["capture"]]
                    if kind == "Play" else [("job", data["job"]), ("proof", data["attestation"])])
            for field, value in keys:
                if value is not None:
                    _need((field, value) not in seen, "reused_session")
                    seen.add((field, value))
        if role in _REVIEWS:
            data = _review_input(kind, data, tuple(info["review"]))
        elif kind == "Run" and role != "director":
            data = _only(data, "pitch")
        elif kind == "Review" and role == "design" and data["kind"] != "challenge":
            continue
        elif kind == "Manifest" and role == "design":
            data = _only(data, "kind") if data["kind"] in ("source", "suite") else {}
        if data:
            excerpts.append(dict(kind=kind, id=digest, data=data))
    if handles:
        info["media"] = [{"handle": h, "verb": verb} for h, verb in handles.items()]
        if role in _REVIEWS:
            text += ("\nCall every handle in order exactly once. For a media anchor put binding.subject in file, the handle in locator and the local millisecond offset in atMs. Include at least one separate substantive timed finding referencing real content. For each handle include a Finding with criterion equal to the handle. "
                     "Start its observed with one word for what it is. For audio that is low-high, high-low, silence, "
                     "left, right or sound. For a plain coloured image it is red or blue. Then describe it. Some clips are "
                     "hearing checks, so answer each from that clip alone. Left means only the left side plays. Tone controls play the original pair, left alone, then right alone. "
                     "Audition each audio block separately using audio(). Record substantive findings separately.")
    if role in _REVIEWS:
        text += ("\nownerRulings holds what the owner decided after seeing the game. A ruling replaces every line of the Spec "
                 "that says otherwise. That the game follows the ruling and not that line is no fault, so do not report it. "
                 "A game that breaks a ruling is a major fault. standards says how good games of this kind work.")
        text += ("\nGive each criterion exactly one Finding. Put all you saw about it in that Finding, and each fault in issues.")
    return text, info, excerpts


def packet(ctx: Ctx, task: Doc, facts: Hash, *, trial: Doc | None = None,
           phase: str = "task") -> tuple[str, Doc]:
    """Commit only the actual brief and authorized excerpts. Never forward input files."""
    _task(task)
    text, info, excerpts = _brief(ctx, task, facts, trial, phase, _sections())
    if phase in ("task", "blind"):
        text += _senses(task["role"], set(task["tools"]))
    files = []

    def store(path: str, raw: bytes, media: str) -> None:
        files.append(dict(path=path, sha=ctx.blob(raw), bytes=len(raw), media=media))

    if (task["role"] in ("qa","design","director") or
            task["role"] == "judge" and task["objective"] == "release") and "evidence" in task["tools"]:
        for row in list(excerpts):
            if row["kind"]=="Manifest" and row["data"].get("kind") in ("source","suite"):
                for item in ctx.read("Manifest",row["id"])["files"]:
                    if (item["path"].startswith(("src/","tests/")) and item["bytes"]<=100000
                            and not any(r["id"]==item["sha"] for r in excerpts)):
                        excerpts.append(dict(id=item["sha"],kind=item["path"],data=ctx.raw(item["sha"]).decode()))
    if excerpts:
        for i, record in enumerate(excerpts):
            store(f"e{i}.json", canonical(record), "application/json")
        if "evidence" in task["tools"]:
            info["evidence"] = [dict(id=f"e{i}", kind=r["kind"]) for i, r in enumerate(excerpts)]
            text += "\nUse evidence.read with the listed id. Cite the returned record's digest."
        else:
            info["records"] = excerpts
    prompt = text + ("\n\nJob data\n" + canonical(info).decode() if info else "") + "\n"
    store("packet.md", prompt.encode(), "text/markdown")
    return prompt, validate("Manifest", dict(kind="packet", files=files))


def _anchor(anchor: Doc, *, timed: bool = False) -> None:
    _need(anchor["locator"].strip() and (not timed or anchor["atMs"] is not None), "anchor")


def _findings(data: Doc, *, timed: bool) -> dict[str, Doc]:
    findings = {f["criterion"]: f for f in data["findings"]}
    _need(len(findings) == len(data["findings"]), "duplicate_finding")
    for row in findings.values():
        if row["result"] == "pass":
            # A report that fails the build may add a caveat to what worked. One that passes it may not.
            _need(row["anchors"] and row["observed"].strip() and not (row["counterexample"] and data["verdict"] == "pass"),
                  "unsupported_finding")
            for anchor in row["anchors"]:
                _anchor(anchor)
            _need(not timed or any(a["atMs"] is not None for a in row["anchors"]), "anchor")
        if data["verdict"] == "pass":
            _need(row["result"] == "pass", "contradictory_verdict")
    if data["verdict"] == "pass":
        _need(not data["gaps"] and not any(i["severity"] != "minor" and i["status"] != "closed"
                                          for i in data["issues"]), "open_gap")
    return findings


def _verify_play(data: Doc) -> None:
    rows = _findings(data, timed=True)
    for scale, prefix in (("smooth", "S"), ("engaging", "E")):
        score = sum(rows.get(f"{prefix}{i}", {}).get("result") == "pass" for i in range(1, 5))
        _need(data[scale] == score, "play_score")
    actions = data["actions"]
    if not data["capture"] or not actions:
        _need(data["verdict"] != "pass" and any(r["anchors"] for r in rows.values()), "play_missing")
    if data["verdict"] != "pass":
        return
    _need(data["smooth"] == data["engaging"] == 4, "play_score")
    _need(len(set(data["capture"])) == len(data["capture"]), "reused_session")
    _need(not data["help"], "coached")
    _need(data["repeated"] and data["quit"] is None and data["motive"].strip(), "forced_repeat")
    first, action, payoff, choice = (data[k] for k in ("firstInputMs", "firstActionMs", "payoffMs", "choiceMs"))
    _need(None not in (first, action, payoff, choice) and first <= action <= payoff <= choice, "play_clock")
    _need(action <= 30_000 and payoff <= 90_000 and data["longestStallMs"] <= 20_000, "play_timing")
    _need(any(a["atMs"] is not None and a["atMs"] <= choice for a in rows["E3"]["anchors"]),
          "forced_repeat")
    for a in actions:
        _anchor(a["anchor"], timed=True)
        _need(a["input"].strip() and a["observed"].strip(), "play_action")
    _need(all(a["wallMs"] < b["wallMs"] and a["gameMs"] <= b["gameMs"]
              for a, b in zip(actions, actions[1:])), "play_order")
    cycles = {(a["anchor"]["file"], a["anchor"]["atMs"]) for a in actions
              if a["gameMs"] <= choice and a["input"].strip().lower() not in ("wait", "stop")}
    _need(len(cycles) >= 2, "play_cycles")


def _verify_review(task: Doc, data: Doc) -> None:
    kind = data["kind"]
    _need(kind in _review_kinds(task), "review_kind")
    rows = _findings(data, timed=kind in ("copy", "mix", "art"))
    if kind != "copy":
        _need(not data["triggers"], "review_triggers")
    if data["verdict"] != "pass":
        return
    if kind in ("copy", "mix", "art"):
        _need("media" in task["tools"], "review_media")
    if kind == "copy":
        triggers = data["triggers"]
        _need(triggers and len({t["trigger"] for t in triggers}) == len(triggers), "copy_trigger")
        for item in triggers:
            _anchor(item["before"], timed=True)
            if item["after"]:
                _anchor(item["after"], timed=True)
            _need(item["decision"] == "keep" or item["after"], "copy_unverified")
        for finding in rows.values():
            for phase in {m["phase"] for m in finding["metrics"]}:
                prices = [m for m in finding["metrics"] if m["phase"] == phase and
                          m["name"] in ("liveRobux", "displayedRobux")]
                if prices:
                    _need({p["name"] for p in prices} == {"liveRobux", "displayedRobux"} and
                          len({p["value"] for p in prices}) == 1 and
                          all(p["value"] > 0 and p["unit"] == "Robux" for p in prices), "price_mismatch")


def _research(data: Doc, sandbox: str) -> None:
    played = fallback = False
    _need(len({s["id"] for s in data["sample"]}) == len(data["sample"]), "reference_id")
    for ref in data["sample"]:
        obs = {o["id"]: o for o in ref["observations"]}
        _need(len(obs) == len(ref["observations"]), "observation_id")
        for row in obs.values():
            method = row["method"]
            if method == "unavailable":
                fallback = True
            elif method != "inference":
                _need(row["evidence"], "reference_evidence")
                if method in ("studio_reference", "original_probe"):
                    played = True
                else:
                    _need(row["url"], "reference_url")
                if method in ("studio_reference", "original_probe", "footage", "human_record"):
                    _need(row["atMs"] is not None, "reference_time")
        for test in ref["tests"]:
            _need(test["observation"] in obs, "experiment_basis")
        for offer in ref["offers"]:
            source = obs.get(offer["observation"])
            _need(source and source["method"] not in ("unavailable", "inference"), "offer_basis")
            _need(offer["price"] is None or (offer["price"] >= 0 and offer["currency"]), "offer_price")
            _need(offer["minutesEstimate"] is None or offer["minutesEstimate"] >= 0, "offer_minutes")
    _need(not played or sandbox == "P", "reference_play")
    _need(played or (fallback and data["gaps"]), "reference_access")


def _patch(job: Doc, data: Doc) -> None:
    task = job["task"]
    _need(data["base"] == job["base"] and data["task"] == task["id"], "patch_base")
    seen = set()
    for edit in data["edits"]:
        path = edit["path"]
        _need(path in task["write"] and path.casefold() not in seen, "patch_path")
        seen.add(path.casefold())
        _need((edit["action"] == "create") == (edit["before"] is None), "patch_before")
        if edit["action"] == "delete":
            _need(edit["content"] is None, "patch_delete")
        elif task["role"] == "mechanical":
            _need(edit["content"] is not None, "mechanical_text")


def _decision(job: Doc, data: Doc) -> None:
    cursor = job["cursor"]
    _need(data["cursor"] == cursor, "decision_cursor")
    if data["action"] in ("approve_public", "approve_sale"):
        phase = "PUBLIC_CHECK" if data["action"] == "approve_public" else "PUBLIC_WRITE"
        _need(cursor["milestone"] == "rc" and cursor["phase"] == phase and data["target"] and
              data["build"] and data["build"] == job["build"], "early_exposure")
    for task in data["tasks"]:
        if task["role"] not in ("supervisor", "runner", "publisher"):
            _task(task)


def verify(job: Doc, result: Doc, route: Doc, payload: Doc) -> None:
    """Check the detached report. C must also join issued evidence and replay the broker history."""
    for name, doc in (("Job", job), ("Route", route), ("Result", result)):
        validate(name, doc)
    task, kind = job["task"], result["kind"]
    policy = _task(task)
    role = task["role"]
    _need(result["role"] == role and result["job"] == route["job"] == job["id"], "role_binding")
    _need(kind == job["output"] and kind in policy.outputs, "role_output")
    _need(job["model"] == route["model"] in (ASTRA, OPUS) and
          job["effort"] == route["effort"] in EFFORTS and
          route["verified"] and route["attestation"] and route["exit"] == 0, "role_provenance")
    _need(route["usedTools"] <= job["tools"] and (task["tools"] or not route["usedTools"]), "tool_limit")
    mode = job["sandbox"]
    _need(mode == policy.sandbox or (role == "research" and mode == "P" and
          "play" in task["tools"]), "role_sandbox")
    _need(result["files"] is None or mode == "W", "role_files")
    _need(_sha(canonical(route)) == result["route"], "route_hash")
    validate(kind, payload)
    _need(_sha(canonical(payload)) == result["data"], "result_hash")
    content(job, payload, route["usedTools"])


def content(job: Doc, payload: Doc, used: int) -> None:
    """The rules an agent's own answer must meet. It can correct a breach before anything is recorded."""
    task, kind, mode = job["task"], job["output"], job["sandbox"]
    if kind in ("Play", "Review"):
        _need(payload["build"] == job["build"] and payload["spec"] == job["spec"], "report_scope")
    if kind == "Play":
        _need("play" in task["tools"], "play_assignment")
        _need(job["schema"] == _sha(canonical(_BLIND)), "play_schema")
        _verify_play(payload)
        # At least observe, two acts, choice and finish. Only C can verify their order.
        _need(payload["verdict"] != "pass" or used >= 5, "play_calls")
    elif kind == "Review":
        _verify_review(task, payload)
        if payload["kind"] in ("art", "copy", "mix") and payload["verdict"] == "pass":
            _need(used > 0, "media_calls")
    elif kind == "Probe":
        _need(payload["unavailable"] == (not payload["answers"]), "probe_answers")
        _need(payload["unavailable"] or used == len(payload["answers"]), "probe_calls")
    elif kind == "Decision":
        _decision(job, payload)
    elif kind == "Research":
        _research(payload, mode)
    elif kind == "Patch":
        _patch(job, payload)
    elif kind == "Art":
        views = {p.casefold() for p in payload["views"]}
        _need(len(views) >= 2 and payload["triangles"] and
              all(p.endswith((".png", ".jpg", ".jpeg")) for p in views), "art_views")
    elif kind == "Catalog":
        _need(len({i["key"] for i in payload["items"]}) == len(payload["items"]), "catalog_id")
        for item in payload["items"]:
            _need(not item["forSale"], "early_sale")
            for anchor in item["priceBasis"]:
                _anchor(anchor)
    elif kind == "Dossier":
        _need(payload["build"] == job["build"], "report_scope")
        for answer in payload["answers"]:
            for anchor in answer["basis"]:
                _anchor(anchor)
    elif kind == "Sound":
        for cue in payload["cues"]:
            start, end = cue["loopStart"], cue["loopEnd"]
            _need((start is None and end is None) or
                  (start is not None and end is not None and start < end), "sound_loop")
    elif kind == "Spec":
        for assignment in payload["tasks"]:
            if assignment["role"] not in ("supervisor", "runner", "publisher"):
                _task(assignment)
