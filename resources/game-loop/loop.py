"""Windows v1 entry point. See design/V1_PLAN.md for the command and exit contract."""
from __future__ import annotations

import argparse
import contextlib
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import draft
import host
import launcher
import machine
import report
from contracts import (Clock, Ctx, Doc, Fault, Hash, Tool, Work, _GRANT, _HOME, _SCHEMA, _clean, _settled,
                       _loads, _pinned, _require, _sha, canonical, safe, validate)
from journal import Journal, _BODY, _Lock, _atomic, _time
from machine import _LIMITS, _View, _halt, _job, _manifest, _work, next_work, reserve

_ROOT = _HOME.parents[1]
_LOCAL = host.LOCAL
_CODES = {"BLOCKED": 2, "BUDGET_EXHAUSTED": 3, "CANCELLED": 4, "AWAITING_APPROVAL": 0, "RELEASED_PUBLIC": 0}
_AGAIN = 75  # The build failed outside a step. Start it again.
_GRANT_PATH = host.GRANT_FILE


def _now() -> datetime:
    return datetime.now(UTC)


def _policy() -> Doc:
    policy = validate("Policy", _pinned(_GRANT_PATH, _GRANT))
    _require(policy["enabled"] and (not policy["validUntil"] or
             datetime.fromisoformat(policy["validUntil"]) > _now()), "revoked")
    return policy


def _fingerprint() -> bytes:
    files = ["contracts.py", "host.py", "loop.py", "draft.py", "release/hub.py", "release/codex-hub.exe", "launcher.py", "machine.py", "journal.py", "report.py",
             "runtime.py","bridge.py","sight.py","specialists.py","blender_recipe.py","services.py","provision.py",
             "sensory.py","commission.py","checks/children.luau","studio/listen.cpp",
             "roles.py", "build.py", "requirements.lock", "schemas/loop.schema.json",
             "prompts/production.md", "prompts/evaluation.md", "mcp/audio_gate.py", "mcp/media_review.py",
             "studio/guard.py", "studio/play.py", "studio/capture.py", "studio/listen.exe", "studio/start.luau", "studio/driver.luau",
             "release/broker.py", "release/cloud.py", "release/launch.py", "checks/place.luau", "checks/hosted.luau",
             "genre/incremental.md", "genre/examples/approved.png"]
    import runtime
    from contracts import _ordinary
    pins={}
    for p in files:
        path=_HOME/p
        if path.is_file():
            _ordinary(path.parent)
            _ordinary(path)
            pins[p]=_sha(path.read_bytes())
        else:
            pins[p]=None
    pins["clients"]=[runtime.MODELS[opus] for opus in runtime.clients()]
    if host.HERE:
        pins["host.json"]=_sha(canonical(host.HERE))
    return canonical(pins)


def preflight(ctx: Ctx, *, live: bool) -> Doc:
    _policy()
    _pinned(_HOME / "schemas/loop.schema.json", _SCHEMA)
    fingerprint = ctx.blob(_fingerprint())
    caps = []
    for name, passed in (("python", sys.version_info[:2] == (3, 13)),
                         ("disk", shutil.disk_usage(ctx.game).free >= machine._FREE),
                         ("tools", all((_HOME.parent/"tools"/(exe+".exe")).is_file()
                                       for exe in ("rojo", "lune", "luau", "luau-analyze", "luau-compile")))):
        caps.append(dict(id=name, gate="local", result="pass" if passed else "fail",
                         version="v1", evidence=[fingerprint], note=name + (" ready" if passed else " unavailable")))
    if live:
        import commission
        caps.append(commission.required(ctx))
        for role in (*machine._OUTPUT, "design"):
            caps.append(launcher.qualify(ctx, role))
    return validate("Preflight", dict(host="windows-local", environment=fingerprint, capabilities=caps))


def _handlers(ctx: Ctx, job: Doc, play_tool: Tool | None = None) -> dict[str, Tool]:
    import build, specialists, services
    def recipe(name: str, args: Doc) -> list[Doc]:
        code, lines = build.command(ctx, args["name"])
        return [dict(type="text", text=canonical(dict(exit=code, diagnostics=list(lines))).decode())]
    result = {"build.run":recipe}
    def graph(name,args):
        return launcher._block(build.graph(ctx,name,args))
    result.update({n:graph for n in launcher._NAMES if n.startswith("graph.")})
    specialists.register(ctx,job,result)
    services.register(ctx,job,result)
    if play_tool:
        result.update({"play."+k: play_tool for k in ("observe", "act", "choice", "finish")})
        if job["task"]["role"]=="research":
            result.pop("play.choice")
    return result


