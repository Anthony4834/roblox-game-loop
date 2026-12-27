"""Trusted local build lane. See design/V1_PLAN.md, T and broker verb contract."""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
import zipfile
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Any

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import host
import win32file
from contracts import Ctx, Doc, Fault, Hash, _settled, canonical, safe, validate

_ROOT = Path(__file__).resolve().parent
_PATHS = host.paths()
_PS = _PATHS["powershell"]
_GRAPH = _PATHS["graph"]
_PINS = {
    "tools/luau-analyze.exe": "1ff7bb62715402d8bbe5bf4083df77f420354892086decdd9f9572b7381cdbdb",
    "tools/luau-compile.exe": "411c317e00eafbe598f5442470523596e0e064acd1e6e57d8fc6a56620a002f6",
    "tools/luau.exe": "225224aaec01b1fce774c12deea6df8570ce02e29ed4b7bc3ed2f4754436c6a4",
    "tools/lune.exe": "78e4ad166e37f7997954403b0f84e521fa8bc2f20c3823e5f4c2ba67ce942a18",
    "tools/rojo.exe": "e73e956676b8b27ff43f2c5d80e040121e49c2f9e8cc69fd65123799473cf6d3",
    "game-loop/templates/AGENTS.md": "c1b964f31d76f83337153a88dc6e7f7803bb79f534c534d13d1392c67fd70692",
    "game-loop/templates/README.md": "3f27bdec6fde70358547aa0ade91f132ba0f237d039486f6693e35066104ee9f",
    "game-loop/templates/Test-Game.ps1": "4c845f538032ff68784bf53ccdcb2566268e74d123e41c82449834beb352f3d5",
    "game-loop/templates/default.project.json": "aa23b732089d3dcb7ce0965886ef8abc639f35ac83e312e82c064b9a82e4266c",
    "game-loop/checks/place.luau": "f99bc43df6d3bfdd9cc82a85192ce8a57599cd552434003d34126655c8746de7",
    "game-loop/checks/hosted.luau": "bd0fcd4aa0fd588819891464da98591a8fa989a2f445d0342b9ca4ca37a32749",
}
# The menu kit that every game shares. A Spec's inventory never has to name these files.
_KIT = {"src/client/"+n: _ROOT.parent/"ui-kit/src/client"/n for n in ("Ui.luau", "UiMotion.luau")}
_PS_HASH = host.PINS["powershell"]
_RUNTIME = {
    _PATHS[name]: host.PINS[name] for name in ("python", "pythonDll", "win32file")
}
_GRAPH_HASH = host.PINS["graph"]
_PROJECT = "default.project.json"
_WRAPPER = "Test-Game.ps1"
_TREE = "work/Game"
_INV = "tests/inventory.json"
STARTERS = (_INV, "tests/fixture.luau")
_NAMES = ("rojo", "lune", "luau-analyze", _WRAPPER)
_ROOTS = {"client": "StarterPlayer.StarterPlayerScripts.Client",
          "server": "ServerScriptService.Server", "shared": "ReplicatedStorage.Shared"}
_GLOBALS = """game workspace script task Enum Instance Vector2 Vector3 Vector2int16 Vector3int16
    CFrame Ray Rect UDim UDim2 Color3 ColorSequence ColorSequenceKeypoint NumberSequence
    NumberSequenceKeypoint Random BrickColor DateTime Region3 TweenInfo RaycastParams
    OverlapParams NumberRange PhysicalProperties Font Axes Faces warn tick time shared
    typeof buffer utf8 Content PathWaypoint RBXScriptSignal settings""".split()
_TEXT = {".py", ".luau", ".json", ".md", ".txt", ".csv"}
_LIMIT = 256 * 1024 * 1024
_Files = dict[str, bytes]
_Pulse = Callable[[], None]


def _need(ok: object, code: str, why: str = "") -> None:
    if not ok:
        raise Fault(code, why or "Build rejected at " + code)


# What a refused build means, for the agent that has to fix it.
_WHY = {"api": "A script uses something the build forbids. Forbidden are EditableImage, EditableMesh, PartOperation, "
               "SurfaceAppearance, BaseWrap, loadstring, getfenv, setfenv, HttpService, InsertService, SavePlaceAsync, "
               "web addresses, rbxasset:// and require of anything but a variable or instance path",
        "asset": "Every rbxassetid must be {{asset:path}} for a file that art or sound made",
        "diagnostic": "A script contains a testing word such as diagnostic, testhook, fixture, probe or debug, or a nocheck comment",
        "remote": "Remotes may exist only as the .model.json files in the Spec's inventory, each holding just a className",
        "authority": "Server-only code sits in a client or shared script, or a script is in the wrong folder for its type",
        "scripts": "The place needs at least one server script, one client script and one module",
        "copy": "Player text contains a decorative dot character", "model": "A .model.json file has an unsupported class or property",
        "save_suite": "Code that uses DataStoreService needs a migration test and three save tests in the Spec's suite"}


def _boundary[**P, T](fn: Callable[P, T]) -> Callable[P, T]:
    @wraps(fn)
    def guarded(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return fn(*args, **kwargs)
        except Fault:
            raise
        except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError,
                EOFError, wave.Error, win32file.error, OverflowError):
            raise Fault("build_input", "Invalid or inaccessible build input") from None
    return guarded


def _sha(data: bytes) -> Hash:
    return hashlib.sha256(data).hexdigest()


def _json(data: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> Doc:
        obj = dict(pairs)
        _need(len(obj) == len(pairs), "duplicate")
        return obj
    value = json.loads(data.decode(), object_pairs_hook=unique)
    canonical(value)
    return value


def _plain(path: Path) -> None:
    try:
        streams = win32file.FindStreams(str(path))
    except win32file.error as exc:
        if exc.winerror == 38 and path.is_dir():
            return
        raise
    _need(all(name == "::$DATA" for _, name in streams), "ads")


def _pin(path: Path, digest: str) -> None:
    # Windows system components and the installed shared binaries are themselves
    # hardlinked. Only these exact host paths have a separately pinned identity.
    if path == _PS or path.parent == _ROOT.parent / "tools":
        safe(path.parent.parent, path.parent.name)
        _need(not path.lstat().st_file_attributes & 0x400, "link")
        p = path
    else:
        p = safe(path.parent, path.name)
    _plain(p)
    with p.open("rb") as stream:
        _need(hashlib.file_digest(stream, "sha256").hexdigest() == digest, "tool_pin")


def _tools() -> Doc:
    for path, digest in _RUNTIME.items():
        _pin(path, digest)
    for name, digest in _PINS.items():
        _pin(_ROOT.parent / name, digest)
    _pin(_PS, _PS_HASH)
    return {**_PINS, "powershell": _PS_HASH, "build.py": _sha(Path(__file__).read_bytes()),
            "globals": _GLOBALS, "python": sys.version.split()[0],
            "runtime": {p.name: digest for p, digest in _RUNTIME.items()}}


def _text(data: bytes) -> str:
    _need(len(data) <= 4_194_304 and b"\x00" not in data, "text")
    s = data.decode()
    _need(not re.search(r"(?i)\.ROBLOSECURITY|_\|WARNING:|BEGIN .*PRIVATE KEY|"
                        r"(authorization|bearer|password|api[_-]?key|secret(?!(?<=universe\.secret):(?:read|write)\b)|access[_-]?token|"
                        r"pt_pat|cfs_key|cookie|sessionid|x-csrf-token)['\"]?\s*[:=]\s*['\"]?[^\s'\"]{4,}|"
                        r"(authorization|bearer)['\"]?\s+['\"]?[^\s'\"]{4,}|"
                        r"(password|api[_-]?key|secret|access[_-]?token|pt_pat|cfs_key|cookie|sessionid|x-csrf-token)"
                        r"['\"]?\s+['\"]?(?=[^\s'\"]{16,}|[^\s'\"]*\d)[^\s'\"]{6,}|"
                        r"(sk-|gh[pousr]_|github_pat_|AKIA|eyJ)[\w.-]{12,}|"
                        r"https?://[^/\s]+:[^\s/]+@|[?&](sig|token|key|signature|x-amz-signature)=", s), "secret")
    return s


def _paths(paths: list[str]) -> None:
    seen: dict[str, str] = {}
    for name in paths:
        _text(name.encode())
        prefix = ""
        for part in name.split("/"):
            _need(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. -]{0,254}", part)
                  and part[-1] not in " ." and not os.path.isreserved(part), "path")
            prefix += "/" + part
            _need(seen.setdefault(prefix.lower(), prefix) == prefix, "alias")
    _need(len(set(paths)) == len(paths), "duplicate")


