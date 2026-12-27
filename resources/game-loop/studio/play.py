"""Trusted Studio broker. Only the four play.* verbs reach the player callback.

No Codex configuration is read or written here. launcher.py owns per-job -c
mcp_servers overrides for the mediated play tools. Raw Studio stdio stays here.
See design/interface-issues/S-studio-seams.md for the v1 evidence vocabulary.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import queue
import re
import secrets
import subprocess
import tempfile
import threading
import time
import traceback
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from jsonschema import Draft202012Validator
from PIL import Image

from contracts import Ctx, Doc, Fault, Hash, Tool, canonical, safe, validate
from machine import frame_ok
from studio import capture, guard

_DIR = Path(__file__).resolve().parent
_TOOLS = _DIR.parents[1] / "tools"
_KEYS = ("W", "A", "S", "D", "E", "F", "Q", "R", "Space", "One", "Two", "Three", "Four")
_CODES = {"key": _KEYS, "button": ("MouseButton1", "MouseButton2"), "touch": ("1", "2")}
_VERBS = ("key", "button", "move", "look", "touch")
_STATS = ("p50", "p95", "p99", "max")
_UNITS = {"frame": "ms", "memory": "MiB", "cpu": "ms", "gpu": "ms",
          "draws": "calls", "triangles": "triangles", "script": "ms"}


def _need(ok: object, code: str) -> None:
    if not ok:
        raise Fault(code, "Studio trial rejected")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(data: str | bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> Doc:
        row = dict(pairs)
        _need(len(row) == len(pairs), "studio_duplicate")
        return row
    try:
        obj = json.loads(data, object_pairs_hook=unique)
        canonical(obj)
        return obj
    except (ValueError, RecursionError, OverflowError):
        raise Fault("studio_json", "Malformed Studio record") from None


def _bytes(ctx: Ctx, digest: str) -> bytes:
    raw = ctx.raw(digest)
    _need(_sha(raw) == digest, "studio_hash")
    return raw


def _profile(ctx: Ctx, trial: Doc) -> Doc:
    validate("Trial", trial)
    _need(0 < trial["durationMs"] <= 1_680_000 and type(trial["durationMs"]) is int, "trial_time")
    fixture = _bytes(ctx, trial["fixture"])
    if hasattr(ctx.read,"events") and trial["mode"]!="reference":
        files = ctx.read("Manifest",trial["fixture"])["files"]
        _need(len(files)==1 and files[0]["path"]=="studio.json","fixture")
        doc = ctx.read("Fixture",files[0]["sha"])
        _need(all(doc[k]==trial[k] for k in ("build","profile","mode","seed","repeat"))
              and doc["assertions"]==trial["expected"],"fixture")
    if trial["mode"] == "reference":
        _need(trial["spec"] is None, "reference_scope")
        _need(hasattr(ctx.read,"events") and trial["profile"]=="beacon" and any(
            cap["id"]=="live" and cap["result"]=="pass" and cap["evidence"]==[trial["fixture"],trial["build"]]
            for event in ctx.read.events if event["type"]=="Probed" and event["actor"]=="runner"
            for cap in ctx.read("Preflight",event["body"])["capabilities"]), "reference_unqualified")
        return validate("Profile",dict(id="beacon",clients=1,device="desktop",graphics="auto",environment="Studio",
               resolution="native",network="local",save="fresh",route="beacon",input="keyboard",seeds=[7],repetitions=1))
    _need(trial["spec"] and ctx.read("Build", trial["build"])["spec"] == trial["spec"], "studio_build")
    profiles = [p for p in ctx.read("Spec", trial["spec"])["profiles"] if p["id"] == trial["profile"]]
    _need(len(profiles) == 1, "studio_profile")
    profile = validate("Profile", profiles[0])
    _need(profile["clients"] in (1, 2) and trial["seed"] in profile["seeds"], "studio_profile")
    _need(trial["mode"] == "scripted" or profile["clients"] == 1, "pair_mode")
    _need((trial["mode"] == "explore") == bool(trial["persona"]), "trial_persona")
    if trial["persona"] == "mobile":
        _need("touch" in profile["input"].lower(), "touch_profile")
    return profile


def _clean(ctx: Ctx, trial: Doc) -> bytes:
    if trial["mode"]=="reference":
        file,=ctx.read("Manifest",trial["build"])["files"]
        _need(file["path"]=="beacon.rbxl","reference_scope")
    else:
        file = ctx.read("Build", trial["build"])["clean"]
    raw = _bytes(ctx, file["sha"])
    _need(raw.startswith(b"<roblox!\x89\xff\r\n\x1a\n") and len(raw) == file["bytes"], "clean_rbxl")
    return raw


def _file(ctx: Ctx, path: str, data: bytes, media: str) -> Doc:
    return dict(path=path, sha=ctx.blob(data), bytes=len(data), media=media)


def _tile(nonce: str) -> tuple[int, int]:
    return 680 + int(nonce[:2], 16) % 80, 515 + int(nonce[2:4], 16) % 100


def inject(ctx: Ctx, trial: Doc) -> tuple[Hash, Hash]:
    _need(trial.get("mode") != "clean", "clean_injection")
    profile = _profile(ctx, trial)
    binary = _clean(ctx, trial)
    # Do not expose goals, persona, expected solutions or any job text in the place.
    nonce = secrets.token_hex(16)
    width, height = _tile(nonce)
    config = canonical(dict(id=trial["id"], nonce=nonce, clients=profile["clients"],
                            tileWidth=width, tileHeight=height,
                            mode=trial["mode"], durationMs=trial["durationMs"], seed=trial["seed"],
                            fixture=trial["fixture"], build=trial["build"], repeat=trial["repeat"],
                            phone="touch" in profile["input"].lower(),
                            variant=trial["seed"] if profile["id"] == "variants" else 0))
    ctx.pulse()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean, info, probe = (root / s for s in ("clean.rbxl", "trial.json", "probe.rbxl"))
            clean.write_bytes(binary)
            info.write_bytes(config)
            result = subprocess.run([_TOOLS / "lune.exe", "run", _DIR / "driver.luau", clean, info, probe],
                                    cwd=root, env=guard._environment(root), timeout=60,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            _need(result.returncode == 0 and probe.is_file() and clean.read_bytes() == binary, "studio_delta")
            derivative = probe.read_bytes()
    except (OSError, subprocess.SubprocessError):
        raise Fault("studio_injection", "Lune could not build the diagnostic copy") from None
    ctx.pulse()
    _need(binary != derivative, "studio_delta")
    sources = re.findall(rb"\[==\[(.*?)\]==\]", (_DIR / "driver.luau").read_bytes(), re.S)
    _need(len(sources) == 2, "studio_sources")
    files = [_file(ctx, "ReplicatedStorage/LoopTrial.json", config, "application/json"),
             _file(ctx, "ReplicatedStorage/LoopWire", b"RemoteEvent", "text/plain"),
             _file(ctx, "ServerScriptService/LoopServer.server.luau", sources[0], "text/x-luau"),
             _file(ctx, "StarterPlayer/StarterPlayerScripts/LoopClient.client.luau", sources[1], "text/x-luau")]
    if profile["id"] == "variants":
        files.append(_file(ctx, "ReplicatedStorage/LoopVariant", str(trial["seed"]).encode(), "text/plain"))
    return ctx.blob(derivative), ctx.put("Manifest", dict(kind="change", files=files))


def metrics(samples: tuple[Doc, ...], profile: Doc) -> tuple[Doc, ...]:
    """Per signal and phase. No averaging between runs, no dropped warm-up frames."""
    validate("Profile", profile)
    series: dict[tuple[str, str], list[float]] = defaultdict(list)
    units: dict[str, str] = {}
    last: dict[str, tuple[int, int]] = {}
    for sample in samples:
        validate("Sample", sample)
        name, phase, unit = (sample[k] for k in ("name", "phase", "unit"))
        value = sample["value"]
        _need(math.isfinite(value) and (name not in _UNITS or value >= 0)
              and (name != "frame" or value > 0), "metric_value")
        _need(units.setdefault(name, _UNITS.get(name, unit)) == unit, "metric_unit")
        wall, game = sample["wallMs"], sample["gameMs"]
        a, b = last.get(name, (0, 0))
        _need(wall >= a and game >= b, "metric_clock")
        last[name] = wall, game
        series[phase, name].append(value)
    rows = []
    for (phase, name), values in sorted(series.items()):
        values.sort()
        n = len(values)
        for pct, label in zip((50, 95, 99, 100), _STATS):
            rows.append(dict(name=f"{name}.{label}", phase=phase, unit=units[name],
                             n=n, value=values[(pct * n + 99) // 100 - 1]))
        if name == "frame":
            if phase == "join":
                rows.append(dict(name="frame.ge100", phase=phase, unit="frames", n=n,
                                 value=sum(v>=100 for v in values)))
                rows.append(dict(name="frame.joinMs", phase=phase, unit="ms", n=n,
                                 value=max(r["wallMs"] for r in samples if r["phase"]==phase and r["name"]==name)))
            for label, count in (("over16_67", sum(v > 16.67 for v in values)),
                                 ("ge25", sum(v >= 25 for v in values))):
                rows.append(dict(name=f"frame.{label}", phase=phase, unit="frames", n=n, value=count))
    return tuple(validate("Metric", row) for row in rows)


def _budget(rows: tuple[Doc, ...]) -> str:
    frames = [row for row in rows if row["name"].startswith("frame.")]
    if not frames:
        return "missing_frames"
    for row in frames:
        if not frame_ok(row):
            return row["name"]
    return ""


def _samples(chunks: list[Doc]) -> tuple[Doc, ...]:
    result = []
    for chunk in chunks:
        for row in chunk["rows"]:
            _need(len(row) == 11 and row[-2] is True, "perf_background")
            phase, ms, *values = row[:-2]
            _need(phase in ("join", "idle", "active", "transition", "soak"), "perf_phase")
            for (name, unit), value in zip(_UNITS.items(), values, strict=True):
                if name == "script" and value == -1:
                    continue  # Missing script time stays missing. Never substitute CPU or Heartbeat.
                result.append(capture._sample(row[-1], ms, name, value, unit, phase))
    return tuple(result)


def _receipt(data: bytes, trial: Doc, nonce: str, clients: int,
             server: str) -> tuple[Doc, tuple[Doc, ...]]:
    chunks: list[Doc] = []
    results = []
    for line in data.splitlines():
        if line.startswith(b"LOOP_SAMPLE "):
            chunk = _json(line.split(b"LOOP_SAMPLE ", 1)[1])
            _need(chunk["nonce"] == nonce and chunk["seq"] == len(chunks) + 1, "sample_sequence")
            chunks.append(chunk)
        elif line.startswith(b"LOOP_END "):
            results.append(_json(line.split(b"LOOP_END ", 1)[1]))
    _need(len(results) == 1, "end_test")
    result = results[0]
    _need(result.get("ended") is True and result.get("success") is True, "end_test")
    _need(result.get("trial") == trial["id"] and result.get("nonce") == nonce, "studio_nonce")
    _need(result.get("fixture") == trial["fixture"] and result.get("build") == trial["build"], "studio_fixture")
    _need(server and result.get("server") == server, "studio_server")
    views = result["views"]
    _need(len(views) == clients and {v["client"] for v in views} == {f"c{i+1}" for i in range(clients)}
          and len({v["uid"] for v in views}) == clients, "client_views")
    for view in views:
        _need(view["server"] == server and view["nonce"] == nonce, "studio_server")
        _need(view["ready"] is True and view["finished"] is True and view["actions"] > 0
              and view["state"]["held"] == 0, "client_handshake")
        _need(view["state"]["altered"] is False, "altered_camera")
    _need(len(chunks) == result["chunks"] and bool(chunks) == (trial["mode"] == "perf"), "sample_count")
    return result, _samples(chunks)


def _control(args: Doc, frame: str | None, held: set[tuple[str, str]], touch: bool) -> None:
    validate("Control", args)
    _need(frame and args["frame"] == frame, "control_frame")
    kind, code, phase = args["kind"], args["code"], args["phase"]
    x, y, ms = args["x"], args["y"], args["ms"]
    _need(type(ms) is int and 0 <= ms <= 2000
          and (not ms or phase == "pulse" or kind == "wait"), "control_duration")
    if kind in ("wait", "stop"):
        _need(phase == "none" and x is y is code is None and (kind == "wait" or not ms), "control_shape")
        return
    _need(not touch or kind == "touch", "touch_only")
    if kind in _CODES:
        _need(code in _CODES[kind], "control_code")
        _need(phase in ("down", "up", "pulse") or (kind == "touch" and phase == "move"), "control_phase")
        _need(((kind, code) in held) == (phase in ("up", "move")), "control_held")
    else:
        _need(code is None and phase == "move", "control_phase")
    if kind == "key":
        _need(x is y is None, "control_shape")
    else:
        lo, hi = (-512, 512) if kind == "look" else (0, 1)
        _need(all(type(v) in (int, float) and math.isfinite(v) and lo <= v <= hi for v in (x, y)),
              "control_bounds")


def _event(kind: str, state: Doc) -> Doc:
    """The event an input caused. Pointer movement may follow a click, so presses keep their own."""
    return kind in ("key", "button") and state.get("press") or state


def _effect(control: Doc, before: Doc, after: Doc) -> bool:
    _need(not after["altered"] and before["camera"] == after["camera"], "altered_camera")
    kind = control["kind"]
    code = {"touch": "Touch", "move": "MouseMovement", "look": "MouseMovement"}.get(kind, control["code"])
    got = _event(kind, after)
    _need(got["serial"] > before["serial"] and got["code"] == code and after["ms"] > before["ms"]
          and before["ms"] <= got["eventMs"] <= after["ms"], "input_receipt")
    _need(kind != "touch" or after["touch"] is True, "touch_receipt")
    phase = control["phase"]
    _need(got["edge"] == phase and after["held"] == before["held"] +
          {"up": -1, "down": 1, "move": 0}[phase], "input_release")
    return (math.dist(before["pos"], after["pos"]) > .05 or
            math.dist(before["look"], after["look"]) > .001 or before["lights"] != after["lights"])


def _text(data: Doc) -> Doc:
    return dict(type="text", text=canonical(data).decode())


_LAUNCHER = "f549373cdd6a378b5e6206855ef9e436d1966a5a79696a8d90d92d3b8c76c273"


def _installation() -> tuple[Path, Path]:
    # Use the installed launcher's primary version. No registry or newest-file fallback.
    base = Path(os.environ["LOCALAPPDATA"]) / "Roblox"
    bat = safe(base, "mcp.bat")
    launcher = bat.read_bytes()
    match = re.search(rb'(?i)if exist "([^"\r\n]+\\StudioMCP\.exe)"', launcher)
    _need(match, "mcp_launcher")
    assert match
    # Studio writes its own folder into this file, so it differs per user and per update. The rest never does.
    _need(_sha(launcher.replace(match[1], b"@")) == _LAUNCHER, "mcp_launcher_changed")
    mcp = Path(os.fsdecode(match[1]))
    _need(mcp.parent.parent == base / "Versions" and re.fullmatch(r"version-[0-9a-f]+", mcp.parent.name),
          "mcp_path")
    safe(base, f"Versions/{mcp.parent.name}/StudioMCP.exe")
    return safe(mcp.parent, "RobloxStudioBeta.exe"), bat


def _fingerprint(exe: Path, bat: Path) -> Doc:
    files = (exe, bat, exe.with_name("StudioMCP.exe"), _DIR / "driver.luau",
             _DIR / "start.luau", _DIR / "listen.cpp", capture._LISTENER,
             _DIR / "play.py", _DIR / "guard.py", _DIR / "capture.py")
    return {p.name: _sha(p.read_bytes()) if p.exists() else None for p in files}


# Static dispatch table, created once over broker constants. No Control, job text or
# runtime value is ever interpolated into executable Luau. No generic execution verb.
_PORT = {
    name: 'return game:GetService("HttpService"):JSONEncode(game.ServerStorage:WaitForChild("LoopPort",8):Invoke('
          + json.dumps(name) + '))'
    for name in ("peek", "begin", "final", "finish", "send", "release", "first", "second",
                 *"0123456789abcdef")
}
# The start script can lag the MCP connection. An empty nonce means it has not run yet.
_ARM = """local arm = game.ServerStorage:WaitForChild("LoopArm",2)
return game:GetService("HttpService"):JSONEncode({nonce=arm and arm:Invoke() or ""})"""
# Profiling runs only AFTER the unprofiled PreRender window has been sealed.
# Sum each root once. Descendants and function totals double-count work.
_PROFILE = """
local profiler = game:GetService("ScriptProfilerService")
local player = game.Players.LocalPlayer
local run = game:GetService("RunService")
local http = game:GetService("HttpService")
local cfg = http:JSONDecode(game.ReplicatedStorage.LoopTrial.Value)
assert(run:IsStudio() and game.PlaceId == 0 and cfg.mode == "perf")
local data, rows = nil, {}
local listener = profiler.OnNewData:Connect(function(who, text)
    if who == player then data = text end
end)
local untilTime = os.clock()+8
for i=1,60 do
    data = nil
    run.PreRender:Wait()
    profiler:ClientStart(player, 10000)
    run.PreRender:Wait()
    profiler:ClientStop(player)
    profiler:ClientRequestData(player)
    repeat task.wait() until data or os.clock() > untilTime
    if not data then break end
    local profile = http:JSONDecode(data)
    local roots = {}
    for _,category in profile.Categories do
        local node = category.NodeId
        assert(not roots[tostring(node)])
        roots[tostring(node)] = profile.Nodes[node].TotalDuration
    end
    rows[i] = {startMs=profile.SessionStartTime,endMs=profile.SessionEndTime,rootsUs=roots,
        categories=#profile.Categories,nodes=#profile.Nodes}
end
listener:Disconnect()
return http:JSONEncode({nonce=cfg.nonce, rows=rows})
"""


def _profile_samples(data: Doc, nonce: str) -> tuple[Doc,...]:
    rows = data["rows"]
    _need(data.get("nonce") == nonce and len(rows) == 60, "script_profile")
    previous = 0
    result = []
    for row in rows:
        start, end, roots = row["startMs"], row["endMs"], row["rootsUs"]
        # JSONEncode represents an empty table as []. Count a sampled
        # interval with zero hits only when the profiler returned no nodes.
        if roots == [] and row["nodes"] == 0:
            roots = {}
        _need(type(start) is int and type(end) is int and previous < start < end
              and isinstance(roots, dict) and row["categories"] == len(roots) <= row["nodes"]
              and bool(roots) == bool(row["nodes"])
              and all(type(v) in (int,float) and math.isfinite(v) and v >= 0 for v in roots.values()),
              "script_profile")
        previous = end
        elapsed = end - rows[0]["startMs"]
        result.append(capture._sample(elapsed,elapsed,"script",sum(roots.values())/1000,"ms","profiled"))
    _need(any(s["value"] > 0 for s in result), "missing_script_time")
    return tuple(result)
_CLEAN_STATE = """
local p = game:GetService("Players").LocalPlayer
local c = workspace.CurrentCamera
local v = p.Character:GetPivot().Position
return game:GetService("HttpService"):JSONEncode({
    localPlay = game.PlaceId == 0 and game:GetService("RunService"):IsRunning(),
    camera = c.CameraType.Name, width = c.ViewportSize.X, height = c.ViewportSize.Y,
    pos = {v.X,v.Y,v.Z}, held = game:GetService("UserInputService"):IsKeyDown(Enum.KeyCode.W)
})
"""
_MCP = {"list_roblox_studios", "get_studio_state", "start_stop_play", "execute_luau",
        "user_keyboard_input", "user_mouse_input", "screen_capture"}


def _native_environment(root: Path) -> dict[str, str]:
    # Studio and its official proxy must use the same installed user profile
    # for local discovery. Keep temporary files private and inherit no tokens.
    env = guard._environment(root)
    for key in ("USERPROFILE", "LOCALAPPDATA", "APPDATA"):
        env[key] = os.environ[key]
    return env


class _Rpc:
    """One local, sterile, bounded MCP stdio client. No shell strings from a caller."""
    def __init__(self, ctx: Ctx, bat: Path, root: Path):
        self.ctx = ctx
        self.seq = 0
        self.schemas: dict[str, Doc] = {}
        self.tool_counts: list[int] = []
        self.pipe: subprocess.Popen[bytes] | None = None
        self.replies: queue.Queue[bytes] = queue.Queue(4)
        self.launch: _Launch | None = None
        self.sid = ""
        self.stem = ""
        self.bat = bat
        self.root = root

    def _read(self) -> None:
        assert self.pipe and self.pipe.stdout
        try:
            while line := self.pipe.stdout.readline(16 * 1024 * 1024):
                self.replies.put_nowait(line)
        except (ValueError, OSError, queue.Full):
            return

    def _launch(self) -> None:
        env = _native_environment(self.root)
        cmd = Path(env["SystemRoot"]) / "System32/cmd.exe"
        _need(not re.search(r'[&|<>%^!"]', str(self.bat)), "mcp_path")
        self.pipe = subprocess.Popen([cmd, "/d", "/c", self.bat], cwd=self.bat.parent, env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._read, daemon=True).start()

    def open(self, launch: Callable[[], None] | None = None) -> None:
        guard.guarded(self.ctx, self._launch)
        init = self.request("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                               clientInfo=dict(name="studio-loop", version="1")))
        _need(init.get("protocolVersion") in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"),
              "mcp_version")
        self.request("notifications/initialized", {})
        if launch:
            launch()
        # The proxy can initialize without a Studio connection. It returns
        # {"tools": []} after its own discovery timeout while Studio starts.
        for attempt in range(3 if launch else 1):
            if attempt:
                time.sleep(.5)
            listing = self.request("tools/list", {})
            tools = listing.get("tools")
            _need(type(tools) is list, "mcp_schema")
            self.tool_counts.append(len(tools))
            if tools:
                break
        _need(tools, "studio_mcp_no_tools")
        self.schemas = {}
        for entry in tools:
            _need(isinstance(entry, dict) and isinstance(entry.get("name"), str), "mcp_schema")
            name = entry["name"]
            if name in _MCP:
                schema = entry.get("inputSchema")
                _need(name not in self.schemas and isinstance(schema, dict)
                      and schema.get("type") == "object" and
                      (name == "list_roblox_studios" or "studio_id" in schema.get("properties", {})),
                      "mcp_schema")
                self.schemas[name] = schema
        _need({"list_roblox_studios", "get_studio_state", "execute_luau"} <= self.schemas.keys(),
              "mcp_schema")

    def close(self) -> None:
        if self.pipe and self.pipe.stdin:
            try:
                self.pipe.stdin.close()
                self.pipe.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                pass  # Never perform a desktop action during revocation cleanup.

    def request(self, method: str, params: Doc) -> Doc:
        self.seq += 1
        msg = dict(jsonrpc="2.0", method=method, params=params)
        notify = method.startswith("notifications/")
        if not notify:
            msg["id"] = self.seq
        data = canonical(msg) + b"\n"

        def exchange() -> Doc:
            if method == "tools/call" and params["name"] != "list_roblox_studios":
                _need(self.launch and self.sid and params["arguments"].get("studio_id") == self.sid,
                      "studio_id")
                self.launch.verify(self.stem)
                _need(self.launch.titled(), "studio_title")
            assert self.pipe and self.pipe.stdin
            self.pipe.stdin.write(data)
            self.pipe.stdin.flush()
            if notify:
                return {}
            until = time.monotonic() + (20 if method == "tools/list" else 12)
            while time.monotonic() < until and not guard._fence(self.ctx).is_set():
                try:
                    response = _json(self.replies.get(timeout=.1))
                except queue.Empty:
                    if self.pipe.poll() is not None:
                        break
                    continue
                if response.get("method", "").startswith("notifications/") and "id" not in response:
                    continue
                _need(response.get("id") == self.seq and "result" in response, "mcp_reply")
                return response["result"]
            guard._fence(self.ctx).check()  # Report what stopped the session, not the wait it cut short.
            raise Fault("mcp_timeout", "Studio MCP did not respond")
        return guard.guarded(self.ctx, exchange)

    def choose(self, name: str, choices: list[Doc]) -> Doc | None:
        if name not in self.schemas:
            return None
        schema = self.schemas[name]
        validator = Draft202012Validator(schema)
        return next((args for args in choices if args.keys() <= schema.get("properties", {}).keys()
                     and validator.is_valid(args)), None)

    def bind(self, stem: str, sid: str) -> None:
        _need(self.launch and (not self.sid or (self.stem, self.sid) == (stem, sid)), "studio_id")
        self.stem, self.sid = stem, sid

    def call(self, name: str, args: Doc) -> Any:
        _need(name in _MCP and self.choose(name, [args]) is not None, "mcp_schema")
        if name != "list_roblox_studios":
            _need(self.launch and self.sid and args.get("studio_id") == self.sid, "studio_id")
            # A mode transition can temporarily clear the display name. Wait
            # for fresh proof from discovery alone, never probe a partial row.
            until = time.monotonic() + 4
            while True:
                current = _studio_id(self.call("list_roblox_studios", {}), self.stem, self.launch.pid)
                if current == self.sid:
                    break
                _need(current is None and time.monotonic() < until, "studio_id")
                time.sleep(.15)
        result = self.request("tools/call", dict(name=name, arguments=args))
        if result.get("isError"):
            raise Fault("mcp_error", name + ": " + " ".join(
                c["text"] for c in result.get("content", []) if c.get("type") == "text"))
        if name == "screen_capture":
            images = [c for c in result["content"] if c["type"] == "image"]
            _need(len(images) == 1, "clean_image")
            return base64.b64decode(images[0]["data"], validate=True)
        if name in ("start_stop_play", "user_keyboard_input", "user_mouse_input"):
            return None  # The measured postcondition, never tool prose, determines success.
        if result.get("structuredContent") is not None:
            data = result["structuredContent"]
        else:
            blocks = result.get("content", [])
            _need(len(blocks) == 1 and blocks[0]["type"] == "text", "mcp_content")
            if name == "get_studio_state":
                return _state(blocks[0]["text"])
            data = _json(blocks[0]["text"])
        if name == "execute_luau" and isinstance(data, dict) and "result" in data:
            data = data["result"]
        return _json(data) if isinstance(data, str) else data


@dataclass(frozen=True)
class _Launch:
    process: subprocess.Popen[bytes]
    pid: int
    started: int
    exe: Path
    place: Path
    job: Any

    def verify(self, stem: str) -> None:
        p = self.process
        _need(p.pid == self.pid and self.place.name == stem + ".rbxl"
              and re.fullmatch(r"Trial[0-9a-f]{32}", stem)
              and p.args[:5] in ([self.exe, "--task", task, "--localPlaceFile", self.place]
                                 for task in ("RunScript", "EditFile")), "studio_launch")
        _need(p.poll() is None, "studio_fixture_exited")
        _need(guard._process(self.pid, self.exe) == self.started, "studio_start")

    def editor(self) -> int:
        import win32gui as gui
        import win32process
        matches = []
        def owned(h: int, _: Any) -> None:
            if (win32process.GetWindowThreadProcessId(h)[1] == self.pid and gui.IsWindowVisible(h)
                    and self.place.stem in gui.GetWindowText(h)):
                matches.append(h)
        gui.EnumWindows(owned, None)
        return matches[0] if len(matches) == 1 else 0

    def titled(self) -> bool:
        return bool(self.editor())

    def lift(self, ctx: Ctx, stem: str) -> None:
        """Put the editor above other windows once. It takes no focus and can be covered again."""
        import win32gui as gui
        self.verify(stem)
        hwnd = self.editor()
        _need(hwnd, "studio_title")
        guard._check(ctx)
        # Windows can open a new process behind the active window. Topmost and back is the only
        # reorder it allows from the background.
        for after in (-1, -2):  # HWND_TOPMOST, HWND_NOTOPMOST
            gui.SetWindowPos(hwnd, after, 0, 0, 0, 0, 0x13)  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE

    def focus(self, ctx: Ctx, stem: str) -> bool:
        import win32gui as gui
        import pywintypes
        self.verify(stem)
        hwnd = self.editor()
        _need(hwnd, "studio_title")
        for renew in (False, True):
            if gui.GetForegroundWindow() == hwnd:
                return True
            guard._check(ctx)
            if renew:
                # Windows lets only the program with the last input hand over focus, and this one runs for hours.
                # A key no program uses renews that. Never do it while someone is using the PC.
                if _idle() < 60:
                    return False
                import win32api
                for up in (0, 2):  # KEYEVENTF_KEYUP
                    win32api.keybd_event(0xE8, 0, up, 0)
            try:
                gui.SetForegroundWindow(hwnd)
            except pywintypes.error:
                continue
            time.sleep(.3)
        return gui.GetForegroundWindow() == hwnd


def _idle() -> float:
    """Seconds since anyone touched this PC."""
    import win32api
    return ((win32api.GetTickCount() - win32api.GetLastInputInfo()) & 0xffffffff) / 1000


def _launch_place(ctx: Ctx, exe: Path, place: Path, diagnostic: bool) -> _Launch:
    import win32job as jobs
    _need(re.fullmatch(r"Trial[0-9a-f]{32}\.rbxl", place.name), "studio_launch")
    args = [exe, "--task", "RunScript" if diagnostic else "EditFile", "--localPlaceFile", place]
    if diagnostic:
        args.extend(["--runScriptFile", _DIR / "start.luau", "--outputFile", place.parent / "studio.log",
                     "--quitAfterExecution"])

    def launch() -> _Launch:
        # Private, non-inheritable lifetime handle. Windows reaps only this launch
        # and its test descendants when the broker exits, even on a broken pipe.
        import ctypes
        import pywintypes
        create = ctypes.WinDLL("kernel32").CreateJobObjectW
        create.restype = ctypes.c_void_p
        job = pywintypes.HANDLE(create(None, None))
        info = jobs.QueryInformationJobObject(job, jobs.JobObjectExtendedLimitInformation)
        # Other work on this PC must not show up as the game's own dropped frames.
        info["BasicLimitInformation"]["LimitFlags"] |= (jobs.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                                                        | jobs.JOB_OBJECT_LIMIT_PRIORITY_CLASS)
        info["BasicLimitInformation"]["PriorityClass"] = subprocess.ABOVE_NORMAL_PRIORITY_CLASS
        jobs.SetInformationJobObject(job, jobs.JobObjectExtendedLimitInformation, info)
        proc = subprocess.Popen(args, env=_native_environment(place.parent), cwd=place.parent,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            jobs.AssignProcessToJobObject(job, int(proc._handle))
        except Exception:
            proc.terminate()  # Only the original, just-created process handle.
            raise
        return _Launch(proc, proc.pid, guard._process(proc.pid, exe), exe, place, job)
    return guard.guarded(ctx, launch)


def _dispose(ctx: Ctx, launch: _Launch | None, stem: str) -> None:
    if launch is None:
        return
    try:
        if guard._fence(ctx).is_set():
            return
        def stop() -> None:
            proc = launch.process
            if proc.poll() is None:
                launch.verify(stem)
                proc.terminate()
                proc.wait(8)
        guard.guarded(ctx, stop)
    finally:
        launch.job.Close()


def qualify(ctx: Ctx, beacon: bytes | None = None, *, discovery: Doc | None = None) -> tuple[Doc, ...]:
    """Probe only what this installation actually demonstrates. Live trials supply the rest."""
    names = ("studio", "mcp", "bridge", "input", "render", "pair", "audio")
    version, evidence, reason = "unavailable", [], "studio_unavailable"
    passed: set[str] = set()
    try:
        exe, bat = _installation()
        version = exe.parent.name
        pins = _fingerprint(exe, bat)
        evidence.append(ctx.blob(canonical(pins)))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, guard.streaming():
            rpc = _Rpc(ctx, bat, Path(tmp))
            proc = None
            stem = "Trial" + secrets.token_hex(16)
            def launch() -> None:
                nonlocal proc
                _need(beacon and beacon.startswith(b"<roblox!\x89\xff\r\n\x1a\n"), "clean_rbxl")
                place = Path(tmp) / (stem + ".rbxl")
                place.write_bytes(beacon)
                proc = _launch_place(ctx, exe, place, False)
                rpc.launch = proc
            def check_process() -> None:
                assert proc is not None
                # The original handle is sufficient. Never enumerate other Studio windows.
                running = guard.guarded(ctx, proc.process.poll) is None
                if discovery is not None:
                    discovery["fixtureRunning"] = running
                _need(running, "studio_fixture_exited")

            try:
                try:
                    rpc.open(launch if beacon is not None else None)
                except Fault as exc:
                    if exc.code == "studio_mcp_no_tools" and proc is not None:
                        check_process()
                    raise
                if beacon is not None:
                    # An unrelated open Studio instance could have supplied the tools.
                    until = time.monotonic() + 30
                    while True:
                        sid = _studio_id(rpc.call("list_roblox_studios", {}), stem, proc.pid)
                        check_process()
                        if sid and guard.guarded(ctx, proc.titled):
                            rpc.bind(stem, sid)
                            state = rpc.call("get_studio_state", dict(studio_id=sid))
                            _need(state["play_state"] == "edit", "studio_play")
                            if discovery is not None:
                                discovery.update(localFile=True, mode="Edit", pidBound=True)
                            break
                        _need(time.monotonic() < until, "studio_mcp_fixture_missing")
                        time.sleep(.5)
                evidence.append(ctx.blob(canonical({k: _sha(canonical(v)) for k, v in rpc.schemas.items()})))
                reason = "live_fixture_required" if pins["listen.exe"] else "listener_missing"
            finally:
                rpc.close()
                _dispose(ctx, proc, stem)
                if discovery is not None:
                    discovery["toolCounts"] = list(rpc.tool_counts)
                    if proc is not None:
                        discovery["fixtureClosed"] = proc.process.returncode is not None
            passed.add("mcp")
    except Fault as exc:
        reason = exc.code
    except (OSError, ValueError, KeyError, TypeError):
        reason = "studio_installation"
    return tuple(validate("Capability", dict(id="studio." + name, gate=name,
                  result="pass" if name in passed else "unknown", version=version, evidence=evidence,
                  note=("Local Studio fixture verified" if beacon else "MCP schemas read") if name in passed else reason)) for name in names)


def _state(text: str) -> Doc:
    def field(label: str) -> str:
        values = re.findall(r"^- " + label + r":[ \t]*([^\r\n]+)", text, re.M)
        _need(len(values) == 1, "studio_state")
        return values[0].strip()
    mode = field("Current Studio Mode")
    models = [s.strip() for s in field("Available DataModels").split(",")]
    return dict(play_state=mode.lower(), models=models)


def _studio_id(listing: Any, stem: str, pid: int | None = None) -> str | None:
    entries = listing.get("studios") if type(listing) is dict else listing
    _need(type(entries) is list, "studio_list")
    _need(re.fullmatch(r"Trial[0-9a-f]{32}", stem), "studio_nonce")
    rows = [r for r in entries if type(r) is dict]
    filename = stem + ".rbxl"
    matches = [r for r in rows if r.get("file") == filename and r.get("name") == filename
               and r.get("persistedToCloud") is False
               and all(r.get(k) in (None, "0", 0) for k in ("placeId","place_id"))
               and all(k not in r or (pid and r[k] in (pid, str(pid))) for k in ("pid","processId","process_id"))
               and r.get("studio_id",r.get("id")) == r.get("id")]
    if not matches:
        return None
    sid = matches[0].get("id")
    if not isinstance(sid, str) or not re.fullmatch(
            r"(?i)[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", sid):
        return None
    _need(len(matches) == 1 and sum(str(r.get("id")).lower() == sid.lower() for r in rows) == 1,
          "studio_ambiguous")
    return sid


def _windows(launch: _Launch, size: tuple[int, int], pair: bool) -> list[tuple[int, int]]:
    """Only windows in our private process tree can be viewport candidates."""
    import win32gui as gui
    import win32job
    import win32process

    members = set(win32job.QueryInformationJobObject(launch.job, win32job.JobObjectBasicProcessIdList))
    _need(launch.pid in members, "studio_launch")
    allowed = members - {launch.pid} if pair else {launch.pid}

    result: list[tuple[int, int]] = []

    def child(h: int, owner: int) -> None:
        if (win32process.GetWindowThreadProcessId(h)[1] == owner and gui.IsWindowVisible(h)
                and gui.GetClientRect(h) == (0, 0, *size)):
            result.append((owner, h))

    def root(h: int, _: Any) -> None:
        owner = win32process.GetWindowThreadProcessId(h)[1]
        if owner in allowed and gui.IsWindowVisible(h):
            gui.EnumChildWindows(h, child, owner)

    gui.EnumWindows(root, None)
    # Studio layers several same-size Qt ancestors around one render surface.
    # Distinct leaves remain ambiguous and must still fail the binding check.
    return [(p,h) for p,h in result if not any(p == q and gui.IsChild(h,k) for q,k in result)]


def _log_owner(file: Any, candidates: set[int]) -> int | None:
    """Identify writers on the open file handle before reading any marker."""
    import ctypes as ct
    import msvcrt
    ids = (ct.c_size_t * 128)()
    io_status = (ct.c_size_t * 2)()
    handle = ct.c_void_p(msvcrt.get_osfhandle(file.fileno()))
    # FileProcessIdsUsingFileInformation. Count is followed by aligned ULONG_PTRs.
    status = ct.WinDLL("ntdll").NtQueryInformationFile(handle, io_status, ids, ct.sizeof(ids), 47)
    if status or ids[0] > 127:
        return None
    owners = set(ids[1:1+ids[0]]) - {os.getpid()}
    return owners.pop() if len(owners) == 1 and owners <= candidates else None


_PEER = re.compile(rb"\[FLog::CreatorOutput\] LOOP_PEER ([a-f0-9]{32}) ([a-f0-9]{64}) ([a-f0-9]{64}) "
                   rb"([a-fA-F0-9-]{36}) (server|c[12])(?: (\d{3,4}) (\d{3,4}))?\s*$")


def _peers(rows: list[tuple[int,int,bytes]], nonce: str, trial: Doc) -> tuple[str,Doc] | None:
    peers = {}
    server = ""
    for pid, start, line in rows:
        match = _PEER.search(line)
        _need(match, "studio_pair_marker")
        tag, fixture, build, sid, role, w, h = (v.decode() if v else "" for v in match.groups())
        _need((tag,fixture,build) == (nonce,trial["fixture"],trial["build"]), "studio_fixture")
        _need(not server or sid == server, "studio_server")
        server = sid
        _need(role not in peers and pid not in {p["pid"] for p in peers.values()}, "client_views")
        _need(bool(w and h) == (role != "server"), "viewport")
        peers[role] = dict(pid=pid, start=start, width=int(w or 0), height=int(h or 0))
    return (server, peers) if len(peers) == 3 else None


def _discover_pair(launch: _Launch, nonce: str, trial: Doc) -> tuple[str,Doc] | None:
    import win32job
    launch.verify("Trial" + nonce)
    members = set(win32job.QueryInformationJobObject(launch.job, win32job.JobObjectBasicProcessIdList))
    _need(launch.pid in members, "studio_launch")
    members.remove(launch.pid)
    rows = []
    logs = Path(os.environ["LOCALAPPDATA"]) / "Roblox/logs"
    for path in logs.glob("*Studio*.log"):
        if path.is_symlink() or path.stat().st_birthtime < launch.started/1e7 - 11644473601:
            continue
        with path.open("rb") as stream:
            pid = _log_owner(stream, members)
            if pid is None:
                continue
            start = guard._process(pid, launch.exe)
            _need(start >= launch.started, "studio_start")
            for line in stream:
                if b"[FLog::CreatorOutput] LOOP_PEER " in line and line.endswith(b"\n"):
                    rows.append((pid,start,line))
    return _peers(rows, nonce, trial)


def _peer_windows(launch: _Launch, peers: Doc) -> dict[str,int]:
    import win32gui as gui
    import win32job
    import win32process
    members = set(win32job.QueryInformationJobObject(launch.job, win32job.JobObjectBasicProcessIdList))
    windows = {}
    for role, peer in peers.items():
        pid = peer["pid"]
        _need(pid in members and pid != launch.pid and peer["start"] >= launch.started and
              guard._process(pid, launch.exe) == peer["start"], "studio_start")
        def visit(hwnd: int, _: Any) -> None:
            if (win32process.GetWindowThreadProcessId(hwnd)[1] == pid and gui.IsWindowVisible(hwnd)
                    and not gui.IsIconic(hwnd) and gui.GetClientRect(hwnd)[2] >= 600):
                _need(role not in windows, "studio_ambiguous")
                windows[role] = hwnd
        gui.EnumWindows(visit, None)
        _need(role in windows, "studio_window")
    return windows


def _pair_turns(turns: list[Doc], size: tuple[int,int]) -> list[tuple[str,Doc]]:
    order = [(i, key) for i in (1,2) for key in ("E","W","Space")]
    _need(len(turns) == len(order), "pair_swap")
    controls = []
    previous = None
    for turn, (actor,key) in zip(turns,order):
        _need(turn["actor"] == actor and turn["key"] == _KEYS.index(key)+1, "pair_swap")
        control = dict(frame=secrets.token_hex(12),kind="key",phase="pulse",code=key,
                       ms=450 if key == "W" else 300,x=None,y=None)
        _control(control,control["frame"],set(),False)
        before, down, up = (turn[k] for k in ("before","down","up"))
        for states in (before,down,up):
            _need(len(states)==2 and all(not s["altered"] and (s["width"],s["height"])==size
                                         for s in states),"client_views")
        if previous:
            _need([s["lights"] for s in previous]==[s["lights"] for s in before],"observer_credit")
        a, b = actor-1, 2-actor
        _need(before[b]["lights"] == down[b]["lights"] == up[b]["lights"],"observer_credit")
        _need(before[a]["held"] == up[a]["held"] == 0 and
              0 <= up[a]["eventMs"] - down[a]["eventMs"] <= 2000, "input_duration")
        for edge, pre, post in (("down",before,down),("up",down,up)):
            _effect(dict(control,phase=edge),pre[a],post[a])
        _need(up[a]["lights"] == before[a]["lights"] + int(key=="E"), "pair_credit")
        previous = up
        controls.append((f"c{actor}",control))
    return controls


def _payload(control: Doc) -> str:
    kind, code = control["kind"], control["code"]
    key = _CODES[kind].index(code) + 1 if kind in _CODES else 0
    phase = {"down": 1, "up": 2, "move": 0}[control["phase"]]
    x, y = (control[c] or 0 for c in ("x", "y"))
    if kind == "look":
        x, y = round(x) + 32768, round(y) + 32768
    else:
        x, y = round(x * 65535), round(y * 65535)
    return f"{_VERBS.index(kind)+1:x}{phase:x}{key:02x}{x:04x}{y:04x}00"


def _input(rpc: _Rpc, sid: str, c: Doc, size: tuple[int, int], inset: int = 0) -> tuple[str, Doc] | None:
    kind = c["kind"]
    if kind not in ("key", "move", "button"):
        return None
    if kind == "key":
        name = "user_keyboard_input"
        op = "key" + c["phase"].capitalize()
        args = dict(key_code=c["code"])
    else:
        name = "user_mouse_input"
        op = "moveTo" if kind == "move" else "mouseButton" + c["phase"].capitalize()
        # Studio measures from below the top bar and the tester from the top of the picture.
        args = dict(x=round(c["x"] * (size[0]-1)), y=round(c["y"] * (size[1]-1)) - inset)
        if args["y"] < 0:
            return None  # On the top bar itself, which only the driver can reach
        if kind == "button":
            args["mouse_button"] = "left" if c["code"] == "MouseButton1" else "right"
    msg = rpc.choose(name, [dict(studio_id=sid, datamodel_type="Client", actions=[dict(action=op, **args)])])
    return (name, msg) if msg is not None else None


@dataclass
class _Session:
    ctx: Ctx
    trial: Doc
    profile: Doc
    exe: Path
    rpc: _Rpc
    root: Path
    nonce: str
    derivative: str
    delta: str
    env_hash: str
    proc: _Launch | None = None
    started: int = 0
    sid: str = ""
    server: str = ""
    targets: dict[str, guard._Binding] = field(default_factory=dict)
    records: dict[str, str] = field(default_factory=dict)
    checks: tuple[Doc, ...] = ()
    facts: set[str] = field(default_factory=set)
    deadline: float = 0
    mode: str = "studio_mcp"
    actions: int = 0
    actor: int = 1
    credits: set[int] = field(default_factory=set)
    actors: set[int] = field(default_factory=set)
    feedback: list[Doc] = field(default_factory=list)
    peers: Doc = field(default_factory=dict)
    timing: Doc = field(default_factory=dict)

    @property
    def stem(self) -> str:
        return "Trial" + self.nonce

    @property
    def pair(self) -> bool:
        return self.profile["clients"] == 2

    def _native(self, fn: Callable[[], Any]) -> Any:
        def run():
            try:
                return fn()
            except Fault as exc:
                # Only a foreground miss is an observation. The guard still
                # checks switch, session, cancellation and watchdog on exit.
                if self.trial["mode"] == "perf" and exc.code == "studio_focus":
                    return exc
                raise
        result = guard.guarded(self.ctx, run)
        if isinstance(result, Fault):
            raise result
        return result

    def _target(self, play: bool) -> None:
        try:
            _need(self.sid and self.rpc.sid == self.sid and self.rpc.stem == self.stem, "studio_id")
            state = self.rpc.call("get_studio_state", dict(studio_id=self.sid))
            required = "Client" if self.trial["mode"] == "clean" else "Server"
            _need(state["play_state"] == ("play" if play else "edit")
                  and (required if play else "Edit") in state["models"], "studio_play")
            self._native(self._identity)
        except BaseException as exc:
            if not (self.trial["mode"] == "perf" and isinstance(exc,Fault) and exc.code=="studio_focus"):
                guard._fence(self.ctx).set()
            raise

    def _identity(self) -> None:
        assert self.proc
        self.proc.verify(self.stem)
        _need(self.started == self.proc.started, "studio_start")
        for t in self.targets.values():
            guard._window(t, self.exe, self.trial["mode"] == "perf")

    def _probe(self, name: str) -> Doc:
        clean = name == "clean"
        args = dict(studio_id=self.sid, datamodel_type="Client" if clean else "Server")
        code = _CLEAN_STATE if clean else _PORT[name]
        call = self.rpc.choose("execute_luau", [dict(args, **{key: code}) for key in ("code", "source")])
        _need(call, "mcp_probe")
        assert call
        data = self.rpc.call("execute_luau", call)
        if clean:
            _need(data.get("localPlay") is True, "clean_play")
        else:
            _need(data["nonce"] == self.nonce and data["trial"] == self.trial["id"], "studio_nonce")
            _need(data["server"] and data["server"] == (self.server or data["server"]), "studio_server")
            self.server = data["server"]
            if self.trial["mode"] == "perf":
                for v in data["views"]:
                    if v["ready"]:
                        _need(v["state"]["focused"] is True, "perf_background")
        return data

    def _port(self, cmd: str, peeked: bool = False) -> Doc:
        self._target(True)
        if cmd != "peek" and not peeked:
            self._probe("peek")
        return self._probe(cmd)

    def _view(self, client: str, state: Doc) -> None:
        assert self.proc
        w, h = state["width"], state["height"]
        _need(type(w) is int and type(h) is int and 180 <= w <= 4096 and 120 <= h <= 4096, "viewport")
        resolution = self.profile["resolution"].lower().replace(" ", "").replace("×", "x")
        # A clean trial opens the untouched place in a plain Studio window, without the phone simulator.
        clean = self.trial["mode"] == "clean"
        _need(clean or resolution == f"{w}x{h}" or resolution == "native", "viewport_profile")
        phone = not clean and (self.trial["persona"] == "mobile" or "touch" in self.profile["input"].lower())
        if phone:
            _need(state["touch"] is True and (w,h) == (800,360), "touch_profile")
        windows = self._native(lambda: _windows(self.proc, (w, h), self.pair))
        if self.pair:
            windows = [(pid,hwnd) for pid,hwnd in windows if pid == self.peers[client]["pid"]]
        _need(len(windows) == 1, "studio_window")
        pid, hwnd = windows[0]
        stamp = self._native(lambda: guard._process(pid, self.exe))
        _need(stamp >= self.started, "studio_start")
        _need(not self.pair or stamp == self.peers[client]["start"], "studio_start")
        target = guard._Binding(self.trial["id"], self.nonce, self.sid, client, pid, stamp, hwnd,
                                (w, h), True, 64 if phone else 0)
        if phone:
            self.pause(500)  # Allow the simulator's bezel and native child to settle before capture.
        self._native(lambda: guard._window(target, self.exe, self.trial["mode"] == "perf"))
        if self.trial["mode"] not in ("clean", "perf"):
            image = self._native(lambda: capture._pixels(target))
            capture._optical(image, target)
        self.targets[client] = target

    def _open_pair(self, until: float) -> None:
        import gc
        import win32gui as gui
        assert self.proc
        while time.monotonic() < until:
            peers = self._native(lambda: _discover_pair(self.proc,self.nonce,self.trial))
            if peers:
                self.server, self.peers = peers
                break
            self.pause(350)
        else:
            raise Fault("studio_pair_unbound", "Missing process-bound peer markers")
        size = _tile(self.nonce)
        clients = ("c1","c2")
        def render_leaf(role: str, dimensions: tuple[int,int]) -> int | None:
            peer = self.peers[role]
            matches = [h for pid,h in _windows(self.proc, dimensions, True) if pid == peer["pid"]]
            _need(len(matches) <= 1, "studio_ambiguous")
            return matches[0] if matches else None
        def tile(role: str, x: int) -> None:
            self.proc.verify(self.stem)
            hwnd = _peer_windows(self.proc,self.peers)[role]
            peer = self.peers[role]
            _need(render_leaf(role,(peer["width"],peer["height"])), "studio_pair_layout")
            l,t,r,b = gui.GetWindowRect(hwnd)
            width, height = r-l-peer["width"]+size[0], b-t-peer["height"]+size[1]
            _need(600 <= width <= 960 and 550 <= height <= 960, "viewport")
            guard._check(self.ctx)
            # Each player window opens behind the app in use. Raise it as lift does, without taking focus.
            for after in (-1,-2):  # HWND_TOPMOST, HWND_NOTOPMOST
                gui.SetWindowPos(hwnd,after,x,50,width,height,0x10)  # SWP_NOACTIVATE
        # Reclaim retired sessions before both real-time encoders share
        # the interpreter. Leave room for render and mixer initialization.
        gc.collect()
        for i, role in enumerate(clients):
            self._native(lambda: tile(role,i*960))
        # A fixed sleep can catch one Qt tree during reparenting. Require
        # stable, unique render leaves for both roles before reading pixels.
        deadline = min(until,time.monotonic()+3)
        previous = None
        while time.monotonic() < deadline:
            self.pause(200)
            current = self._native(lambda: tuple(render_leaf(role,size) for role in clients))
            if all(current) and current == previous:
                break
            previous = current
        else:
            raise Fault("studio_pair_layout","Render surfaces did not settle")
        # Studio freezes every client once for 0.13 to 0.3 s, 8 to 11 s after it joins, even in an empty place.
        # Record after that, or the recording holds a gap that is not the game's.
        self.pause(10_200)
        for role in clients:
            self._view(role,dict(width=size[0],height=size[1]))
        self.mode = "studio_bridge"
        self.facts.add("boot")
        self.deadline = time.monotonic() + self.trial["durationMs"]/1000
        self._record()

    def pair_end(self) -> tuple[Doc,...]:
        assert self.proc
        while time.monotonic() < self.deadline:
            for rid in self.records.values():
                capture._recordings[rid].check()
            self._native(self._identity)
            self._native(lambda: _peer_windows(self.proc,self.peers))
            clocks = [capture._recordings[rid].clocks for rid in self.records.values()]
            if all(c and c[-1][1] == 0 and any(mark==2 for _,mark in c) for c in clocks):
                return self.end()
            self.pause(100)
        raise Fault("pair_timeout","Missing paired completion markers")

    def _record(self) -> None:
        for client, target in self.targets.items():
            capture._bind(self.ctx, capture._Source(target, self.exe, self.derivative,
                                                   self.delta, self.env_hash, self.pair))
            self.records[client] = capture.start(self.ctx, self.trial, client, target.pid, target.hwnd)

    def open(self) -> None:
        clean = self.trial["mode"] == "clean"
        place = self.root / (self.stem + ".rbxl")
        place.write_bytes(_bytes(self.ctx, self.derivative))
        def launch() -> None:
            self.proc = _launch_place(self.ctx, self.exe, place, not clean)
            self.rpc.launch = self.proc
        self.rpc.open(launch)
        assert self.proc
        self.started = self.proc.started
        until = time.monotonic() + 80
        armed = False
        while time.monotonic() < until:
            sid = _studio_id(self.rpc.call("list_roblox_studios", {}), self.stem, self.proc.pid)
            self._native(lambda: self.proc.verify(self.stem))
            if sid and self._native(self.proc.titled):
                self.rpc.bind(self.stem, sid)
                _need(not self.sid or sid == self.sid, "studio_id")
                if not self.sid:
                    self._native(lambda: self.proc.lift(self.ctx, self.stem))
                self.sid = sid
                status = self.rpc.call("get_studio_state", dict(studio_id=sid))
                if clean:
                    self._target(False)
                    return
                if not armed:
                    _need(status["play_state"] == "edit" and "Edit" in status["models"], "studio_play")
                    if self.trial["mode"] == "perf":
                        _need(self._native(lambda: self.proc.focus(self.ctx,self.stem)), "studio_focus")
                    result = self.rpc.call("execute_luau", dict(studio_id=sid, datamodel_type="Edit", code=_ARM))
                    if result.get("nonce") == "":
                        continue
                    _need(result.get("nonce") == self.nonce, "studio_nonce")
                    armed = True
                    if self.pair:
                        return self._open_pair(until)
                elif status["play_state"] == "play" and "Server" in status["models"]:
                    break
            time.sleep(.25)
        else:
            raise Fault("studio_timeout", "Disposable Studio did not reach expected state")
        # The fixed port must be installed and all intended peers must answer.
        while time.monotonic() < until:
            data = self._port("peek")
            views = data["views"]
            if len(views) == self.profile["clients"] and all(v["ready"] for v in views):
                break
            time.sleep(.25)
        else:
            raise Fault("client_ready", "Missing client handshake")
        for i, view in enumerate(views, 1):
            _need(view["client"] == f"c{i}" and view["nonce"] == self.nonce, "studio_nonce")
            self._view(view["client"], view["state"])
        _need(len({t.pid for t in self.targets.values()}) == len(views), "client_views")
        if self.trial["mode"] != "perf":
            self._record()
        self._port("begin")
        self.pause(1250 if self.records else 100)
        self.deadline = time.monotonic() + self.trial["durationMs"] / 1000
        self.facts.add("boot")

    def pause(self, ms: int) -> None:
        until = time.monotonic() + ms / 1000
        next_check = time.monotonic() + .15
        while time.monotonic() < until:
            self.ctx.pulse()
            guard._fence(self.ctx).check()
            if not self.records and time.monotonic() >= next_check:
                guard._check(self.ctx)
                if self.targets and self.trial["mode"] == "perf":
                    self._native(self._identity)
                next_check = time.monotonic() + .15
            time.sleep(min(.05, max(0., until - time.monotonic())))

    def _states(self) -> list[Doc]:
        data = self._port("peek")
        _need(data["phase"] == "play" and data["actor"] == self.actor
              and len(data["views"]) == len(self.targets), "studio_play")
        states = []
        for v, t in zip(data["views"], self.targets.values(), strict=True):
            s = v["state"]
            live = guard._Binding(data["trial"], v["nonce"], self.sid, v["client"],
                                  t.pid, t.start, t.hwnd, (s["width"], s["height"]), v["ready"], t.marker_x)
            guard._match(t, live)
            _need(not s["altered"], "altered_camera")
            states.append(s)
        return states

    def aiming(self) -> bool:
        """Studio refuses relative movement unless the game or a held right button locks the pointer."""
        return self._states()[self.actor-1]["locked"] is True

    def observe(self) -> tuple[int, int, list[Doc]]:
        _need(time.monotonic() < self.deadline, "trial_timeout")
        self._states()
        return capture._recordings[self.records["c1"]].inline()

    def log(self, kind: str, data: Doc) -> None:
        for rid in self.records.values():
            capture._recordings[rid].log(kind, data)

    def act(self, control: Doc) -> bool:
        _need(time.monotonic() < self.deadline, "trial_timeout")
        if control["kind"] == "wait":
            self.pause(control["ms"])
            return False
        changed = False
        down_ms = None
        before = self._states()
        edges = ("down", "up") if control["phase"] == "pulse" else (control["phase"],)
        for edge in edges:
            c = dict(control, phase=edge, ms=0)
            normal = None if self.pair else _input(self.rpc, self.sid, c, self.targets["c1"].size,
                                                         round(before[0].get("inset", 0)))
            if normal:
                self.rpc.call(*normal)
            elif edge == "up" and control["phase"] == "pulse":
                # _states has just peeked. A second peek would only hold the finger down longer, and a game may
                # not count a touch of more than a second as a tap.
                self._port("release", True)
            else:
                self.mode = "studio_bridge"
                # Stage data only. No VirtualInput before the freshly guarded send.
                for digit in _payload(c):
                    self._probe(digit)
                self._port("send")
            self.pause(control["ms"] if edge == "down" else 125)
            after = self._states()
            for i, (pre, post) in enumerate(zip(before, after, strict=True), 1):
                if i != self.actor:
                    _need(pre["lights"] == post["lights"], "observer_credit")
                    continue
                changed |= _effect(c, pre, post)
                got = _event(c["kind"], post)
                if control["phase"] == "pulse":
                    if edge == "down":
                        down_ms = got["eventMs"]
                    else:
                        # Studio is checked between press and release, so a hold runs longer than asked.
                        _need(down_ms is not None and
                              0 <= got["eventMs"] - down_ms <= max(2000, control["ms"] + 1500),
                              "input_duration")
                self.actors.add(i)
                if post["lights"] > max(0, pre["lights"]):
                    self.credits.add(i)
                feedback = post.get("feedback")
                if (feedback and feedback["serial"] == got["serial"] and edge != "up"
                        and self.trial["mode"] == "explore"):
                    _need(pre["ms"] <= feedback["ms"] <= post["ms"] and
                          0 <= feedback["delay"] <= feedback["ms"] - pre["ms"], "feedback_clock")
                    rec = capture._recordings[self.records[f"c{i}"]]
                    index = min(range(len(rec.clocks)), key=lambda n: abs(rec.clocks[n][0] - feedback["ms"]))
                    sample = capture._sample(rec.pts[index]["ptsUs"] // 1000, feedback["ms"],
                                             "feedback", feedback["delay"], "ms", "active")
                    rec.log("Sample", sample)
                    self.feedback.append(sample)
            before = after
        self.facts.add("input")
        if len(self.credits) == self.profile["clients"]:
            self.facts.add("interaction")
        if edges[-1] == "up":
            self.facts.add("release")
        if control["kind"] == "touch":
            self.facts.add("touch")
        if changed:
            self.facts.add("change")
        self.actions += 1
        return changed

    def _check(self, evidence: list[Doc], samples: tuple[Doc, ...] = ()) -> Doc:
        rows = metrics(samples, self.profile)
        issue = ""
        if self.trial["mode"] == "perf":
            issue = _budget(rows)
            if not issue and not {"join", "idle", "active"} <= {m["phase"] for m in rows}:
                issue = "missing_phase"
            if not issue and not any(m["name"]=="script.p95" and m["phase"]=="profiled"
                                     and m["n"]==60 for m in rows):
                issue = "missing_script_time"
            if not issue:
                self.facts.add("perf")
        expected = self.trial["expected"]
        observed = [name for name in expected if name in self.facts]
        if Counter(expected) != Counter(observed):
            issue = issue or "assertion_multiset"
        if not {"boot", "input", "change"} <= self.facts:
            issue = issue or "missing_effect"
        return validate("Check", dict(id="studio." + self.trial["mode"], build=self.trial["build"],
                        profile=self.trial["profile"], seed=self.trial["seed"], runId=self.trial["id"],
                        expected=expected, observed=observed, result="fail" if issue else "pass",
                        metrics=list(rows), anchors=evidence, reason=issue or "Studio assertions observed"))

    def end(self) -> tuple[Doc, ...]:
        profile = None
        script_samples = ()
        if not self.pair:
            self._port("final")
            self.pause(1400)
            if self.trial["mode"] == "perf":
                self._target(True)
                profile = self.rpc.call("execute_luau",dict(studio_id=self.sid,
                                        datamodel_type="Client",code=_PROFILE))
                script_samples = _profile_samples(profile,self.nonce)
        # Fence both views at the same boundary before closing the test. Offline
        # decoding must never keep another client recording or delay EndTest.
        for rid in self.records.values():
            capture._recordings[rid].stop.set()
        for rid in self.records.values():
            rec = capture._recordings[rid]
            assert rec.thread
            rec.thread.join(4)
            rec.check()
            _need(not rec.thread.is_alive(), "recorder_timeout")
        if not self.pair:
            self._port("finish")
        assert self.proc
        until = time.monotonic() + 40
        while time.monotonic() < until:
            if self._native(self.proc.process.poll) is not None:
                break
            time.sleep(.3)
        path = self.root / "studio.log"
        _need(self.proc.process.returncode == 0 and path.is_file() and path.stat().st_size < 128 << 20, "end_test")
        result, samples = _receipt(path.read_bytes(), self.trial, self.nonce, self.profile["clients"], self.server)
        if "touch" in self.profile["input"].lower():
            _need(result.get("restored") is True, "touch_restore")
        if self.pair:
            for client, control in _pair_turns(result["turns"], _tile(self.nonce)):
                capture._recordings[self.records[client]].log("Control",control)
            self.facts.update(("pair","swap","input","release","change","interaction","independent"))
        captures = []
        startup_gap = None
        for client, rid in list(self.records.items()):
            del self.records[client]
            try:
                cap = capture.finish(self.ctx, rid)
            except Fault as exc:
                if not self.pair or exc.code != "capture_startup_gap":
                    raise
                # Check the other side too. Never reclassify an in-play
                # drop, bad sync or missing audio as a startup failure.
                startup_gap = exc
                continue
            _need(cap and cap["verified"] and cap["client"] == client, "client_views")
            captures.append(cap)
        if startup_gap:
            raise startup_gap
        _need(len(captures) == (0 if self.trial["mode"] == "perf" else self.profile["clients"]), "client_views")
        proof = dict(result=result, environment=self.env_hash, fixture=self.trial["fixture"],
                     peers=self.peers, editor=dict(pid=self.proc.pid,start=self.proc.started),
                     timing=self.timing,
                     derivative=self.derivative, delta=self.delta, mode=self.mode, trial=self.trial)
        anchors = [dict(file=self.ctx.blob(canonical(proof)), atMs=None, locator="EndTest")]
        if samples:
            trace = b"".join(canonical(dict(kind="Sample", data=row)) + b"\n" for row in samples)
            anchors.append(dict(file=self.ctx.blob(trace), atMs=None, locator="PreRender"))
        if profile is not None:
            anchors.append(dict(file=self.ctx.blob(canonical(profile)),atMs=None,locator="ScriptProfilerService"))
            samples += script_samples
        self.checks = (self._check(anchors, samples + tuple(self.feedback)),)
        return tuple(captures)

    def _toggle(self, start: bool) -> None:
        self._target(not start)
        args = self.rpc.choose("start_stop_play", [dict(studio_id=self.sid, **{field: start})
                                                   for field in ("is_start", "start")])
        _need(args, "mcp_play")
        assert args
        self.rpc.call("start_stop_play", args)

    def smoke(self) -> tuple[Doc, ...]:
        self._toggle(True)
        self.pause(3000)
        self._target(True)
        before = self._probe("clean")
        self._view("c1", before)
        size = self.targets["c1"].size
        anchors = []
        for step in ("before", "down", "up", "after"):
            self._target(True)
            if step in ("down", "up"):
                action = _input(self.rpc, self.sid, dict(kind="key", phase=step, code="W"), size)
                _need(action, "clean_input_unsupported")
                assert action
                self.rpc.call(*action)
                self.pause(450)
                state = self._probe("clean")
                _need(state["held"] == (step == "down"), "clean_input")
            else:
                image = self.rpc.call("screen_capture", dict(studio_id=self.sid, capture_id="ScreenCapture_" + step))
                with Image.open(io.BytesIO(image)) as im:
                    _need(im.size == size and im.convert("L").getextrema()[1] > 5, "clean_image")
                anchors.append(dict(file=self.ctx.blob(image), atMs=None, locator=step))
        after = self._probe("clean")
        _need(before["camera"] == after["camera"], "altered_camera")
        _need(math.dist(before["pos"], after["pos"]) > .1
              and anchors[0]["file"] != anchors[1]["file"], "clean_change")
        self._toggle(False)
        self.targets.clear()
        self.pause(1200)
        self._target(False)
        self.facts.update(("boot", "input", "change", "release", "clean"))
        return (self._check(anchors),)

@contextmanager
def _session(ctx: Ctx, trial: Doc) -> Iterator[_Session]:
    profile = _profile(ctx, trial)
    exe, bat = _installation()
    pins = _fingerprint(exe, bat)
    _need(pins["listen.exe"] or trial["mode"] in ("clean", "perf"), "listener_missing")
    if trial["mode"] == "clean":
        derivative, delta, nonce = _sha(_clean(ctx, trial)), "", secrets.token_hex(16)
    else:
        derivative, delta = inject(ctx, trial)
        entry = ctx.read("Manifest", delta)["files"][0]
        nonce = _json(ctx.raw(entry["sha"]))["nonce"]
    env_hash = ctx.blob(canonical(dict(profile=profile, pins=pins)))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, guard.streaming():
        root = Path(tmp)
        session = _Session(ctx, trial, profile, exe, _Rpc(ctx, bat, root), root, nonce,
                           derivative, delta, env_hash)
        try:
            session.open()
            yield session
        except (OSError, KeyError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
            traceback.print_exc()  # Only in this PC's log. The fault itself names no cause.
            raise Fault("studio_protocol", "Invalid Studio transport or evidence") from None
        finally:
            for rid in session.records.values():
                capture.finish(ctx, rid, abort=True)
            session.rpc.close()
            _dispose(ctx, session.proc, session.stem)


def scripted(ctx: Ctx, trial: Doc, *, diagnostics: Doc | None = None) -> tuple[tuple[Doc, ...], tuple[Doc, ...]]:
    validate("Trial", trial)
    _need(trial["mode"] in ("clean", "perf", "scripted"), "scripted_exploration")
    if trial["mode"] != "perf":
        return _scripted(ctx,trial,{})
    report = dict(retryLimit=2, discarded=[])
    if diagnostics is not None:
        diagnostics["timing"] = report
    for attempt in range(1,4):
        report["attempts"] = attempt
        start = time.monotonic()
        try:
            return _scripted(ctx,trial,report)
        except Fault as exc:
            if exc.code not in ("studio_focus","perf_background") or guard._fence(ctx).is_set():
                raise
            report["discarded"].append(dict(attempt=attempt,reason=exc.code,
                                             elapsedMs=round((time.monotonic()-start)*1000)))
            if attempt == 3:
                raise
            guard._check(ctx)
            time.sleep(.5)


def _scripted(ctx: Ctx, trial: Doc, timing: Doc) -> tuple[tuple[Doc,...],tuple[Doc,...]]:
    with _session(ctx, trial) as session:
        session.timing = timing
        if trial["mode"] == "clean":
            return session.smoke(), ()
        if session.pair:
            captures = session.pair_end()
            return session.checks, captures
        if trial["mode"] == "perf":
            idle = min(60_000, trial["durationMs"] // 4)
            session.pause(idle)
        touch = "touch" in session.profile["input"].lower()
        for actor in range(1, session.profile["clients"] + 1):
            for code in (("1",) if touch else ("E", "W", "Space")):
                # On a busy computer the first tap can land while the game still loads. A player taps again.
                for _ in range(5 if touch else 1):
                    control = dict(frame=secrets.token_hex(12), kind="touch" if touch else "key",
                                   phase="pulse", code=code, ms=450 if code == "W" else 120,
                                   x=.5 if touch else None, y=.8 if touch else None)
                    _control(control, control["frame"], set(), touch)
                    if session.records:
                        capture._recordings[session.records[f"c{actor}"]].log("Control", control)
                    if session.act(control):
                        break
        if trial["mode"] == "perf":
            while time.monotonic() < session.deadline:
                session._native(session._identity)
                session.pause(250)
        captures = session.end()
        return session.checks, captures


@dataclass
class _Player:
    session: _Session
    frame: str | None = None
    held: set[tuple[str, str]] = field(default_factory=set)
    choice: str | None = None
    done: bool = False
    stopped: bool = False
    cycles: int = 0
    probes: int = 0
    changed: bool = False
    wall: int = 0
    game: int = 0
    issued: float = 0
    at: tuple[float, float] | None = None
    busy: threading.Lock = field(default_factory=threading.Lock)

    def observe(self) -> list[Doc]:
        self.wall, self.game, media = self.session.observe()
        _need([m["type"] for m in media] == ["image", "audio"] and all(m["data"] for m in media),
              "observation_media")
        self.frame = secrets.token_hex(16)
        self.issued = time.monotonic()
        return [_text(dict(frame=self.frame, wallMs=self.wall, gameMs=self.game)), *media]

    def call(self, name: str, args: Doc) -> list[Doc]:
        _need(self.busy.acquire(False), "play_concurrent")
        try:
            _need(not self.done and not self.stopped and type(args) is dict, "play_closed")
            self.session.ctx.pulse()
            left = self.session.deadline - time.monotonic()
            if name == "play.observe" and not args or name == "play.act":
                # A tester who loses count of time would otherwise lose the whole session at the limit.
                if left < 15 and self.choice and self.probes and not self.held:
                    raise Fault("time_up", "The time is up. Call play.finish now")
                blocks = self.observe() if name == "play.observe" else self.act(dict(args))
                if left < 120:
                    blocks.append(_text(dict(secondsLeft=max(0, int(left)-15), note="Make your choice if you have not, "
                                             "try the probes, release what you hold, and call "
                                             "play.finish before this runs out")))
                return blocks
            if name == "play.choice":
                _need(self.session.trial["mode"] == "explore" and self.choice is None
                      and args in ({"choice": "continue"}, {"choice": "quit"}), "choice_sealed")
                _need(self.cycles >= 2 and self.changed and not self.held, "choice_early")
                self.choice = args["choice"]
                self.frame = None
                wall, game, _ = self.session.observe()
                self.session.log("Sample", capture._sample(wall, game, "choice",
                                 int(self.choice == "continue"), "continue", "blind"))
                # Only the C wrapper can append the authorized P probe brief.
                return [_text(dict(choice=self.choice, sealed=True, wallMs=wall, gameMs=game))]
            if name == "play.finish" and not args:
                _need(not self.held and (self.session.trial["mode"] == "reference"
                      or (self.choice and self.probes)), "play_incomplete")
                self.done = True
                captures = self.session.end()
                _need(len(captures) == self.session.profile["clients"], "client_views")
                hashes = [self.session.ctx.emit("Captured", cap) for cap in captures]
                traces = [cap["trace"]["sha"] for cap in captures]
                return [_text(dict(capture=hashes, traces=traces, mode=self.session.mode, sealed=True))]
            raise Fault("play_verb", "Unrecognized play operation or extra arguments")
        except Fault as exc:
            if exc.code.startswith(("studio_", "desktop_", "mcp_", "input_", "capture_")) or exc.code in (
                    "altered_camera", "stale_frame", "touch_receipt", "missing_pcm", "trial_timeout"):
                self.stopped = True
                guard._fence(self.session.ctx).set()
            raise
        finally:
            self.busy.release()

    def act(self, c: Doc) -> list[Doc]:
        _control(c, self.frame, self.held, self.session.trial["persona"] == "mobile")
        # Studio registers none of these. Say so before sending, while the session is still sound.
        spot = (c["x"], c["y"])
        _need(c["kind"] != "touch" or "touch" in self.session.profile["input"].lower(), "keyboard_only")
        _need(c["kind"] != "look" or any(map(round, spot)), "control_still")
        _need(c["kind"] != "move" or not self.at or math.dist(spot, self.at) > .005, "control_still")
        _need(c["kind"] != "look" or self.session.aiming(), "look_free")
        if c["kind"] in ("move", "button"):
            self.at = spot
        self.frame = None
        self.session.log("Control", c)
        if c["kind"] == "stop":
            self.stopped = True
            return [_text(dict(stopped=True))]
        wait = round((time.monotonic() - self.issued) * 1000)
        changed = self.session.act(c)
        key = c["kind"], c["code"]
        if c["phase"] == "down":
            self.held.add(key)
        if c["phase"] == "up":
            self.held.remove(key)
        before = self.wall
        response = self.observe()
        _need(self.wall > before, "stale_frame")
        if c["kind"] != "wait" and c["phase"] != "up":
            if self.choice:
                self.probes += 1
            else:
                self.cycles += 1
                self.changed |= changed
        digest = self.session.ctx.blob(canonical(c))
        self.session.log("Action", dict(wallMs=self.wall, gameMs=self.game, waitMs=wait,
                         input=c["kind"], expected="Studio input receipt" if c["kind"] != "wait" else "Elapsed",
                         observed="State changed" if changed else "No measured state change",
                         anchor=dict(file=digest, atMs=before, locator=c["frame"])))
        return response


def interactive(ctx: Ctx, trial: Doc, player: Callable[[Tool], None]) -> tuple[Doc, ...]:
    validate("Trial", trial)
    _need(trial["mode"] in ("explore", "reference"), "interactive_scripted")
    with _session(ctx, trial) as session:
        broker = _Player(session)
        try:
            player(broker.call)
            _need(broker.done and session.checks, "play_incomplete")
            return session.checks
        finally:
            broker.stopped = True