def _model(ctx: Ctx, refs: dict[str, str]) -> None:
    import roles
    job = ctx.read("Job", refs["job"])
    packets = []
    def phase_tool(player: Tool) -> Tool:
        trial = ctx.read("Trial", refs["trial"])
        def call(name: str, args: Doc) -> list[Doc]:
            response = player(name, args)
            if name not in ("play.choice", "play.finish") or trial["mode"] == "reference":
                return response
            _require(len(response) == 1 and response[0]["type"] == "text", "play_seal")
            seal = _loads(response[0]["text"].encode())
            _require(seal.get("sealed") is True, "play_seal")
            facts = refs["facts"]
            actions = []
            if name == "play.choice":
                _require(seal["choice"] == args["choice"], "play_choice")
                ctx.emit("ChoiceSealed",dict(trial=refs["trial"],choice=seal["choice"],
                         gameMs=seal["gameMs"],wallMs=seal["wallMs"]))
                phase = "probe"
            else:
                phase = "debrief"
                _require(seal["capture"] and len(seal["capture"]) == len(seal["traces"]), "captures")
                entries = []
                for i, (h, trace) in enumerate(zip(seal["capture"], seal["traces"], strict=True)):
                    cap = ctx.read("Capture", h)
                    _require(cap["trace"]["sha"] == trace and cap["trial"] == trial["id"]
                             and cap["verified"], "capture_binding")
                    entries.append((f"capture-{i}.json", h))
                    import sensory
                    sensory.measure(ctx,trial,cap)
                    for line in ctx.raw(trace).splitlines():
                        row = _loads(line)
                        if row["kind"] == "Action":
                            action = validate("Action", row["data"])
                            actions.append({**action, "anchor": {**action["anchor"], "file": trace}})
                facts = _manifest(ctx, "packet", entries)
            brief, packet = roles.packet(ctx, job["task"], facts, trial=trial, phase=phase)
            packet_hash = ctx.put("Manifest", packet)
            receipt = ctx.blob(canonical(dict(job=job["id"], trial=trial["id"], seal=seal, packet=packet_hash)))
            ctx.emit("Indexed", dict(kind="evidence", files=[
                dict(path=phase+".json", sha=receipt, bytes=len(ctx.raw(receipt)), media="application/json"),
                dict(path=phase+"-packet.json", sha=packet_hash, bytes=len(ctx.raw(packet_hash)),
                     media="application/json")]))
            return [*response, dict(type="text", text=brief), dict(type="text", text=canonical(actions).decode())]
        return call

    def invoke(player: Tool | None = None) -> None:
        _require(not packets, "nested_client")
        handlers = _handlers(ctx, job, phase_tool(player) if player else None)
        media = tuple(ctx.read("Media", f["sha"]) for f in ctx.read("Manifest", refs["facts"])["files"]
                      if f["path"].startswith("media-"))
        if media:
            channel = launcher._media("media_review").serve(ctx, media, blind=True)
            for item in media:
                verb = ("sound_library.play_sound" if len(item["handle"])==12 else
                        "media.listen" if item["kind"]=="audio" else "media.frame")
                handlers[verb] = channel
        tool = launcher.bind(ctx, job, handlers)
        def check(data: Doc) -> None:
            import sensory, specialists
            if job["output"] == "Dossier":
                data = dict(data, form=ctx.blob(draft.questions(data["answers"])))
            if job["output"] == "Play":
                machine.clocked(ctx.read, data)
            if job["output"] == "Patch":
                specialists.written(ctx, job, data)
            roles.content(job, data, len(tool.calls))
            ctx.read(job["output"], ctx.put(job["output"], data))  # Every cited digest must exist
            sensory.scope(ctx, job, refs, data)
            sensory.form(job, data, media, tool.receipts)
            if job["sandbox"]=="P" and job["task"]["role"]=="research":
                captures={e["body"] for e in ctx.read.events if e["type"]=="Captured" and e["job"]==job["id"]}
                _require(tool.finished() and captures and all(o["method"]!="studio_reference" and
                     (o["method"]!="original_probe" or captures.intersection(o["evidence"]))
                     for r in data["sample"] for o in r["observations"]),"original_probe")
            machine.admissible(ctx.read, job, data)
            try:
                specialists.stage(ctx, job, data, handlers)  # The author can still correct its files
            except (KeyError, TypeError, AttributeError, OSError) as exc:
                raise Fault("files_incomplete", type(exc).__name__) from exc
        route, data, files = launcher.execute(ctx, job, ctx.raw(job["prompt"]).decode(), tool, check)
        _require(route["verified"] and data is not None, "no_route")
        import specialists
        if job["output"] == "Dossier":
            data = dict(data, form=ctx.blob(draft.questions(data["answers"])))
        files = specialists.stage(ctx,job,data,handlers)
        result = dict(job=job["id"], role=job["task"]["role"], route=ctx.put("Route", route),
                      kind=job["output"], data=ctx.put(job["output"], data),
                      files=ctx.put("Manifest", files) if files else None)
        roles.verify(job, result, route, data)
        import sensory
        sensory.verify(ctx,job,refs,data,media,tool.receipts)
        if media:
            _require({m["handle"] for m in media} <= {d["handle"] for d in tool.receipts}, "missing_media")
        if tool.receipts:
            proof = _manifest(ctx, "evidence", [(f"delivery-{i}.json", ctx.blob(canonical(delivery)))
                                                for i, delivery in enumerate(tool.receipts)])
            ctx.emit("Indexed", ctx.read("Manifest", proof))
        packets.append(result)
    if "trial" in refs:
        from studio import play
        checks = play.interactive(ctx, ctx.read("Trial", refs["trial"]), invoke)
        for check in checks:
            ctx.emit("Measured", check)
    else:
        invoke()
    _require(len(packets) == 1, "missing_result")
    ctx.emit("Reported", packets[0])