def _source(files: _Files, project: bytes, *, text_only: bool = False) -> None:
    _paths(list(files))
    # Real shadows are the one setting a game may choose.
    _need(files.get(_PROJECT) in (project, project.replace(b'"Voxel"', b'"ShadowMap"')), "project")
    for name, data in files.items():
        if name == _PROJECT:
            continue
        _need(re.fullmatch(r"src/(client|server|shared)/[A-Za-z_]\w*(?:\.(?:client|server))?\.luau"
                           r"|src/shared/[A-Za-z_]\w*\.model\.json|tests/[\w-]+\.luau"
                           r"|tests/inventory\.json|(?:art|sound)/[\w.-]+/(?:takes/)?[\w. -]+\."
                           r"(?:blend|glb|png|wav|ogg|py|json|txt|md|csv)|listing/(?:(?:icon|thumb-[\w-]+)\.png|store\.json)",
                           name), "layout")
        _need(not re.search(r"(?i)(?:^|/)(?:init|profile|sitecustomize|usercustomize|__init__|"
                            r"packages?|BuildStamp)(?:\.|/)", name), "startup")
        if Path(name).suffix in _TEXT:
            _text(data)
        else:
            _need(not text_only, "binary")


def _scan(root: Path, *, artifact=False) -> _Files:
    if not artifact:
        safe(root, _PROJECT)
    _plain(root)
    files: _Files = {}
    size = 0
    def visit(folder: Path) -> None:
        nonlocal size
        for child in folder.iterdir():
            rel = child.relative_to(root).as_posix()
            path = safe(root, rel)
            _plain(path)
            if path.is_dir():
                _need((artifact and rel == "takes") or re.fullmatch(r"src(?:/client|/server|/shared)?|tests|listing|"
                                   r"(?:art|sound)(?:/[\w.-]+(?:/takes)?)?", rel), "layout")
                visit(path)
            else:
                size += path.stat().st_size
                _need(size <= _LIMIT and len(files) < 4096, "size")
                files[rel] = path.read_bytes()
    visit(root)
    return files


def _file(ctx: Ctx, path: str, data: bytes) -> Doc:
    suffix = Path(path).suffix
    media = {".zip": "application/zip", ".json": "application/json", ".png": "image/png",
             ".wav": "audio/wav", ".ogg": "audio/ogg", ".glb": "model/gltf-binary"}.get(
                 suffix, "text/plain" if suffix in _TEXT else "application/octet-stream")
    return {"path": path, "bytes": len(data), "sha": ctx.blob(data), "media": media}


def _manifest(ctx: Ctx, kind: str, files: _Files) -> Doc:
    _paths(list(files))
    return validate("Manifest", {"kind": kind, "files": [_file(ctx, k, v) for k, v in sorted(files.items())]})


def _load(ctx: Ctx, digest: Hash, kind: str) -> _Files:
    m = ctx.read("Manifest", digest)
    _need(m["kind"] == kind, "manifest")
    _paths([f["path"] for f in m["files"]])
    _need(sum(f["bytes"] for f in m["files"]) <= 3 * _LIMIT, "size")
    files = {}
    for f in m["files"]:
        data = ctx.raw(f["sha"])
        _need(len(data) == f["bytes"] and _sha(data) == f["sha"], "digest")
        files[f["path"]] = data
    return files


def _templates(slug: str, run: str) -> _Files:
    _need(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug) and len(slug) <= 96
          and not os.path.isreserved(slug) and slug not in {"resources", "collect-the-fallen-stars"}, "slug")
    validate("Id", run)
    values = {"slug": slug, "project": "Game_" + slug.replace("-", "_"), "store": f"gl_{run}_v1"}
    files = {}
    for name in ("AGENTS.md", "README.md", _PROJECT, _WRAPPER):
        path = _ROOT / "templates" / name
        _pin(path, _PINS["game-loop/templates/" + name])
        data = path.read_bytes()
        for key, value in values.items():
            data = data.replace(("{{" + key + "}}").encode(), value.encode())
        files[name] = data
    return files


_RULES = b"""local Rules = {}
function Rules.step(count, action)
    if action ~= "light" then return count end
    return math.min(count + 1, 9999)
end
return Rules
"""

_SERVER = b"""local shared = game:GetService("ReplicatedStorage"):WaitForChild("Shared")
local players = game:GetService("Players")
local rules = require(shared:WaitForChild("Rules"))
local enabled = true

local function part(class, name, position, size, colour)
    local p = Instance.new(class)
    p.Name = name
    p.Anchored = true
    p.Size = size
    p.Position = position
    p.Color = colour
    p.Parent = workspace
    return p
end
part("Part", "Deck", Vector3.new(0, -1, 0), Vector3.new(64, 2, 64), Color3.fromRGB(39, 66, 85))
local spawnPad = part("SpawnLocation", "Pad", Vector3.new(0, 0.25, 3), Vector3.new(8, 0.5, 8), Color3.fromRGB(96, 166, 174))
spawnPad.Neutral = true
spawnPad.Duration = 0
local beacon = part("Part", "Beacon", Vector3.new(0, 4, -6), Vector3.new(4, 4, 4), Color3.fromRGB(81, 100, 121))
beacon.Shape = Enum.PartType.Ball
local last = {}
local function joined(player)
    if player:GetAttribute("Lights") == nil then player:SetAttribute("Lights", 0) end
end
players.PlayerAdded:Connect(joined)
for _, player in players:GetPlayers() do joined(player) end
players.PlayerRemoving:Connect(function(player) last[player] = nil end)
local turns = 0
shared:WaitForChild("Pulse").OnServerEvent:Connect(function(player, ...)
    local now = os.clock()
    if not enabled or select("#", ...) ~= 0 or now - (last[player] or -1) < 0.3 then return end
    local avatar = player.Character
    local root = avatar and avatar:FindFirstChild("HumanoidRootPart")
    local human = avatar and avatar:FindFirstChildOfClass("Humanoid")
    if not root or not human or human.Health <= 0 or (root.Position - beacon.Position).Magnitude > 17 then return end
    last[player] = now
    turns += 1
    beacon.Material = Enum.Material.Neon
    beacon.Color = if turns % 2 == 1 then Color3.fromRGB(255, 166, 46) else Color3.fromRGB(65, 245, 205)
    player:SetAttribute("Lights", rules.step(player:GetAttribute("Lights") or 0, "light"))
end)
"""

_CLIENT = b"""local player = game:GetService("Players").LocalPlayer
local input = game:GetService("UserInputService")
local pulse = game:GetService("ReplicatedStorage"):WaitForChild("Shared"):WaitForChild("Pulse")
local screen = Instance.new("ScreenGui")
screen.ResetOnSpawn = false
screen.Name = "BeaconPanel"
local button = Instance.new("TextButton")
button.AnchorPoint = Vector2.new(0.5, 0.5)
button.Position = UDim2.fromScale(0.5, 0.8)
button.Size = UDim2.fromOffset(216, 66)
button.BackgroundColor3 = Color3.fromRGB(18, 27, 47)
button.TextColor3 = Color3.fromRGB(255, 241, 197)
button.Font = Enum.Font.GothamBold
button.TextSize = 18
button.Parent = screen
Instance.new("UICorner", button)
local function label()
    local key = if input:GetLastInputType() == Enum.UserInputType.Gamepad1 then "[X] "
        elseif input.TouchEnabled then "" else "[E] "
    button.Text = key .. "Light beacon\\nLights " .. (player:GetAttribute("Lights") or 0)
end
player:GetAttributeChangedSignal("Lights"):Connect(label)
input.LastInputTypeChanged:Connect(label)
label()
screen.Parent = player:WaitForChild("PlayerGui")
button.Activated:Connect(function() pulse:FireServer() end)
input.InputBegan:Connect(function(event, processed)
    if not processed and (event.KeyCode == Enum.KeyCode.E or event.KeyCode == Enum.KeyCode.ButtonX) then
        pulse:FireServer()
    end
end)
"""

_LEDGER = b"""local Ledger = {store = "{{store}}"}
function Ledger.migrate(old)
    assert(old.version == 0 or old.version == 1)
    local balance = old.coins
    assert(balance >= 0 and balance <= 1000000 and balance % 1 == 0)
    return {version = 1, coins = balance, owned = old.owned or false, grants = table.clone(old.grants or {})}
end
function Ledger.buy(state)
    if state.coins < 5 or state.owned then return false end
    state.coins -= 5
    state.owned = true
    return true
end
-- The injected atomic operation owns persistence. No client signal is a receipt.
function Ledger.receipt(update, purchase, product, known)
    if product ~= known or type(purchase) ~= "string" or purchase == "" then return "NotProcessedYet" end
    local ok, saved = pcall(update, function(previous)
        local nextState = Ledger.migrate(previous)
        if not nextState.grants[purchase] then
            nextState.coins += 2
            nextState.grants[purchase] = true
        end
        return nextState
    end)
    if ok and saved and saved.grants[purchase] then return "PurchaseGranted" end
    return "NotProcessedYet"
end
return Ledger
"""

