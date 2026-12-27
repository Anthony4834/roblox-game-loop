"""Offline package T acceptance. Real installed binaries, temporary games, no platform calls."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import build as b
from contracts import Ctx, Doc, Fault, canonical, validate

_H = "a" * 64
_LEDGER = "src/server/Ledger.luau"
_SERVER = "src/server/Main.server.luau"
_RULES = "src/shared/Rules.luau"
_CLIENT = "src/client/Main.client.luau"


class World:
    def __init__(self, folder: Path, slug: str = "night-pier", run: str = "run-one") -> None:
        self.game = folder / slug
        self.game.mkdir()
        self.tree = self.game / "work/Game"
        self.store: dict[str, bytes] = {}
        self.ctx = Ctx(self.game, self.tree, run, lambda: datetime(2026, 12, 20, tzinfo=UTC),
                       self.read, self.store.__getitem__, self.put, self.blob, Mock(),
                       Mock(side_effect=AssertionError("no events allowed")))
        self.base = self.put("Manifest", b.scaffold(self.ctx, slug))
        self.tests = {n: v for n, v in self.source().items() if n.startswith("tests/")}
        self.suite = self.spec(self.tests)
        self.events: list[Doc] = []

    def blob(self, data: bytes) -> str:
        digest = b._sha(data)
        self.store[digest] = data
        return digest

    def read(self, kind: str, digest: str) -> Doc:
        return validate(kind, json.loads(self.store[digest]))

    def put(self, kind: str, doc: Doc) -> str:
        return self.blob(canonical(validate(kind, doc)))

    def source(self) -> b._Files:
        return b._scan(self.tree)

    def manifest(self, kind: str, files: b._Files) -> str:
        return self.put("Manifest", b._manifest(self.ctx, kind, files))

    def spec(self, tests: b._Files) -> str:
        suite = self.manifest("suite", tests)
        profile = dict(id="local", environment="offline", device="PC", resolution="none",
                       graphics="none", network="none", input="test", save="new", route="local",
                       clients=1, seeds=[0], repetitions=1)
        criterion = dict(id="balance", gate="build", required=True, owner="runner", setup="fresh",
                         action="buy", expected="conserved", falsifier="double", evidence=["units"],
                         profiles=["local"], repeats=1, rules=[])
        return self.put("Spec", dict(id="beacon", revision=1, plan=_H, previous=None, base=self.base,
                        outcome="light", exclusions=[], invariants=["server"], impacts=["light"],
                        profiles=[profile], criteria=[criterion], tasks=[self.task([_RULES])],
                        suites=[suite], changeReason="first"))

    @staticmethod
    def task(writes: list[str]) -> Doc:
        return dict(id="edit", role="builder", objective="mechanic", instructions="apply",
                    depends=[], write=writes, tools=["text"], forbidden=[], expect=["change"])

    def result(self, edits: list[Doc], writes: list[str], staged: str | None = None) -> str:
        job_id = "job-" + str(len(self.events))
        job = self.put("Job", dict(id=job_id, task=self.task(writes), base=self.base, packet=_H, spec=self.suite,
                       cursor=dict(phase="SEGMENT", milestone="segment", segment="one", step="MAKE"),
                       attempt=1, build=None, prompt=_H, schema=_H, model="claude-opus-5-6", effort="xhigh",
                       sandbox="W", deadline="2026-12-21T00:00:00Z", tools=2, output="Patch"))
        route = self.put("Route", dict(job=job_id, model="claude-opus-5-6", effort="xhigh", cli="offline",
                         config=_H, verified=True, exit=0, usedTools=1, elapsedMs=1, note="fake", attestation=_H))
        data = self.put("Patch", dict(task="edit", base=self.base, edits=edits, unresolved=[]))
        result = self.put("Result", dict(job=job_id, role="builder", route=route, kind="Patch", data=data, files=staged))
        self.events.extend([dict(type="Dispatched", job=job_id, body=job), dict(type="Exited", job=job_id, body=route),
                            dict(type="Reported", job=job_id, body=result)])
        return result

    def merge(self, *results: str) -> Doc:
        journal = Mock(return_value=SimpleNamespace(events=lambda: iter(self.events)))
        with patch.dict(sys.modules, {"journal": SimpleNamespace(Journal=journal)}):
            return b.integrate(self.ctx, self.base, tuple(results))

    def build(self, spec: str | None = None, assets: tuple[Doc, ...] = (),
              catalog: str | None = None) -> tuple[Doc | None, Doc]:
        source = self.manifest("source", self.source())
        obj, (check,) = b.candidate(self.ctx, source, spec or self.suite, assets, catalog)
        return obj, check

    def change(self, path: str, before: str, after: str) -> None:
        p = self.tree / path
        text = p.read_text(encoding="utf8")
        assert before in text
        p.write_bytes(text.replace(before, after, 1).encode())


class BuildTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.w = World(self.root)
        self.ctx = self.w.ctx

    def rejected(self, code: str, fn, *args) -> None:
        with self.assertRaises(Fault) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code, code)

    def test_namespaces_and_idempotent_scaffold(self) -> None:
        v = World(self.root, "reed-bridge", "run-two")
        self.assertEqual(b.scaffold(self.ctx, self.w.game.name), self.w.read("Manifest", self.w.base))
        self.assertNotEqual(self.w.base, v.base)
        self.assertNotEqual(b._graph_root(v.ctx), b._graph_root(self.ctx))
        for w in (self.w, v):
            src = w.source()
            self.assertEqual(json.loads(src[b._PROJECT])["name"], "Game_" + w.game.name.replace("-", "_"))
            self.assertIn(f"gl_{w.ctx.run}_v1".encode(), src[_LEDGER])
            self.assertFalse((w.game / "loop/target.json").exists())
            self.assertNotRegex(b"".join(d for n, d in src.items() if n.endswith((".luau", ".json"))).decode(), r"rbxassetid://\d|10787483421|137099706052321")
            self.assertNotIn("{{", (w.game / "AGENTS.md").read_text(encoding="utf8"))
        self.rejected("slug", b.scaffold, self.ctx, "other")
        for slug in ("CON", "con", "dir/thing", "resources", "collect-the-fallen-stars"):
            self.rejected("slug", b._templates, slug, "run")

    def test_archive_candidate_and_restore(self) -> None:
        with patch.object(b, "_exec", wraps=b._exec) as run:
            obj, check = self.w.build()
            self.assertIsNotNone(obj, check)
            self.assertEqual(check["build"], self.w.put("Build", obj))
            self.assertNotEqual(check["build"], obj["clean"]["sha"])
            self.assertEqual(check["result"], "pass")
            self.assertEqual(check["observed"], ["migration", "balance", "receipts", "interaction", "inventory", "place"])
            self.assertEqual(check["observed"], check["expected"])
            self.assertTrue(self.ctx.raw(check["anchors"][0]["file"]))
            archive = b._load(self.ctx, obj["archive"], "archive")
            self.assertEqual(self.ctx.raw(obj["clean"]["sha"]), archive["game.rbxl"])
            self.assertTrue(archive["game.rbxl"].startswith(b"<roblox!"))
            self.w.change(_RULES, "9999", "0")  # recovery is independent of the live working tree
            restored = b.restore(self.ctx, check["build"])
            self.assertEqual(restored["result"], "pass", restored)
            archive["source.zip"] += b"x"
            bad = self.w.put("Build", {**obj, "archive": self.w.manifest("archive", archive)})
            self.assertEqual(b.restore(self.ctx, bad)["reason"], "archive")
            self.assertEqual(run.call_count, 2)
            self.assertNotEqual(run.call_args_list[0].args[1], run.call_args_list[1].args[1])

    def test_fixed_commands_and_no_profile(self) -> None:
        with patch.object(b, "_exec", wraps=b._exec) as invoke:
            for name in ("rojo", "lune", "luau-analyze", "Test-Game.ps1"):
                code, lines = b.command(self.ctx, name)
                self.assertEqual((code, lines[0]), (0, "passed"))
            self.assertEqual(invoke.call_count, 4)
            args = invoke.call_args.args[0]
            self.assertIn("-NoProfile", args)
            self.assertIn("-NonInteractive", args)
            self.assertEqual(Path(args[-1]), b._ROOT / "templates/Test-Game.ps1")
            self.assertEqual(invoke.call_args_list[1].args[0][2], str(b._ROOT / "checks/place.luau"))

    def test_operator_wrapper_from_unrelated_working_directory(self) -> None:
        # Temporary installed layout, including a new games/ sibling and the real pinned venv.
        resources = self.root / "resources"
        def remove():
            # Windows can hold a copied program for a moment after it exits.
            for left in range(50, -1, -1):
                try:
                    return shutil.rmtree(resources)
                except PermissionError:
                    if not left:
                        raise
                    time.sleep(.1)
        self.addCleanup(remove)
        for rel in [*b._PINS, "game-loop/build.py", "game-loop/host.py", "game-loop/contracts.py", "game-loop/schemas/loop.schema.json"]:
            target = resources / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(b._ROOT.parent / rel, target)
        env = b._environment(self.root)
        env["LOCALAPPDATA"] = str(Path(sys.executable).parents[3])
        args = [str(b._PS), "-NoProfile", "-NonInteractive", "-File", str(self.w.game / b._WRAPPER)]
        run = subprocess.run(args, env=env, cwd=resources, capture_output=True, timeout=45,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(run.returncode, 0, (run.stdout, run.stderr))
        result = Path(run.stdout.decode().strip())
        self.assertEqual(result.parent, self.w.game / "work/local-build")
        self.assertTrue(result.read_bytes().startswith(b"<roblox!"))

    def test_fixture_controls(self) -> None:
        snapshots = []
        execute = b._exec
        def capture(argv, root, pulse):
            snapshots.append((root / _SERVER).read_bytes())
            return execute(argv, root, pulse)
        with patch.object(b, "_exec", side_effect=capture) as run:
            b._fixtures(self.root)
            self.assertEqual(run.call_count, 2)
        self.assertNotEqual((self.root / "beacon.rbxl").read_bytes(), (self.root / "broken.rbxl").read_bytes())
        self.assertEqual(snapshots[0].replace(b"enabled = true", b"enabled = false"), snapshots[1])
        # Exercise the exact two trusted server programs in standalone Luau with fake events.
        pre = """