def perform(ctx: Ctx, work: Work) -> None:
    name, refs = work.name, dict(work.refs)
    ctx.pulse()
    if work.kind == "model":
        _model(ctx, refs)
    elif work.kind == "remote":
        from release import broker
        if name == "send":
            broker.grant(_GRANT_PATH, _GRANT)
        events = broker.call(ctx, name, refs)
        _require(events, "publisher_empty")
        for typ, doc in events:
            ctx.emit(typ, doc)
    elif work.kind == "wait" and name == "until":
        wake = datetime.fromisoformat(ctx.read("Wait", refs["wait"])["wake"])
        while (delay := (wake - ctx.now()).total_seconds()) > 0:
            ctx.pulse()
            time.sleep(min(delay, 0.25))
    elif work.kind == "local":
        if name == "preflight":
            ctx.emit("Probed", preflight(ctx, live=True))
            return
        import build
        if name == "scaffold":
            ctx.emit("Indexed", build.scaffold(ctx, ctx.game.name))
        elif name == "merge":
            results = tuple(f["sha"] for f in ctx.read("Manifest", refs["results"])["files"])
            ctx.emit("Indexed", build.integrate(ctx, refs["base"], results))
        elif name == "build":
            assets = []
            for item in ctx.read("Manifest", refs["assets"])["files"]:
                assets.extend(validate("Asset", a) for a in _loads(ctx.raw(item["sha"])))
            candidate, checks = build.candidate(ctx, refs["source"], refs["spec"], tuple(assets), refs.get("catalog"))
            if candidate:
                ctx.emit("Built", candidate)
            for check in checks:
                ctx.emit("Measured", check)
            import provision
            for check in provision.receipt_checks(ctx,candidate,checks):
                ctx.emit("Measured",check)
            _require(checks, "candidate_failed")
        elif name in ("scripted", "perf", "clean"):
            from studio import play
            trial = ctx.read("Trial", refs["trial"])
            checks, captures = play.scripted(ctx, trial)
            for capture in captures:
                ctx.emit("Captured", capture)
                import sensory
                sensory.measure(ctx,trial,capture)
            for check in checks:
                ctx.emit("Measured", check)
            _require(checks, "studio_missing")
            if name == "clean" and trial["mode"] == "clean":
                ctx.emit("Measured", build.restore(ctx, trial["build"]))
        elif name == "qualify":
            _require(refs.get("profile"), "profile")
            ctx.emit("Probed", preflight(ctx, live=True))
        else:
            raise Fault("work", "Unknown local operation")
    else:
        raise Fault("work", "Unknown adapter")


def _route(log: Journal, job: Doc, error: str | None = None, used: int = 0) -> Doc:
    success = not error and job["sandbox"] == "T"
    return dict(job=job["id"], model=job["model"], effort=job["effort"], cli="supervisor",
                config=job["packet"], verified=success, exit=0 if success else None, usedTools=used,
                elapsedMs=0, note=error or "Trusted adapter completed", attestation=job["packet"] if success else None)


def _origin(job: Doc, fence: int) -> dict[str, Any]:
    return dict(actor=job["task"]["role"], job=job["id"], fence=fence)


def _size(root: Path) -> int:
    total = 0
    import stat
    stack=[root]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for item in entries:
                info=item.stat(follow_symlinks=False)
                _require(not (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT),"workspace_link")
                if item.is_dir(follow_symlinks=False):
                    stack.append(item.path)
                else:
                    total+=info.st_size
    return (total + 1048575)//1048576


def _unfinished(ctx: Ctx, v: _View, job: Doc) -> dict[str, bytes]:
    """The files a cut-off attempt at this same task had already written, from the attempt that got furthest."""
    base = {f["path"]: f["sha"] for f in ctx.read("Manifest", job["base"])["files"]}
    done = {e["job"] for e in v.e if e["type"] == "Reported"}
    best: dict[str, bytes] = {}
    for e in v.e:
        if e["type"] != "Dispatched" or e["actor"] != job["task"]["role"] or e["job"] in done:
            continue
        old = ctx.read("Job", e["body"])
        if any(old[k] != job[k] for k in ("task", "base", "output")):
            continue
        files = {}
        for home in ("jobs", "quarantine"):  # An interrupted job is moved to quarantine
            for p in job["task"]["write"]:
                file = safe(ctx.game, f"loop/{home}/{old['id']}/work/{p}", write=True)
                if file.is_file():
                    files[p] = file.read_bytes()
        files = {p: b for p, b in files.items() if _sha(b) != base.get(p)}
        if len(files) >= len(best):
            best = files
    return best


