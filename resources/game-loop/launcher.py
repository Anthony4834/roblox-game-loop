"""Job-scoped CLI and broker. No ambient CLI discovery, shell, login file or fallback.
See design/V1_PLAN.md and design/interface-issues/C-core-seams.md.
"""
from __future__ import annotations

import base64
import os
import importlib.util
import linecache
import secrets
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from contracts import (OPUS, Ctx, Doc, Fault, Hash, Tool, _HOME, _clean, _loads, _require, _settled, _sha,
                       canonical, safe, validate)
from journal import _atomic, _time

_NAMES = {
    "evidence.suite":"content", "evidence.read": "id", "sources.search": "query", "sources.read": "id",
    "graph.search_graph": "name_pattern", "graph.trace_path": "function_name direction",
    "graph.get_code_snippet": "qualified_name", "graph.query_graph": "query",
    "text.read": "path", "text.edit": "path action before content", "build.run": "name",
    "blender.get_scene_info": "", "blender.get_object_info": "object_name", "art.render": "inputs", "art.draw": "inputs", "sound.render": "inputs", "media.frame": "handle",
    "media.listen": "handle", "play.observe": "", "play.choice": "choice", "play.finish": "",
    "play.act": "frame kind code x y ms phase",
}
_LIBRARY = {"sound_library." + name for name in ("browse_sounds", "search_sounds", "get_sound",
                                                 "play_sound", "download_sound")}