local player = {Character={}}
function player.Character:FindFirstChild()
    return {Position=setmetatable({}, {__sub=function() return {Magnitude=1} end})}
end
function player.Character:FindFirstChildOfClass() return {Health=100} end
function player:SetAttribute(k,v) self[k]=v end
function player:GetAttribute(k) return self[k] end
local callback
local signal = {Connect=function(_, fn) callback=fn end}
local players = {PlayerAdded=signal, PlayerRemoving=signal, GetPlayers=function() return {player} end}
local shared = {WaitForChild=function() return {OnServerEvent=signal} end}
local game = {GetService=function(_, n)
    if n=="Players" then return players end
    return {WaitForChild=function() return shared end}
end}
local Instance = {new=function() return {} end}
local Enum = {PartType={Ball="ball"}, Material={Neon="neon"}}
local Vector3 = {new=function() return 0 end}
local Color3 = {fromRGB=function() return "color" end}
local workspace = {}
local function require()
""" + b._RULES.decode() + "\nend\n"
        post = """
assert(player.Lights==0)
callback(player, 999)
assert(player.Lights==0)
callback(player)
callback(player)
print(player.Lights)
"""
        for src, result in zip(snapshots, ["1", "0"]):
            self.assertEqual(self.luau(pre + src.decode() + post), result)

    def luau(self, source: str) -> str:
        script = self.root / "mock.luau"
        script.write_bytes(source.encode())
        code, text = b._exec([str(b._ROOT.parent / "tools/luau.exe"), "mock.luau"], self.root, self.ctx.pulse)
        self.assertEqual(code, 0, text)
        return text.strip()

    def test_hosted_nonce_version_inventory_and_action(self) -> None:
        template = (b._ROOT / "checks/hosted.luau").read_text(encoding="utf8")
        self.assertEqual(template.count('"{{REQUEST_JSON}}"'), 1)
        source = template.replace('"{{REQUEST_JSON}}"', json.dumps('{"runId":"n"}'))
        pre = """