def _dispatch(ctx: Ctx, log: Journal, v: _View, work: Work, perform: Callable[[Ctx, Work], None]) -> None:
    challenges=ctx.challenges
    if work.kind == "model":
        import sensory
        refs=dict(work.refs)
        job = dict(ctx.read("Job",refs["job"]))
        if "media" in job["task"]["tools"] and job["output"]=="Review":
            challenges=sensory.prepare(ctx,log,job,refs)
            work=Work(work.kind,work.name,tuple(refs.items()))
        if job["output"]=="Play":
            _require(job["schema"]==_sha(canonical(machine._BLIND)), "play_schema")
    else:
        task = dict(id=secrets.token_hex(12), role="publisher" if work.kind == "remote" else "runner",
                    objective=work.name, instructions=work.kind, depends=[], write=[], tools=[], forbidden=[],
                    expect=[work.name])
        inputs = _manifest(ctx, "packet", [("refs.json", ctx.blob(canonical(dict(work.refs))))])
        job = _job(ctx, v, task["role"], "none", task, inputs)
    reconciliation = work.kind == "remote" and work.name == "reconcile"
    if not reconciliation:
        reserve(v.s, v.run, ctx.now(), machine.limit(v.run, "jobSec"))
    root = safe(ctx.game, f"loop/jobs/{job['id']}/work", write=True)
    root.mkdir(parents=True)
    if job["sandbox"] == "W" and job["base"]:
        for f in ctx.read("Manifest", job["base"])["files"]:
            # A repair works from what the first round made, so the recordings and the model recipe go along.
            again = job["task"]["role"] == "sound" and "/takes/" in f["path"] or \
                job["task"]["role"] == "art" and f["path"].endswith("/make.py")
            if again or f["path"].endswith((".luau", ".json", ".txt", ".md")):
                path = safe(root, f["path"], write=True)
                path.parent.mkdir(parents=True, exist_ok=True)
                _atomic(path, ctx.raw(f["sha"]))
        if job["output"] == "Patch":
            for name, data in _unfinished(ctx, v, job).items():
                path = safe(root, name, write=True)
                path.parent.mkdir(parents=True, exist_ok=True)
                _atomic(path, data)
    origin = _origin(job, log._history.state["sequence"]+1)
    log.append("Dispatched", job, **origin)
    staged = []
    count = 0
    open_job = True
    # Recorder and watchdog threads pulse during a trial. The journal has no current state while it writes.
    writing = threading.RLock()
    newer = safe(ctx.game, "loop/adopt", write=True) if work.kind != "remote" and machine.gives_way(v) else None

    def pulse() -> None:
        with writing:
            _require(open_job and log._history.state["generation"] == origin["fence"]
                     and log._history.state["jobs"], "stale_job")
        _require(ctx.now() <= datetime.fromisoformat(job["deadline"]), "timeout")
        if not reconciliation:
            ctx.pulse()
        _require(not newer or not newer.is_dir(), "superseded")

    def emit(typ: str, body: Doc) -> str:
        nonlocal count
        _require(open_job, "stale_job")
        if typ == "Metered":
            pulse()
            _require(count < job["tools"] and body.get("job") == job["id"], "quota")
            count += 1
            used = log._history.state["used"]
            with writing:
                return log.append("Metered", {**used, "tools": used["tools"]+1})["body"]
        if typ == "Reported":
            _require(work.kind == "model" and not staged, "report")
            staged.append(body)
            return ctx.put("Result", body)
        _require(typ in machine._SCOPES.get(origin["actor"], "").split(), "scope")
        with writing:
            return log.append(typ, body, **origin)["body"]

    scoped = Ctx(ctx.game, root, ctx.run, ctx.now, ctx.read, ctx.raw, ctx.put, ctx.blob, pulse, emit,challenges)
    try:
        pulse()
        perform(scoped, work)
        if work.kind == "model":
            _require(staged, "missing_result")
            route = ctx.read("Route", staged[0]["route"])
        else:
            route = _route(log, job)
        _require(route["usedTools"] == count, "tool_count")
        if work.kind != "remote":
            pulse()
        log.append("Exited", route, **origin)
    except Exception as exc:
        code = exc.code if isinstance(exc, Fault) else "adapter_error"
        if log._history and log._history.state["jobs"]:
            log.append("Exited", _route(log, job, code, count), **origin)
        raise Fault(code, "Adapter stopped") from None
    finally:
        open_job = False
    if staged:
        log.append("Reported", staged[0], **origin)


# Delays in seconds before each new attempt at a failed step. The owner wants no waiting, so they only keep a step that
# fails at once from running thousands of times. A provider can be down, or out of quota for hours.
_OUTAGE = (5, 15, 30, 60, 60, 60)
_HEAL = (0, 5, 15, 60)
# Frame times count only while Studio is in front. While the owner uses the PC the build goes on without them.
_BEHIND = {"studio_focus", "perf_background"}
# These skip the quick retries. persist() still reopens the run after a pause.
_FATAL = launcher._FINAL | {"cancel", "revoked", "policy", "clock_rollback", "installation_drift", "log_drift",
                            "readonly", "draft_changed", "owner_only"}
_DESKTOP = {"desktop_off", "desktop_revoked", "desktop_locked", "desktop_session"}


def _again(work: Work, code: str, failures: int) -> int | None:
    """Seconds before another attempt, or None to stop. A write is never repeated here, only reconciled."""
    if code in _FATAL or work.kind not in ("model", "local", "remote") or work.name in ("send", "reconcile"):
        return None
    if code in ("client_exit", "client_output"):
        delays = _OUTAGE
    elif work.kind == "local" and not dict(work.refs).get("trial"):
        delays = _HEAL[:2]
    else:
        delays = _HEAL
    return delays[failures] if failures < len(delays) else None


def _desktop(pulse: Callable[[], None]) -> bool:
    """Wait for the owner's switch and an unlocked screen. Never act around them. True if there was a wait."""
    from studio import guard
    waited = False
    while True:
        try:
            guard.require_on()
            guard._session()
            return waited
        except Fault:
            waited = True
            _pause(2, pulse)


def _orphans() -> None:
    """End clients a dead supervisor left running. Only this loop uses the pinned copies, and it holds the lock."""
    import win32api
    import win32process
    home = str(_LOCAL/"cli").casefold() + os.sep
    for pid in win32process.EnumProcesses():
        try:
            proc = win32api.OpenProcess(0x1001, False, pid)  # Terminate, query limited information
            if win32process.GetModuleFileNameEx(proc, 0).casefold().startswith(home):
                win32api.TerminateProcess(proc, 1)
        except win32api.error:
            continue  # Another user's or a protected process is not ours