_UNIT = b"""local L = require("../src/server/Ledger")
local rules = require("../src/shared/Rules")
local function fresh(n) return {version = 0, coins = n} end
return {
    migration = function()
        local old = fresh(4)
        local migrated = L.migrate(old)
        assert(old.version == 0 and migrated.coins == 4 and migrated.version == 1)
        assert(L.migrate(migrated).coins == 4)
        assert(not pcall(L.migrate, {version = 2, coins = 0}))
        assert(not pcall(L.migrate, fresh(-1)))
        assert(not pcall(L.migrate, fresh(1.5)))
    end,
    balance = function()
        for n = 0, 300 do
            local state = L.migrate(fresh(n))
            local ok = L.buy(state)
            assert(ok == (n >= 5) and state.owned == ok)
            assert(not L.buy(state))
            assert(state.coins == n - (if ok then 5 else 0))
        end
    end,
    receipts = function()
        local state = fresh(3)
        local function commit(fn)
            local attempt = fn(state)
            assert(state.coins == 3 and attempt.coins == 5)
            state = fn(attempt)
            error("lost reply")
        end
        local function update(fn) state = fn(state) return state end
        assert(L.receipt(update, "x", "unknown", "p") == "NotProcessedYet")
        assert(L.receipt(function() error("offline") end, "a", "p", "p") == "NotProcessedYet")
        assert(state.coins == 3)
        assert(L.receipt(commit, "a", "p", "p") == "NotProcessedYet")
        assert(state.coins == 5)
        assert(L.receipt(update, "a", "p", "p") == "PurchaseGranted" and state.coins == 5)
        state = L.migrate(state)
        assert(L.receipt(update, "a", "p", "p") == "PurchaseGranted" and state.coins == 5)
        assert(L.receipt(update, "b", "p", "p") == "PurchaseGranted" and state.coins == 7)
    end,
    interaction = function()
        assert(rules.step(0, "light") == 1 and rules.step(1, "light") == 2)
        assert(rules.step(1, "grant") == 1 and rules.step(9999, "light") == 9999)
    end,
}
"""


def _starter(run: str) -> _Files:
    files = {"src/shared/Rules.luau": _RULES, "src/server/Main.server.luau": _SERVER,
             "src/client/Main.client.luau": _CLIENT,
             "src/server/Ledger.luau": _LEDGER.replace(b"{{store}}", f"gl_{run}_v1".encode()),
             "src/shared/Pulse.model.json": canonical({"className": "RemoteEvent"})}
    files[_INV] = canonical({
        "sources": sorted(files), "remotes": ["Pulse"],
        "units": {"tests/fixture.luau": ["migration", "balance", "receipts", "interaction"]},
        "cases": {"interaction": [[0, "light", 1], [1, "light", 2]],
                  "regression": [[1, "grant", 1], [9999, "light", 9999]]}})
    files["tests/fixture.luau"] = _UNIT
    return files