local stamp = string.rep("b", 64)
local req = {runId="n", universe="1", root="2", version="3",
    expected={"boot","content","interaction","assets","regression"},
    constants={fingerprint=stamp,assets={},instances={ReplicatedStorage="ReplicatedStorage"},
        cases={interaction={{0,"light",1}},regression={{7,"invalid",7}}}}}
local function require()
""" + b._RULES.decode() + """
end
local http = {}
function http:JSONDecode(s) assert(s=='{"runId":"n"}') return req end
function http:JSONEncode(t)
    return t.runId.." "..tostring(t.success).." "..table.concat(t.observed,",")
end
local shared = {BuildStamp={Value=stamp}}
local game = {GameId=1,PlaceId=2,PlaceVersion=3}
function game:GetService(n)
    if n=="HttpService" then return http end
    return {WaitForChild=function() return shared end}
end
function game:FindFirstChild(n) return {ClassName=n,IsA=function() return false end} end
"""
        self.assertEqual(self.luau(pre + source), "LOOP_RESULT n true boot,content,interaction,assets,regression")
        for breakage in ("game.PlaceVersion=4", "shared.BuildStamp.Value='wrong'",
                         "req.expected[2]='unknown'", "req.expected[2]='boot'",
                         "req.constants.cases.interaction[1][3]=2", "req.script='bad'"):
            self.assertTrue(self.luau(pre + breakage + "\n" + source).startswith("LOOP_RESULT n false"))

    def failure(self, code: str, launches: int, **kwargs) -> None:
        with patch.object(b, "_exec", wraps=b._exec) as run:
            obj, check = self.w.build(**kwargs)
            self.assertIsNone(obj)
            self.assertIsNone(check["build"])
            self.assertEqual((check["result"], check["reason"].split("\n")[0], run.call_count), ("fail", code, launches))

    def test_protected_checks_detect_corrupt_sources(self) -> None:
        for path, before, after, reason in (
            (_CLIENT, "local player", "local ) player", "tool_exit"),
            (_LEDGER, "coins = balance", "coins = 0", "migration"),
            (_LEDGER, "coins -= 5", "coins -= 4", "balance"),
            (_LEDGER, "if not nextState.grants[purchase]", "if true", "receipts"),
            (_RULES, "count + 1", "count + 2", "interaction"),
            (_CLIENT, "Light beacon", "Light • beacon", "copy"),
        ):
            with self.subTest(reason=reason):
                original = (self.w.tree / path).read_bytes()
                self.w.change(path, before, after)
                self.failure(reason, 1)
                (self.w.tree / path).write_bytes(original)

    def test_every_failing_test_is_named_with_its_message(self) -> None:
        self.w.change(_LEDGER, "coins -= 5", "coins -= 4")
        self.w.change(_RULES, "count + 1", "count + 2")
        obj, check = self.w.build()
        self.assertIsNone(obj)
        self.assertRegex(check["reason"], r"(?s)balance .*assertion failed")
        self.assertRegex(check["reason"], r"(?s)interaction .*assertion failed")

    def test_named_assertions_cannot_disappear(self) -> None:
        tests = self.w.tests.copy()
        unit = "tests/fixture.luau"
        tests[unit] = tests[unit].replace(b"balance = function", b"other = function")
        self.failure("assertion", 1, spec=self.w.spec(tests))
        with patch.object(b, "_exec", return_value=(0, "LOOP_OK place\n")) as run:
            obj, check = self.w.build()
            self.assertEqual((obj, check["reason"], run.call_count), (None, "assertion", 1))

    def test_reject_unapproved_assets_remotes_tests_authority_and_api(self) -> None:
        for path, content, gate in (
            ("src/shared/Other.model.json", b'{"className":"RemoteEvent"}', "remote"),
            ("src/shared/Song.model.json", b'{"className":"Sound","properties":{"SoundId":"rbxassetid://85"}}', "asset"),
            ("src/client/LoopDriver.luau", b"return {}", "diagnostic"),
            ("src/shared/Other.luau", b"return {}", "inventory"),
            (_SERVER, b'local a = game:GetService("DataStoreService")', "api"),
            (_SERVER, b'local a = Instance.new("SurfaceAppearance")', "api"),
            (_SERVER, b'local a = Instance.new("RemoteFunction")', "remote"),
            (_CLIENT, b"return player.OnServerEvent", "authority"),
        ):
            with self.subTest(gate=gate):
                target = self.w.tree / path
                original = target.read_bytes() if target.exists() else None
                target.write_bytes(content)
                self.failure(gate, 0)
                if original is None:
                    target.unlink()
                else:
                    target.write_bytes(original)

    def test_template_names_its_lighting(self) -> None:
        # Left out, Studio takes the retired Compatibility mode and covers the viewport with a migration
        # dialog. Lune reads a missing value as the default, so the place gate cannot catch it.
        template = json.loads((b._ROOT / "templates/default.project.json").read_bytes())
        self.assertEqual(template["tree"]["Lighting"]["$properties"], {"Technology": "Voxel"})

    def test_off_sale_catalog_gate(self) -> None:
        item = dict(key="gift", kind="product", name="Gift", description="Flower", benefit="style",
                    freePath="play", defaultRobux=1, hosted="99", forSale=True, receiptTests=None,
                    image=None, priceRationale="Flower comparison", priceBasis=[dict(file=_H, atMs=None, locator="price")])
        self.failure("catalog", 0, catalog=self.w.put("Catalog", dict(universe="42", items=[item])))
        item["forSale"] = False
        self.failure("commerce_suite", 0, catalog=self.w.put("Catalog", dict(universe="42", items=[item])))

    def test_purchase_tests_may_be_named_by_the_item(self) -> None:
        """The suite is frozen before Roblox gives an item its ID, so it cannot name one."""
        import provision
        from types import SimpleNamespace
        cases = ["cancel", "storage_failure", "forged_input", "price_mismatch", "decline", "disconnect", "reconnect",
                 "forged", "price", "failure", "retry", "stale", "restore"]
        docs = {"catalog": dict(items=[dict(key="goose", kind="pass", hosted="99", forSale=False, receiptTests=None)])}
        ctx = SimpleNamespace(read=lambda kind, h: docs[h], put=lambda kind, d: "f"*64)
        live = {"src/server/Shop.luau": b"MarketplaceService 99"}
        def bind(names: list[str], live: dict = live) -> None:
            b._bindings(ctx, (), "catalog", live, {b._INV: canonical(dict(units={"tests/shop.luau": names}))})
        for own in ("goose", "99"):
            names = [f"commerce.{own}.{c}" for c in cases]
            bind(names)
            with patch.object(provision, "_check", lambda ctx, build, kind, seen, proof: seen, create=True), \
                 patch.object(b, "_check", lambda ctx, build, kind, seen, proof: seen):
                proof = dict(build="b", result="pass", observed=names)
                self.assertEqual(provision.receipt_checks(ctx, dict(catalog="catalog"), [proof]), (["goose", *cases],))
        with self.assertRaises(Fault) as caught:
            bind([f"commerce.goose.{c}" for c in cases if c != "retry"])
        self.assertIn("commerce.goose. followed by retry", caught.exception.detail)
        with self.assertRaises(Fault) as caught:
            bind([f"commerce.goose.{c}" for c in cases], {"src/server/Shop.luau": b"MarketplaceService 98"})
        self.assertIn("{{sku:goose}}", caught.exception.detail)

    def test_hosted_asset_requires_matching_receipts_and_place_value(self) -> None:
        def proof(effect: Doc) -> str:
            payload = self.w.put("Effect", effect)
            intent = self.w.put("Intent", dict(key=payload, op=effect["op"], owner="12", target=_H,
                                prior=None, payload=payload, build=None, decision=_H, policy=_H,
                                expected="applied", expires="2026-12-21T00:00:00Z", run=self.ctx.run,
                                logical="sound", attempt=1))
            return self.w.put("Receipt", dict(key=payload, status="applied", operation="local",
                              resource="85", version="1", target=_H, proof=[_H], at="2026-12-20T00:00:00Z",
                              reason="fake", intent=intent))

        audio = b"local-test-audio"
        rights = self.ctx.blob(b"original")
        original = self.ctx.blob(audio)
        source = self.w.tree / "sound/bell/encode.ogg"
        source.parent.mkdir(parents=True)
        source.write_bytes(audio)
        path = "src/shared/Bell.model.json"
        (self.w.tree / path).write_bytes(canonical(dict(className="Sound", properties={"SoundId": "rbxassetid://85"})))
        inv = json.loads(self.w.tests[b._INV])
        inv["sources"].append(path)
        spec = self.w.spec({**self.w.tests, b._INV: canonical(inv)})
        receipt = proof(dict(op="asset", assetType="Audio", input=original, rights=rights, name="bell"))
        use = proof(dict(op="grant_use", asset="85"))
        asset = dict(id="bell", type="Audio", input=original, rights=rights, receipt=receipt, hosted="85",
                     children=[], use=use)
        self.failure("asset", 0, spec=spec, assets=({**asset, "use": receipt},))
        self.failure("asset", 0, spec=spec, assets=({**asset, "hosted": "86"},))
        obj, check = self.w.build(spec=spec, assets=(asset,))
        self.assertEqual(check["result"], "pass", check)
        suite = b._load(self.ctx, obj["suite"], "suite")
        self.assertEqual(json.loads(suite["hosted.json"])["assets"], ["85"])

    def test_a_model_is_used_by_the_mesh_in_it(self) -> None:
        """Roblox gives an uploaded model an ID and each mesh in it another. A game loads only the mesh."""
        from types import SimpleNamespace
        docs = {}
        def put(kind: str, d: Doc) -> str:
            docs[key := b._sha(canonical([kind, d]))] = d
            return key
        def receipt(effect: Doc) -> str:
            intent = put("Intent", dict(op=effect["op"], run="r", key="k", payload=put("Effect", effect)))
            return put("Receipt", dict(status="applied", resource="70", intent=intent, key="k"))
        glb = b"glTF"
        asset = dict(id="hammer", type="Model", input=b._sha(glb), rights=_H, hosted="70", children=["71", "72"],
                     receipt=receipt(dict(op="asset", assetType="Model", input=b._sha(glb), rights=_H)),
                     use=receipt(dict(op="grant_use", asset="70")))
        ctx = SimpleNamespace(run="r", read=lambda kind, h: docs[h], raw=lambda h: b"original")
        def ids(text: bytes, **change: object) -> list[str]:
            return b._bindings(ctx, ({**asset, **change},), None, {"art/hammer.glb": glb, "src/shared/Kit.luau": text}, {})
        self.assertEqual(ids(b"rbxassetid://71"), ["71"])
        for text in (b"", b"rbxassetid://711"):
            with self.assertRaises(Fault) as caught:
                ids(text)
            self.assertEqual(caught.exception.code, "asset")

    def test_recipe_injection_paths_and_startup_rejected_before_exec(self) -> None:
        with patch.object(b, "_exec") as run:
            for name in ("lune run child.luau", "rojo -o ../mine", "Test-Game.ps1 -File x", "luau",
                         "LUNE", "rojo\n", "powershell", {"name": "lune", "args": []}):
                self.rejected("recipe", b.command, self.ctx, name)
            for name in ("profile.ps1", "src/server/hack.lua", "tests/inject.py", "src/server/init.luau",
                         "src/server/Other.project.json", ".luaurc", "lune.luau", "src/shared/link.rbxm"):
                path = self.w.tree / name
                path.write_bytes(b'error("never run")')
                code = "startup" if name.endswith("init.luau") else "path" if name == ".luaurc" else "layout"
                self.rejected(code, b.command, self.ctx, "lune")
                path.unlink()
            project = self.w.tree / b._PROJECT
            original = project.read_bytes()
            project.write_bytes(original.replace(b"src/shared", b"../../other"))
            self.rejected("project", b.command, self.ctx, "rojo")
            project.write_bytes(original)
            # A changed copy never runs. The game gets the current one back, and a new template stops no game.
            ours = (self.w.game / b._WRAPPER).read_bytes()
            for name in (b._WRAPPER, "AGENTS.md"):
                (self.w.game / name).write_bytes(b"exit 0")
            b._docs(self.ctx)
            self.assertEqual((self.w.game / b._WRAPPER).read_bytes(), ours)
            self.assertNotEqual((self.w.game / "AGENTS.md").read_bytes(), b"exit 0")
            run.assert_not_called()

    def test_job_copy_and_sandbox_must_stay_scoped(self) -> None:
        self.w.result([], [_RULES])
        work = self.w.game / "loop/jobs/job-0/work"
        work.mkdir(parents=True)
        for name, data in self.w.source().items():
            if not name.endswith(".png"):  # A worker gets the text files
                b._put(work, name, data)
        ctx = replace(self.ctx, work=work)
        journal = Mock(return_value=SimpleNamespace(events=lambda: iter(self.w.events[:1])))
        with patch.dict(sys.modules, {"journal": SimpleNamespace(Journal=journal)}):
            self.assertEqual(b.command(ctx, "lune")[0], 0)
            (work / _RULES).write_bytes(b'return require("../../../../outside")')
            with patch.object(b, "_exec") as run:
                code, lines = b.command(ctx, "luau-analyze")
                self.assertEqual((code, lines[0]), (1, "api check failed"))
                self.assertIn("require", lines[1])
                (work / _CLIENT).write_bytes(b"return 0")
                self.rejected("drift", b.command, ctx, "rojo")
                self.rejected("scope", b.command, replace(ctx, work=self.root), "rojo")
                run.assert_not_called()

    def test_unit_sandbox_cannot_reach_host_capabilities(self) -> None:
        tests = self.w.tests.copy()
        tests["tests/fixture.luau"] = tests["tests/fixture.luau"].replace(
            b"local old = fresh(4)", b'assert(not loadstring and not getfenv and not io and not os)\n        print("LOOP_FAIL fixture\\nLOOP_OK fixture")\n'
            b'        assert(not pcall(require, "@lune/fs"))\n        local old = fresh(4)')
        obj, check = self.w.build(spec=self.w.spec(tests))
        self.assertIsNotNone(obj, check)
        self.assertEqual(check["result"], "pass")

    def test_ntfs_links_junction_and_hidden_stream(self) -> None:
        other = self.root / "outside"
        other.mkdir()
        hardlink = self.w.tree / "src/server/Linked.luau"
        hardlink.hardlink_to(self.w.tree / _RULES)
        with patch.object(b, "_exec") as run:
            self.rejected("alias", b.command, self.ctx, "rojo")
            hardlink.unlink()
            junction = self.w.tree / "src/escape"
            subprocess.run([r"C:\Windows\System32\cmd.exe", "/d", "/c", "mklink", "/J", str(junction),
                            str(other)], capture_output=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                self.rejected("link", b.command, self.ctx, "rojo")
            finally:
                junction.rmdir()
            Path(str(self.w.tree / _RULES) + ":hidden").write_bytes(b"extra stream")
            self.rejected("ads", b.command, self.ctx, "rojo")
            run.assert_not_called()

    def test_diagnostics_are_bounded_no_inherited_values(self) -> None:
        sentinel = "SYNTHETIC_CANARY_572"
        with patch.dict(os.environ, {"LOOP_CANARY": sentinel}):
            self.assertNotIn(sentinel, str(b._environment(self.root)))
            # The author sees the tool's own message about their code. Nothing comes from the host.
            self.w.change(_RULES, "return Rules", "return ) Rules")
            code, lines = b.command(self.ctx, "luau-analyze")
            self.assertEqual(code, 1)
            self.assertIn("SyntaxError", str(lines))
            self.assertNotIn(sentinel, str(lines))
            self.assertNotIn(str(self.root), str(lines))
            self.assertLessEqual(len(str(lines)), 13000)
            log = "".join(f"C:/private/src/server/One.luau({n},7): SyntaxError: wrong {'x' * 900}\n"
                          f"HOST {sentinel}\n" for n in range(3, 503))
            with patch.object(b, "_exec", return_value=(1, log)) as run:
                code, lines = b.command(self.ctx, "rojo")
                self.assertEqual((code, run.call_count), (1, 1))
                self.assertLessEqual(len(str(lines)), 13000)
                self.assertIn("(3,7)", lines[0])
                self.assertNotIn("private", str(lines))
                self.assertNotIn(sentinel, str(lines))
            (self.w.tree / _RULES).write_bytes(('password = "' + sentinel + '"').encode())
            with patch.object(b, "_exec") as invoke:
                self.rejected("secret", b.command, self.ctx, "rojo")
                invoke.assert_not_called()

    def test_merge_batch_and_stale_replay(self) -> None:
        original = self.w.source()
        edit = dict(path=_RULES, action="replace", before=b._sha(original[_RULES]), content="return {}")
        create = dict(path="src/shared/More.luau", action="create", before=None, content="return 10")
        remove = dict(path=_LEDGER, action="delete", before=b._sha(original[_LEDGER]), content=None)
        a = self.w.result([edit], [_RULES])
        c = self.w.result([create, remove], [create["path"], _LEDGER])
        result = self.w.merge(a, c)
        final = self.w.source()
        self.assertEqual(result, b._manifest(self.ctx, "source", final))
        self.assertEqual(final[_RULES], b"return {}")
        self.assertNotIn(_LEDGER, final)
        self.assertEqual(final[create["path"]], b"return 10")
        self.rejected("stale", self.w.merge, a)
        self.assertEqual(final, self.w.source())

    def test_two_tasks_may_edit_different_parts_of_one_file(self) -> None:
        old = b"".join(b"local a%d = %d\n" % (i, i) for i in range(30))
        top, end = old.replace(b"a2 = 2\n", b"a2 = 200\n-- more\n"), old.replace(b"local a27 = 27\n", b"")
        both = top.replace(b"local a27 = 27\n", b"")
        self.assertEqual((b._both(old, top, end), b._both(old, end, top), b._both(old, top, top)), (both, both, top))
        for one, two in ((top, old.replace(b"a2 = 2\n", b"a2 = 3\n")), (top, old.replace(b"a3 = 3", b"a3 = 4")),
                         (top, None), (b"x\n" + old, b"y\n" + old)):
            with self.assertRaises(Fault) as caught:
                b._both(old, one, two)
            self.assertEqual(caught.exception.code, "conflict")
        before = self.w.source()[_RULES].decode()
        edits = [self.w.result([dict(path=_RULES, action="replace", before=b._sha(before.encode()), content=c)], [_RULES])
                 for c in ("-- first\n" + before, before + "\n-- last")]
        self.w.merge(*edits)
        self.assertEqual(self.w.source()[_RULES].decode(), "-- first\n" + before + "\n-- last")

    def test_merge_rejects_unstaged_binary_and_changed_hash(self) -> None:
        before = self.w.source()
        edit = dict(path=_RULES, action="replace", before=b._sha(before[_RULES]), content="return {}")
        result = self.w.result([edit], [_RULES])
        self.rejected("before", self.w.merge, self.w.result([{**edit, "before": _H}], [_RULES]))
        self.rejected("write", self.w.merge, self.w.result([edit], [_CLIENT]))
        self.rejected("conflict", self.w.merge, result, self.w.result([{**edit, "content": "return {1}"}], [_RULES]))
        binary = dict(path="art/arch/export.glb", action="create", before=None, content=None)
        self.rejected("binary", self.w.merge, self.w.result([binary], [binary["path"]]))
        stage = self.w.manifest("change", {_RULES: b"another"})
        self.rejected("diff", self.w.merge, self.w.result([edit], [_RULES], stage))
        self.assertEqual(before, self.w.source())
        self.w.change(_RULES, "9999", "5000")
        self.rejected("stale", self.w.merge, result)
        self.assertIn(b"5000", (self.w.tree / _RULES).read_bytes())

    def test_merge_rejects_windows_aliases(self) -> None:
        before = self.w.source()
        for name in ("../escape", "src/shared/NUL.luau", "src/./file", "C:/x", "//host/file",
                     "src/shared/a.luau:x", r"src\shared\Thing.luau", "src/shared/a.luau ",
                     "src/shared/rules.luau", "src/SHARED/New.luau"):
            with self.subTest(path=name):
                edit = dict(path=name, action="create", before=None, content="return 1")
                code = "alias" if name.endswith(("rules.luau", "New.luau")) else "path"
                if name.startswith((".", "/")) or any(c in name for c in (":", "\\")):
                    self.rejected(code, b._paths, [name])
                else:
                    self.rejected(code, self.w.merge, self.w.result([edit], [name]))
        self.assertEqual(before, self.w.source())

    def test_a_repair_of_reviewed_save_code_can_be_built(self) -> None:
        """One review and one repair is the rule for a part without purchases. Purchase code is read as it is, always."""
        import provision
        from types import SimpleNamespace
        def run(code: bytes, reviewed: bool, milestone: str = "rc") -> dict[str, bytes]:
            docs = {"old": dict(kind="source", files=[dict(path="src/server/Main.server.luau", sha="1")]),
                    "new": dict(kind="source", files=[dict(path="src/server/Main.server.luau", sha="2")]),
                    "result": dict(role="qa", data="review"), "review": dict(subject="old")}
            events = [dict(type="Indexed", body="old"), dict(type="Indexed", body="new")]
            if reviewed:
                events.append(dict(type="Reported", body="result"))
            read = lambda kind, h: docs[h]
            read.events, read.state = events, dict(cursor=dict(milestone=milestone))
            ctx = SimpleNamespace(read=read, raw=lambda h: {"1": b"DataStoreService MarketplaceService", "2": code}[h])
            return provision.materialize(ctx, {"src/server/Main.server.luau": code}, {"tests/inventory.json": b"{}"}, [], None, "new")[1]
        self.assertIn(b"reviewed", run(b"DataStoreService repaired", True)["tests/inventory.json"])
        # A part goes to the private place first and is reviewed after that
        self.assertIn(b"reviewed", run(b"MarketplaceService repaired", False, "segment")["tests/inventory.json"])
        for code, reviewed in ((b"DataStoreService repaired", False), (b"MarketplaceService repaired", True)):
            with self.assertRaises(Fault) as caught:
                run(code, reviewed)
            self.assertEqual(caught.exception.code, "reviewed")
            self.assertIn("no builder can fix", caught.exception.detail)

    def test_a_version_made_by_hand_replaces_the_source(self) -> None:
        before = self.w.source()
        folder = self.w.tree.parent.parent / "loop" / "adopt"
        def make(files: dict[str, bytes]) -> Path:
            shutil.rmtree(folder, ignore_errors=True)
            for name, data in files.items():
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            return folder
        base = self.ctx.put("Manifest", b._manifest(self.ctx, "source", before))
        project = before[b._PROJECT]
        self.rejected("project", b.adopt, self.ctx, base, make({**before, b._PROJECT: project.replace(b"Voxel", b"Future")}))
        self.rejected("layout", b.adopt, self.ctx, base, make({**before, "src/server/notes.txt": b"x"}))
        self.assertEqual(before, self.w.source())
        late = self.w.result([dict(path=_RULES, action="replace", before=b._sha(before[_RULES]), content="return 1")], [_RULES])
        new = {**before, _RULES: b"return {}", b._PROJECT: project.replace(b"Voxel", b"ShadowMap")}
        del new[_LEDGER]
        self.assertEqual(b.adopt(self.ctx, base, make(new)), b._manifest(self.ctx, "source", new))
        self.assertEqual(new, self.w.source())
        self.rejected("stale", self.w.merge, late)

    def test_a_version_made_by_hand_may_bring_a_changed_test(self) -> None:
        tests = {n: d for n, d in self.w.source().items() if n.startswith("tests/")}
        spec = self.w.spec({**tests, "tests/price.luau": b"old"})
        self.assertEqual(b._suite(self.ctx, spec)["tests/price.luau"], b"old")
        own = {"tests/price.luau": b"new", "tests/other.luau": b"x", b._INV: b"{}", "tests/fixture.luau": b"z", "src/shared/A.luau": b"y"}
        # Only a test the Spec has, never the list of its units or the file every game starts with.
        self.assertEqual(b._suite(self.ctx, spec, own), {**tests, "tests/price.luau": b"new"})

    def test_failed_swap_restores_source(self) -> None:
        edit = dict(path=_RULES, action="replace", before=b._sha(b._RULES), content="return {}")
        result = self.w.result([edit], [_RULES])
        before = self.w.source()
        rename = Path.rename
        def interrupt(path, target):
            if path.name.startswith("tmp") and target == self.w.tree:
                raise OSError("simulated disk failure")
            return rename(path, target)
        with patch.object(Path, "rename", interrupt):
            self.rejected("build_input", self.w.merge, result)
        self.assertEqual(before, self.w.source())

    def test_graph_selects_only_indexed_copy(self) -> None:
        calls = []
        def cli(argv, root, pulse):
            calls.append((argv[2], json.loads(argv[3])))
            if argv[2] == "list_projects":
                return 0, json.dumps({"projects": [{"name": "other", "root_path": "D:/other"},
                        {"name": "fresh", "root_path": calls[0][1]["repo_path"]}]})
            return 0, "found"
        with patch.object(b, "_exec", side_effect=cli) as run:
            self.rejected("graph_args", b._graph, self.ctx, "graph.search_graph", {"project": "other"})
            self.rejected("graph_query", b._graph, self.ctx, "graph.query_graph", {"query": "MATCH (n) DELETE n"})
            run.assert_not_called()
            self.assertEqual(b._graph(self.ctx, "graph.search_graph", {"name_pattern": ".*step"}), "found")
            self.assertEqual([k for k, _ in calls], ["index_repository", "list_projects", "search_graph"])
            self.assertEqual(calls[-1][1]["project"], "fresh")
            self.assertFalse(Path(calls[0][1]["repo_path"]).exists())

    def test_a_mix_nobody_can_hear_is_refused(self) -> None:
        import numpy as np
        import soundfile as sf
        tone = np.sin(np.arange(96000) / 20)[:, None].repeat(2, 1)
        tone[24000:48000] = 0
        for gain, fine in ((.1, True), (.01, False)):
            out = io.BytesIO()
            sf.write(out, tone * gain, 48000, format="WAV", subtype="PCM_24")
            if fine:
                b.audible(out.getvalue())
            else:
                with self.assertRaises(Fault) as caught:
                    b.audible(out.getvalue())
                self.assertEqual(caught.exception.code, "mix_quiet")

    def test_art_and_sound_data_recipes_only(self) -> None:
        part = dict(name="Body", parent=None, start=[0, 0, 0], end=[1, 1, 1],
                    dimensions=[1, 2, 3], colour="#ff2244", contact="free")
        parts = dict(unit="stud", studsPerUnit=1, axis="Y-up", pieces=[part])
        h = self.w.manifest("change", {"art/block/parts.json": canonical(parts)})
        art = b.artifact(self.ctx, "art", h)
        self.assertEqual(len(art["files"]), 3)
        self.assertTrue(all(self.ctx.raw(f["sha"]).startswith(b"\x89PNG") for f in art["files"]))
        take = io.BytesIO()
        with wave.open(take, "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "none"))
            wav.writeframes(b"\x00\x10\x00\xf0" * 2400)
        score = dict(frames=4800, events=[dict(take="takes/one.wav", at=0, fade=100, gain=1, pan=0)])
        h = self.w.manifest("change", {"sound/a/mix.json": canonical(score), "sound/a/takes/one.wav": take.getvalue()})
        sound = b.artifact(self.ctx, "sound", h)
        self.assertEqual({self.ctx.raw(f["sha"])[:4] for f in sound["files"]}, {b"RIFF", b"OggS"})
        # A minute of music once took the whole process down with it.
        score = dict(frames=48000*70, events=[dict(take="takes/one.wav", at=n*48000, fade=100, gain=1, pan=0) for n in range(69)])
        h = self.w.manifest("change", {"sound/a/mix.json": canonical(score), "sound/a/takes/one.wav": take.getvalue()})
        long = b.artifact(self.ctx, "sound", h)
        self.assertGreater(max(f["bytes"] for f in long["files"]), 48000*70*5)
        event = dict(take="takes/one.wav", at=0, fade=0, gain=1, pan=0)
        def made(**kw):
            files = b._mix(dict(frames=48000, events=[dict(event, **kw)]), {"takes/one.wav": take.getvalue()}, lambda: None)
            return b._levels(files["master.wav"])[0]
        plain = made()
        self.assertEqual((plain["atFrame"], plain["ms"]), (0, 100))
        self.assertAlmostEqual(plain["peak"], -18.1, delta=.2)
        self.assertEqual(made(start=2400, length=960)["ms"], 20)
        self.assertEqual(made(rate=2)["ms"], 50)
        self.assertLess(made(low=2000)["rms"], plain["rms"]-20)  # The take is a tone at half the sample rate
        self.assertAlmostEqual(made(high=200)["rms"], plain["rms"], delta=1)
        self.assertLess(made(decay=960)["rms"], plain["rms"]-6)
        self.assertLessEqual(made(limit=.05)["peak"], -26)
        with self.assertRaisesRegex(Fault, "rate is a number from"):
            made(rate=9)
        with self.assertRaisesRegex(Fault, "Each event needs"):
            b._mix(dict(frames=48000, events=[dict(take="takes/one.wav")]), {}, lambda: None)
        for kind in ("art", "sound"):
            h = self.w.manifest("change", {kind + "/block/make.py": b"raise RuntimeError"})
            self.rejected(kind + "_recipe", b.artifact, self.ctx, kind, h)


if __name__ == "__main__":
    unittest.main()