def _observed(hist: Any) -> bool:
    """Whether the current trial already left a measurement, a verified capture or a sealed choice."""
    since = max((e["seq"] for e in hist.events if e["type"] == "Tried"), default=0)
    return any(e["type"] in ("Measured", "Captured", "ChoiceSealed") for e in hist.events[since:])


def _set_aside(game: Path, trial: Doc) -> None:
    """Keep a failed recording for inspection and free its path for the next attempt."""
    evidence = safe(game, "loop/evidence/"+trial["id"], write=True)
    if evidence.exists():
        kept = safe(game, f"loop/quarantine/{trial['id']}-{secrets.token_hex(4)}", write=True)
        kept.parent.mkdir(exist_ok=True)
        _settled(lambda: evidence.rename(kept))


def _retry_trial(game: Path, log: Journal, ref: Hash) -> bool:
    """Ready a trial that already ran. One that left evidence keeps it and gets a new trial. True if it did."""
    hist = log._history
    since = max((e["seq"] for e in hist.events if e["type"] == "Tried"), default=0)
    if not any(e["type"] == "Exited" for e in hist.events[since:]):
        return False
    trial = hist("Trial", ref)
    if not _observed(hist):
        _set_aside(game, trial)
        return False
    log.append("Tried", dict(trial, id=secrets.token_hex(12)))
    return True


def _pause(seconds: int, pulse: Callable[[], None]) -> None:
    end = time.monotonic()+seconds
    while (left := end-time.monotonic()) > 0:
        pulse()
        time.sleep(min(left, 1))


# The owner asks for the review of the whole game with this file. A new version by hand withdraws it.
_REVIEW = "loop/review"


class _News(Exception):
    """Something arrived that is worth more than the rest of a pause."""


def _rest(game: Path, seconds: int, pulse: Callable[[], None]) -> None:
    """Pause after a failure. A new version made by hand or changed loop files end the pause."""
    folder, review = safe(game, "loop/adopt", write=True), safe(game, _REVIEW, write=True)
    before = folder.is_dir(), _sha(_fingerprint()), review.is_file()  # What already failed must not cut its own pause short

    def look() -> None:
        pulse()
        if folder.is_dir() and not before[0] or _sha(_fingerprint()) != before[1] or review.is_file() and not before[2]:
            raise _News

    with contextlib.suppress(_News):
        _pause(seconds, look)


def _signal(game: Path, run_id: str) -> Path:
    return (_LOCAL if game.parent == _ROOT else game.parent) / ("cancel-" + run_id)