def _put(root: Path, name: str, data: bytes) -> None:
    p = safe(root, name, write=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    with safe(root, name, write=True).open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def _docs(ctx: Ctx) -> bytes:
    """A game keeps the current text of its generated files. One that differs is rewritten and stops nothing."""
    files = _templates(ctx.game.name, ctx.run)
    project = files.pop(_PROJECT)
    for name, data in files.items():
        path = safe(ctx.game, name, write=True)
        if path.is_file() and path.read_bytes() == data:
            continue
        temp = safe(ctx.game, name + ".tmp", write=True)
        temp.write_bytes(data)
        os.replace(temp, path)
    return project


@_boundary
def scaffold(ctx: Ctx, slug: str) -> Doc:
    """Expand approved templates once and return initial source Manifest, never a target."""
    ctx.pulse()
    _need(ctx.game.name == slug, "slug")
    docs = _templates(slug, ctx.run)
    src = {_PROJECT: docs.pop(_PROJECT), **_starter(ctx.run), **{n: p.read_bytes() for n, p in _KIT.items()}}
    art = _ROOT.parent/"ui-kit/art"
    src |= {"art/kit/"+n: (art/n).read_bytes() for n in ("icons.png", "studs.png", "rays.png")}
    _source(src, src[_PROJECT])
    _need(not set(os.listdir(ctx.game)) - {"loop", "work", *docs}, "occupied")
    tree = safe(ctx.game, _TREE, write=True)
    if tree.parent.exists():
        _need(not set(os.listdir(tree.parent)) - {"Game"}, "occupied")
    if tree.exists() and (tree / _PROJECT).exists():
        _need(all(src.get(n) == d for n, d in _scan(tree).items()), "occupied")
    for name, data in docs.items() | {(_TREE + "/" + k, v) for k, v in src.items()}:
        path = safe(ctx.game, name, write=True)
        if path.exists():
            _plain(path)
            _need(path.read_bytes() == data, "occupied")
        else:
            _put(ctx.game, name, data)
    _need(_scan(tree) == src, "occupied")
    return _manifest(ctx, "source", src)


def _authorized(ctx: Ctx, results: tuple[Hash, ...]) -> dict[Hash, Doc]:
    from journal import Journal
    jobs: dict[str, Doc] = {}
    authorized: dict[Hash, Doc] = {}
    for event in Journal(ctx.game, ctx.run, ctx.now, readonly=True).events():
        if event["type"] == "Dispatched":
            job = ctx.read("Job", event["body"])
            jobs[job["id"]] = job
        if event["type"] == "Reported" and event["body"] in results:
            authorized[event["body"]] = jobs[event["job"]]
    _need(len(authorized) == len(results) > 0, "unreported")
    return authorized


def _changes(ctx: Ctx, base: Hash, initial: _Files, result: Doc, job: Doc) -> dict[str, bytes | None]:
    role = result["role"]
    task = job["task"]
    _paths(task["write"])
    # Art and sound may come from before a version made by hand replaced the source.
    _need(job["id"] == result["job"] and (job["base"] == base or role in ("art", "sound")) and task["role"] == role
          and job["sandbox"] == "W" and job["output"] == result["kind"], "job")
    route = ctx.read("Route", result["route"])
    _need(route["verified"] and route["attestation"] and route["job"] == job["id"] and route["exit"] == 0
          and route["model"] == job["model"] and route["effort"] == job["effort"], "route")
    staged = _load(ctx, result["files"], "change") if result["files"] else {}
    data = ctx.read(result["kind"], result["data"])
    edits: dict[str, bytes | None] = {}
    if role in ("builder", "mechanical"):
        _need(result["kind"] == "Patch" and data["task"] == task["id"]
              and data["base"] == base, "patch")
        for edit in data["edits"]:
            name = edit["path"]
            prior = initial.get(name)
            _need(name not in edits and edit["before"] == (None if prior is None else _sha(prior))
                  and (edit["action"] == "create") == (prior is None), "before")
            content = edit["content"]
            if edit["action"] == "delete":
                _need(content is None, "delete")
                edits[name] = None
            elif content is not None:
                _need(Path(name).suffix in _TEXT, "binary")
                edits[name] = content.encode()
            else:
                _need(role != "mechanical" and name in staged, "binary")
                edits[name] = staged[name]
        if result["files"]:
            _need(staged == {k: v for k, v in edits.items() if v is not None}, "diff")
    else:
        _need((role, result["kind"]) in {("art", "Art"), ("sound", "Sound")}, "role")
        _need(all(k.startswith(role + "/") or (role == "art" and k.startswith("listing/"))
                  for k in staged), "specialist")
        edits.update(staged)
        # Only the library broker may supply dynamic filenames beneath an assigned mix.
    def declared(n):
        if n in task["write"]:
            return True
        match = re.fullmatch(r"(sound/[\w-]+)/takes/[0-9a-f]{12}(?:\.wav|\.original\.(?:wav|ogg)(?:\.json)?)", n)
        return role == "sound" and match and match[1]+"/mix.json" in task["write"]
    _need(all(declared(n) and n != _PROJECT and not n.startswith("tests/") for n in edits), "write")
    return {n: d for n, d in edits.items() if initial.get(n) != d}


def _both(base: bytes | None, one: bytes | None, two: bytes | None) -> bytes:
    """Two builder tasks start from the same source and may edit one file. Combine them unless they touch the same lines."""
    if one is not None and one == two:
        return one
    _need(None not in (base, one, two), "conflict")
    old = base.splitlines(True)
    edits = []
    for new in (one.splitlines(True), two.splitlines(True)):
        matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
        edits += [(i, j, new[a:b]) for tag, i, j, a, b in matcher.get_opcodes() if tag != "equal"]
    out, at = [], 0
    for i, j, lines in sorted(edits, key=lambda e: e[:2]):
        # Edits that meet without a line between them may depend on each other.
        _need(i > at or not at and not out, "conflict")
        out += old[at:i] + lines
        at = j
    return b"".join(out + old[at:])


@_boundary
def integrate(ctx: Ctx, base: Hash, results: tuple[Hash, ...]) -> Doc:
    """Validate the entire batch before moving either tree. Never overwrite a racing edit."""
    project = _docs(ctx)
    tree = safe(ctx.game, _TREE)
    initial = _load(ctx, base, "source")
    _source(initial, project)
    _need(_scan(tree) == initial, "stale")
    jobs = _authorized(ctx, results)
    changes: dict[str, bytes | None] = {}
    owner: dict[str, str] = {}
    for h in results:
        ctx.pulse()
        diff = _changes(ctx, base, initial, ctx.read("Result", h), jobs[h])
        role = ctx.read("Result", h)["role"]
        # A repair may redo a file. Two roles never share one.
        _need(all(owner.get(n, role) == role for n in diff), "conflict")
        if role not in ("art", "sound"):
            for n in changes.keys() & diff.keys():
                diff[n] = _both(initial.get(n), changes[n], diff[n])
        changes.update(diff)
        owner.update(dict.fromkeys(diff, role))
    _paths(list(initial.keys() | changes.keys()))
    final = {n: d for n, d in (initial | changes).items() if d is not None}
    _source(final, project)
    manifest = _manifest(ctx, "source", final)
    _swap(ctx, tree, initial, final)
    return manifest


def _swap(ctx: Ctx, tree: Path, initial: _Files, final: _Files) -> None:
    """Replace the whole source tree, or leave it as it was."""
    with tempfile.TemporaryDirectory(dir=tree.parent) as tmp:
        stage = Path(tmp)
        for name, data in final.items():
            _put(stage, name, data)
        ctx.pulse()
        _need(_scan(tree) == initial, "drift")
        backup = tree.with_name("previous-" + uuid.uuid4().hex)
        _settled(lambda: tree.rename(backup))
        try:
            _need(_scan(backup) == initial, "drift")
            _settled(lambda: stage.rename(tree))
        except BaseException:
            _settled(lambda: backup.rename(tree))  # Windows rename fails if a conflicting tree appeared.
            raise
        # Delete only the exact known files displaced by this commit.
        for name, data in initial.items():
            p = safe(backup, name)
            _need(p.read_bytes() == data, "drift")
            p.unlink()
        for parent in sorted({p for n in initial for p in (backup / n).parents
                              if p.is_relative_to(backup)}, key=lambda p: -len(p.parts)):
            parent.rmdir()


@_boundary
def adopt(ctx: Ctx, base: Hash, folder: Path) -> Doc:
    """Make a version of the game written by hand the source."""
    tree = safe(ctx.game, _TREE)
    initial, final = _load(ctx, base, "source"), _scan(folder)
    _source(final, _docs(ctx))
    _need(_scan(tree) == initial, "stale")
    manifest = _manifest(ctx, "source", final)
    _swap(ctx, tree, initial, final)
    return manifest


_SANDBOX = r"""
-- Only the reviewed harness has access to the host's loader or output.
local function unit(source, imports)
    local env = {
        assert=assert, error=error, ipairs=ipairs, pairs=pairs, next=next,
        pcall=pcall, select=select, tostring=tostring, tonumber=tonumber,
        type=type, typeof=typeof, math=math, string=string, table=table,
        bit32=bit32, utf8=utf8, buffer=buffer, vector=vector,
        print=function(...)  -- Marked, so nothing a test prints can pass for a result
            local said = {...}
            for i = 1, select("#", ...) do said[i] = tostring(said[i]) end
            print("LOOP_SAID " .. (string.gsub(string.sub(table.concat(said, " "), 1, 300), "%c", " ")))
        end,
        require=function(key) return assert(imports[key], "module not approved") end
    }
    local fn = assert(loadstring(source, "unit"))
    setfenv(fn, env)
    return fn()
end
local modules = {}
local failed = false
local function run(source, ids)
    local suite = unit(source, modules)
    local seen = {}
    for _, id in ids do
        if type(suite[id]) ~= "function" then print("LOOP_FAIL assertion") error("missing") end
        local ok, value = pcall(suite[id])
        seen[id] = true
        if not ok or value == false then
            failed = true
            print("LOOP_FAIL " .. id)
            print("LOOP_NOTE " .. id .. " " .. (string.gsub(string.sub(tostring(value), 1, 300), "%c", " ")))
        else
            print("LOOP_OK " .. id)
        end
    end
    for id in suite do
        if not seen[id] then print("LOOP_FAIL assertion") error("extra") end
    end
end
local function load(name, source)
    local ok, value = pcall(unit, source, {})
    if ok then modules[name] = value return end
    failed = true
    print("LOOP_FAIL assertion")
    print("LOOP_NOTE " .. name .. " did not load " .. (string.gsub(string.sub(tostring(value), 1, 300), "%c", " ")))
    modules[name] = {}
end
"""


def _units(files: _Files, tests: _Files, units: Doc) -> bytes:
    # Escaped bytes in a trusted chunk. Compiled data can never close a lexical wrapper.
    def literal(data: bytes) -> str:
        return '"' + "".join(f"\\{b:03d}" for b in data) + '"'
    lines = [_SANDBOX]
    for name, data in files.items():
        if re.fullmatch(r"src/\w+/\w+\.luau", name):
            key = "../" + name[:-5]
            if any(key.encode() in tests[t] for t in units):
                lines.append(f'load("{key}", {literal(data)})')
    for name, ids in units.items():
        lines.append(f'run({literal(tests[name])}, {{{",".join(map(json.dumps, ids))}}})')
    lines.append('if failed then error("assertion") end')
    return "\n".join(lines).encode()


def _suite(ctx: Ctx, spec: Hash, source: _Files | None = None) -> _Files:
    """The tests of a Spec. A version made by hand may bring its own copy of one, when the owner changes a number that
    test holds. Only such a version can: no builder may write tests. Its units keep their names, or the build fails.
    The two files every game starts with are never such a copy."""
    tests: _Files = {}
    for digest in ctx.read("Spec", spec)["suites"]:
        additions = _load(ctx, digest, "suite")
        _need(not tests.keys() & additions.keys(), "duplicate")
        tests.update(additions)
    tests.update((n, d) for n, d in (source or {}).items() if n in tests and n not in STARTERS)
    return tests


def _inventory(files: _Files, tests: _Files, ids: list[str]) -> tuple[Doc, Doc, list[str]]:
    _need(_INV in tests, "suite")
    inv = _json(tests[_INV])
    reviewed = inv.pop("reviewed", {})
    _need(set(inv) == {"units", "sources", "remotes", "cases"} and type(reviewed) is dict, "suite")
    _need(all(n.startswith("src/server/") and n in files and _sha(files[n]) == h
              for n, h in reviewed.items()), "reviewed")
    units = inv["units"]
    _need(isinstance(units, dict) and units and set(tests) == {_INV, *units}
          and all(re.fullmatch(r"tests/[\w-]+\.luau", t) for t in units), "units")
    for t in tests.values():
        _text(t)
    expected = [name for seq in units.values() for name in seq]
    _need(all(type(v) is list and v for v in units.values()) and len(set(expected)) == len(expected)
          and all(re.fullmatch(r"[A-Za-z0-9][\w.-]{0,95}", name, re.ASCII)
                  and name not in {"inventory", "place"} for name in expected), "assertion")
    _need({"interaction", "regression"} <= inv["cases"].keys(), "cases")
    for name, cases in inv["cases"].items():
        validate("Id", name)
        _need(name not in {"assets", "boot", "content"} and cases and
              all(len(row) == 3 and type(row[0]) is type(row[2]) is int
                  and re.fullmatch(r"[\w.-]+", row[1], re.ASCII) for row in cases), "cases")
    instances = {name: {"class": name}
                 for name in ("Lighting", "ReplicatedStorage", "ServerScriptService", "StarterPlayer")}
    instances["StarterPlayer.StarterPlayerScripts"] = {"class": "StarterPlayerScripts"}
    for root in _ROOTS.values():
        instances[root] = {"class": "Folder"}
    remotes: dict[str, str] = {}
    used: set[str] = set()
    src = sorted(k for k in files if k.startswith("src/"))
    for name in src:
        _, area, leaf = name.split("/")
        label = leaf.split(".")[0]
        path = _ROOTS[area] + "." + label
        _need(path not in instances, "inventory")
        data = files[name]
        s = _text(data)
        _need(not re.search(r"(?i)diagnostic|testhook|testservice|loop[_-]?(?:driver|probe|test|result)|"
                            r"gettestargs|virtualinput|testfixture|_spec\b|debugremote|--!\s*(nocheck|nolint)",
                            s + " " + leaf) and not re.match(r"(?i)test|fixture|probe|debug|spec\.", leaf), "diagnostic")
        _need(not re.search(r"(?i)EditableImage|EditableMesh|PartOperation|SurfaceAppearance|BaseWrap|"
                            r"loadstring|getfenv|setfenv|\brequire\b(?!\s*\(\s*[A-Za-z_])|HttpService|InsertService|"
                            r"SavePlaceAsync|rbxasset://|https?://", s), "api")
        if re.search(r"DataStoreService|MarketplaceService", s):
            _need(name in reviewed, "api")
        if "DataStoreService" in s:
            _need(any("migrat" in n for n in expected) and sum("save" in n for n in expected) >= 3, "save_suite")
        _need(not re.search(r"(?i)UnreliableRemoteEvent|Remote(?:Event|Function)", s)
              or leaf.endswith(".model.json"), "remote")
        if area != "server":
            _need(not re.search(r"OnServer(?:Event|Invoke)|ProcessReceipt|PurchaseGranted|UpdateAsync", s), "authority")
        used.update(re.findall(r"rbxassetid://([1-9]\d*)\b", s))
        _need(s.count("rbxassetid") == len(re.findall(r"rbxassetid://[1-9]\d*\b", s)), "asset")
        if leaf.endswith(".model.json"):
            model = _json(data)
            cls = model["className"]
            if cls in {"RemoteEvent", "RemoteFunction"}:
                _need(set(model) == {"className"} and label in inv["remotes"], "remote")
                remotes[path] = cls
                instances[path] = {"class": cls}
            else:
                prop = {"Sound": "SoundId", "Decal": "Texture"}.get(cls)
                _need(prop and set(model) == {"className", "properties"} and set(model["properties"]) == {prop}, "model")
                value = model["properties"][prop]
                _need(re.fullmatch(r"rbxassetid://[1-9]\d*", value), "asset")
                instances[path] = {"class": cls, "property": prop, "value": value}
        else:
            cls = "ModuleScript"
            if leaf.endswith(".server.luau"):
                _need(area == "server", "authority")
                cls = "Script"
            if leaf.endswith(".client.luau"):
                _need(area == "client", "authority")
                cls = "LocalScript"
            instances[path] = {"class": cls, "source": name, "sha": _sha(data)}
    have = sorted(k.split(".")[-1] for k in remotes)
    _need(sorted(inv["remotes"]) == have, "remote", f"The Spec's inventory names the remotes {sorted(inv['remotes'])}. The source has {have}")
    _need(sorted(used) == sorted(ids), "asset")
    _need(set(inv["sources"])-_KIT.keys() == set(src)-_KIT.keys(), "inventory", "The source must hold exactly the files in the Spec's inventory. "
          f"Missing {sorted(set(inv['sources'])-set(src))}. Extra {sorted(set(src)-set(inv['sources'])-_KIT.keys())}")
    _need({"Script", "LocalScript", "ModuleScript"} <= {v["class"] for v in instances.values()}, "scripts")
    fingerprint = _sha(canonical({n: _sha(files[n]) for n in src + [_PROJECT]}))
    instances["ReplicatedStorage.Shared.BuildStamp"] = {"class": "StringValue", "property": "Value", "value": fingerprint}
    hosted = {"fingerprint": fingerprint, "assets": sorted(ids),
              "instances": {k: v["class"] for k, v in instances.items()}, "cases": inv["cases"]}
    return {"instances": instances, "remotes": remotes, "units": units}, hosted, [*expected, "inventory", "place"]


def _environment(home: Path) -> dict[str, str]:
    return {"SystemRoot": r"C:\Windows", "WINDIR": r"C:\Windows", "PATH": r"C:\Windows\System32", "PATHEXT": ".EXE",
            "PSModulePath": str(_PS.parent / "Modules"), "POWERSHELL_TELEMETRY_OPTOUT": "1",
            **dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
                             "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"), str(home))}