def _media(name: str) -> Any:
    _require(name in ("media_review", "audio_gate"), "import")
    key = "loop_" + name
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, safe(_HOME, "mcp/"+name+".py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(key, None)
            raise
    return sys.modules[key]


def _group(name: str) -> str:
    return {"blender": "art", "sound_library": "library", "sound": "render"}.get(name.split(".")[0], name.split(".")[0])


def _block(value: object) -> list[Doc]:
    return [dict(type="text", text=canonical(value).decode())]


def _shaped(kind: str, args: Doc) -> None:
    try:
        validate(kind, args)
    except Fault as err:
        raise Fault("tool_schema", err.detail) from None


def _text(ctx: Ctx, job: Doc, name: str, args: Doc) -> list[Doc]:
    task, path = job["task"], args["path"]
    if name == "text.read" and task["role"] in ("builder", "sound") and path not in task["write"]:
        import machine
        sha = machine.readable(ctx.read, tuple(ctx.read.events), job["base"], job["spec"]).get(path)
        _require(sha, "text_scope")
        data = ctx.raw(sha)
        _require(len(data) <= 131072, "text_size")
        _clean(data.decode())
        return _block(dict(content=data.decode(), sha=sha))
    _require(path in task["write"] and path.startswith(("src/", "art/", "sound/", "listing/"))
             and (path.endswith((".luau", ".json", ".txt", ".md")) or task["role"] == "art" and path.endswith("/make.py")), "text_scope")
    file = safe(ctx.work, path, write=name == "text.edit")
    old = file.read_bytes() if file.exists() else None
    before = _sha(old) if old is not None else None
    if name == "text.read":
        _require(old is not None and len(old) <= 131072, "text_size")
        value = old.decode()
        _clean(value)
        return _block(dict(content=value, sha=before))
    _shaped("Edit", args)
    _require(args["before"] == before and (old is None) == (args["action"] == "create"), "edit_base")
    if args["action"] == "delete":
        _require(args["content"] is None, "delete")
        file.unlink()
        return _block(None)
    _require(args["content"], "edit_content")
    file.parent.mkdir(parents=True, exist_ok=True)
    _atomic(file, args["content"].encode())
    return _block(_sha(file.read_bytes()))


def _brief_doc(doc: Doc, most: int = 120000) -> Doc:
    """A record small enough for one tool result. Whole when it fits, else with its longest texts shortened."""
    def cut(x: Any, n: int) -> Any:
        if isinstance(x, dict):
            return {k: cut(y, n) for k, y in x.items()}
        if isinstance(x, list):
            return [cut(y, n) for y in x]
        return x if not isinstance(x, str) or len(x) <= n else f"{x[:n]} [shortened, {len(x)} characters in all]"
    size, short = 1 << 20, doc
    while len(_block(short)[0]["text"]) > most and size > 200:
        size //= 2
        short = cut(doc, size)
    return short


def bind(ctx: Ctx, job: Doc, handlers: dict[str, Tool]) -> Tool:
    import roles
    validate("Job", job)
    task = job["task"]
    role = task["role"]
    policy = roles.profile(role)
    allowed = set(task["tools"]) & set(policy.tools)
    remaining = job["tools"]
    refusals = 0
    receipts: list[Doc] = []
    calls = []
    closed = choice = False
    actions = 0
    excerpts = {Path(f["path"]).stem: f for f in ctx.read("Manifest", job["packet"])["files"]
                if f["path"].endswith(".json")}

    def invoke(name: str, args: Doc) -> list[Doc]:
        nonlocal remaining, refusals, closed, choice, actions
        ctx.pulse()
        _require(not closed and refusals < 10 and ctx.now() <= datetime.fromisoformat(job["deadline"]),
                 "tool_closed")
        if remaining <= 0:
            refusals += 1
            raise Fault("tool_budget", "No tool calls left. Return your result now from what you have. "
                        "Record anything unfinished as unknown")
        _require((name in _NAMES or name in _LIBRARY) and (_group(name) in allowed or name in allowed)
                 and (name not in _LIBRARY or role in ("sound", "probe")), "tool_denied")
        _clean(canonical(args).decode())
        _require(type(args) is dict and len(canonical(args)) <= 131072, "tool_args")
        if name in _NAMES:
            _require(set(args) == set(_NAMES[name].split()), "tool_keys")
            if name not in ("text.edit", "play.act"):
                _require(all(type(x) is str and x for x in args.values()), "tool_values")
        if name == "play.act":
            _shaped("Control", args)
            _require(args["ms"] <= 2000, "control")
        if name == "play.choice":
            _require(not choice and actions >= 2 and args["choice"] in ("continue", "quit"), "choice")
        if name == "play.finish":
            _require(choice or role == "research", "early_finish")
        if name == "build.run":
            _require(args["name"] in ("rojo", "lune", "luau-analyze", "Test-Game.ps1"), "recipe")
        if name == "sound_library.play_sound":
            _require(args.get("output") == "inline", "library_output")
        if name == "sound_library.download_sound":
            _require(not set(args) - {"sound_id"}, "download_path")
        if role == "probe":
            _require(not receipts or receipts[0]["mime"] == ("image/png" if name == "media.frame"
                     else "audio/wav"), "channel")
            _require(name in ("media.listen", "media.frame", "sound_library.play_sound"), "channel")
        if name == "evidence.read":
            _require(args["id"] in excerpts, "unissued")
        elif not name.startswith("text."):
            _require(name in handlers, "unavailable_tool")
        remaining -= 1
        # The pump consumes this internal admission before returning to the handler.
        ctx.emit("Metered", {"job": job["id"], "tool": name})
        calls.append(dict(name=name, args=_sha(canonical(args)), at=_time(ctx.now())))
        if name == "evidence.read":
            result = _block(_brief_doc(_loads(ctx.raw(excerpts[args["id"]]["sha"]))))
        elif name.startswith("text."):
            result = _text(ctx, job, name, args)
        else:
            result = handlers[name](name, args)
        ctx.pulse()
        _require(isinstance(result, list) and result and len(result) <= 16, "tool_result")
        inline = name in ("media.listen", "media.frame", "sound_library.play_sound")
        for block in result:
            if block.get("type") == "text":
                _require(not inline and set(block) == {"type", "text"} and len(block["text"]) <= 131072,
                         "tool_content")
                _clean(block["text"])
                continue
            mime = block.get("mimeType")
            _require((inline or name in ("play.observe", "play.act")) and
                     set(block) == {"type", "mimeType", "data"} and
                     (block["type"], mime) in (("image", "image/png"), ("audio", "audio/wav"))
                     and len(block["data"]) <= 32*1024**2, "media_content")
            if inline:
                _require(len(result) == 1 and mime == ("image/png" if name == "media.frame" else "audio/wav"),
                         "media_channel")
            try:
                data = base64.b64decode(block["data"], validate=True)
            except ValueError:
                raise Fault("base64", "Malformed media") from None
            _require(data, "empty_media")
            receipts.append(dict(handle=args.get("handle", args.get("sound_id", args.get("frame", "viewport"))),
                                 mime=mime, sha=ctx.blob(data), bytes=len(data), job=job["id"], at=_time(ctx.now())))
        actions += int(name == "play.act")
        choice |= name == "play.choice"
        closed |= name == "play.finish"
        if not inline and not closed and (remaining <= 10 or remaining in (60, 30, 20)):
            left = f"{remaining} tool calls left in this job."
            if role == "play":
                left += " Call play.finish before they run out."
            result = [*result, dict(type="text", text=left)]
        return result
    invoke.names = {n for n in set(handlers) | {"text.read","text.edit","evidence.read"}
                    if _group(n) in allowed}
    invoke.calls = calls
    invoke.receipts = receipts
    invoke.finished = lambda: closed
    return invoke


def _installed(role: str, ctx: Ctx | None = None) -> Doc:
    """The installed client's proof of its model. A job makes a missing one with one short call."""
    import roles, runtime
    opus = roles.profile(role).model == OPUS
    try:
        return runtime.installed(opus)
    except Fault as exc:
        if not ctx or exc.code != "commission_route_required":
            raise
        root = safe(ctx.game, f"loop/quarantine/route-{secrets.token_hex(6)}/work", write=True)
        root.mkdir(parents=True)
        runtime.qualify(replace(ctx, work=root), opus)
        return runtime.installed(opus)


def qualify(ctx: Ctx, role: str) -> Doc:
    import roles
    roles.profile(role)
    ctx.pulse()
    try:
        record = _installed(role)
        return dict(id=role, gate="route", result="pass", version=record["profile"]["version"],
                    evidence=[ctx.blob(canonical(record))], note=record["proof"]["effortEvidence"])
    except Fault as e:
        return dict(id=role, gate="route", result="unknown", version="unqualified", evidence=[], note=e.code)


def _proof(job: Doc, runtime: Doc, exe: Hash, argv: list[str], config: Hash) -> Doc:
    _require(runtime.get("job") == job["id"] and runtime.get("exe") == exe and
             runtime.get("argv") == _sha(canonical(argv)) and runtime.get("config") == config and
             runtime.get("fallback") is False and runtime.get("complete") is True
             and runtime.get("tools") == [] and runtime.get("isolated") is True, "attestation")
    expected = dict(model=job["model"], effort=job["effort"],
                    provider="anthropic" if job["model"] == OPUS else "openai")
    _require(runtime.get("calls") and all(
             c == expected for c in runtime["calls"]), "effective_route")
    return {k: runtime[k] for k in ("job", "exe", "argv", "config", "calls", "tools")}


def _parse(job: Doc, data: bytes, finished: bool) -> Doc:
    _require(len(data) <= 2**20, "output_size")
    value = _loads(data)
    if job["model"] == OPUS:
        _require(isinstance(value, dict) and value.get("is_error") is False
                 and isinstance(value.get("structured_output"), dict), "claude_result")
        value = value["structured_output"]
    if job["output"] == "Play":
        _require(finished and type(value) is dict and set(value) == {"response"}
                 and type(value["response"]) is str, "play_envelope")
        value = _loads(value["response"].encode())
    _clean(canonical(value).decode())
    value = validate(job["output"], value)
    if job["output"] == "Play":  # Each total is a count of the tester's own passes, so nobody has to add it up
        for total, letter in (("smooth", "S"), ("engaging", "E")):
            value[total] = len({f["criterion"] for f in value["findings"] if f["result"] == "pass"}
                               & {letter+n for n in "1234"})
    return value


_TURNS = 3
# Refused outright. An attempt to release early or spend, a leak and a spent budget are not slips to correct.
_FINAL = {"secret"}  # Never store or repeat it. A new job starts instead.


def _refusal(exc: Fault, job: Doc, raw: bytes, over: bool) -> str:
    """Tell the author which rule refused the answer. Testers never see thresholds, so theirs has no rule text."""
    frame = next(f for f in reversed(traceback.extract_tb(exc.__traceback__)) if f.name not in ("_need", "_require"))
    rule = " ".join(linecache.getline(frame.filename, n).strip() for n in range(frame.lineno, frame.end_lineno+1))
    try:
        value = _loads(raw)
        answer = canonical(value["structured_output"] if job["model"] == OPUS else value).decode()
        _clean(answer)
    except (Fault, KeyError, TypeError, ValueError):
        answer = "unreadable"
    text = ("\n\nYour previous answer to this job was refused and nothing was recorded. Reason " + exc.code +
            (" " + exc.detail if exc.code == "schema" or job["task"]["role"] != "play" else "") + ".")
    if job["task"]["role"] != "play":
        text += " Rule " + rule
    elif exc.code != "schema":
        text += " The report contradicts itself or the recorded session."
    if over:
        text += " The play session is over. Call no tools."
    return (text + "\nReturn the complete corrected answer. Fix what broke the rule. Never change an observation, "
            "time, measurement or score to get past a rule. If the evidence does not support a claim or a pass, "
            "withdraw it.\nPrevious answer, as data\n" + answer[:200000] + "\n")


def execute(ctx: Ctx, job: Doc, prompt: str, tool: Tool,
            check: Callable[[Doc], None] | None = None) -> tuple[Doc, Doc | None, Doc | None]:
    import roles
    validate("Job", job)
    role = job["task"]["role"]
    profile = roles.profile(role)
    _require(profile.model == job["model"] and profile.effort == job["effort"]
             and job["output"] in profile.outputs and ctx.raw(job["prompt"]) == prompt.encode(), "profile")
    _clean(prompt)
    ctx.pulse()
    import runtime
    inst = _installed(role, ctx)["profile"]
    schema = ctx.raw(job["schema"])
    if role == "play":
        _require(schema == canonical(roles._BLIND), "play_schema")
    _atomic(safe(ctx.work.parent, "packet.md", write=True), prompt.encode())
    start = time.monotonic()
    ask, refused = prompt, []
    for turn in range(1, _TURNS+1):
        proof, raw = runtime.launch(ctx, inst, ask, schema, tool, job["id"])
        try:
            payload = _parse(job, raw, tool.finished())
            if check:
                check(payload)
            break
        except Fault as exc:
            if role == "probe" or exc.code in _FINAL:
                raise
            if turn == _TURNS:
                raise Fault("refused." + exc.code, "Answer still refused after corrections") from None
            print(f"{_time(ctx.now())} {role} answer refused: {exc.code}", flush=True)
            refused.append(dict(code=exc.code, answer=ctx.blob(raw), proof=ctx.blob(canonical(proof))))
            ask = prompt + _refusal(exc, job, raw, tool.finished())
            for name in ("result.json", "provider"):
                old = safe(ctx.work.parent, name, write=True)
                if old.exists():
                    _settled(lambda: old.rename(old.with_name(f"refused-{turn}-{name}")))
    if refused:
        proof["refused"] = refused
    proof.update(calls=tool.calls, receipts=tool.receipts, payload=_sha(canonical(payload)),
                 packet=job["packet"], fence=ctx.read.state["generation"])
    route = dict(job=job["id"], model=job["model"], effort=job["effort"], cli=inst["version"],
                 config=ctx.blob(canonical(inst)), verified=True, exit=0, usedTools=len(tool.calls),
                 elapsedMs=int(1000*(time.monotonic()-start)), note=proof["effortEvidence"],
                 attestation=ctx.blob(canonical(proof)))
    return validate("Route", route), payload, None