def run(game: Path, log: Journal, now: Clock, perform: Callable[[Ctx, Work], None]) -> Doc:
    state = log.replay()
    _require(game == log.game, "game")
    hist = log._history
    admission = draft.active_run(hist("Run", hist.events[0]["body"]), state)
    _require(admission["game"] == game.name, "game")
    harness = draft.harness(hist.events, hist)
    started = datetime.fromisoformat(admission["start"])
    monotonic, baseline = time.monotonic(), now()
    cancelled = _signal(game, log.run)
    failure = None
    if state["jobs"]:
        job = hist("Job", state["jobs"][0])
        log.append("Exited", _route(log, job, "interrupted"), **_origin(job, state["generation"]))
        tree = safe(game, "loop/jobs/"+job["id"], write=True)
        if tree.exists():
            quarantine = safe(game, "loop/quarantine/"+job["id"], write=True)
            quarantine.parent.mkdir(exist_ok=True)
            with contextlib.suppress(PermissionError):  # Only tidying. A tool that is still closing may hold the folder
                _settled(lambda: tree.rename(quarantine))
        if job["sandbox"] != "T" and game.parent == _ROOT:
            _orphans()  # Studio already ends with its supervisor

    def pulse() -> None:
        _require(not cancelled.exists(), "cancel")
        t = now()
        _require(t >= baseline - timedelta(seconds=1) and
                 (now is not _now or (t-baseline).total_seconds()+2 >= time.monotonic()-monotonic), "clock_rollback")
        _policy()

    def deny(typ: str, doc: Doc) -> Hash:
        raise Fault("scope", "No adapter has been dispatched")

    ctx = Ctx(game, game/"work", log.run, now, hist, log.raw, log.put, log.blob, pulse, deny)
    if state["approval"] and not state["stop"] and not state["pending"]:
        draft.unchanged(game, hist("ReleaseDraft", state["draft"]), hist, log.raw)
    pending_send = None
    last_day = None
    last_size = 0
    failures = 0
    while True:
        state = hist.state
        if state["stop"]:
            report.render(game, state, tuple(hist.events), hist)
            return log.read("Stop", state["stop"])
        day = report._pacific(now()).date()
        if day != last_day:
            report.render(game, state, tuple(hist.events), hist)
            last_day = day
        asked = None  # A guard can stop the run before this pass chooses any work.
        try:
            if not state["pending"] and not failure:
                pulse()
                _require(_sha(_fingerprint()) == harness, "installation_drift")
            elapsed = int((now()-started).total_seconds())
            if not failure and not state["pending"]:
                _require(elapsed >= state["used"]["elapsedSec"], "clock_rollback")
            if not failure and not pending_send and (elapsed > state["used"]["elapsedSec"] or not last_size
                                                    or state["sequence"] % 20 == 0):
                last_size = max(last_size, state["used"]["storageMiB"], _size(game))
                used = {**state["used"], "storageMiB": last_size, "elapsedSec": max(
                        elapsed, state["used"]["elapsedSec"])}
                if used != state["used"]:
                    log.append("Metered", used)
                    state = hist.state
            if pending_send:
                work = _work("remote", "send", intent=pending_send)
                pending_send = None
            elif failure and (not state["pending"] or failure == "reconciliation_failed"):
                outcome = "CANCELLED" if failure == "cancel" else "BLOCKED"
                work = _halt(ctx, state, failure, outcome)
            elif (folder := safe(game, "loop/adopt", write=True)).is_dir() and machine.adoptable(
                    v := _View(state, hist.events, hist)):
                import build
                log.append("Indexed", build.adopt(ctx, v.source(), folder))
                shutil.rmtree(folder)
                safe(game, _REVIEW, write=True).unlink(missing_ok=True)
                continue
            elif not state["pending"] and not state["approval"] and not safe(game, _REVIEW, write=True).is_file() and machine.finished(
                    _View(state, hist.events, hist)):
                print(f"{_time(now())} every part is on Roblox. The review of the whole game starts with: "
                      f"loop.py review {game.name}", flush=True)
                _rest(game, 3600, pulse)
                continue
            else:
                work = next_work(ctx, state, tuple(hist.events))
            if work.kind == "commit":
                h = dict(work.refs)["body"]
                kw = {}
                if work.name == "IntentSaved" and state["approval"]:
                    draft.unchanged(game, hist("ReleaseDraft", state["draft"]), hist, log.raw)
                if work.name == "Decided" and any(r["data"] == h for _, r in _View(state, hist.events, hist).rows(
                        "Reported", max(0, state["generation"]-1))):
                    kw = _origin(hist("Job", hist.events[state["generation"]-1]["body"]), state["generation"])
                event = log.append(work.name, log.read(_BODY[work.name], h), **kw)
                if work.name == "IntentSaved":
                    pending_send = event["body"]
                    for _, h in work.refs[1:]:  # Uploads that go in the same round
                        log.append(work.name, log.read("Intent", h))
            elif work.kind == "stop":
                if work.name == "AWAITING_APPROVAL":
                    report.render(game, state, tuple(hist.events), hist)
                    draft.unchanged(game, hist("ReleaseDraft", state["draft"]), hist, log.raw)
                log.append("Stopped", log.read("Stop", dict(work.refs)["stop"]))
            elif work.kind == "wait":
                perform(ctx, work)
            else:
                while shutil.disk_usage(game).free < machine._FREE:
                    print(f"{_time(now())} under 5 GB free: waiting for space", flush=True)
                    _pause(15, pulse)
                asked = work
                if (ref := dict(work.refs).get("trial")) and _retry_trial(game, log, ref):
                    continue
                v = _View(state, hist.events, hist)
                _dispatch(ctx, log, v, work, perform)
                if work.kind == "model" or dict(work.refs).get("trial"):
                    failures = 0
                if work.name == "reconcile" and hist.state["pending"]:
                    # Each upload that is still waiting, the oldest last
                    left = [r for _, r in _View(hist.state, hist.events, hist).rows("Reconciled", hist.state["generation"]-1)
                            if r["intent"] in hist.state["pending"]]
                    if not left or any(r["status"] != "pending" for r in left):
                        failure = "reconciliation_failed"
                    else:
                        receipt = left[-1]
                        attempts = [w for _, w in v.rows("Waiting") if w["key"] == receipt["key"]]
                        end = datetime.fromisoformat(attempts[0]["deadline"]) if attempts else min(
                            now()+timedelta(hours=6), datetime.fromisoformat(admission["deadline"]))
                        wake = min(end, now()+timedelta(seconds=min(15, 2*2**min(6, len(attempts)))))
                        _require(wake > now(), "reconciliation_failed")
                        log.append("Waiting", dict(continuation=v.c, key=receipt["key"], attempt=len(attempts)+1,
                            wake=_time(wake), deadline=_time(end), reason=receipt["reason"]))
        except Exception as exc:
            if log._history is None or hist.state["stop"]:
                raise
            code = exc.code if isinstance(exc, Fault) else "adapter_unavailable" if isinstance(
                exc, ImportError) else "internal_" + type(exc).__name__.lower()
            if not asked and code != "cancel":
                traceback.print_exc()  # The loop's own rule or bug, not a job's
            if hist.state["pending"]:
                pending_send = None
                if work.name in ("reconcile", "until") or code == "reconciliation_failed":
                    failure = "reconciliation_failed"
                else:
                    failure = code
            elif failure:
                raise
            elif code == "superseded":
                print(f"{_time(now())} {asked.name} ended: a new version made by hand is waiting", flush=True)
            elif asked and asked.name == "perf" and code in _BEHIND and not hist.state["jobs"]:
                print(f"{_time(now())} the PC is in use: going on without this frame-time run", flush=True)
            elif asked and not hist.state["jobs"] and (
                    delay := _again(asked, code, failures)) is not None:
                print(f"{_time(now())} {asked.name} {code}: trying again in {delay}s", flush=True)
                try:
                    if code not in _DESKTOP or not _desktop(pulse):
                        failures += 1
                        _rest(game, delay, pulse)
                except Fault as halt:
                    failure = halt.code
            else:
                failure = code