def _exec(argv: list[str], root: Path, pulse: _Pulse) -> tuple[int, str]:
    pulse()
    home = root / "private"
    home.mkdir(exist_ok=True)
    out = bytearray()
    deadline = time.monotonic() + 60
    with subprocess.Popen(argv, cwd=root, env=_environment(home), close_fds=True, shell=False,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        def drain() -> None:
            assert proc.stdout
            while block := proc.stdout.read1(8192):
                out.extend(block)
                if len(out) > 262144:
                    return
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            while proc.poll() is None or reader.is_alive():
                pulse()
                _need(time.monotonic() < deadline, "timeout")
                _need(len(out) <= 262144, "output_limit")
                time.sleep(0.025)
            _need(len(out) <= 262144, "output_limit")
            return proc.returncode, out.decode("utf-8", errors="replace")
        finally:
            if proc.poll() is None:
                proc.kill()
            reader.join(1)


def _diagnostics(raw: str) -> tuple[str, ...]:
    # Return only coordinates and fixed categories. Source lines, paths and messages are untrusted.
    lines = []
    for match in re.finditer(r"(?im)(?:^|[/\\])src[/\\](client|server|shared)[/\\](\w{1,64}(?:\.\w+)?\.luau)"
                             r"[:(](\d{1,6})[:,](\d{1,6})[):]", raw):
        area, file, row, col = match.groups()
        suffix = raw[match.end():match.end()+32]
        category = next((c for c in ("SyntaxError", "TypeError", "UnknownGlobal", "LocalUnused")
                         if c in suffix), "check source")
        lines.append(f"src/{area}/{file}({row},{col}) {category}")
        if len(lines) == 8:
            break
    return tuple(lines or ["build check failed"])


class _AssertionFailed(Fault):
    """A test failure, distinct from a cancellation, quota or transport fault."""


def _notes(out: str, root: Path) -> tuple[str, ...]:
    """What the tools said, for the author of the code. Bounded plain text without the staging path."""
    keep = []
    for line in out.replace(str(root) + os.sep, "").splitlines():
        if line.startswith("LOOP_NOTE ") or re.search(r"\bsrc[/\\]\w+[/\\]\w", line):
            line = re.sub(r"^\S*?(?=\bsrc[/\\])", "", line) if not line.startswith("LOOP_NOTE ") else line[10:]
            keep.append("".join(c for c in line if c.isprintable())[:400])
    return tuple(dict.fromkeys(keep))[:30]


def _explain(fault: Fault) -> tuple[str, ...]:
    said = getattr(fault, "notes", ())
    why = fault.detail if fault.detail not in ("Build rejected at " + fault.code, "Named build check failed") else ""
    return tuple(said) or tuple(x for x in (why or _WHY.get(fault.code, ""),) if x)


def _run(name: str, files: _Files, tests: _Files, ids: list[str], pulse: _Pulse) -> tuple[bytes, _Files, list[str]]:
    _need(name in _NAMES, "recipe")
    plan, hosted, expected = _inventory(files, tests, ids)
    materialized = {**tests, "hosted.json": canonical(hosted), "expected.json": canonical(plan)}
    with tempfile.TemporaryDirectory(prefix="gl-") as tmp:
        root = Path(tmp)
        for path, data in files.items():
            if path == _PROJECT or path.startswith("src/"):
                _put(root, path, data)
        _put(root, "src/shared/BuildStamp.model.json", canonical({
            "className": "StringValue", "properties": {"Value": hosted["fingerprint"]}}))
        _put(root, "expected.json", materialized["expected.json"])
        _put(root, "units.luau", _units(files, tests, plan["units"]))
        (root / ".luaurc").write_bytes(canonical({"globals": _GLOBALS}))
        tools = _ROOT.parent / "tools"
        argv = {
            "rojo": [str(tools / "rojo.exe"), "build", _PROJECT, "-o", "clean.rbxl"],
            "luau-analyze": [str(tools / "luau-analyze.exe"), "--mode=nonstrict", "src"],
            "lune": [str(tools / "lune.exe"), "run", str(_ROOT / "checks/place.luau"), "expected.json"],
            _WRAPPER: [str(_PS), "-NoLogo", "-NoProfile", "-NonInteractive",
                       "-File", str(_ROOT / "templates" / _WRAPPER)],
        }[name]
        _tools()
        code, out = _exec(argv, root, pulse)
        if code:
            gate = re.search(r"(?m)^LOOP_FAIL ([\w.-]{1,96})\r?$", out, re.ASCII)
            if gate and gate[1] in set(expected) | _GATES:
                fault = _AssertionFailed(gate[1], "Named build check failed")
            else:
                fault = Fault("tool_exit", "\n".join(_diagnostics(out)))
            fault.notes = _notes(out, root)
            raise fault
        if name == _WRAPPER:
            _need(re.findall(r"(?m)^LOOP_OK ([\w.-]+)\r?$", out) == expected, "assertion")
        if name == "lune":
            _need(out.strip() == "LOOP_OK inventory", "inventory")
        binary = b""
        if name in ("rojo", _WRAPPER):
            binary = safe(root, "clean.rbxl").read_bytes()
            _need(binary.startswith(b"<roblox!\x89\xff\r\n\x1a\n") and len(binary) <= _LIMIT, "binary")
        return binary, materialized, expected


def _worker_source(ctx: Ctx) -> tuple[_Files, Doc | None]:
    _need(ctx.work.is_relative_to(ctx.game), "scope")
    rel = ctx.work.relative_to(ctx.game).as_posix()
    _need(rel == _TREE or re.fullmatch(r"loop/jobs/[\w.-]+/work", rel), "scope")
    project = _docs(ctx)
    files = _scan(safe(ctx.game, rel))
    _source(files, project, text_only=rel != _TREE)
    if rel == _TREE:
        return files, None
    from journal import Journal
    history = Journal(ctx.game, ctx.run, ctx.now, readonly=True)
    dispatch = next((e for e in reversed(tuple(history.events())) if e["type"] == "Dispatched"), None)
    _need(dispatch, "scope")
    job = ctx.read("Job", dispatch["body"])
    _need(job["id"] == ctx.work.parent.name and job["sandbox"] == "W" and job["base"], "scope")
    base = _load(ctx, job["base"], "source")
    base = {n: d for n, d in base.items() if n.endswith((".luau", ".json", ".txt", ".md"))}
    for path in files.keys() | base.keys():
        if files.get(path) != base.get(path):
            _need(path in job["task"]["write"] and not path.startswith("tests/"), "drift")
    return files, job


@_boundary
def command(ctx: Ctx, name: str) -> tuple[int, tuple[str, ...]]:
    """Fixed job recipes. No worker-controlled arguments, scripts, paths or output text."""
    _need(type(name) is str and name in _NAMES, "recipe")
    ctx.pulse()
    files, job = _worker_source(ctx)
    tests = {n: d for n, d in _starter(ctx.run).items() if n.startswith("tests/")}
    if job and job["spec"]:
        tests = _suite(ctx, job["spec"], files)
    else:
        _need(all(tests.get(n) == d for n, d in files.items() if n.startswith("tests/")), "suite")
    assets = ctx.read("Build", job["build"])["assets"] if job and job["build"] else []
    # Uploads and the save review come later. Stand in for both, so a correct change can pass here.
    from provision import TOKEN
    names: dict[bytes, bytes] = {}
    def stand(match: re.Match[bytes]) -> bytes:
        return names.setdefault(match[0], str(9_000_000_001 + len(names)).encode())
    files = {n: TOKEN.sub(stand, d) if n.startswith("src/") else d for n, d in files.items()}
    tests = {n: TOKEN.sub(stand, d) for n, d in tests.items()}
    used = set(re.findall(rb"rbxassetid://([1-9]\d*)\b", b"\n".join(d for n, d in files.items() if n.startswith("src/"))))
    known = {n.encode() for asset in assets for n in (asset["hosted"], *asset["children"])} | set(names.values())
    ids = sorted(n.decode() for n in used & known)
    inv = _json(tests[_INV])
    tests[_INV] = canonical({**inv, "reviewed": {n: _sha(d) for n, d in files.items() if n.startswith("src/server/")
                             and re.search(rb"DataStoreService|MarketplaceService", d)}})
    try:
        _, _, expected = _run(name, files, tests, ids, ctx.pulse)
    except Fault as fault:
        if fault.code == "tool_exit":
            return 1, tuple(getattr(fault, "notes", ())) or (fault.detail,)
        if isinstance(fault, _AssertionFailed) or fault.code in _GATES:
            return 1, (fault.code + " check failed", *_explain(fault))
        raise
    return 0, ("passed", *(expected if name == _WRAPPER else ()))


def _zip(files: _Files) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(name), data)
    return buffer.getvalue()


