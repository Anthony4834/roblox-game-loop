"""Run from game-loop with python -B -m unittest discover -s tests -p test_studio.py.

Only LOOP_LIVE=1 enters Studio. Live runs require a compiled studio/listen.exe
and Studio MCP already enabled. No Player, global settings or publishing paths.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from contracts import Ctx, Doc, Fault, canonical, validate
from studio import capture, guard, play


def profile() -> Doc:
    return dict(id="desk", clients=1, environment="Studio", device="desktop", resolution="native",
                graphics="auto", network="local", input="keyboard", save="fresh", route="smoke",
                seeds=[7], repetitions=1)


def trial(mode: str = "scripted") -> Doc:
    return dict(id="t1", build="a"*64, spec="b"*64, profile="desk", seed=7, repeat=1, mode=mode,
                persona="newcomer" if mode == "explore" else None, goal="Explore", durationMs=90000,
                fixture=play._sha(b"fixture"), expected=["boot", "input", "change", "release"])


def control(frame: str = "f", **kwargs: object) -> Doc:
    return dict(dict(frame=frame, kind="key", code="W", phase="pulse", ms=150, x=None, y=None), **kwargs)


def binding() -> guard._Binding:
    return guard._Binding("t1", "a"*32, "studio1", "c1", 123, 133000000000000001, 77, (240, 180), True)


def picture(game: int, mark: int = 0, gray: int = 45) -> Image.Image:
    target = binding()
    bits = int(target.nonce[:8], 16) | ((1 << 26 | mark << 24 | game) << 32)
    image = Image.new("RGB", target.size, (gray,) * 3)
    for i in range(60):
        image.putpixel((3*i+1, 1), (255, 0, 255) if bits & 1 << i else (0, 255, 0))
    return image


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, bytes] = {}
        self.events = []
        self.profile = profile()
        self.blob(b"fixture")
        self.ctx = Ctx(path, path, "run", lambda: datetime.now(timezone.utc), self.read,
                       self.data.__getitem__, self.put, self.blob, lambda: None, self.emit)

    def blob(self, raw: bytes) -> str:
        digest = play._sha(raw)
        self.data[digest] = raw
        return digest

    def read(self, name: str, digest: str) -> Doc:
        if name == "Spec":
            return dict(profiles=[self.profile])
        if name == "Build":
            return dict(spec="b"*64, clean=self.clean)
        return validate(name, json.loads(self.data[digest]))

    def put(self, kind: str, data: Doc) -> str:
        return self.blob(canonical(validate(kind, data)))

    def emit(self, kind: str, data: Doc) -> str:
        self.events.append(kind)
        return self.blob(canonical(data))

    def build(self, collision: bool = False) -> None:
        root = self.path
        (root / "server").mkdir()
        (root / "server/Spawn.server.luau").write_text(
            'local pad=Instance.new("SpawnLocation")\n'
            'pad.Size=Vector3.new(96,1,96)\n'
            'pad.Anchored=true\npad.Neutral=true\npad.Parent=workspace\n')
        (root / "client").mkdir()
        (root / "client/Button.client.luau").write_text(
            'local p=game.Players.LocalPlayer\n'
            'local s=Instance.new("ScreenGui",p:WaitForChild("PlayerGui"))\n'
            's.ScreenInsets=Enum.ScreenInsets.None\n'
            'local b=Instance.new("TextButton",s)\n'
            'b.AnchorPoint=Vector2.new(.5,.5)\n'
            'b.Position=UDim2.fromScale(.5,.8)\n'
            'b.Size=UDim2.fromOffset(140,60)\n'
            'b.Text="Light"\n'
            'b.Activated:Connect(function()\n'
            '  local n=(p:GetAttribute("Lights") or 0)+1\n'
            '  p:SetAttribute("Lights",n)\n'
            '  b.Text=tostring(n)\n'
            'end)\n')
        tree = {"$className": "DataModel", "ServerScriptService": {"$path": "server"},
                "Lighting": {"$className": "Lighting", "$properties": {"Technology": "Voxel"}},
                "StarterPlayer": {"$className": "StarterPlayer",
                                  "StarterPlayerScripts": {"$className": "StarterPlayerScripts",
                                                           "Client": {"$path":"client"}}},
                "ReplicatedStorage": {"$className": "ReplicatedStorage"}}
        if collision:
            tree["ReplicatedStorage"]["LoopWire"] = {"$className": "RemoteEvent"}
        (root / "default.project.json").write_bytes(canonical(dict(name="StudioTest", tree=tree)))
        subprocess.run([play._TOOLS / "rojo.exe", "build", "-o", "candidate.rbxl"], cwd=root,
                       check=True, env=guard._environment(root), capture_output=True)
        data = (root / "candidate.rbxl").read_bytes()
        self.clean = play._file(self.ctx, "candidate.rbxl", data, "application/octet-stream")


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.ctx = self.store.ctx

    def rejects(self, code: str, fn, *args, **kwargs) -> None:
        with self.assertRaises(Fault) as caught:
            fn(*args, **kwargs)
        self.assertEqual(code, caught.exception.code)


class Desktop(Base):
    def test_a_clean_trial_of_a_phone_profile_opens_a_plain_window(self) -> None:
        state = dict(localPlay=True, camera="Custom", width=1452, height=772, pos=[0, 0, 0], held=False)
        phone = dict(profile(), resolution="800x360", input="touch")
        for mode, code in (("clean", None), ("scripted", "viewport_profile")):
            fake = SimpleNamespace(proc=1, profile=phone, trial=dict(trial(mode), persona=None), pair=False, started=5,
                                   nonce="a"*32, sid="s", exe=Path("x"), targets={}, records={}, pause=Mock(),
                                   _native=lambda fn: fn())
            with patch.object(play, "_windows", return_value=[(9, 7)]), patch.object(guard, "_process", return_value=6), \
                    patch.object(guard, "_window"), patch.object(capture, "_pixels"), patch.object(capture, "_optical"):
                if code:
                    with self.assertRaises(Fault) as caught:
                        play._Session._view(fake, "c1", state)
                    self.assertEqual(caught.exception.code, code)
                else:
                    play._Session._view(fake, "c1", state)
                    self.assertEqual((fake.targets["c1"].size, fake.targets["c1"].marker_x), ((1452, 772), 0))

    def test_status_exact(self) -> None:
        good = guard._ON + b"\r\n"
        for out, err, rc in ((good, b"", 0), (b"OFF", b"", 0), (b"", b"", 0),
                             (good + b"OFF", b"", 0), (good, b"warning", 0), (good, b"", 1)):
            with patch("subprocess.run", return_value=SimpleNamespace(
                    stdout=out, stderr=err, returncode=rc)) as run:
                if (out, err, rc) == (good, b"", 0):
                    guard.require_on()
                else:
                    self.rejects("desktop_off", guard.require_on)
                self.assertEqual(run.call_count, 1)
                self.assertEqual(run.call_args.args[0][1:], [str(guard._SWITCH), "status"])
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired([], 2)):
            self.rejects("desktop_off", guard.require_on)

    def test_streaming_runs_status_afresh_and_never_toggles(self):
        script = self.ctx.work / "switch.py"
        script.write_text("import sys\nassert sys.argv[1:] == ['status']\nprint(" +
                          repr(guard._ON.decode()) + ")\n")
        import win32process
        def priority():
            return win32process.GetPriorityClass(win32process.GetCurrentProcess())
        usual = priority()
        with patch.object(guard,"_SWITCH",script), guard.streaming():
            self.assertEqual(priority(), subprocess.ABOVE_NORMAL_PRIORITY_CLASS)
            guard.require_on()
            script.write_text("print('OFF')\n")
            self.rejects("desktop_off",guard.require_on)

    def test_streaming_start_is_not_permission(self):
        for body in ("print('OFF')", "import time; time.sleep(3)", "raise SystemExit(1)"):
            script = self.ctx.work / "switch.py"
            script.write_text(body)
            with self.subTest(body=body), patch.object(guard,"_SWITCH",script), guard.streaming():
                self.rejects("desktop_off",guard.require_on)
        with patch.object(guard,"_READER","raise SystemExit"), patch.object(guard.queue.Queue,"get",side_effect=guard.queue.Empty):
            with self.assertRaisesRegex(Fault,"desktop_off"), guard.streaming():
                self.fail("Unready reader admitted work")
        self.assertIsNone(guard._reader)

    def test_off_unknown_before_and_during_every_operation(self) -> None:
        for name in ("launch", "session", "window", "mcp", "frame", "audio", "input", "shutdown"):
            for condition in ("off", "unknown"):
                for at in (0, 1, 2, 3):
                    with self.subTest(name=name, condition=condition, at=at):
                        ctx = replace(self.ctx)
                        calls: list[str] = []
                        vals = iter([None] * at + [Fault("desktop_off", condition)])
                        with patch.object(guard, "require_on", side_effect=vals), patch.object(
                                guard, "_session", side_effect=lambda: calls.append("session") or 4):
                            action = lambda: calls.append(name)
                            if at == 3:
                                guard.guarded(ctx, action)
                                self.assertEqual(len(calls), 3)
                            else:
                                self.rejects("desktop_off", guard.guarded, ctx, action)
                                self.assertEqual(len(calls), at)
                                self.rejects("desktop_off", guard.guarded, ctx, action)
                                self.assertEqual(len(calls), at)

    def test_watchdog_mid_call_and_lost_session(self) -> None:
        ready = threading.Event()
        def check() -> None:
            if ready.is_set():
                raise Fault("desktop_off", "unknown")
        def block() -> None:
            ready.set()
            self.assertTrue(guard._fence(self.ctx).wait(1))
        with patch.object(guard, "_session", return_value=7) as session, patch.object(
                guard, "require_on", side_effect=check):
            self.rejects("desktop_off", guard.guarded, self.ctx, block)
            self.assertEqual(session.call_count, 1)

    def test_fence_keeps_the_first_fault(self):
        with patch.object(guard, "require_on", side_effect=AssertionError):
            for cause, code in ((Fault("audio_gap", "first"), "audio_gap"), (OSError(), "desktop_revoked")):
                ctx = replace(self.ctx)
                for exc in (cause, Fault("audio_lost", "second")):
                    try:
                        raise exc
                    except Exception:
                        guard._fence(ctx).set()
                self.rejects(code, guard._check, ctx)
                rec = capture._Recording(ctx, {}, None, ctx.work)
                rec.run()  # Its own fault is only the closed pipe
                self.assertEqual(rec.failed.code, code)
        with patch.object(guard, "_session", side_effect=[7, 8]), patch.object(guard, "require_on"):
            self.rejects("desktop_session", guard.guarded, replace(self.ctx), lambda: 1)

    def test_every_binding_component(self) -> None:
        expected = binding()
        guard._match(expected, expected)
        for field, value in dict(trial="t2", pid=1, start=expected.start+1, hwnd=77+1,
                                 client="c2", studio="other", nonce="b"*32,
                                 size=(230, 140), play=False).items():
            self.rejects("studio_"+field, guard._match, expected, replace(expected, **{field:value}))
        with patch.object(guard, "guarded") as native:
            self.rejects("capture_binding", capture.start, self.ctx, trial(), "c1", 123, 77)
            native.assert_not_called()

    def test_wrong_target_never_sends_input(self) -> None:
        rpc = Mock()
        rpc.call.return_value = [dict(name="other", studio_id="id")]
        session = play._Session(self.ctx, trial(), profile(), Path("test"), rpc, Path("tmp"),
                                "a"*32, "d"*64, "c"*64, "e"*64, sid="id")
        session.deadline = time.monotonic()+10
        self.rejects("studio_id", session.act, control())
        rpc.call.assert_not_called()
        sid = "11223344-5566-7788-99aa-bbccddeeff00"
        filename = session.stem + ".rbxl"
        listing = [dict(name=filename, file=filename, id=sid, mode="Edit", persistedToCloud=False)]
        self.assertEqual(play._studio_id(listing, session.stem), sid)
        self.rejects("studio_ambiguous", play._studio_id, listing*2, session.stem)

        foreign = dict(name="Other", id="00000000-0000-0000-0000-000000000000")
        self.assertEqual(play._studio_id({"studios":[None, foreign, *listing]}, session.stem), sid)
        self.rejects("studio_ambiguous", play._studio_id, [dict(foreign, id=sid), *listing], session.stem)
        for change in (dict(persistedToCloud=True),dict(file="Other"),dict(name="Other"),dict(id=None),
                       dict(place_id=12),dict(id="malformed")):
            self.assertIsNone(play._studio_id([dict(listing[0], **change),foreign],session.stem))
        self.assertIsNone(play._studio_id([dict(listing[0],pid=19)],session.stem,22))
        self.assertEqual(play._studio_id([dict(listing[0],pid=22)],session.stem,22),sid)
        state = "- Current Studio Mode: Play\n- Available DataModels: Client, Server\n- Focused DataModel in the viewport: Client"
        self.assertEqual(play._state(state), dict(play_state="play",models=["Client","Server"]))
        self.rejects("studio_state", play._state, state+"\n"+state)

    def test_environment(self) -> None:
        with patch.dict(os.environ, {"SENTINEL": "must-not-inherit"}):
            self.assertNotIn("SENTINEL", guard._environment(self.ctx.work))

    def test_qualification_never_promotes_unseen_capabilities(self) -> None:
        with patch.object(play,"_installation",return_value=(Path("version-test/RobloxStudioBeta.exe"),Path("mcp.bat"))), \
                patch.object(play,"_fingerprint",return_value={"listen.exe":None}), \
                patch.object(play._Rpc,"open") as opening:
            rows = play.qualify(self.ctx)
            self.assertEqual([c["id"] for c in rows if c["result"]=="pass"], ["studio.mcp"])
            self.assertEqual(len(rows), 7)
            opening.side_effect = Fault("desktop_off","unknown")
            self.assertTrue(all(c["result"]=="unknown" for c in play.qualify(self.ctx)))
            self.assertEqual(opening.call_count,2)

    def test_audio_watchdog_during_blocked_first_frame(self) -> None:
        rec = capture._Recording(self.ctx, trial(), Mock(), self.ctx.work)
        rec.audio = Mock()
        rec.audio.stdin.closed = False
        with patch.object(guard, "require_on", side_effect=Fault("desktop_off","unknown")) as status:
            thread = threading.Thread(target=rec.watch,daemon=True)
            thread.start()
            self.assertTrue(rec.ready.wait(1))
            thread.join(1)
            self.assertTrue(rec.stop.is_set())
            self.assertTrue(guard._fence(self.ctx).is_set())
            rec.audio.stdin.write.assert_called_once_with(b"ABORT\n")
            status.assert_called_once()

    def test_mid_frame_revocation_fences_output(self) -> None:
        rec = capture._Recording(self.ctx, trial(), capture._Source(
            binding(),Path("test"),"d"*64,"c"*64,"e"*64), self.ctx.work)
        rec.audio = Mock(stdout=io.BytesIO(b"10000000\n"), stdin=Mock(closed=False), returncode=1)
        rec.audio.poll.return_value = None
        with patch.object(guard,"require_on",side_effect=[None,Fault("desktop_off","off")]), \
                patch.object(guard,"_session"), patch.object(guard,"_window") as window, \
                patch.object(capture,"_pixels") as pixels:
            rec.run()
            self.rejects("desktop_off",rec.check)
            window.assert_called_once()
            pixels.assert_not_called()
            rec.audio.stdin.write.assert_called_once_with(b"ABORT\n")


class Injection(Base):
    def test_real_offline_tools_and_delta(self) -> None:
        self.store.build()
        clean = (self.ctx.game / "candidate.rbxl").read_bytes()
        derivative, delta = play.inject(self.ctx, trial())
        self.assertNotEqual(derivative, play._sha(clean))
        self.assertEqual(clean, self.ctx.raw(self.store.clean["sha"]))
        manifest = self.ctx.read("Manifest", delta)
        self.assertEqual(len(manifest["files"]), 4)
        config, _, server, client = (self.ctx.raw(f["sha"]) for f in manifest["files"])
        self.assertNotIn(b"goal", config)
        self.assertNotIn(b"expected", config)
        self.assertNotIn(b"PivotTo", client)
        self.assertNotIn(b".CFrame=", client)
        self.assertIn(b"cfg.clients == 1 and not loading(current)", client)  # Studio starts on a Fixed camera
        self.assertIn(b"SendTouch", client)
        self.assertNotIn(b"pos=p.Character", client)  # A respawn must not end the session
        self.assertIn(b"EndTest", server)
        for i, code in enumerate((client, server, (play._DIR/"start.luau").read_bytes(),
                                  (play._DIR/"driver.luau").read_bytes())):
            path = self.ctx.work / f"check{i}.luau"
            path.write_bytes(code)
            run = subprocess.run([play._TOOLS/"luau-compile.exe", path], cwd=self.ctx.work,
                                 env=guard._environment(self.ctx.work), capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_the_game_is_told_which_version_to_play(self) -> None:
        self.store.build()
        real = play._profile
        with patch.object(play, "_profile", lambda ctx, t: dict(real(ctx, t), id="variants")):
            derivative, delta = play.inject(self.ctx, dict(trial(), seed=trial()["seed"]))
        files = self.ctx.read("Manifest", delta)["files"]
        self.assertEqual(files[-1]["path"], "ReplicatedStorage/LoopVariant")
        self.assertEqual(self.ctx.raw(files[-1]["sha"]), str(trial()["seed"]).encode())
        self.assertTrue(derivative)  # The driver itself checks that the finished file holds the number

    def test_no_driver_collision(self) -> None:
        self.store.build(True)
        self.rejects("studio_delta", play.inject, self.ctx, trial())

    def test_no_shortcuts(self) -> None:
        with patch.object(play, "_session") as enter:
            self.rejects("clean_injection", play.inject, self.ctx, trial("clean"))
            self.rejects("scripted_exploration", play.scripted, self.ctx, trial("explore"))
            self.rejects("interactive_scripted", play.interactive, self.ctx, trial(), Mock())
            enter.assert_not_called()

    def test_end_and_pair(self) -> None:
        views = [dict(client=f"c{i}", uid=-i, server="s", nonce="n", ready=True, actions=2,
                      finished=True, state=dict(held=0, altered=False)) for i in (1,2)]
        def line(**kw) -> bytes:
            return b"LOOP_END "+canonical(dict(dict(trial="t1", nonce="n", server="s", ended=True,
                                                    fixture=trial()["fixture"],build=trial()["build"],
                                                    success=True, chunks=0, views=views), **kw))+b"\n"
        params = (trial(), "n", 2, "s")
        echoed = b'print("LOOP_END " .. http:JSONEncode(result))\nprint("LOOP_SAMPLE " .. payload)\n'
        self.assertEqual(play._receipt(echoed + line(), *params)[0]["views"], views)
        for data, code in ((b"", "end_test"), (line()*2, "end_test"), (line(ended=False), "end_test"),
                           (line(nonce="x"), "studio_nonce"), (line(server="x"), "studio_server"),
                           (line(fixture="b"*64), "studio_fixture"),(line(build="b"*64), "studio_fixture"),
                           (line(views=views[:1]), "client_views"), (line(views=views[:1]*2), "client_views"),
                           (line(views=[views[0],dict(views[1], actions=0)]), "client_handshake"),
                           (line(chunks=1), "sample_count")):
            self.rejects(code, play._receipt, data, *params)


class Controls(Base):
    def test_matching_listing_cannot_qualify_a_dead_fixture(self):
        proc = Mock(returncode=1)
        proc.poll.return_value = 1
        def opened(launch):
            launch()
        def stale(name, args):
            self.assertEqual((name, args), ("list_roblox_studios", {}))
            return [dict(name=launch.call_args.args[2].stem, studio_id="stale", place_id=0)]
        diagnostic = {}
        with patch.object(play, "_installation", return_value=(Path("v/RobloxStudioBeta.exe"),Path("mcp.bat"))), \
                patch.object(play, "_fingerprint", return_value={"listen.exe":None}), \
                patch.object(play, "_launch_place", return_value=Mock(process=proc)) as launch, \
                patch.object(play._Rpc, "open", side_effect=opened), patch.object(play._Rpc, "call", side_effect=stale), \
                patch.object(guard, "guarded", side_effect=lambda ctx, fn: fn()):
            caps = play.qualify(self.ctx, b"<roblox!\x89\xff\r\n\x1a\n", discovery=diagnostic)
        self.assertFalse(diagnostic["fixtureRunning"])
        self.assertTrue(all(c["result"]=="unknown" and c["note"]=="studio_fixture_exited" for c in caps))
        proc.terminate.assert_not_called()

    def test_discovery_distinguishes_early_exit_from_empty_lists(self):
        # Preserve counts only, including when the proxy carries unrelated metadata.
        for exit_code, reason in ((None, "studio_mcp_no_tools"), (1, "studio_fixture_exited")):
            with self.subTest(exit_code=exit_code):
                proc = Mock(returncode=exit_code)
                proc.poll.return_value = exit_code
                proc.wait.side_effect = lambda timeout: setattr(proc, "returncode", 1)
                replies = [dict(protocolVersion="2025-06-18"), {}] + [
                    dict(tools=[], metadata="private-placeholder") for _ in range(3)]
                diagnostic = {}
                with patch.object(play, "_installation", return_value=(Path("v/RobloxStudioBeta.exe"),Path("mcp.bat"))), \
                        patch.object(play, "_fingerprint", return_value={"listen.exe":None}), \
                        patch.object(play, "_launch_place", return_value=Mock(process=proc)), patch("time.sleep"), \
                        patch.object(play._Rpc, "_launch"), patch.object(play._Rpc, "request", side_effect=replies), \
                        patch.object(guard, "guarded", side_effect=lambda ctx, fn: fn()):
                    caps = play.qualify(self.ctx, b"<roblox!\x89\xff\r\n\x1a\n", discovery=diagnostic)
                self.assertEqual(diagnostic, dict(toolCounts=[0,0,0],fixtureRunning=exit_code is None,
                                                  fixtureClosed=True))
                self.assertTrue(all(c["result"]=="unknown" and c["note"]==reason for c in caps))
                self.assertEqual(proc.terminate.call_count, int(exit_code is None))

    def test_proxy_discovery_requires_a_connected_studio(self):
        def tool(name):
            props={} if name=="list_roblox_studios" else {"studio_id":{"type":"string"}}
            return dict(name=name,inputSchema=dict(type="object",properties=props))
        valid={"tools":[tool(name) for name in ("list_roblox_studios","execute_luau","get_studio_state")]}
        empty={"tools":[]}  # Actual StudioMCP tools/list result with no connected server.
        for listings,error in (([empty]*3,"studio_mcp_no_tools"),([{"tools":[tool("save_place")]}],"mcp_schema"),
                               ([empty,valid],None)):
            rpc=play._Rpc(self.ctx,Path("mcp.bat"), self.ctx.work)
            launch=Mock()
            with patch.object(guard,"guarded"), patch("time.sleep"), patch.object(
                    rpc,"request",side_effect=[dict(protocolVersion="2025-06-18"),{},*listings]) as request:
                if error:
                    self.rejects(error,rpc.open,launch)
                else:
                    rpc.open(launch)
                    self.assertEqual(set(rpc.schemas),{t["name"] for t in valid["tools"]})
                launch.assert_called_once_with()
                self.assertEqual([c.args[0] for c in request.call_args_list],
                                 ["initialize","notifications/initialized"]+["tools/list"]*len(listings))

    def test_dispose_only_owned_handle_and_never_after_revocation(self):
        proc=Mock()
        proc.poll.return_value=None
        with patch.object(guard,"guarded",side_effect=lambda ctx,fn:fn()):
            play._dispose(self.ctx,Mock(process=proc),"Trial"+"a"*32)
            proc.terminate.assert_called_once_with()
            proc.wait.assert_called_once_with(8)
            guard._fence(self.ctx).set()
            play._dispose(self.ctx,Mock(process=proc),"Trial"+"a"*32)
            proc.terminate.assert_called_once_with()

    def test_wrong_launch_cannot_receive_mcp_or_termination(self):
        exe = Path("v/RobloxStudioBeta.exe")
        stem = "Trial" + "a"*32
        place = self.ctx.work / (stem+".rbxl")
        proc = Mock(pid=22,args=[exe,"--task","EditFile","--localPlaceFile",place])
        proc.poll.return_value = None
        launch = play._Launch(proc,22,123,exe,place,Mock())
        with patch.object(guard,"guarded",side_effect=lambda ctx,fn:fn()), patch.object(
                guard,"_process",return_value=123):
            for wrong, expected, error in ((replace(launch,pid=11),stem,"studio_launch"),
                    (launch,"Trial"+"b"*32,"studio_launch"),(replace(launch,started=1),stem,"studio_start")):
                rpc = play._Rpc(self.ctx,Path("mcp.bat"),self.ctx.work)
                rpc.pipe = Mock()
                rpc.launch = wrong
                rpc.bind(expected,"fixture")
                self.rejects(error,play._dispose,self.ctx,wrong,expected)
                self.rejects(error,rpc.request,"tools/call",dict(name="get_studio_state",
                             arguments=dict(studio_id="fixture")))
                self.rejects("studio_id",rpc.request,"tools/call",dict(name="get_studio_state",
                             arguments=dict(studio_id="other")))
                rpc.pipe.stdin.write.assert_not_called()
                proc.terminate.assert_not_called()
            play._dispose(self.ctx,launch,stem)
            proc.terminate.assert_called_once_with()

    def test_stale_listing_never_dispatches_to_cached_id(self):
        rpc=play._Rpc(self.ctx, Path("mcp.bat"), self.ctx.work)
        rpc.launch=Mock()
        rpc.bind("Trial"+"a"*32,"11223344-5566-7788-99aa-bbccddeeff00")
        rpc.schemas={"list_roblox_studios":{"type":"object"},
                     "get_studio_state":{"type":"object","properties":{"studio_id":{"type":"string"}}}}
        data={"studios":[{"id":rpc.sid,"file":"Other.rbxl","name":"Other.rbxl","persistedToCloud":False}]}
        with patch.object(rpc,"request",return_value=dict(structuredContent=data)) as request, \
                patch("studio.play.time.monotonic",side_effect=[0,6]):
            self.rejects("studio_id",rpc.call,"get_studio_state",dict(studio_id=rpc.sid))
            request.assert_called_once_with("tools/call",dict(name="list_roblox_studios",arguments={}))

    def test_late_start_script_is_armed_again_and_window_lifted_once(self):
        sid = "11223344-5566-7788-99aa-bbccddeeff00"
        nonce = "a"*32
        replies = iter(["", "", nonce])
        seen = []
        def call(name, args):
            seen.append(name)
            if name == "execute_luau":
                return dict(nonce=next(replies))
            return dict(play_state="play" if seen.count("execute_luau") == 3 else "edit",
                        models=["Edit", "Server"])
        rpc = Mock(call=call)
        (self.ctx.work/"place").mkdir()
        session = play._Session(self.ctx, trial(), profile(), Path("test"), rpc, self.ctx.work/"place",
                                nonce, "d"*64, "c"*64, "e"*64)
        proc = Mock(started=1)
        with patch.object(play, "_bytes", return_value=b""), patch.object(play, "_launch_place", return_value=proc),                 patch.object(play, "_studio_id", return_value=sid), patch.object(session, "_native", lambda fn: fn()),                 patch.object(session, "_port", side_effect=Fault("reached", "Play mode")), patch("studio.play.time.sleep"):
            rpc.open.side_effect = lambda launch: launch()
            self.rejects("reached", session.open)
        self.assertEqual(seen.count("execute_luau"), 3)
        proc.lift.assert_called_once_with(self.ctx, session.stem)

    def test_lift_takes_no_focus(self):
        launch = play._Launch(Mock(), 22, 123, Path("exe"), Path("place"), Mock())
        with patch.object(play._Launch, "verify"), patch.object(play._Launch, "editor", return_value=7),                 patch.object(guard, "_check") as check, patch("win32gui.SetWindowPos") as move,                 patch("win32gui.SetForegroundWindow") as focus:
            launch.lift(self.ctx, "stem")
            self.assertEqual([c.args for c in move.call_args_list], [(7, z, 0, 0, 0, 0, 0x13) for z in (-1, -2)])
            focus.assert_not_called()
            check.side_effect = Fault("desktop_off", "off")
            self.rejects("desktop_off", launch.lift, self.ctx, "stem")
            self.assertEqual(move.call_count, 2)

    def test_focus_is_renewed_only_when_nobody_is_there(self):
        launch = play._Launch(Mock(), 22, 123, Path("exe"), Path("place"), Mock())
        for idle, taken in ((5, False), (600, True)):
            front = [3]
            keys = []
            def give(h):
                if keys:
                    front[0] = h
            with patch.object(play._Launch, "verify"), patch.object(play._Launch, "editor", return_value=7), \
                    patch.object(guard, "_check"), patch.object(play, "_idle", return_value=idle), \
                    patch("win32gui.GetForegroundWindow", side_effect=lambda: front[0]), \
                    patch("win32gui.SetForegroundWindow", side_effect=give), \
                    patch("win32api.keybd_event", side_effect=lambda *a: keys.append(a[0])):
                self.assertIs(launch.focus(self.ctx, "stem"), taken)
            self.assertEqual(keys, [0xE8, 0xE8] if taken else [])

    def test_tool_error_names_the_tool(self):
        rpc = play._Rpc(self.ctx, Path("mcp.bat"), self.ctx.work)
        rpc.schemas = {"list_roblox_studios": {"type": "object"}}
        reply = dict(isError=True, content=[dict(type="text", text="no peer")])
        with patch.object(rpc, "request", return_value=reply), self.assertRaises(Fault) as caught:
            rpc.call("list_roblox_studios", {})
        self.assertEqual((caught.exception.code, caught.exception.detail), ("mcp_error", "list_roblox_studios: no peer"))

    def test_no_mcp_passthrough(self) -> None:
        rpc = play._Rpc(self.ctx,Path("mcp.bat"), self.ctx.work)
        with patch.object(rpc, "request") as request:
            for name in ("character_navigation","save_place","open_place","subagent","http_get"):
                self.rejects("mcp_schema", rpc.call, name, {})
            request.assert_not_called()
        rpc.schemas["user_keyboard_input"] = {
            "type":"object", "properties":{"studio_id":{"type":"string"},"datamodel_type":{"type":"string"},"actions":{"type":"array"}}}
        name, args = play._input(rpc,"issued",control(ms=0,phase="down"),(320,180))
        self.assertEqual((name,args["studio_id"]),("user_keyboard_input","issued"))
        self.assertEqual(args["actions"],[dict(action="keyDown",key_code="W")])
        self.assertIsNone(play._input(rpc,"issued",control(kind="touch"),(320,180)))
        rpc.schemas["user_mouse_input"] = rpc.schemas["user_keyboard_input"]
        click = control(ms=0,phase="down",kind="button",code="MouseButton1",x=.5,y=.5)
        _, args = play._input(rpc,"issued",click,(1452,772),58)
        self.assertEqual((args["actions"][0]["x"],args["actions"][0]["y"]),(726,328))
        self.assertIsNone(play._input(rpc,"issued",dict(click,y=.03),(1452,772),58))

    def test_pair_actor_and_observer(self) -> None:
        before = dict(camera="Custom", pos=[0,0,0], look=[1,0,0], serial=1, held=0, lights=0, ms=0)
        down = dict(before, serial=2, edge="down", held=1, altered=False, code="E", lights=1, ms=10,eventMs=8)
        up = dict(down, serial=3, edge="up", held=0, ms=20,eventMs=18)
        session = play._Session(self.ctx,trial(),dict(profile(),clients=2),Path("Studio"),Mock(),
                                self.ctx.work,"a"*32,"d"*64,"c"*64,"e"*64,
                                deadline=time.monotonic()+5)
        for actor in (1,2):
            session.actor = actor
            def views(state):
                return [state, before] if actor == 1 else [before, state]
            with patch.object(session,"_states",side_effect=[views(before),views(down),views(up)]), \
                    patch.object(session,"pause"), patch.object(session,"_probe") as staged, \
                    patch.object(session,"_port") as send:
                self.assertTrue(session.act(control(code="E")))
                self.assertEqual(staged.call_count,14)
                self.assertEqual([call.args[0] for call in send.call_args_list],["send","release"])
        self.assertEqual(session.credits,{1,2})
        late = dict(up, ms=2050, eventMs=2040)
        with patch.object(session,"_states",side_effect=[[before,before],[before,down],[before,late]]), \
                patch.object(session,"pause"), patch.object(session,"_probe"), \
                patch.object(session,"_port") as send:
            self.rejects("input_duration",session.act,control(code="E"))
            self.assertEqual(send.call_count,2)
        with patch.object(session,"_states",side_effect=[[before,before],[before,down],[before,late]]), \
                patch.object(session,"pause"), patch.object(session,"_probe"), patch.object(session,"_port"):
            session.act(control(code="E",ms=1500))  # The same hold is fine for a longer press
        with patch.object(session,"_states",side_effect=[[before,before],[down,down]]), \
                patch.object(session,"pause"), patch.object(session,"_probe"), \
                patch.object(session,"_port") as send:
            self.rejects("observer_credit",session.act,control(code="E"))
            send.assert_called_once_with("send")

    def test_a_click_keeps_its_receipt_when_the_pointer_moves(self) -> None:
        click = control(kind="button", phase="down", code="MouseButton1", x=.5, y=.5, ms=0)
        before = dict(camera="Custom", pos=[0,0,0], look=[1,0,0], serial=1, held=0, lights=0, ms=0)
        press = dict(serial=2, code="MouseButton1", edge="down", eventMs=8)
        after = dict(before, serial=20, code="MouseMovement", edge="move", held=1, altered=False, lights=1,
                     ms=30, eventMs=25, press=press)
        self.assertTrue(play._effect(click, before, after))
        for wrong in (dict(serial=1), dict(code="E"), dict(eventMs=40)):  # An old or different press is no receipt
            self.rejects("input_receipt", play._effect, click, before, dict(after, press=dict(press, **wrong)))
        self.rejects("input_release", play._effect, click, before, dict(after, press=dict(press, edge="up")))
        self.rejects("input_release", play._effect, click, before, dict(after, held=0))

    def test_bounds_and_held(self) -> None:
        held = {("key", "W")}
        play._control(control(), "f", set(), False)
        play._control(control(ms=0, phase="up"), "f", held, False)
        for kw, code in ((dict(ms=2001), "control_duration"), (dict(code="LeftAlt"), "control_code"),
                         (dict(code="F5"), "control_code"), (dict(ms=0,phase="up"), "control_held"),
                         (dict(x=.5), "control_shape"), (dict(frame="old"), "control_frame"),
                         (dict(kind="move", phase="move", x=1.1, y=0, ms=0, code=None), "control_bounds"),
                         (dict(kind="look", phase="move", x=-513, y=0, ms=0, code=None), "control_bounds"),
                         (dict(kind="teleport"), "schema"), (dict(arbitrary="luau"), "schema")):
            self.rejects(code, play._control, control(**kw), "f", set(), False)
        self.rejects("control_held", play._control, control(), "f", held, False)
        self.rejects("touch_only", play._control, control(kind="button",code="MouseButton1",x=.1,y=.2),
                     "f", set(), True)

    def test_real_touch_observed_effect_and_camera(self) -> None:
        touch = control(kind="touch", phase="down", code="1", x=.2,y=.8, ms=0)
        play._control(touch, "f", set(), True)
        self.assertEqual(len(play._payload(touch)), 14)
        before = dict(camera="Custom", pos=[0,0,0], look=[1,0,0], serial=1, held=0, lights=0, ms=0)
        after = dict(before, serial=2, edge="down", held=1, altered=False, code="Touch",
                     touch=True, lights=1, ms=10,eventMs=8)
        self.assertTrue(play._effect(touch, before, after))
        self.assertFalse(play._effect(touch, before, dict(after, lights=0)))
        for fields, code in ((dict(code="MouseButton1"), "input_receipt"), (dict(touch=False),"touch_receipt"),
                             (dict(held=0), "input_release"), (dict(altered=True), "altered_camera"),
                             (dict(camera="Scriptable"), "altered_camera")):
            self.rejects(code, play._effect, touch, before, dict(after, **fields))

    def test_inputs_studio_ignores_are_refused_before_sending(self) -> None:
        session = Mock(ctx=self.ctx, profile=dict(profile(), input="keyboard"), trial=trial("explore"), mode="studio_bridge",
                       deadline=1e12)
        session.act.return_value = True
        session.observe.side_effect = [(i, i, [dict(type=k, data="x") for k in ("image", "audio")]) for i in range(9)]
        player = play._Player(session)
        def send(**kw):
            return player.call("play.act", dict(control(player.frame), **kw))
        player.call("play.observe", {})
        spot = dict(kind="move", code=None, phase="move", ms=0, x=.5, y=.5)
        self.rejects("keyboard_only", lambda: send(kind="touch", code="1", x=.5, y=.5))
        self.rejects("control_still", lambda: send(**dict(spot, kind="look", x=0, y=0)))
        session.aiming.return_value = False
        self.rejects("look_free", lambda: send(**dict(spot, kind="look", x=90, y=0)))
        self.assertEqual(session.act.call_count, 0)
        send(**spot)
        self.rejects("control_still", lambda: send(**spot))
        send(**dict(spot, x=.6))
        self.assertEqual(session.act.call_count, 2)
        self.assertFalse(player.stopped)

    def test_a_slow_tester_is_warned_and_can_still_finish(self) -> None:
        session = Mock(ctx=self.ctx, profile=profile(), trial=trial("explore"), mode="studio_bridge",
                       deadline=time.monotonic()+60)
        session.act.return_value = True
        session.end.return_value = [dict(trial="t1", client="c1", verified=True, trace=dict(sha="d"*64))]
        session.observe.side_effect = [(i, i, [dict(type=k, data="x") for k in ("image", "audio")]) for i in range(1,9)]
        player = play._Player(session)
        blocks = player.call("play.observe", {})
        self.assertIn("secondsLeft", blocks[-1]["text"])
        for _ in range(2):
            blocks = player.call("play.act", control(player.frame))
        player.call("play.choice", {"choice": "continue"})
        session.deadline = time.monotonic()+5
        player.call("play.observe", {})  # Nothing probed yet, so the session goes on
        player.call("play.act", control(player.frame))
        self.rejects("time_up", player.call, "play.observe", {})
        self.assertFalse(player.stopped)
        player.call("play.finish", {})
        self.assertTrue(player.done)

    def test_explore_choice_finish_and_replay(self) -> None:
        name = "play."
        session = Mock(ctx=self.ctx, profile=profile(), trial=trial("explore"), mode="studio_bridge", deadline=1e12)
        caps = [dict(trial="t1", client="c1", verified=True, trace=dict(sha="d"*64))]
        session.end.return_value = caps
        session.act.return_value = True
        session.observe.side_effect = [(i, i, [dict(type=k, data="x") for k in ("image", "audio")])
                                       for i in range(0,900,100)]
        call = play._Player(session).call
        def frame(blocks) -> str:
            return json.loads(blocks[0]["text"])["frame"]
        f = frame(call(name+"observe", {}))
        f2 = frame(call(name+"act", control(f)))
        self.rejects("control_frame", call, name+"act", control(f))
        self.rejects("choice_early", call, name+"choice", {"choice":"quit"})
        self.assertEqual(session.act.call_count, 1)
        call(name+"act", control(f2))
        call(name+"choice", {"choice":"quit"})
        self.rejects("choice_sealed", call, name+"choice", {"choice":"continue"})
        self.rejects("play_incomplete", call, name+"finish", {})
        self.assertFalse(self.store.events)
        call(name+"act", control(frame(call(name+"observe", {}))))
        call(name+"finish", {})
        self.assertEqual(session.act.call_count, 3)
        self.assertEqual(self.store.events, ["Captured"])
        self.rejects("play_closed", call, name+"finish", {})
        session.end.assert_called_once()

class Commissioning(Base):
    def test_peer_identity_is_a_complete_bijection(self):
        req, nonce = trial(), "c"*32
        server = "01234567-89ab-cdef-0123-456789abcdef"
        def peer(pid,role):
            size = "" if role=="server" else " 960 540"
            return pid, 200+pid, (f"[FLog::CreatorOutput] LOOP_PEER {nonce} {req['fixture']} "
                                  f"{req['build']} {server} {role}{size}\r\n").encode()
        rows = [peer(10,"server"),peer(11,"c1"),peer(12,"c2")]
        self.assertIsNone(play._peers(rows[:2],nonce,req))
        sid, peers = play._peers(rows[::-1],nonce,req)
        self.assertEqual((sid,peers["c1"]["pid"],peers["server"]["start"]),(server,11,210))
        for extra in (peer(11,"c2"),peer(12,"c1")):
            self.rejects("client_views",play._peers,rows[:2]+[extra],nonce,req)
        self.rejects("studio_fixture",play._peers,rows,"e"*32,req)
        for key in ("build","fixture"):
            self.rejects("studio_fixture",play._peers,rows,nonce,dict(req,**{key:"e"*64}))
        other = (12,212,rows[2][2].replace(server.encode(),b"d"*36))
        self.rejects("studio_server",play._peers,rows[:2]+[other],nonce,req)

    def test_pair_swap_and_independent_credits(self):
        size = (700,550)
        def state():
            return dict(ms=1,held=0,camera="Custom",altered=False,lights=0,serial=0,
                        width=700,height=550,pos=[0,0,0],look=[1,0,0])
        views = [state(),state()]
        turns = []
        for actor in (0,1):
            for key in ("E","W","Space"):
                turn = dict(actor=actor+1,key=play._KEYS.index(key)+1,before=views[:])
                for edge in ("down","up"):
                    old = views[actor]
                    views[actor] = dict(old,code=key,held=int(edge=="down"),edge=edge,
                                        lights=old["lights"]+int(key=="E" and edge=="down"),
                                        ms=old["ms"]+100,eventMs=old["ms"]+60,serial=old["serial"]+1)
                    turn[edge] = views[:]
                turns.append(turn)
        self.assertEqual([role for role,_ in play._pair_turns(turns,size)],["c1"]*3+["c2"]*3)
        self.rejects("pair_swap",play._pair_turns,turns[:3]*2,size)
        self.rejects("client_views",play._pair_turns,turns,(701,550))
        turns[0]["down"][1] = dict(state(),lights=1)
        self.rejects("observer_credit",play._pair_turns,turns,size)

    def test_focus_retry_replaces_whole_window(self):
        report = {}
        result = ((dict(result="pass"),),())
        attempts = [Fault("studio_focus","lost"),Fault("perf_background","blur"),result]
        with patch.object(play,"_scripted",side_effect=attempts) as execute, \
                patch.object(guard,"_check") as recheck, patch("time.sleep"):
            self.assertEqual(play.scripted(self.ctx,trial("perf"),diagnostics=report),result)
        self.assertEqual((execute.call_count,recheck.call_count),(3,2))
        self.assertEqual([r["reason"] for r in report["timing"]["discarded"]],
                         ["studio_focus","perf_background"])
        with patch.object(play,"_scripted",side_effect=Fault("studio_focus","lost")) as execute, \
                patch.object(guard,"_check"), patch("time.sleep"):
            self.rejects("studio_focus",play.scripted,self.ctx,trial("perf"),diagnostics=report)
            self.assertEqual(execute.call_count,3)
            self.assertEqual(len(report["timing"]["discarded"]),3)

    def test_no_retry_after_revoke_identity_or_budget_failures(self):
        for code in ("studio_start","studio_id","desktop_revoked","frame.p95","studio_occluded"):
            with patch.object(play,"_scripted",side_effect=Fault(code,"stop")) as execute:
                self.rejects(code,play.scripted,self.ctx,trial("perf"))
                execute.assert_called_once()
        guard._fence(self.ctx).set()
        with patch.object(play,"_scripted",side_effect=Fault("studio_focus","lost")) as execute:
            self.rejects("studio_focus",play.scripted,self.ctx,trial("perf"))
            execute.assert_called_once()

    def test_join_budget_and_stall_count(self):
        def measured(phase,tail):
            samples = tuple(capture._sample(i*17,i*17,"frame",value,"ms",phase)
                            for i,value in enumerate([16]*30+tail))
            return play._budget(play.metrics(samples,profile()))
        self.assertFalse(measured("join",[29.5,244]))
        self.assertEqual(measured("join",[34,244]),"frame.p95")
        self.assertEqual(measured("join",[501]),"frame.p99")
        self.assertTrue(measured("join",[101,150]+[16]*20))
        for phase in ("idle","active","transition","soak"):
            self.assertEqual(measured(phase,[19,20]),"frame.p95")
            self.assertEqual(measured(phase,[26]),"frame.p99")

    def test_script_profiles_are_distinct_complete_intervals(self):
        data = dict(nonce="n",rows=[dict(startMs=5+i*32,endMs=22+i*32,rootsUs={"1":180,"3":120},
                                           nodes=4,categories=2) for i in range(60)])
        rows = data["rows"]
        rows[5].update(rootsUs=[],nodes=0,categories=0)
        samples = play._profile_samples(data,"n")
        self.assertEqual((samples[0]["value"],samples[0]["phase"],samples[5]["value"]),(.3,"profiled",0))
        self.rejects("script_profile",play._profile_samples,data,"wrong")
        self.rejects("script_profile",play._profile_samples,dict(data,rows=rows[:-1]),"n")
        self.rejects("script_profile",play._profile_samples,dict(data,rows=rows[:1]*60),"n")
        rows[5]["nodes"]=1
        self.rejects("script_profile",play._profile_samples,data,"n")

    def test_phone_marker_is_inset_and_still_nonce_bound(self):
        target = replace(binding(),size=(800,360),marker_x=64)
        frame = Image.new("RGB",target.size)
        frame.paste(picture(1000),(64,0))
        self.rejects("frame_nonce",capture._optical,frame,replace(target,nonce="b"*32))
        self.assertEqual(capture._optical(frame,target),(1000,0))
        self.assertEqual(frame.getpixel((65,1)),(0,0,0))

    def test_pair_startup_gap_restarts_once_with_new_trial(self):
        import commission
        err = Fault("capture_startup_gap","unusable recording")
        diag = {}
        with patch.object(play,"scripted",side_effect=[err,err]) as run, patch.object(guard,"_check"):
            self.rejects(err.code,commission.studio,self.ctx,("a","b","c"),"pair",diag)
        ids = [call.args[1]["id"] for call in run.call_args_list]
        self.assertEqual(len(ids),2)
        self.assertNotEqual(*ids)
        self.assertEqual(diag["pairRetry"],dict(discarded=ids[0],reason=err.code,limit=1))
        for name,code in (("pair","frame_drop"),("pair","capture_drift"),("solo",err.code)):
            with patch.object(play,"scripted",side_effect=Fault(code,"lost")) as run:
                self.rejects(code,commission.studio,self.ctx,("a","b","c"),name,{})
                run.assert_called_once()

    def test_early_flash_uses_a_new_scanout_only(self):
        self.assertFalse(capture._pair_due(24000,100,120,False))
        self.assertTrue(capture._pair_due(24000,100,120,True))
        self.assertFalse(capture._pair_due(70000,100,100,True))
        self.assertTrue(capture._pair_due(70000,100,160,False))
        self.assertFalse(capture._pair_due(150000,100,100,False))
        self.rejects("stale_frame",capture._pair_due,1000000,100,100,False)
        self.rejects("stale_frame",capture._pair_due,23000,100,90,True)

    def test_phone_admission_requires_emulation_and_real_viewport(self):
        session = play._Session(self.ctx,dict(trial("explore"),persona="mobile"),
                                dict(profile(),input="touch"),Path("test"),Mock(),self.ctx.work,
                                "a"*32,"d"*64,"c"*64,"e"*64,proc=Mock())
        with patch.object(session,"_native") as native:
            for w,h,touch in ((800,360,False),(1452,812,True),(1,1,True)):
                self.rejects("viewport" if w==1 else "touch_profile",session._view,"c1",
                             dict(width=w,height=h,touch=touch))
            native.assert_not_called()

    def test_focus_observation_preserves_guard_but_identity_failure_revokes(self):
        session = play._Session(self.ctx,trial("perf"),profile(),Path("test"),Mock(),self.ctx.work,
                                "a"*32,"d"*64,"c"*64,"e"*64)
        with patch.object(guard,"_session",return_value=1), patch.object(guard,"require_on"):
            for code in ("studio_focus","studio_start"):
                self.rejects(code,session._native,Mock(side_effect=Fault(code,"failed")))
                self.assertEqual(guard._fence(self.ctx).is_set(),code=="studio_start")


class Evidence(Base):
    def test_per_phase_nearest_rank(self) -> None:
        def rows(high: int):
            samples = tuple(capture._sample(i,i,"frame",value,"ms","active")
                            for i, value in enumerate([12]*98 + [high]*2))
            return play.metrics(samples + (capture._sample(101,101,"frame",12,"ms","idle"),), profile())
        bad = rows(60)
        self.assertEqual(play._budget(rows(17)), "")
        self.assertEqual(play._budget(bad), "frame.p99")
        by_name = {r["name"]:r for r in bad if r["phase"]=="active"}
        self.assertEqual(by_name["frame.p95"]["value"], 12)
        self.assertEqual(by_name["frame.p99"]["value"], 60)
        self.assertEqual(by_name["frame.ge25"]["value"], 2)
        self.assertEqual(by_name["frame.over16_67"]["n"], 100)
        self.assertEqual(play._budget((dict(name="frame.max",phase="active",value=100),)), "frame.max")
        self.rejects("perf_background", play._samples, [dict(rows=[["join",1,1,1,1,1,1,1,1,False]])])
        self.rejects("metric_unit", play.metrics, (capture._sample(0,0,"frame",10,"s","active"),),profile())

    def test_assertion_multiset(self) -> None:
        session = play._Session(self.ctx, trial(), profile(), Path("test"), Mock(), self.ctx.work,
                                "n","d","c","e")
        session.facts.update(trial()["expected"])
        self.assertEqual(session._check([])["result"], "pass")
        session.trial["expected"].append("fake")
        result = session._check([])
        self.assertEqual((result["result"],result["reason"]), ("fail","assertion_multiset"))

    def test_verified_optical_window(self) -> None:
        self.assertEqual(capture._optical(picture(100,1), binding()), (100,1))
        self.rejects("frame_nonce", capture._optical, picture(100), replace(binding(),client="c2"))
        self.rejects("frame_nonce", capture._optical, picture(100), replace(binding(),nonce="b"*32))
        self.rejects("black_frame", capture._optical, picture(100,0,0), binding())
        self.rejects("frame_marker", capture._optical, Image.new("RGB",binding().size), binding())
        clear = Image.new("RGB", binding().size)
        bits = int(binding().nonce[:8],16) | 4321 << 32 | 1 << 58
        for i in range(60):
            clear.paste((255,0,255) if bits >> i & 1 else (0,255,0), (i*3,0,i*3+3,3))
        hurt = Image.blend(clear, Image.new("RGB", clear.size, (184,2,2)), .7)  # Roblox's damage tint
        self.assertEqual(capture._optical(hurt.copy(), binding()), (4321,0))
        self.rejects("frame_marker", capture._optical, Image.blend(clear, Image.new("RGB",clear.size), .95), binding())
        self.rejects("frame_nonce", capture._optical, hurt, replace(binding(), nonce="b"*32))

    def test_pcm_and_drift(self) -> None:
        for raw in (b"", b"bogus", capture._wav(b"\0"*400)):
            self.rejects("missing_pcm", capture._pcm, raw)
        tone = np.random.default_rng(0).normal(size=1440)
        pts = [dict(frame=i, ptsUs=50000*i, wallUs=200000+50000*i, sampleIndex=2400*i)
               for i in range(61)]
        clocks = [(i*50, {8:1,44:2}.get(i,0)) for i in range(61)]
        def sound(delay):
            pcm = np.zeros((144001,2), np.int16)
            for i in [8*2400,44*2400+delay]:
                pcm[i:i+len(tone)] = (tone*1000)[:,None]
            return capture._pcm(capture._wav(pcm.tobytes()))
        good = sound(0)
        self.assertAlmostEqual(capture._quality(pts, clocks, good, tone), 0)
        noise = np.random.default_rng(1).normal(size=(len(good), 1))*3000
        self.assertAlmostEqual(capture._quality(pts, clocks, (good+noise).astype(np.int16), tone), 0)  # A louder game
        self.rejects("missing_chirp", capture._quality, pts, clocks, noise.repeat(2, 1).astype(np.int16), tone)
        self.rejects("capture_drift", capture._quality, pts, clocks,sound(3100),tone)
        self.rejects("stale_frame", capture._quality, pts,[clocks[0]]+clocks[:-1],good,tone)
        self.rejects("missing_chirp", capture._quality, pts,clocks,np.zeros_like(good),tone)
        with self.assertRaises(Fault) as caught:
            capture._quality(pts,clocks,np.ones_like(good),tone)
        self.assertEqual(caught.exception.detail,"The client played no sound at all")
        self.rejects("pcm_length", capture._quality, pts,clocks,good[:-100],tone)
        gaps = pts.copy()
        gaps[9] = dict(gaps[9], ptsUs=900000)
        self.rejects("frame_drop", capture._quality, gaps,clocks,good,tone)
        for offset, code in ((2,"capture_startup_gap"),(10,"frame_drop")):
            kept = [i for i in range(len(pts)) if i not in (offset,offset+1)]
            reduced = [dict(pts[i],frame=j) for j,i in enumerate(kept)]
            self.rejects(code,capture._quality,reduced,[clocks[i] for i in kept],good,tone)

    def test_vfr_roundtrip_and_seal_once(self) -> None:
        root = self.ctx.work
        target = binding()
        rec = capture._Recording(self.ctx, trial(), capture._Source(
            target, root / "studio.exe", "d"*64, "c"*64, "e"*64), root)
        rec.audio = Mock(stdout=io.BytesIO(b"10000000\n"), stdin=io.BytesIO(), returncode=0)
        rec.audio.poll.return_value = None
        tones = {5:1, 25:2}
        ticks = [1_000_000 + i*66667 + (i%3)*153 for i in range(36)]
        frames = iter(range(len(ticks)))
        def image(t):
            i = next(frames)
            if i == len(ticks)-1:
                rec.stop.set()
            return picture(round((ticks[i]-ticks[0])/1000),tones.get(i,0))
        nano = iter(stamp*1000 for stamp in ticks)
        rec.stop.wait = Mock()
        with patch.object(guard, "_check"), patch.object(guard,"_session"), patch.object(guard,"_window"), \
                patch.object(capture,"_pixels",side_effect=image), \
                patch("time.perf_counter_ns",side_effect=lambda:next(nano)):
            rec.run()
        self.assertIsNone(rec.failed)
        tone = np.random.default_rng(1).normal(size=1440)
        pcm = np.zeros((rec.pts[-1]["sampleIndex"]+3200,2), np.int16)
        for flash in tones:
            i = rec.pts[flash]["sampleIndex"]
            pcm[i:i+len(tone)] = (tone*1000)[:,None]
        (root / "raw.wav").write_bytes(capture._wav(pcm.tobytes()))
        rec.thread = Mock()
        rec.thread.is_alive.return_value = False
        with patch.dict(capture._recordings,{"r":rec}), patch.object(
                capture.sf,"read",return_value=(tone,48000)):
            cap = capture.finish(self.ctx,"r")
            self.assertTrue(cap["verified"])
            self.assertTrue(cap["start"].endswith(".0000001Z"))
            self.assertEqual(cap["derivative"], "d"*64)
            self.assertEqual(len(self.ctx.raw(cap["pts"]["sha"]).splitlines()), len(ticks))
            self.rejects("recording_id",capture.finish,self.ctx,"r")

    def test_abort_pipe_only(self) -> None:
        rec = capture._Recording(self.ctx, trial(), Mock(), self.ctx.work)
        rec.audio = Mock()
        rec.audio.stdin.closed = False
        guard._fence(self.ctx).set()
        with patch.dict(capture._recordings,{"r":rec}), patch.object(guard, "require_on") as desktop:
            self.assertIsNone(capture.finish(self.ctx,"r",abort=True))
            desktop.assert_not_called()
            rec.audio.stdin.write.assert_called_once_with(b"ABORT\n")
            self.assertEqual(self.store.events, [])


@unittest.skipUnless(os.environ.get("LOOP_LIVE") == "1", "local Studio commissioning only")
class Live(Base):
    def setUp(self) -> None:
        super().setUp()
        self.store.build()

    def test_mcp(self) -> None:
        caps = {c["id"]: c for c in play.qualify(self.ctx)}
        self.assertEqual(caps["studio.mcp"]["result"], "pass")

    def test_solo_pair_clean_perf(self) -> None:
        for mode, clients in (("scripted",1), ("scripted",2), ("clean",1), ("perf",1)):
            with self.subTest(mode=mode,clients=clients):
                self.store.profile["clients"] = clients
                req = dict(trial(mode),id=mode+str(clients))
                checks, captures = play.scripted(self.ctx,req)
                self.assertEqual([row["result"] for row in checks],["pass"])
                self.assertEqual(len(captures),clients if mode == "scripted" else 0)
                self.assertTrue(all(c["verified"] for c in captures))

    def test_control(self) -> None:
        def player(call):
            result = call("play.observe",{})
            for key in ("W","A","D"):
                if key == "D":
                    call("play.choice",dict(choice="continue"))
                    result = call("play.observe",{})
                result = call("play.act",control(json.loads(result[0]["text"])["frame"],code=key))
            call("play.finish",{})
        self.assertEqual(play.interactive(self.ctx,trial("explore"),player)[0]["result"],"pass")
        self.assertEqual(self.store.events, ["Captured"])

    def test_narrow_touch(self) -> None:
        self.store.profile.update(input="touch",device="phone emulation")
        def player(call):
            blocks = call("play.observe",{})
            for step in range(3):
                if step == 2:
                    call("play.choice",dict(choice="quit"))
                    blocks = call("play.observe",{})
                frame = json.loads(blocks[0]["text"])["frame"]
                blocks = call("play.act",control(frame,kind="touch",code="1",x=.5,y=.8))
            call("play.finish",{})
        req = dict(trial("explore"),persona="mobile",expected=["boot","touch","release","interaction"])
        self.assertEqual(play.interactive(self.ctx,req,player)[0]["result"],"pass")


if __name__ == "__main__":
    unittest.main()