def _owner(log: Journal, notes: str | None = None) -> None:
    _require(not os.environ.get("ROBLOX_LOOP_WORKER"), "owner_only")
    state = log.replay()
    hist = log._history
    _require(state["cursor"]["phase"] == "AWAITING_APPROVAL" and state["stop"] and
             not state["approval"] and state["draft"], "owner_review_required")
    run = hist("Run", hist.events[0]["body"])
    _require(run["game"] == log.game.name and draft.harness(hist.events, hist) == _sha(_fingerprint()),
             "installation_drift")
    policy = _policy()
    if notes is not None:
        _clean(notes)
        _require(notes.strip(), "owner_notes")
        log.append("OwnerRevised", dict(draft=state["draft"], notes=notes))
        return
    frozen = hist("ReleaseDraft", state["draft"])
    draft.unchanged(log.game, frozen, hist, log.raw)
    version = frozen["version"]
    _require(safe(log.root, f"releases/{version}/verification.json").read_bytes()
             == canonical(hist("Verification", frozen["verification"])), "draft_changed")
    log.append("OwnerApproved", draft.approval(frozen, state["draft"], policy["owner"]))


def _repair(log: Journal) -> None:
    """Reopen a stopped run on the loop files installed now. The last check goes on record. It decides nothing."""
    import commission
    matrix = commission.LIVE.read_bytes() if commission.LIVE.is_file() else b"{}"
    log.append("Repaired", dict(stop=log._history.state["stop"], harness=log.blob(_fingerprint()),
                                commission=log.blob(matrix)))
    _signal(log.game, log.run).unlink(missing_ok=True)


def persist(game: Path, log: Journal, now: Clock, perform: Callable[[Ctx, Work], None]) -> Doc:
    """Keep going to the owner's review, the release or a cancellation. Any other stop reopens after a pause."""
    tries = before = 0
    loaded = _sha(_fingerprint())

    def pulse() -> None:
        _require(not _signal(game, log.run).exists(), "cancel")

    while True:
        held = log._history.state["stop"]
        stop = log.read("Stop", held) if held else run(game, log, now, perform)
        if stop["outcome"] in ("AWAITING_APPROVAL", "RELEASED_PUBLIC") or stop["outcome"] == "CANCELLED" and not held:
            return stop
        if stop["reasons"] == ["installation_drift"] and not held:
            _repair(log)
            raise Fault("reload", "This process still holds the old code")
        if held:
            _signal(game, log.run).unlink(missing_ok=True)  # The owner asked to continue
        done = sum(e["type"] in ("Reported", "Built", "Measured") or e["type"] == "Reconciled"
                   and log.read("Receipt", e["body"])["status"] == "applied" for e in log._history.events)
        tries = tries+1 if done == before else 0
        before = done
        delay = 0 if held else _HEAL[min(tries, len(_HEAL)-1)]
        print(f"{_time(now())} stopped on {', '.join(stop['reasons'])}: continuing in {delay}s", flush=True)
        try:
            _rest(game, delay, pulse)
        except Fault:
            return dict(stop, outcome="CANCELLED")
        _repair(log)
        if _sha(_fingerprint()) != loaded:
            raise Fault("reload", "This process still holds the old code")


def _slug(value: str) -> str:
    _require(bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", value)) and not os.path.isreserved(value)
             and value not in ("resources", "collect-the-fallen-stars"), "slug")
    return value


def _reservation(slug: str) -> Doc:
    path = safe(_LOCAL, _slug(slug)+".json")
    data = _loads(path.read_bytes())
    _require(data["slug"] == slug and data["hash"] == _sha(data["pitch"].encode()), "reservation")
    validate("Id", data["run"])
    return data


def _reserve(pitch: str) -> tuple[Doc, bool]:
    validate("Text", pitch)
    _clean(pitch)
    _require(pitch.strip() and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in pitch), "pitch")
    base = "-".join(re.findall("[a-z0-9]+", pitch.lower())[:3])[:60].rstrip("-") or "game"
    if os.path.isreserved(base) or base in ("resources", "collect-the-fallen-stars"):
        base = "game-"+base
    for i in range(1, 10001):
        slug = _slug(base if i == 1 else f"{base}-{i}")
        path = safe(_LOCAL, slug+".json", write=True)
        if path.exists():
            previous = _reservation(slug)
            if previous["pitch"] == pitch:
                return previous, False
        elif not (_ROOT/slug).exists():
            record = dict(slug=slug, run=secrets.token_hex(16), pitch=pitch, hash=_sha(pitch.encode()))
            _atomic(path, canonical(record))
            return record, True
    raise Fault("collision", "No available game name")


def _admit(record: Doc, log: Journal, now: Clock) -> None:
    start = now()
    _policy()
    policy = log.blob(_GRANT_PATH.read_bytes())
    _require(policy == _GRANT, "policy", "Policy must retain its exact installed bytes")
    rules = [log.blob((_ROOT/"AGENTS.md").read_bytes())]
    doc = dict(game=record["slug"], pitch=record["pitch"], start=_time(start),
               deadline=_time(start+timedelta(seconds=_LIMITS["wallSec"])), policy=policy,
               harness=log.blob(_fingerprint()), rules=rules, limits=_LIMITS.copy())
    log.append("Admitted", doc)


def _registry(slug: str) -> None:
    # Not in the README, which belongs to the repository. The games do not.
    path = safe(_ROOT, "GAMES.md", write=True)
    link = f"[{slug}]({slug}/README.md)"
    text = path.read_bytes() if path.is_file() else b"# Games on this PC"
    if link.encode() not in text:
        _atomic(path, text.rstrip() + ("\n\n- "+link+"\n").encode())