def _check(ctx: Ctx, build: Hash | None, kind: str, expected: list[str],
           proof: Doc, error: str | None = None) -> Doc:
    anchor = ctx.blob(canonical(proof))
    return validate("Check", {"id": kind, "profile": "local", "seed": 0, "runId": uuid.uuid4().hex,
                             "build": build, "expected": expected, "observed": [] if error else expected,
                             "result": "fail" if error else "pass", "metrics": [],
                             "anchors": [{"file": anchor, "atMs": None, "locator": kind}],
                             "reason": error or "All named checks passed"})


def _bindings(ctx: Ctx, assets: tuple[Doc, ...], catalog: Hash | None, files: _Files, tests: _Files) -> list[str]:
    ids = []
    inputs = {_sha(v) for k, v in files.items() if k.startswith(("art/", "sound/", "listing/"))}
    source = b"\n".join(v for k, v in files.items() if k.startswith("src/"))
    for asset in assets:
        validate("Asset", asset)
        _need(asset["input"] in inputs, "asset")
        for key, op in (("receipt", "asset"), ("use", "grant_use")):
            _need(asset[key], "asset")
            receipt = ctx.read("Receipt", asset[key])
            _need(receipt["status"] == "applied" and (op == "grant_use" or receipt["resource"] == asset["hosted"]), "asset")
            intent = ctx.read("Intent", receipt["intent"])
            _need(intent["op"] == op and intent["run"] == ctx.run and intent["key"] == receipt["key"], "asset")
            effect = ctx.read("Effect", intent["payload"])
            _need(effect["op"] == op, "asset")
            if op == "asset":
                _need((effect["input"], effect["assetType"], effect["rights"]) ==
                      (asset["input"], asset["type"], asset["rights"]), "asset")
            else:
                _need(receipt["resource"] == effect["asset"] and
                      asset["hosted"] in (effect["asset"], *effect.get("more", ())), "asset")
        _need(ctx.raw(asset["rights"]), "rights")
        own = [asset["hosted"], *asset["children"]]
        if asset["type"] == "Model":
            # A game loads the mesh in it by the mesh's own ID, and nothing else in it has to be used.
            own = [i for i in own if re.search(rb"rbxassetid://" + i.encode() + rb"\b", source)]
            _need(own, "asset", "Nothing in the source uses a model that was uploaded for it")
        ids.extend(own)
    items = ctx.read("Catalog", catalog)["items"] if catalog else []
    _need(all(i["hosted"] and not i["forSale"] and i["receiptTests"] is None for i in items)
          and len({i["hosted"] for i in items}) == len({i["key"] for i in items}) == len(items), "catalog")
    commerce = b"\n".join(d for n, d in files.items() if n.startswith("src/server/") and
                          (b"MarketplaceService" in d or b"ProcessReceipt" in d))
    if items or commerce:
        _need(items and commerce, "commerce_suite")
        units = _json(tests[_INV])["units"]
        names = {case for group in units.values() for case in group}
        for item in items:
            sku = item["hosted"]
            required = {"cancel","storage_failure","forged_input","price_mismatch","decline", "disconnect", "reconnect", "forged", "price", "failure", "retry"}
            if item["kind"] == "product":
                required.update({"unknown_product","unknown", "duplicate", "beforeCommit", "afterCommit"})
            else:
                required.update({"stale", "restore"})
            # The suite is frozen before Roblox gives an item its ID, so its tests may be named by the item's key instead.
            _need(re.search(rb"\b" + sku.encode() + rb"\b", commerce), "commerce_suite",
                  f"The server code does not hold the ID of {item['key']}. Write it as {{{{sku:{item['key']}}}}}.")
            missing = sorted(name for name in required if not names & {f"commerce.{sku}.{name}", f"commerce.{item['key']}.{name}"})
            _need(not missing, "commerce_suite", f"The Spec's suite has no test named commerce.{item['key']}. followed by "
                  + ", ".join(missing) + ". Only a replan can add tests.")
        dispatchers = re.findall(rb"\bProcessReceipt\s*=", commerce)
        _need(len(dispatchers) == int(any(i["kind"] == "product" for i in items)), "dispatcher")
    return ids


_RECOVERY = (b"Check target, privacy, current head and save compatibility before any recovery. "
             b"Rebuild source.zip in isolation with the pinned tools. Compare the tested game.rbxl. "
             b"Keep the original bytes. Require fresh Director approval and publisher verification. "
             b"No automatic rollback or save writes.\n")


@_boundary
def candidate(ctx: Ctx, source: Hash, spec: Hash, assets: tuple[Doc, ...],
              catalog: Hash | None) -> tuple[Doc | None, tuple[Doc, ...]]:
    """Build from immutable source. Bind the original bytes and the exact suite before returning."""
    ctx.pulse()
    files = _load(ctx, source, "source")
    _source(files, _docs(ctx))
    _need(files == _scan(safe(ctx.game, _TREE)), "stale")
    tools = ctx.blob(canonical(_tools()))
    tests = _suite(ctx, spec, files)
    try:
        from provision import materialize
        live, tests = materialize(ctx, files, tests, assets, catalog, source)
        ids = _bindings(ctx, assets, catalog, live, tests)
        clean, suite, expected = _run(_WRAPPER, live, tests, ids, ctx.pulse)
    except Fault as fault:
        if not isinstance(fault, _AssertionFailed) and fault.code not in _GATES:
            raise
        proof = {"source": source, "spec": spec, "failure": fault.code, "tools": tools}
        return None, (_check(ctx, None, "build", ["build"], proof, "\n".join((fault.code, *_explain(fault)))[:4000]),)
    archive = {"game.rbxl": clean, "source.zip": _zip(files), "RECOVERY.md": _RECOVERY}
    obj = validate("Build", {"source": source, "spec": spec, "tools": tools, "assets": list(assets),
            "clean": _file(ctx, "game.rbxl", clean), "catalog": catalog,
            "suite": ctx.put("Manifest", _manifest(ctx, "suite", suite)),
            "archive": ctx.put("Manifest", _manifest(ctx, "archive", archive))})
    digest = ctx.put("Build", obj)
    ctx.pulse()
    _need(files == _scan(safe(ctx.game, _TREE)), "drift")
    return obj, (_check(ctx, digest, "build", expected, {"build": digest, "observed": expected}),)


_GATES = {"alias", "api", "asset", "assertion", "authority", "balance", "binary", "cases", "copy",
          "rights", "tool_exit", "catalog", "commerce_suite", "dispatcher", "reviewed", "save_suite",
          "diagnostic", "disabled", "interaction", "inventory", "migration", "missing", "model",
          "receipts", "remote", "script", "scripts", "source", "suite", "units"}


@_boundary
def restore(ctx: Ctx, build: Hash) -> Doc:
    """Compare a fresh build to the archived original. Never extract untrusted zip paths."""
    ctx.pulse()
    obj = ctx.read("Build", build)
    archive = _load(ctx, obj["archive"], "archive")
    files = _load(ctx, obj["source"], "source")
    _source(files, _templates(ctx.game.name, ctx.run)[_PROJECT])
    proof = {"build": build, "archive": obj["archive"]}
    try:
        _need(set(archive) == {"source.zip", "game.rbxl", "RECOVERY.md"}
              and archive["source.zip"] == _zip(files) and archive["RECOVERY.md"] == _RECOVERY
              and _file(ctx, "game.rbxl", archive["game.rbxl"]) == obj["clean"], "archive")
        _need(ctx.raw(obj["tools"]) == canonical(_tools()), "environment")
        with zipfile.ZipFile(io.BytesIO(archive["source.zip"])) as zip_source:
            files = {item.filename: zip_source.read(item) for item in zip_source.infolist()}
        tests = _suite(ctx, obj["spec"], files)
        from provision import materialize
        files, tests = materialize(ctx, files, tests, obj["assets"], obj["catalog"], obj["source"])
        ids = _bindings(ctx, tuple(obj["assets"]), obj["catalog"], files, tests)
        clean, suite, _ = _run(_WRAPPER, files, tests, ids, ctx.pulse)
        _need(_load(ctx, obj["suite"], "suite") == suite, "suite")
        proof["rebuilt"] = _sha(clean)
        _need(clean == archive["game.rbxl"], "rebuild")
    except Fault as fault:
        if not isinstance(fault, _AssertionFailed) and fault.code not in {"archive", "environment", "rebuild", "suite", "tool_exit"} | _GATES:
            raise
        return _check(ctx, build, "restore", ["restore"], proof, fault.code)
    return _check(ctx, build, "restore", ["restore"], proof)

def _layout(parts: Doc) -> _Files:
    """Render three matched, same-scale planning views. No execution of submitted Blender files."""
    from PIL import Image, ImageDraw
    validate("Parts", parts)
    _need(parts["studsPerUnit"] > 0 and len(parts["pieces"]) <= 1024, "parts")
    bounds = []
    for piece in parts["pieces"]:
        dims = piece["dimensions"]
        _need(min(dims) > 0 and re.fullmatch("#[0-9a-fA-F]{6}", piece["colour"]), "parts")
        center = [(a + b) / 2 for a, b in zip(piece["start"], piece["end"])]
        lo = [c - d / 2 for c, d in zip(center, dims)]
        hi = [c + d / 2 for c, d in zip(center, dims)]
        bounds.append((lo, hi, piece["colour"]))
    low = [min(a[i] for a, _, _ in bounds) for i in range(3)]
    high = [max(b[i] for _, b, _ in bounds) for i in range(3)]
    span = max(b - a for a, b in zip(low, high))
    _need(1e-6 < span < 1e6, "parts")
    def pos(v: float, axis: int) -> float:
        return 256 + (v - (low[axis] + high[axis]) / 2) * 464 / span
    images = {}
    for label, x, y in (("front", 0, 1), ("side", 2, 1), ("top", 0, 2)):
        canvas = Image.new("RGB", (512, 512), "white")
        draw = ImageDraw.Draw(canvas)
        for a, b, colour in sorted(bounds, key=lambda box: box[1][3-x-y]):
            draw.rectangle((pos(a[x], x), 512-pos(b[y], y), pos(b[x], x), 512-pos(a[y], y)),
                           fill=colour, outline="#212529")
        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        images["layout-" + label + ".png"] = buf.getvalue()
    return images


_SHAPE = dict(start=(0, 8640000), length=(1, 8640000), rate=(.25, 4), low=(40, 20000), high=(20, 12000),
              decay=(48, 480000), limit=(.02, 1))


def _shape(samples: Any, event: Doc) -> Any:
    """The optional edits of one take, in the order they apply: cut, speed, filters, decay."""
    import numpy as np
    start = event.get("start", 0)
    samples = samples[start:start+event.get("length", len(samples))]
    if "rate" in event and len(samples) > 1:
        x = np.arange(0, len(samples)-1, event["rate"])
        samples = np.stack([np.interp(x, np.arange(len(samples)), c) for c in samples.T], axis=1).astype(np.float32)
    if ("low" in event or "high" in event) and len(samples):
        n = len(samples)
        hz = np.fft.rfftfreq(n + 4800, 1/48000)
        gain = np.ones_like(hz)
        if "low" in event:
            gain /= np.sqrt(1 + (hz/event["low"])**4)
        if "high" in event:
            gain *= (hz/event["high"])**2 / np.sqrt(1 + (hz/event["high"])**4)
        samples = np.fft.irfft(np.fft.rfft(samples, n + 4800, axis=0) * gain[:, None], n + 4800, axis=0)[:n].astype(np.float32)
    if "decay" in event:
        samples = samples * (10 ** (-np.arange(len(samples), dtype=np.float32) / event["decay"]))[:, None]
    return samples.copy()


def _levels(master: bytes) -> list[Doc]:
    """Where each sound of the finished file lies and how loud it is, because its author cannot measure."""
    import numpy as np
    import soundfile as sf
    data, _ = sf.read(io.BytesIO(master), dtype="float32", always_2d=True)
    step = 480
    loud = np.array([np.abs(data[i:i+step]).max() > .0005 for i in range(0, len(data), step)] + [False]*6)
    rows, begin = [], None
    for i, on in enumerate(loud):
        if on and begin is None:
            begin = i
        elif begin is not None and not loud[i:i+5].any():
            part = data[begin*step:i*step]
            db = [round(20*float(np.log10(max(v, 1e-6))), 1) for v in (np.abs(part).max(), np.sqrt((part**2).mean()))]
            rows.append(dict(atFrame=begin*step, ms=round(len(part)/48), peak=db[0], rms=db[1]))
            begin = None
    return rows[:200]