def _commission(live: bool, skip=(), only=(), resume=False) -> int:
    import commission
    return commission.run(live, skip, only, resume)


def _building(scope: dict[str, Any]) -> bool:
    """Whether main() failed after it had opened a build, rather than on its arguments."""
    return "log" in scope and scope["args"].cmd in ("pitch", "resume")


def supervise(argv: list[str]) -> int:
    """Start the build again on the installed files whenever its process fails or its code changed."""
    code = main(argv)
    if os.environ.get("ROBLOX_LOOP_CHILD") or code != _AGAIN:
        return code
    slug = argv[1] if argv[0] == "resume" else _reserve(argv[1])[0]["slug"]
    while code not in (0, 4):
        time.sleep(2)
        code = subprocess.call([sys.executable, "-B", str(_HOME/"loop.py"), "resume", slug],
                               env=dict(os.environ, ROBLOX_LOOP_CHILD="1"))
    return code


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise Fault("arguments", "Invalid command or arguments")


def main(argv: list[str]) -> int:
    parser = _Parser(allow_abbrev=False)
    commands = parser.add_subparsers(dest="cmd", required=True)
    pitch = commands.add_parser("pitch", allow_abbrev=False)
    pitch.add_argument("pitch")
    pitch.add_argument("--reference", help="A text file on what was seen in the games this one follows")
    for cmd in ("resume", "status", "cancel", "review", "approve", "revise"):
        sub = commands.add_parser(cmd, allow_abbrev=False)
        sub.add_argument("slug")
        if cmd == "revise":
            sub.add_argument("notes")
        if cmd == "status":
            sub.add_argument("--json", action="store_true")
    qualify = commands.add_parser("commission", allow_abbrev=False)
    qualify.add_argument("--live", action="store_true")
    selection = qualify.add_mutually_exclusive_group()
    for option in ("--skip", "--only"):
        selection.add_argument(option, action="append", default=[], metavar="STEP",
                               help="Live step or group (media, studio). Repeat for more steps.")
    selection.add_argument("--resume", action="store_true",
                           help="Rerun only what the last live run did not pass. Refused if any source changed.")
    try:
        args = parser.parse_args(argv)
        owner_command = args.cmd in ("approve", "revise")
        if owner_command:
            _require(not os.environ.get("ROBLOX_LOOP_WORKER"), "owner_only")
        if args.cmd in ("status", "cancel", "review"):
            record = _reservation(args.slug)
            game = safe(_ROOT, args.slug)
            if args.cmd == "review":
                _atomic(safe(game, _REVIEW, write=True), b"asked")
                print("Acknowledged", args.slug)
                return 0
            with Journal(game, record["run"], _now, readonly=True) as log:
                state = log.replay()
                if args.cmd == "cancel":
                    if not state["stop"]:
                        _atomic(_signal(game, log.run), b"cancel")
                    print("Acknowledged", args.slug)
                else:
                    print(canonical(state).decode() if args.json else
                          report._status(state, tuple(log._history.events), log._history))
                return 0
        local = _HOME/".runs" if args.cmd=="commission" and not args.live else _LOCAL
        local.mkdir(exist_ok=True, parents=True)
        with _Lock(safe(local, "machine.lock", write=True)):
            if args.cmd == "commission":
                return _commission(args.live, args.skip, args.only, args.resume)
            if args.cmd == "pitch":
                sheet = Path(args.reference).read_bytes() if args.reference else b""
                _clean(sheet.decode("utf-8"))
                record, fresh = _reserve(args.pitch)
            else:
                record, fresh = _reservation(args.slug), False
            game = safe(_ROOT, record["slug"], write=True)
            if owner_command:
                _require(game.exists() and safe(game, "loop/events.jsonl").is_file(), "owner_review_required")
            if not game.exists():
                game.mkdir()
            elif fresh or (not (game/"loop"/"events.jsonl").exists() and any(game.iterdir())):
                raise Fault("existing_game", "Cannot adopt an existing game")
            if fresh and args.cmd == "pitch" and sheet:
                _atomic(safe(game, "reference.md", write=True), sheet)
            with Journal(game, record["run"], _now) as log:
                if owner_command:
                    _owner(log, getattr(args, "notes", None))
                elif not log._scan().state:
                    _admit(record, log, _now)
                elif args.cmd == "pitch" and not fresh:
                    state = log.replay()
                    print(report._status(state, tuple(log._history.events), log._history))
                    return _CODES[log.read("Stop", state["stop"])["outcome"]] if state["stop"] else 0
                if not owner_command:
                    _registry(game.name)
                print(game.name, log.run, game/"loop"/"STATUS.md", flush=True)
                stop = persist(game, log, _now, perform)
                print(report._status(log._history.state, tuple(log._history.events), log._history))
                return _CODES[stop["outcome"]]
    except Fault as exc:
        if "args" in locals() and args.cmd == "approve":
            print(exc.code, "Approval refused. Re-review the verified RC and RELEASE_DRAFT.md.", file=sys.stderr)
            return 2
        print(exc.code, file=sys.stderr, flush=True)
        return _AGAIN if _building(locals()) else 2 if exc.code == "locked" else 5
    except Exception:
        print("bootstrap_failure", file=sys.stderr)
        if _building(locals()):
            traceback.print_exc()
            return _AGAIN
        return 5


if __name__ == "__main__":
    raise SystemExit(supervise(sys.argv[1:]))