def _mix(recipe: Doc, takes: _Files, pulse: _Pulse) -> _Files:
    """Bounded, additive stereo mix of approved PCM takes with sample offsets and fades."""
    import numpy as np
    import soundfile as sf
    _need(set(recipe) == {"frames", "events"} and type(recipe["frames"]) is int
          and 1 <= recipe["frames"] <= 48000 * 180 and 1 <= len(recipe["events"]) <= 512, "mix",
          "mix.json needs exactly frames and events. frames is at most 8640000 and events holds 1 to 512 rows")
    mix = np.zeros((recipe["frames"], 2), dtype=np.float32)
    used: set[str] = set()
    for event in recipe["events"]:
        pulse()
        _need(set(event) - set(_SHAPE) == {"take", "at", "gain", "pan", "fade"}, "mix",
              f"Each event needs take, at, gain, pan and fade, and may add {', '.join(_SHAPE)}. One has {sorted(event)}")
        for key in set(event) & set(_SHAPE):
            lo, hi = _SHAPE[key]
            _need(type(event[key]) in ((int,) if key in ("start", "length", "decay") else (int, float))
                  and lo <= event[key] <= hi, "mix", f"{key} is a number from {lo} to {hi}. Frames are whole")
        name, at, gain, pan, fade = (event[k] for k in ("take", "at", "gain", "pan", "fade"))
        _need(re.fullmatch(r"takes/[\w.-]+\.wav", name) and name in takes and
              type(at) is type(fade) is int and at >= 0 and -1 <= pan <= 1 and 0 < gain <= 2, "mix",
              f"Bad event for {name}. at and fade are whole frames, pan is -1 to 1, gain is above 0 and at most 2")
        with wave.open(io.BytesIO(takes[name]), "rb") as wav:
            n, channels = wav.getnframes(), wav.getnchannels()
            _need(wav.getsampwidth() == 2 and wav.getframerate() == 48000 and channels in (1, 2) and n > 0, "pcm")
            samples = np.frombuffer(wav.readframes(n), dtype="<i2").reshape(n, channels) / np.float32(32768)
        if set(event) & set(_SHAPE):
            samples = _shape(samples, event)
        n = len(samples)
        _need(0 <= 2 * fade <= n and n > 0 and at+n <= len(mix), "pcm",
              f"{name} is {n} frames long here. It must end within the {len(mix)} frames of the mix, and fade is at most half of it")
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)[:, None]
            samples[:fade] *= ramp
            samples[-fade:] *= ramp[::-1]
        samples = samples * np.array([gain * min(1, 1-pan), gain * min(1, 1+pan)], dtype=np.float32)
        if "limit" in event:  # Rounds off peaks above the ceiling and leaves quieter parts alone
            knee = event["limit"] * .7
            size = np.abs(samples)
            samples = np.where(size <= knee, samples, np.sign(samples) * (
                knee + (event["limit"]-knee) * np.tanh((size-knee) / (event["limit"]-knee))))
        mix[at:at+n] += samples
        used.add(name)
    peak = float(np.abs(mix).max())
    _need(used == set(takes) and 0 < peak <= 0.89, "mix_peak", f"The peak is {peak:.3f}. It must be above 0 and at most 0.89. "
          "Scale every gain by the same factor")
    master, encoded = io.BytesIO(), io.BytesIO()
    sf.write(master, mix, 48000, format="WAV", subtype="PCM_24")
    # libsndfile overflows its stack, and takes the process with it, when a long OGG is written in one call.
    with sf.SoundFile(encoded, "w", 48000, 2, format="OGG", subtype="VORBIS") as ogg:
        for i in range(0, len(mix), 4096):
            pulse()
            ogg.write(mix[i:i+4096])
    return {"master.wav": master.getvalue(), "encode.ogg": encoded.getvalue()}


def audible(master: bytes) -> None:
    """Refuse a new mix whose usual level is so low that no code setting makes it comfortable."""
    import numpy as np
    import soundfile as sf
    data, _ = sf.read(io.BytesIO(master), dtype="float32", always_2d=True)
    n = min(4800, len(data))
    level = np.sqrt((data[:len(data)//n*n].reshape(-1, n, data.shape[1]) ** 2).mean(axis=(1, 2)))
    level = level[level > .0005]  # Leave out the silence between sounds
    usual = 20 * float(np.log10(np.median(level))) if len(level) else -99.
    _need(usual >= -34, "mix_quiet", f"The usual level is {usual:.0f} dBFS, too quiet to hear in a game. It must be -34 or more, "
          "and music near -24. Raise the gains together, and lower single loud hits if the peak passes 0.89")


@_boundary
def artifact(ctx: Ctx, kind: str, inputs: Hash) -> Doc:
    """Approved change Manifest in, staged output Manifest out. No executable input format."""
    ctx.pulse()
    _need(kind in {"art", "sound"}, "recipe")
    files = _load(ctx, inputs, "change")
    prefix = "/".join(next(iter(files)).split("/")[:2]) + "/"
    _need(re.fullmatch(kind + r"/[\w.-]+/", prefix) and all(k.startswith(prefix) for k in files), "artifact")
    files = {k[len(prefix):]: v for k, v in files.items()}
    if kind == "art":
        _need(set(files) == {"parts.json"}, "art_recipe")
        result = _layout(_json(files["parts.json"]))
    else:
        _need("mix.json" in files and all(k == "mix.json" or k.endswith(".wav") for k in files), "sound_recipe")
        result = _mix(_json(files.pop("mix.json")), files, ctx.pulse)
    ctx.pulse()
    return _manifest(ctx, "change", {prefix + n: data for n, data in result.items()})


def _graph_root(ctx: Ctx) -> str:
    return "Game_" + _sha(canonical([ctx.game.name, ctx.run, str(ctx.work)]))[:24]


@_boundary
def graph(ctx: Ctx, name: str, args: Doc) -> str:
    """Index only a copy of validated game sources."""
    keys = {"graph.search_graph": {"name_pattern"}, "graph.trace_path": {"function_name", "direction"},
            "graph.get_code_snippet": {"qualified_name"}, "graph.query_graph": {"query"}}
    _need(name in keys and set(args) == keys[name] and
          all(isinstance(s, str) and 0 < len(s) <= 256 for s in args.values()), "graph_args")
    if "query" in args:
        _need(re.fullmatch(r"MATCH \(n:(?:Function|Class|Module|Variable|Method|File)\)"
                           r" RETURN n\.(?:qualified_name|name)(?: LIMIT [1-9]\d?)?", args["query"]), "graph_query")
    else:
        _need(all(re.fullmatch(r"[\w.*^$():|+-]+", s, re.ASCII) for s in args.values())
              and args.get("direction", "both") in ("inbound", "outbound", "both"), "graph_args")
    _pin(_GRAPH, _GRAPH_HASH)
    files, _ = _worker_source(ctx)
    with tempfile.TemporaryDirectory(prefix="gl-index-") as tmp:
        root = Path(tmp)
        project = root / _graph_root(ctx)
        project.mkdir()
        for path, data in files.items():
            if path.startswith("src/") or path == _PROJECT:
                _put(project, path, data)

        def invoke(verb: str, fields: Doc) -> str:
            code, text = _exec([str(_GRAPH), "cli", verb, canonical(fields).decode()], root, ctx.pulse)
            text = "\n".join(x for x in text.splitlines() if not x.startswith("level="))  # The tool logs to the same stream
            _need(not code and text.strip(), "graph_unavailable")
            return text

        invoke("index_repository", {"repo_path": str(project), "mode": "fast", "persistence": False})
        projects = _json(invoke("list_projects", {}).encode())
        matches = [p["name"] for p in projects["projects"] if Path(p["root_path"]) == project]
        _need(len(matches) == 1, "graph_scope")
        query = {**args, "project": matches[0]}
        if "query" in args:
            query["max_rows"] = 32
        if "name_pattern" in args:
            query["limit"] = 32
        result = invoke(name.removeprefix("graph."), query)
        for absolute in (str(project), project.as_posix(), str(project).replace("\\", "\\\\"), matches[0]):
            result = result.replace(absolute, "Game")
        _need(not re.search(r"(?i)[a-z]:[/\\]|\\\\[^\\]|[.][.][/\\]", result), "graph_scope")
        return _text(result.encode())[:8192]


@_boundary
def _local(game: Path) -> Path:
    """Operator's game-root wrapper only. A local output can never become a publish input."""
    _need(game.parent == _ROOT.parent.parent, "location")
    files = _scan(safe(game, _TREE))
    templates = _templates(game.name, "local")
    _need(safe(game, _WRAPPER).read_bytes() == templates[_WRAPPER], "wrapper")
    _source(files, templates[_PROJECT])
    tests = {n: d for n, d in _starter("local").items() if n.startswith("tests/")}
    _need(tests == {n: d for n, d in files.items() if n.startswith("tests/")}, "suite")
    data, _, _ = _run(_WRAPPER, files, tests, [], lambda: None)
    name = "work/local-build/" + uuid.uuid4().hex + ".rbxl"
    _put(game, name, data)
    return safe(game, name)


def _fixtures(root: Path) -> None:
    """Offline Studio controls for a trusted commissioning process, never exposed to a job."""
    run = "fixture-" + uuid.uuid4().hex
    files = {_PROJECT: _templates("beacon", run)[_PROJECT], **_starter(run)}
    tests = {n: v for n, v in files.items() if n.startswith("tests/")}
    server = "src/server/Main.server.luau"
    for name in ("beacon", "broken"):
        if name == "broken":
            _need(files[server].count(b"local enabled = true") == 1, "fixture")
            files[server] = files[server].replace(b"local enabled = true", b"local enabled = false")
        data, _, _ = _run(_WRAPPER, files, tests, [], lambda: None)
        _put(root, name + ".rbxl", data)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--fixtures"]:
            output = Path(tempfile.mkdtemp(prefix="gl-beacon-"))
            _fixtures(output)
            print(output)
        elif len(sys.argv) == 3 and sys.argv[1] == "--local":
            print(_local(Path(sys.argv[2])))
        else:
            raise SystemExit("Expected local game wrapper or --fixtures")
    except Fault as exc:
        raise SystemExit(f"{exc.code} {exc.detail}") from None

_graph = graph  # v1 package callers
