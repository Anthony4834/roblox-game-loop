"""Cross-adapter fake world. No network, CLI, installed profiles, credentials or desktop."""
from __future__ import annotations

from types import SimpleNamespace
import contextlib
import io
import os
import sys
import tempfile
import threading
import types
import unittest
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import contracts as c
import draft
import provision
from release import broker as real_broker
import journal
import launcher
import loop
import machine
import report
import roles
from contracts import OPUS, Ctx, Doc, Fault, Role, Work, _loads, _sha, canonical, safe, validate
from journal import Journal, _time

NOW = datetime(2026, 12, 21, 6, tzinfo=UTC)
ZERO = "0"*64
MODEL = {role: policy.model for role, policy in roles._ROLES.items()}  # The world below replaces roles
PITCH = "Ferry lost constellations home by steering with the wind"


def _example(schema: Doc, sha: str) -> object:
    if "$ref" in schema:
        return _doc(schema["$ref"].split("/")[-1], sha)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        return None
    if "oneOf" in schema:
        return _example(schema["oneOf"][0], sha)
    if "properties" in schema:
        return {k: _example(v, sha) for k, v in schema["properties"].items()}
    if "items" in schema:
        return [_example(schema["items"], sha) for _ in range(schema.get("minItems", 0))]
    return {"string": "fake", "number": 1, "integer": 1, "boolean": True, "null": None}[schema["type"]]


def _doc(kind: str, sha: str = ZERO, **fields: object) -> Doc:
    primitives = dict(Hash=sha, Time=_time(NOW), RemoteId="17", Url="https://example.org/")
    if kind in primitives:
        return primitives[kind]
    value = _example(c._DEFS[kind], sha)
    if fields:
        value.update(fields)
    return value


class _Clock:
    def __init__(self) -> None:
        self.time = NOW

    def __call__(self) -> datetime:
        return self.time


class _Crash(BaseException):
    pass


class _World:
    """Model packets, Studio observations, build service and remote ledger in one isolated fixture."""
    def __init__(self, log: Journal, public: bool = False, sales: bool = False):
        self.log, self.clock = log, log.now
        self.public, self.sales = public, sales
        self.calls = Counter()
        self.sent: dict[str, Doc] = {}
        self.sample = log.blob(b"local fake trusted evidence")
        self.anchor = _doc("Anchor", self.sample, atMs=80)
        self.plan = self.spec = self.target = self.catalog = None
        self.approved = {}
        self.sale = False
        self.bad = ""
        self.refuse = lambda op: False  # Roblox turns down this write
        self.crashed = False
        self.director_notes = []
        self.last_ctx = None

    def profile(self, role: str) -> Role:
        outputs = ("Spec", "Plan", "Dossier", "Catalog") if role == "design" else (machine._OUTPUT[role],)
        return Role(MODEL[role], "xhigh", "P" if role == "play" else "R", outputs, ())

    def packet(self, ctx: Ctx, task: Doc, facts: str, **kwargs: object) -> tuple[str, Doc]:
        return task["objective"], ctx.read("Manifest", facts)

    def intent(self, ctx: Ctx, op: str, logical: str, effect: Doc, decision: str,
               target: str | None, build: str | None, attempt: int) -> Doc:
        t = ctx.read("Target", target) if target else {}
        payload = ctx.put("Effect", effect)
        key = _sha(canonical([ctx.run, machine._OWNER, op, logical, t.get("universe"),
                              t.get("root"), t.get("version"), payload]))
        return dict(key=key, op=op, owner=machine._OWNER, target=target, prior=t.get("version"),
                    payload=payload, build=build, decision=decision, policy=c._GRANT, expected="exact",
                    expires=_time(self.clock()+timedelta(hours=2)), run=ctx.run, logical=logical, attempt=attempt)

    def install(self) -> contextlib.AbstractContextManager:
        return patch.dict(sys.modules, {"roles": self, "release": types.SimpleNamespace(broker=self)})

    def file(self, name: str, sha: str | None = None) -> Doc:
        sha = sha or self.sample
        return dict(path=name, sha=sha, bytes=len(self.log.raw(sha)), media="application/octet-stream")

    def manifest(self, kind: str, name: str) -> Doc:
        return dict(kind=kind, files=[self.file(name)])

    def check(self, build: str, ident: str, profile: str = "desktop", seed: int = 1,
              names: list[str] | None = None) -> Doc:
        return _doc("Check", self.sample, id="boot", runId=ident, profile=profile, build=build,
                    seed=seed, anchors=[self.anchor], expected=names or ["boot"], observed=names or ["boot"],
                    metrics=[dict(name="feedbackP95", value=45, unit="ms", phase="input", n=35)])

    def probe(self, ctx: Ctx, gate: str) -> None:
        blocker = gate == "public" and not self.public
        cap = _doc("Capability", self.sample, gate=gate, result="unknown" if blocker else "pass",
                   note="hub_ai_permission_unproven" if blocker else "qualified")
        ctx.emit("Probed", _doc("Preflight", self.sample, capabilities=[cap]))

    def _model(self, ctx: Ctx, job: Doc) -> Doc:
        kind, task, x = job["output"], job["task"], self.sample
        goal = task["objective"]
        hist = self.log._history
        s = hist.state
        v = machine._View(s, hist.events, hist)
        if kind == "Research":
            return _doc(kind, x)
        if kind == "Plan" and v.phase == "SELECT":  # The design turn after a part
            self.plan = dict(deepcopy(v.r("Plan", s["plan"])), previous=s["plan"], revision=v.r("Plan", s["plan"])["revision"]+1)
            return self.plan
        if kind == "Plan":
            self.plan = _doc(kind, x, pitch=hist.events[0]["body"], research=next(v.result("Research"))[0])
            self.plan["listing"]["alt"] = ["Ferry sailing"]
            return self.plan
        if kind == "Spec":
            profiles = [_doc("Profile", x, id=k, input=i) for k, i in
                        (("desktop", "keys"), ("mobile", "touch"))]
            tasks = [_doc("Task", x, id=r, role=r, objective=r) for r in ("builder", "sound", "art")]
            criterion = _doc("Criterion", x, id="boot", profiles=["desktop", "mobile"], owner="runner")
            suite = ctx.put("Manifest", self.manifest("suite", "test.luau"))
            self.spec = _doc(kind, x, plan=s["plan"], base=v.source(), criteria=[criterion],
                             profiles=profiles, tasks=tasks, suites=[suite])
            return self.spec
        if kind == "Patch":
            return _doc(kind, x, task=task["id"], base=job["base"])
        if kind == "Art":
            return _doc(kind, x)
        if kind == "Sound":
            return _doc(kind, x)
        if kind == "Decision":
            for row in ctx.read("Manifest", job["packet"])["files"]:
                if row["path"] == "owner-revision.json":
                    self.director_notes.append(ctx.read("OwnerRevision", row["sha"])["notes"])
            subject = x
            evidence = [x]
            if goal == "adopt":
                subject = ctx.put("Plan", self.plan)
            if goal == "select":
                subject = ctx.put("Segment", self.plan["segments"][0])
            if goal == "freeze":
                subject = machine._assembly(ctx, v) if v.phase == "SELECT" else ctx.put("Spec", self.spec)
            if goal == "approve_art":
                subject = next(v.result("Art"))[0]
            if goal == "approve_stage":
                subject = next(f["sha"] for f in ctx.read("Manifest",job["packet"])["files"] if f["path"]=="subject.json")
            if goal == "approve_public":
                draft = deepcopy(next(v.result("Dossier"))[1])
                draft["answers"][0]["reviewer"] = next(v.result("Review"))[0]
                subject = ctx.put("Dossier", draft)
                evidence = [draft["answers"][0]["reviewer"],
                            ctx.put("Effect", dict(op="audience", dossier=subject, screen=x, step="expose"))]
            if goal == "approve_private":
                subject = v.build
            if goal == "approve_sale":
                subject = next(v.result("Dossier"))[1]["commerce"]
                evidence = [ctx.put("Effect", dict(op="sale", item="fake", hosted="567", catalog=subject,
                                                   forSale=True))]
            return _doc(kind, x, subject=subject, action=goal, cursor=v.c, target=s["target"],
                        build=v.build, spec=v.spec, plan=s["plan"], evidence=evidence,
                        **(dict(recheck=["boot"], counterevidence=evidence, tasks=[]) if goal == "repair" else {}))
        if kind == "Dossier":
            return _doc(kind, x, target=s["target"], build=v.build, commerce=provision.final_catalog(ctx,v),
                        form=ctx.blob(canonical(["fake"])), listing=provision.listing(ctx,v), devices=self.plan["devices"],
                        eligibility=v.last("Probed")[0],
                        answers=[_doc("Answer", x, response="No")])
        if kind == "Review":
            subject = next(v.result("Dossier"))[0] if v.phase == "PUBLIC_CHECK" else v.build or ctx.put("Spec", self.spec)
            if v.step == "SPEC":
                subject = ctx.put("Spec", self.spec)
            if v.phase == "SELECT":
                subject = machine._assembly(ctx, v)
            return dict(_doc(kind, x), kind=goal,
                build=v.build, subject=subject, spec=v.spec, findings=[_doc("Finding", x, anchors=[self.anchor])])
        if kind == "Play":
            t = hist("Trial", s["trial"])
            capture = _doc("Capture", x, build=v.build, trial=t["id"], profile=t["profile"], driftMs=0,
                           drops=0, **{k: self.file(k) for k in ("video", "audio", "trace", "pts")})
            ctx.emit("ChoiceSealed",dict(trial=s["trial"],choice="continue",gameMs=6,wallMs=6))
            trace = []
            for i in range(31):
                if i == 2:
                    trace.append(dict(kind="Sample", data=_doc("Sample", name="choice", gameMs=6, wallMs=6)))
                control = _doc("Control", frame=f"f{i}", code="1" if goal == "mobile" else "W",
                               phase="pulse")
                control["kind"] = "touch" if goal == "mobile" else "key"
                trace.extend([dict(kind="Control", data=control),
                              dict(kind="Action", data=_doc("Action", x, wallMs=i+1,gameMs=i+1,anchor=self.anchor)),
                              dict(kind="Sample", data=_doc("Sample", name="feedback", value=45, unit="ms"))])
            raw = b"".join(canonical(row)+b"\n" for row in trace)
            capture["trace"] = self.file("trace", ctx.blob(raw))
            h = ctx.emit("Captured", capture)
            ctx.emit("Measured", self.check(v.build, t["id"], t["profile"], names=t["expected"]))
            findings = [_doc("Finding", x, criterion=k+str(i), anchors=[self.anchor])
                        for k in "SE" for i in range(1, 5)]
            actions = [_doc("Action", x, wallMs=a, gameMs=a, anchor=dict(self.anchor,file=capture["trace"]["sha"])) for a in (1, 2)]
            return _doc(kind, x, build=v.build, spec=v.spec, persona=t["persona"], profile=t["profile"],
                        seed=t["seed"], trial=t["id"], capture=[h], findings=findings, actions=actions,
                        smooth=3 if self.bad == "score" else 4, engaging=4, firstInputMs=1,
                        firstActionMs=2, payoffMs=4, choiceMs=6)
        raise AssertionError(kind)

    def _target(self, ctx: Ctx, version: str | None = None, public: bool = False) -> str:
        t = _doc("Target", self.sample, owner="9" if self.bad == "owner" else machine._OWNER,
                 universe="130", root="241", version=version, visibility="public" if public else "private",
                 rating="Minimal" if public else None, audience="all" if public else None)
        self.target = ctx.put("Target", t)
        return self.target

    def _catalog(self, ctx: Ctx) -> None:
        items = []
        if self.sales:
            items.append(_doc("Item", self.sample, hosted="567", receiptTests=None, forSale=self.sale))
        self.catalog = ctx.emit("CatalogRead", dict(universe="130", items=items))

    def _remote(self, ctx: Ctx, name: str, refs: dict[str, str]) -> None:
        if name in ("preflight", "eligibility"):
            self.probe(ctx, "public" if name == "eligibility" else "publisher")
            return
        if name=="proposal":
            h=ctx.put("Effect",dict(op="audience",dossier=refs["dossier"],screen=self.sample,step="expose"))
            cap=_doc("Capability",self.sample,id="hub_steps",gate="PUBLIC_CHECK",result="pass",evidence=[h])
            ctx.emit("Probed",_doc("Preflight",self.sample,capabilities=[cap]))
            return
        if name == "catalog":
            self._catalog(ctx)
            return
        if name == "inspect":
            ctx.emit("Inspected", ctx.read("Target", self.target))
            return
        digest = refs["intent"]
        intent = ctx.read("Intent", digest)
        op = intent["op"]
        if name == "send":
            assert self.log._history.state["pending"] == [digest]
            checkpoint = _loads((ctx.game/"loop/head.json").read_bytes())
            assert checkpoint["seq"] == self.log._history.state["sequence"]
            if self.bad == "before" and not self.crashed:
                self.crashed = True
                raise _Crash()
            self.calls["send."+op] += 1
            if self.refuse(op):
                self.sent[digest] = _doc("Receipt", self.sample, status="rejected", intent=digest, key=intent["key"],
                                         reason="invalid_place", proof=[self.sample])
                ctx.emit("Received", self.sent[digest])
                return
            if op == "create":
                self._target(ctx)
            if op == "publish":
                self._target(ctx, str(6 + self.calls["send.publish"]))
            if op == "audience":
                self._target(ctx, str(6 + self.calls["send.publish"]), True)
            if op == "sale":
                self.sale = True
            d = _doc("Receipt", self.sample, status="applied", intent=digest, key=intent["key"],
                     target=self.target, version=ctx.read("Target", self.target)["version"], proof=[self.sample])
            if op == "create":
                d.update(resource="130", operation="universes/130/places/241")
            if op == "asset":
                d.update(resource="543",proof=[ctx.blob(real_broker._evidence(dict(children=[])))])
            if op == "grant_use":
                d.update(resource="543")
            self.sent[digest] = d
            if self.bad == "after" and not self.crashed:
                self.crashed = True
                raise _Crash()
            if self.bad == "cancel":
                loop._signal(ctx.game, ctx.run).touch()
            ctx.emit("Received", d)
        elif name == "reconcile":
            receipt = self.sent.get(digest, _doc("Receipt", self.sample, status="absent", intent=digest,
                                                 key=intent["key"], proof=[self.sample]))
            if self.bad == "forged":
                receipt = dict(receipt, key=ZERO)
            if self.bad == "uncertain":
                receipt = dict(receipt, status="uncertain")
            if op == "test":
                e = ctx.read("Effect", intent["payload"])
                check = self.check(intent["build"], e["nonce"], names=e["expected"])
                ack = ctx.put("Receipt", receipt)
                check.update(anchors=[dict(self.anchor, file=ack)])
                receipt = dict(receipt, proof=[ack, ctx.put("Check", check)])
            ctx.emit("Reconciled", receipt)
            if op == "test":
                ctx.emit("Measured", check)
            if op == "sale":
                self._catalog(ctx)
        elif name == "verify":
            if self.bad == "drift":
                self._target(ctx, "8")
            t = ctx.read("Target", self.target)
            ctx.emit("Inspected", t)
            checks = [f["sha"] for f in ctx.read("Manifest", refs["tests"])["files"]]
            ctx.emit("Verified", _doc("Verification", self.sample, intent=digest, receipt=refs["receipt"],
                     target=self.target, build=intent["build"], tests=checks, version=str(6+self.calls["send.publish"]), catalog=self.catalog,
                     remote="verified_"+t["visibility"], publicProof=refs.get("publicProof")))
        else:
            raise AssertionError(name)

    def __call__(self, ctx: Ctx, work: Work) -> None:
        name, refs = work.name, dict(work.refs)
        self.calls[work.kind+"."+name] += 1
        self.last_ctx = ctx
        if work.kind == "remote":
            return self._remote(ctx, name, refs)
        if work.kind == "model":
            j = ctx.read("Job", refs["job"])
            data = self._model(ctx, j)
            route = dict(loop._route(self.log, j), exit=0, verified=True,
                         attestation=ctx.blob(canonical(dict(job=j["id"], cli="fake"))))
            if self.bad == "role":
                route["model"] = OPUS if j["model"] != OPUS else "other"
            result = dict(job=j["id"], role=name, route=ctx.put("Route", route), kind=j["output"],
                          data=ctx.put(j["output"], data), files=None)
            if j["output"]=="Art":
                result["files"] = ctx.put("Manifest",dict(kind="change",files=[
                    self.file(p,ctx.blob(b"image")) for p in ("listing/icon.png","listing/thumb-1.png")]))
            ctx.emit("Reported", result)
        elif name == "preflight":
            self.probe(ctx, "local")
        elif name in ("scaffold", "merge"):
            root = ctx.game / "work/Game"
            files = []
            for path in ("default.project.json", "src/main.luau", "listing/icon.png", "listing/thumb-1.png"):
                dst = root/path
                dst.parent.mkdir(exist_ok=True, parents=True)
                data = (name + str(self.calls["local.merge"])).encode() if path.endswith("luau") else b"image"
                dst.write_bytes(data)
                files.append(self.file(path, ctx.blob(data)))
            ctx.emit("Indexed", dict(kind="source", files=files))
        elif name == "build":
            archive = ctx.put("Manifest", self.manifest("archive", "source.zip"))
            b = _doc("Build", self.sample, source=refs["source"], spec=refs["spec"],
                     suite=self.spec["suites"][0], catalog=self.catalog, clean=self.file("game.rbxl", ctx.blob(b"revised")
                     if self.calls["local.merge"] > 1 else self.sample), archive=archive)
            build = ctx.emit("Built", b)
            ctx.emit("Measured", self.check(build, "build"))
            if self.sales:
                ctx.emit("Measured", dict(self.check(build, "commerce", names=["fake", "restore", "cancel",
                                 "duplicate", "storage", "reconnect", "forged", "price"]), id="receipts"))
        elif name in ("scripted", "perf", "clean"):
            t = ctx.read("Trial", refs["trial"])
            check = self.check(t["build"], t["id"], t["profile"], names=t["expected"])
            if name == "perf":
                check["metrics"] = [dict(name="frame."+k, value=value, unit="ms", phase="busy", n=300)
                                    for k, value in (("p95", 17), ("p99", 22), ("max", 32))]
            ctx.emit("Measured", check)
        elif name == "until":
            self.clock.time = datetime.fromisoformat(ctx.read("Wait", refs["wait"])["wake"])
        else:
            raise AssertionError(name)


class Core(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.clock = _Clock()
        self.game = self.root/"ferry"
        self.game.mkdir()
        self.log = Journal(self.game, "run1", self.clock)
        self.addCleanup(self.log.__exit__)
        (self.game/"loop/review").write_bytes(b"asked")  # Most tests go through to the owner's approval
        self.world = _World(self.log)
        self.enterContext(self.world.install())
        self.enterContext(patch.object(loop, "_fingerprint", lambda: b"installation"))
        loop._admit(dict(slug="ferry", pitch=PITCH), self.log, self.clock)

    def pump(self) -> Doc:
        with patch.object(loop, "_pause"), contextlib.redirect_stdout(io.StringIO()):
            return loop.run(self.game, self.log, self.clock, self.world)

    def golden(self, public: bool, sales: bool) -> None:
        self.world.public, self.world.sales = public, sales
        stop = self.pump()
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertFalse(self.world.calls["remote.proposal"])
        if public:
            loop._owner(self.log)
            stop = self.pump()
            self.assertEqual(stop["outcome"], "RELEASED_PUBLIC", stop)
        self.assertEqual(loop._CODES[stop["outcome"]], 0)
        self.assertEqual(stop["pending"], [])
        for name in ("astra", "opus"):
            self.assertEqual(stop["used"][name], sum(v for k, v in self.world.calls.items() if k.startswith("model.")
                             and (MODEL[k.split(".")[1]] == OPUS) == (name == "opus")))
        for key, n in (("create", 1), ("publish", 1), ("test", 2), ("audience", int(public)), ("sale", int(sales))):
            self.assertEqual(self.world.calls["send."+key], n)
        self.assertEqual(self.world.calls["model.play"], 4)  # One after the first publish, three for the whole game
        self.assertEqual(self.world.calls["wait.until"], int(public))
        self.assertEqual(stop["used"]["elapsedSec"], 300 if public else 0)
        if not public:
            self.assertTrue((self.log.root / "RELEASE_DRAFT.md").exists())
        state = self.log._history.state
        self.assertEqual(self.log.replay(), state)
        self.assertEqual(_loads((self.game/"loop/state.json").read_bytes()), state)
        status = (self.game/"loop/STATUS.md").read_text(encoding="utf8")
        digest = (self.game/"loop/digest/2026-12-20.md").read_text(encoding="utf8")
        self.assertIn("https://www.roblox.com/games/241", status)
        self.assertIn("../objects/", digest)
        self.assertEqual((self.game/"loop/releases/7/game.rbxl").read_bytes(), self.log.raw(self.world.sample))
        calls = self.world.calls.copy()
        self.assertEqual(self.pump(), stop)
        self.assertEqual(self.pump(), stop)
        self.assertEqual(self.world.calls, calls)

    def test_private(self) -> None:
        self.golden(False, False)

    def test_public(self) -> None:
        self.golden(True, False)

    def test_sales(self) -> None:
        self.golden(True, True)


    def test_owner_commands(self):
        # Run through argparse, host lock, reservation, durable journal and status.
        local = self.root/"reservations"
        local.mkdir()
        (self.root/"AGENTS.md").write_text("Test rules")
        self.world.public = self.world.sales = True
        def perform(ctx, work):
            if self.world.log.game != ctx.game:
                self.world.__init__(ctx.read.log, True, True)
            self.world.log = ctx.read.log
            self.world(ctx, work)
        with patch.object(loop, "_ROOT", self.root), patch.object(loop, "_LOCAL", local), \
                patch.object(loop, "_now", self.clock), patch.object(loop, "perform", perform), \
                patch.object(loop, "time", types.SimpleNamespace(monotonic=lambda:0)), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            slug = "ferry-lost-constellations"
            asked = patch.object(loop, "_rest", lambda *_: self.assertEqual(loop.main(["review", slug]), 0))
            asked.start()  # The owner asks for the review of the whole game once the loop waits for it
            self.addCleanup(asked.stop)
            def main(*args):
                out.seek(0)
                out.truncate()
                return loop.main(list(args))
            self.assertEqual(main("pitch", PITCH), 0, (out.getvalue(),err.getvalue()))
            root = self.root/slug/"loop"
            path = root/"RELEASE_DRAFT.md"
            initial = path.read_bytes()
            self.assertIn("AWAITING_APPROVAL", out.getvalue())
            for phrase in ("RC build SHA-256", "Draft SHA-256", "Thumbnail 1", "Icon", "Robux",
                           "off sale", "Price rationale", "How to play", "Evidence", "Listening",
                           "Known issues", "Untested", "Actions on approval", "private version 7"):
                self.assertIn(phrase, initial.decode())
            self.assertEqual(main("resume", slug), 0)
            self.assertEqual(main("status", slug), 0)
            self.assertIn(initial.decode(), out.getvalue())
            head = (root/"head.json").read_bytes()
            with patch.dict(os.environ, ROBLOX_LOOP_WORKER="1"):
                self.assertNotEqual(main("approve", slug), 0)
                self.assertNotEqual(main("revise", slug, "notes"), 0)
            self.assertNotEqual(main("revise", slug, " "), 0)
            for file in (path, root/"releases/7/game.rbxl", root/"releases/7/icon.png",
                         self.root/slug/"work/Game/src/main.luau"):
                original = file.read_bytes()
                file.write_bytes(original + b"changed")
                self.assertEqual(main("approve", slug), 2, file)
                self.assertIn("Re-review", err.getvalue())
                self.assertEqual((root/"head.json").read_bytes(), head)
                file.write_bytes(original)
            self.assertEqual(self.world.calls["remote.proposal"], 0)
            self.clock.time += timedelta(days=10)
            notes = "Make the first ferry turn easier"
            self.assertEqual(main("revise", slug, notes), 0, (out.getvalue(),err.getvalue()))
            self.assertIn(notes, self.world.director_notes)
            self.assertIn("AWAITING_APPROVAL", out.getvalue())
            updated = path.read_bytes()
            self.assertNotEqual(initial, updated)
            self.assertIn(b"private version 8", updated)
            self.assertIn(notes.encode(), updated)
            path.write_bytes(initial)
            self.assertEqual(main("approve", slug), 2)
            self.assertFalse(self.world.sale)
            path.write_bytes(updated)
            self.assertEqual(main("approve", slug), 0, (out.getvalue(),err.getvalue()))
            self.assertIn("RELEASED_PUBLIC", out.getvalue())
            self.assertTrue(self.world.sale)
            self.assertEqual(self.world.calls["send.publish"], 2)
            self.assertEqual(self.world.calls["send.sale"], 1)
            self.assertNotEqual(main("approve", slug), 0)
            self.assertNotEqual(main("revise", slug, "too late"), 0)
            self.assertEqual(main("resume", slug), 0)
            self.assertEqual(self.world.calls["send.sale"], 1)

    def test_failed_recordings_are_repeated(self):
        left = dict(scripted=2, play=1)
        trials = []
        def perform(ctx, work):
            if left.get(work.name):
                left[work.name] -= 1
                trial = ctx.read("Trial", dict(work.refs)["trial"])
                (self.game/"loop/evidence"/trial["id"]).mkdir(parents=True)
                trials.append(trial["id"])
                raise Fault("frame_drop" if work.kind == "local" else "client_exit", "simulated")
            self.world(ctx, work)
        with patch.object(loop, "_pause"), contextlib.redirect_stdout(io.StringIO()):
            stop = loop.run(self.game, self.log, self.clock, perform)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertEqual((len(trials), len(set(trials))), (3, 2))
        self.assertEqual(len(list((self.game/"loop/quarantine").iterdir())), 3)
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_a_trial_with_evidence_keeps_it_and_gets_a_new_one(self):
        failed = []
        def perform(ctx, work):
            if work.name == "scripted" and not failed:
                failed.append(ctx.read("Trial", dict(work.refs)["trial"])["id"])
                job = self.log._history("Job", self.log._history.state["jobs"][0]) if self.log._history.state["jobs"] else None
                self.assertIsNotNone(job)
                raise Fault("frame_drop", "simulated")
            self.world(ctx, work)
        with patch.object(loop, "_pause"), contextlib.redirect_stdout(io.StringIO()), \
                patch.object(loop, "_observed", lambda hist: len(failed) == 1 and not failed.append("seen")):
            stop = loop.run(self.game, self.log, self.clock, perform)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        tried = [self.log.read("Trial", e["body"]) for e in self.log._history.events if e["type"] == "Tried"]
        first = next(i for i, t in enumerate(tried) if t["id"] == failed[0])
        self.assertEqual({**tried[first], "id": 0}, {**tried[first+1], "id": 0})
        self.assertNotEqual(tried[first]["id"], tried[first+1]["id"])
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_a_stopped_run_continues_on_repaired_files(self):
        stop, _ = self.flaky("schema", 99, "builder")
        self.assertEqual(stop["outcome"], "BLOCKED", stop)
        researched = self.world.calls["model.research"]
        at = self.log._history.state["cursor"]
        spent = self.log._history.state["used"]["opus"]
        self.clock.time += timedelta(days=9)  # Time spent stopped is not the game's
        with patch.object(loop, "_fingerprint", return_value=canonical({"loop.py": "b"*64})):
            import commission
            with patch.object(commission, "run") as check:  # A failed, stale or missing check never holds a build
                loop._repair(self.log)
                check.assert_not_called()
            self.assertEqual(self.log._history.state["cursor"], dict(at, phase="SEGMENT"))
            self.assertGreaterEqual(self.log._history.state["used"]["opus"], spent)
            stop = self.pump()
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertEqual(self.world.calls["model.research"], researched)
        with self.assertRaisesRegex(Fault, "repair"):  # The owner's review is not an error
            self.log.append("Repaired", dict(stop=self.log._history.state["stop"], harness=self.log.blob(b"{}"), commission=self.log.blob(b"{}")))
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_a_returned_spec_goes_back_to_its_author(self):
        seen, real = [], self.world._model
        def model(ctx, job):
            task = job["task"]
            step = self.log._history.state["cursor"]["step"]
            if step == "SPEC":
                paths = {f["path"]: f["sha"] for f in ctx.read("Manifest", dict(asked[-1].refs)["facts"])["files"]}
                seen.append((task["role"], task["objective"], {h for p, h in paths.items() if p.startswith("returned")}, task))
            data = real(ctx, job)
            if job["output"] == "Decision" and task["objective"] == "freeze" and step == "SPEC" \
                    and [s[1] for s in seen].count("freeze") == 1:
                data.update(action="repair", spec=None, recheck=["boot"], counterevidence=data["evidence"], tasks=[dict(_doc("Task", self.world.sample), id="r2", role="design",
                            instructions="Test every lane order", write=[], depends=[], tools=["evidence"], forbidden=["weaken"])])
            if job["output"] == "Spec" and len(seen) > 1:
                data["revision"] += 1
            return data
        asked = []
        def perform(ctx, work):
            asked.append(work)
            self.world(ctx, work)
        with patch.object(self.world, "_model", model), patch.object(loop, "_pause"), \
                contextlib.redirect_stdout(io.StringIO()):
            stop = loop.run(self.game, self.log, self.clock, perform)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertEqual([s[:2] for s in seen[:6]], [("design","Spec"), ("qa","challenge"), ("director","freeze")]*2)
        self.assertFalse(seen[0][2] | seen[1][2] | seen[2][2])
        specs = [self.log.read("Result", e["body"])["data"] for e in self.log._history.events if e["type"] == "Reported"
                 and self.log.read("Result", e["body"])["kind"] == "Spec"]
        back = next(e["body"] for e in self.log._history.events if e["type"] == "Decided"
                    and self.log.read("Decision", e["body"])["action"] == "repair")
        self.assertLessEqual({specs[0], back}, seen[3][2])
        suites = set(self.log.read("Spec", specs[0])["suites"])
        self.assertLessEqual(suites, seen[3][2])
        self.assertEqual(seen[4][2], {specs[0]} | suites)  # The reviewer compares Specs and never sees the Director's reasons
        self.assertLessEqual({specs[0], back}, seen[5][2])
        self.assertIn("Test every lane order", seen[3][3]["instructions"])
        self.assertEqual(seen[3][3]["forbidden"], ["weaken"])
        self.assertEqual(self.log.replay(), self.log._history.state)

    def returned(self, goal, action):
        """The Director sends the work back once at this decision. The run must still finish."""
        done, real = [], self.world._model
        def model(ctx, job):
            data = real(ctx, job)
            if job["output"] == "Decision" and job["task"]["objective"] == goal and not done:
                done.append(self.log._history.state["cursor"]["step"])
                spec = ctx.read("Spec", data["spec"]) if data["spec"] else self.world.spec
                data.update(action=action, recheck=["boot"], counterevidence=data["evidence"], tasks=spec["tasks"])
            return data
        with patch.object(self.world, "_model", model):
            stop = self.pump()
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", (done, stop))
        self.assertTrue(done)
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_a_repair_after_judging(self):
        self.returned("accept", "repair")

    def test_a_replan_after_judging(self):
        self.returned("accept", "replan")

    def test_a_corrected_check_builds_the_same_source_again(self):
        """The Director returns the Spec over a failed check. Once the loop's files change, the build runs again first."""
        real, seen, files = self.world._model, [], ["a"]
        def model(ctx, job):
            step = self.log._history.state["cursor"]["step"]
            seen.append((step, job["task"]["role"]))
            if seen[-1] == ("SPEC", "design") and len(files) == 2:
                files.append("c")
                raise Fault("installation_drift", "simulated")
            data = real(ctx, job)
            if job["output"] == "Decision" and step == "BUILD":
                data.update(action="replan", recheck=["boot"], counterevidence=data["evidence"], tasks=[])
            return data
        def perform(ctx, work):
            if work.name == "build" and len(files) == 1:
                files.append("b")
                ctx.emit("Measured", dict(self.world.check(None, "build"), result="fail", observed=[], reason="wrong check"))
                return
            self.world(ctx, work)
        with patch.object(self.world, "_model", model), \
                patch.object(loop, "_fingerprint", lambda: canonical({"loop.py": files[-1]*64}) if len(files) == 3 else harness):
            harness = self.log.raw(self.log.read("Run", self.log._history.events[0]["body"])["harness"])
            with self.assertRaisesRegex(Fault, "reload"):
                self.persist(perform)
            stop, _ = self.persist(perform)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", (seen, stop))
        self.assertEqual(len(files), 3)
        at = seen.index(("BUILD", "director"))
        self.assertEqual(seen[at+1], ("SPEC", "design"))  # Interrupted by the new files
        self.assertNotIn(("SPEC", "design"), seen[at+2:])
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_a_noisy_frame_time_is_measured_again_without_a_builder(self):
        real, slow, seen = self.world._model, [], []
        def model(ctx, job):
            step = self.log._history.state["cursor"]["step"]
            seen.append((step, job["task"]["role"]))
            data = real(ctx, job)
            if job["output"] == "Decision" and step == "BUILD":
                self.assertIn("where 33.3 is allowed", job["task"]["instructions"])
                data.update(action="retest", recheck=["perf"], counterevidence=data["evidence"], tasks=[])
            return data
        def perform(ctx, work):
            if work.name == "perf" and not slow:
                trial = ctx.read("Trial", dict(work.refs)["trial"])
                slow.append(trial["build"])
                ctx.emit("Measured", dict(self.world.check(trial["build"], trial["id"], trial["profile"], names=trial["expected"]),
                    result="fail", observed=[], reason="frame.p95",
                    metrics=[dict(name="frame.p95", value=33.5, unit="ms", phase="join", n=60)]))
                return
            self.world(ctx, work)
        with patch.object(self.world, "_model", model):
            stop, _ = self.persist(perform)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", (seen, stop))
        self.assertEqual(seen.count(("BUILD", "director")), 1, seen)
        self.assertNotIn(("MAKE", "builder"), seen[seen.index(("BUILD", "director")):])

    def test_prices_seen_elsewhere_reach_the_designer_and_the_director(self):
        real, told = self.world._model, {}
        def model(ctx, job):
            told.setdefault(job["task"]["role"], []).append((job["task"]["instructions"], ctx.raw(job["packet"]).decode()))
            return real(ctx, job)
        found = _doc("Research", self.world.sample)
        for text, given in ((canonical(found), True), (b"not a record", False)):
            (self.game/"market.json").write_bytes(text)
            ctx = Mock(game=self.game, put=lambda kind, d: machine._require(kind == "Research", "kind") or "f"*64)
            self.assertEqual(machine._market(ctx), "f"*64 if given else None)
        (self.game/"market.json").write_bytes(canonical(found))
        with patch.object(self.world, "_model", model):
            self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")
        record = c._sha(canonical(found))
        self.assertTrue(all(record in text and record in packet for text, packet in told["director"] + told["design"]))
        self.assertFalse(any(record in text for r in told if r not in ("director", "design") for text, _ in told[r]))

    def test_a_retest_after_judging(self):
        self.returned("accept", "retest")

    def test_a_repair_before_private(self):
        self.returned("approve_private", "repair")

    def test_a_repair_of_art(self):
        self.returned("approve_art", "repair")

    def test_a_replan_of_a_spec(self):
        self.returned("freeze", "replan")

    def persist(self, perform=None):
        waits, real, self.asked = [], loop._rest, []
        def rest(game, seconds, pulse):
            if seconds < 3600:
                return real(game, seconds, pulse)
            hist = self.log._history  # Only the review of the whole game is left, and here the owner asks for it
            self.asked.append((hist.state["cursor"]["phase"], len([e for e in hist.events if e["type"] == "Closed"])))
            (game/"loop/review").write_bytes(b"asked")
        with patch.object(loop, "_pause", lambda seconds, pulse: (waits.append(seconds), pulse())), \
                patch.object(loop, "_rest", rest), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return loop.persist(self.game, self.log, self.clock, perform or self.world), waits

    def test_the_review_goes_on_while_the_owner_uses_the_pc(self):
        tries = []
        def perform(ctx, work):
            if work.name == "perf":
                tries.append(1)
                raise Fault("studio_focus", "Studio is behind another window")
            self.world(ctx, work)
        stop, waits = self.persist(perform)
        self.assertEqual((stop["outcome"], len(tries), waits), ("AWAITING_APPROVAL", 1, []))
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_the_review_of_the_whole_game_waits_for_the_owner(self):
        (self.game/"loop/review").unlink()
        self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")
        self.assertEqual(self.asked, [("SELECT", 1)])

    def test_a_repair_of_the_loop_during_a_pause_is_loaded(self):
        prints, ran = [b"old"], []
        def run(*args):
            ran.append(1)
            return dict(outcome="BLOCKED", reasons=["rc_regression"])
        with patch.object(loop, "run", run), patch.object(loop, "_repair", lambda log: None), \
                patch.object(loop, "_fingerprint", lambda: prints[-1]), \
                patch.object(loop, "_pause", lambda seconds, pulse: prints.append(b"new")), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(Fault) as caught:
            loop.persist(self.game, self.log, self.clock, None)
        self.assertEqual((caught.exception.code, len(ran)), ("reload", 1))

    def test_something_new_ends_a_pause(self):
        folder, looked = self.game/"loop/adopt", []
        def pause(seconds, pulse):
            for n in range(5):
                looked.append(n)
                if n == 2:
                    act()
                pulse()
        prints = [b"old"]
        with patch.object(loop, "_pause", pause), patch.object(loop, "_fingerprint", lambda: prints[-1]):
            for act, seen in ((lambda: None, 5), (lambda: prints.append(b"new"), 3), (lambda: folder.mkdir(parents=True), 3),
                              (lambda: None, 5)):  # The folder is still there, so it does not end the next pause
                looked.clear()
                loop._rest(self.game, 600, lambda: None)
                self.assertEqual(len(looked), seen)

    def test_nothing_but_the_owner_ends_a_build(self):
        """Every kind of failure, longer than the quick retries last, at a model, a local, a remote and a loop step."""
        left = {("research", "secret"): 2, ("design", "budget"): 7, ("qa", "early_exposure"): 1, ("merge", "revoked"): 9,
                ("scripted", "studio_focus"): 6, ("catalog", "clock_rollback"): 2, ("copy", "anything_new"): 11}
        def perform(ctx, work):
            for key in left:
                if work.name == key[0] and left[key]:
                    left[key] -= 1
                    raise Fault(key[1], "simulated")
            self.world(ctx, work)
        real, broken = loop.next_work, [KeyError("x"), Fault("object_hash", "x"), StopIteration()]
        def next_work(ctx, state, events):
            if broken and state["cursor"]["step"] == "MAKE":
                raise broken.pop()
            return real(ctx, state, events)
        with patch.object(loop, "next_work", next_work):
            stop, _ = self.persist(perform)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertFalse(any(left.values()) or broken)
        self.assertFalse(self.world.calls["remote.proposal"] or self.world.sale)
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_repairs_have_no_cap(self):
        left, real = [6], self.world._model
        def model(ctx, job):
            data = real(ctx, job)
            if job["output"] == "Decision" and job["task"]["objective"] == "accept" and left[0]:
                left[0] -= 1
                data.update(action="repair", recheck=["boot"], counterevidence=data["evidence"], tasks=[])
            return data
        with patch.object(self.world, "_model", model):
            stop, _ = self.persist()
        self.assertEqual((stop["outcome"], left), ("AWAITING_APPROVAL", [0]), stop)
        self.assertEqual(self.log._history.state["segments"][0]["repairs"], 6)

    def test_a_refused_write_is_repaired(self):
        """Roblox turns down the publish. The Director repairs the build. The new one is published."""
        left = [1]
        self.world.refuse = lambda op: op == "publish" and left and left.pop()
        stop, _ = self.persist()
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertFalse(left)
        self.assertEqual(self.log._history.state["segments"][0]["repairs"], 1)

    def test_a_plan_turned_down_is_rewritten(self):
        real, asked = self.world._model, []
        def model(ctx, job):
            data = real(ctx, job)
            if job["output"] == "Plan":
                asked.append(job["task"]["instructions"])
            if job["output"] == "Decision" and job["task"]["objective"] == "adopt" and len(asked) == 1:
                data.update(action="stop", reason="Too many worlds")
            return data
        with patch.object(self.world, "_model", model):
            stop, _ = self.persist()
        self.assertEqual((stop["outcome"], len(asked)), ("AWAITING_APPROVAL", 2), stop)
        self.assertIn("Too many worlds", asked[1])

    def test_reviewers_who_are_never_satisfied_do_not_hold_the_build(self):
        real, sent, built = self.world._model, [], []
        def model(ctx, job):
            data, goal = real(ctx, job), job["task"]["objective"]
            step = job["cursor"]["step"]
            if job["output"] in ("Review", "Play"):
                data.update(verdict="fail", issues=[dict(id="x1", criterion="boot", severity="critical",
                            expected="better", actual=f"never good enough for {goal}", repro=["look"],
                            evidence=[self.world.anchor], owner="qa", status="open")])
            if job["output"] == "Decision" and goal in ("freeze", "accept", "repair") and (
                    goal != "freeze" or "Do not send it back" not in job["task"]["instructions"]) and goal != "accept":
                data.update(action="repair", recheck=["boot"], tasks=[], counterevidence=data["evidence"])
                sent.append((job["cursor"]["milestone"], step))
            if job["task"]["role"] == "builder":
                built.append(job["task"]["instructions"])
            return data
        with patch.object(self.world, "_model", model):
            stop, waits = self.persist()
        self.assertEqual((stop["outcome"], waits), ("AWAITING_APPROVAL", []), stop)
        self.assertLessEqual(max(sent.count(x) for x in sent), 2, sent)
        self.assertTrue(built and all("never good enough for challenge" in x for x in built), built[:1])
        draft = self.log.read("ReleaseDraft", self.log._history.state["draft"])
        text = self.log.raw(draft["digest"]).decode()
        self.assertIn("never good enough for assessment", text)
        self.assertIn("never good enough for release", text)

    def test_missing_proof_is_a_note_and_not_a_repair(self):
        real, sent, briefs = self.world._model, [], []
        def model(ctx, job):
            data, goal = real(ctx, job), job["task"]["objective"]
            if job["output"] == "Review" and data["kind"] in ("qa", "play"):
                data.update(verdict="unknown", gaps=["No gamepad was available"])
            if job["output"] == "Decision":
                sent.append(data["action"])
                if goal == "accept":
                    briefs.append(job["task"]["instructions"])
            return data
        with patch.object(self.world, "_model", model):
            self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")
        self.assertNotIn("repair", sent)
        self.assertEqual(len(briefs), 1)  # A part whose tests pass needs no answer. Only the whole game does
        self.assertIn("no reason for a repair", briefs[-1])

    def test_a_version_made_by_hand_goes_out_between_two_parts(self):
        """It is built, tested and published on the finished part, and the next part goes on with the art it already had."""
        real, made, folder, spec = self.world._model, [], self.game/"loop/adopt", []
        def model(ctx, job):
            data, goal, at = real(ctx, job), job["task"]["objective"], job["cursor"]
            made.append((at["segment"], at["step"], goal))
            if job["output"] == "Plan":
                data["segments"].append(dict(data["segments"][0], id="second", depends=[data["segments"][0]["id"]]))
            if goal == "select":
                closed = [p["status"] for p in ctx.read.state["segments"]].count("closed")
                data["subject"] = ctx.put("Segment", self.world.plan["segments"][closed])
            if at["segment"] == "second" and job["output"] == "Spec":
                data["tasks"] = [dict(t, depends=["art"] if t["role"] != "art" else []) for t in data["tasks"]]
            if at["segment"] == "second" and job["output"] == "Art":
                folder.mkdir()
            if goal == "repair":  # The first hand-made version does not build, so a second one replaces it
                folder.mkdir()
                data.update(action="replan", recheck=["boot"], counterevidence=data["evidence"], tasks=[])
            return data
        def adopt(ctx, base, where):
            self.assertEqual(where, folder)
            spec.append((base, ctx.read.state["segments"][1]["spec"]))
            old = [f for f in ctx.read("Manifest", base)["files"] if f["path"] != "src/hand.luau"]
            text = self.log.blob(b"version %d" % len(spec))
            (self.game/"work/Game/src/hand.luau").write_bytes(self.log.raw(text))
            return dict(kind="source", files=[*old, self.world.file("src/hand.luau", text)])
        def perform(ctx, work):
            if work.name == "merge":
                (self.game/"work/Game/src/hand.luau").unlink(missing_ok=True)  # The fake merge writes its own files
            if work.name == "build" and len(spec) == 1:
                ctx.emit("Measured", dict(self.world.check(None, "build"), result="fail", observed=[], reason="not reviewed"))
                return
            self.world(ctx, work)
        with patch.object(self.world, "_model", model), patch("build.adopt", adopt):
            self.assertEqual(self.persist(perform)[0]["outcome"], "AWAITING_APPROVAL")
        self.assertFalse(folder.exists())
        second = [row[1:] for row in made if row[0] == "second"]
        for row in (("SPEC", "Spec"), ("MAKE", "art"), ("MAKE", "builder"), ("MAKE", "sound")):
            self.assertEqual(second.count(row), 1, second)
        hist = self.log._history
        v = machine._View(hist.state, hist.events, hist)
        closed = [c for _, c in v.rows("Closed")][::-1]
        self.assertEqual([c["segment"] for c in closed], [closed[0]["segment"]]*2 + ["second"])
        self.assertEqual((closed[0]["snapshot"], closed[2]["spec"]), spec[0])
        self.assertNotEqual(closed[0]["build"], closed[1]["build"])
        self.assertEqual(self.world.calls["send.publish"], 3)
        self.assertEqual(self.log.replay(), hist.state)

    def test_a_newer_version_made_by_hand_ends_the_review_of_the_whole_game(self):
        """The owner sees the change at once. The review starts again on the new version."""
        real, folder, seen = self.world._model, self.game/"loop/adopt", []
        def model(ctx, job):
            if job["cursor"]["milestone"] == "rc" and job["output"] == "Play" and not seen:
                seen.append(1)
                folder.mkdir()
                ctx.pulse()
                self.fail("The tester went on")
            return real(ctx, job)
        def adopt(ctx, base, where):
            old = [f for f in ctx.read("Manifest", base)["files"] if f["path"] != "src/hand.luau"]
            text = self.log.blob(b"by hand")
            (self.game/"work/Game/src/hand.luau").write_bytes(self.log.raw(text))
            return dict(kind="source", files=[*old, self.world.file("src/hand.luau", text)])
        with patch.object(self.world, "_model", model), patch("build.adopt", adopt):
            self.assertEqual(self.persist(self.world)[0]["outcome"], "AWAITING_APPROVAL")
        hist = self.log._history
        v = machine._View(hist.state, hist.events, hist)
        closed = [c["snapshot"] for _, c in v.rows("Closed")]
        self.assertEqual((seen, len(closed), len(set(closed))), ([1], 2, 2))
        self.assertEqual(self.asked, [("SELECT", 2)])  # The new version withdrew the first request
        self.assertIn("superseded", [r["note"] for _, r in v.rows("Exited")])
        self.assertEqual(v.source(), closed[0])
        self.assertEqual(self.log.replay(), hist.state)

    def test_a_private_version_goes_out_before_its_full_checks(self):
        """The owner plays first. A newer version made by hand does not wait for the checks of the last one."""
        folder, seen, made = self.game/"loop/adopt", [], []
        def adopt(ctx, base, where):
            made.append(1)
            old = [f for f in ctx.read("Manifest", base)["files"] if f["path"] != "src/hand.luau"]
            text = self.log.blob(b"by hand %d" % len(made))
            (self.game/"work/Game/src/hand.luau").write_bytes(self.log.raw(text))
            return dict(kind="source", files=[*old, self.world.file("src/hand.luau", text)])
        def perform(ctx, work):
            rc = ctx.read.state["cursor"]["milestone"] == "rc"
            seen.append(("rc " if rc else "part ") + work.name)
            if rc and not made:
                folder.mkdir()
                ctx.pulse()
                self.fail("The review went on")
            if not rc and work.name == "scripted" and len(made) == 1:
                folder.mkdir()
                ctx.pulse()
                self.fail("The checks of the older version went on")
            self.world(ctx, work)
        with patch("build.adopt", adopt):
            self.assertEqual(self.persist(perform)[0]["outcome"], "AWAITING_APPROVAL")
        steps = [x for x in seen if x.split()[1] in ("build", "verify", "scripted", "clean")]
        part = ["part build", "part verify", "part scripted"]
        self.assertEqual(steps[:4], [*part, "part clean"])
        rest = steps[next(i for i in range(4, len(steps)) if steps[i] == "part build"):]
        self.assertEqual(rest[:7], [*part, *part, "part clean"])
        self.assertLess(rest.index("rc scripted"), rest.index("rc verify"))
        hist = self.log._history
        v = machine._View(hist.state, hist.events, hist)
        self.assertEqual((len(made), len(list(v.rows("Closed")))), (2, 2))
        self.assertEqual(self.log.replay(), hist.state)

    def two_parts(self, more=None):
        """A game of two parts. Returns every job it made, with what the job was told."""
        real, jobs = self.world._model, []
        def model(ctx, job):
            data, goal = real(ctx, job), job["task"]["objective"]
            packet = {f["path"]: f["sha"] for f in ctx.read("Manifest", job["packet"])["files"]}
            told = "\n".join([job["task"]["instructions"], *(ctx.raw(h).decode("utf8", "replace") for h in packet.values())])
            jobs.append(SimpleNamespace(role=job["task"]["role"], goal=goal, at=dict(job["cursor"]), told=told,
                                        task=job["task"], output=job["output"]))
            if job["output"] == "Plan" and job["cursor"]["phase"] == "CONCEPT":
                data["segments"].append(dict(data["segments"][0], id="second", depends=[data["segments"][0]["id"]]))
            if goal == "select":
                closed = [p["status"] for p in ctx.read.state["segments"]].count("closed")
                data["subject"] = ctx.put("Segment", self.world.plan["segments"][closed])
            return (more or (lambda ctx, job, data: data))(ctx, job, data)
        with patch.object(self.world, "_model", model):
            self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")
        hist = self.log._history
        self.assertEqual(self.log.replay(), hist.state)
        return jobs, machine._View(hist.state, hist.events, hist)

    def test_the_design_is_looked_at_again_after_each_part(self):
        """What the tester says reaches the designer, who may add a part. Finished parts and the listing stay."""
        def more(ctx, job, data):
            if job["output"] == "Play" and job["cursor"]["step"] == "PRIVATE":
                data.update(verdict="fail", motive="Nothing drew me on", engaging=1)
            if job["output"] == "Plan" and job["cursor"]["phase"] == "SELECT":
                first, *rest = data["segments"]
                admit = lambda d: machine.admissible(ctx.read, job, d)
                marked = dict(data, assumptions=["GUESS the fly gives gold"])
                admit(marked)
                for bad, code in ((dict(marked, assumptions=["the fly gives gold"]), "who_decided"),
                                  (dict(marked, previous=None), "plan_revision"),
                                  (dict(marked, listing=dict(data["listing"], title="Other")), "plan_listing"),
                                  (dict(marked, segments=[dict(first, outcome="other"), *rest]), "plan_closed"),
                                  (dict(marked, segments=[*data["segments"], *(dict(first, id=f"n{i}") for i in range(9))]), "plan_parts")):
                    with self.assertRaisesRegex(Fault, code):
                        admit(bad)
                if len(rest) == 1:
                    data["segments"] = [first, dict(first, id="simpler", depends=[first["id"]]), *rest]
            return data
        jobs, v = self.two_parts(more)
        turns = [j for j in jobs if j.output == "Plan" and j.at["phase"] == "SELECT"]
        self.assertEqual(len(turns), 2)  # After the first part and the second. The owner asked for the review after the last
        self.assertIn("Nothing drew me on", turns[0].told)
        self.assertEqual([p["segment"] for p in v.s["segments"]], ["fake", "simpler", "second"])
        self.assertEqual([p["status"] for p in v.s["segments"]], ["closed"]*3)
        self.assertEqual(v.r("Plan", v.s["plan"])["revision"], 3)
        picks = [j for j in jobs if j.goal == "select" and j.at["phase"] == "SELECT"]
        self.assertTrue(all("Nothing drew me on" in j.told for j in picks[1:]))

    def test_a_design_turn_that_does_not_work_is_left_out(self):
        def more(ctx, job, data):
            return dict(data, previous=None) if job["output"] == "Plan" and job["cursor"]["phase"] == "SELECT" else data
        jobs, v = self.two_parts(more)
        self.assertEqual(sum(j.output == "Plan" and j.at["phase"] == "SELECT" for j in jobs), 3)
        self.assertEqual(v.r("Plan", v.s["plan"])["revision"], 1)

    def test_one_tester_and_the_judge_look_at_each_new_version(self):
        """They never hold it. The owner's words are compared once, and rulings reach every reviewer and no player."""
        (self.game/"owner-asks.md").write_text("Walls need a health bar", encoding="utf8")
        (self.game/"owner-notes.md").write_text("There is no ram button", encoding="utf8")
        (self.game/"reference.md").write_text("Mog Battle has ten treadmills", encoding="utf8")
        jobs, v = self.two_parts()
        parts = [j for j in jobs if j.at["milestone"] == "segment" and j.at["step"] == "PRIVATE"]
        self.assertEqual([(j.at["segment"], j.role, j.goal) for j in parts], [
            ("fake", "play", "specialist"), ("fake", "judge", "assessment"),
            ("second", "play", "specialist"), ("second", "judge", "assessment")][:len(parts)])
        judged = [j for j in parts if j.role == "judge"]
        self.assertEqual([("Walls need a health bar" in j.told) for j in judged], [True] + [False]*(len(judged)-1))
        for j in jobs:
            blind = j.role in ("play", "probe")
            self.assertEqual("There is no ram button" in j.told, not blind, (j.role, j.goal))
            self.assertEqual("ten treadmills" in j.told, j.role not in ("play", "probe", "listen", "sound"), (j.role, j.goal))
        self.assertEqual(sum(j.role == "art" for j in jobs), 2)  # The rulings in a task do not make its art new

    def test_a_tester_who_fails_holds_nothing(self):
        self.world.refused = 0
        def perform(ctx, work):
            if work.name == "play" and ctx.read.state["cursor"]["milestone"] == "segment":
                self.world.refused += 1
                raise Fault("studio_launch", "no window")
            self.world(ctx, work)
        self.assertEqual(self.persist(perform)[0]["outcome"], "AWAITING_APPROVAL")
        self.assertLessEqual(self.world.refused, 6)

    def test_a_first_plan_starts_with_the_main_loop(self):
        def model(ctx, job):
            data = real(ctx, job)
            if job["output"] == "Plan" and job["cursor"]["phase"] == "CONCEPT":
                part = data["segments"][0]
                machine.admissible(ctx.read, job, dict(data, assumptions=["OWNER a number falls by itself"]))
                for parts in ([part, dict(part, id="b")], [dict(part, required=False), dict(part, id="b", depends=[part["id"]])]):
                    with self.assertRaisesRegex(Fault, "core_first"):
                        machine.admissible(ctx.read, job, dict(data, segments=parts))
            return data
        real = self.world._model
        with patch.object(self.world, "_model", model):
            self.persist()

    def test_each_version_of_the_main_loop_is_played(self):
        one = lambda name, seeds, device: dict(id=name, clients=1, seeds=seeds, repetitions=1, input=device)
        spec = dict(profiles=[one("desktop", [1], "keys"), one("mobile", [1], "touch")])
        self.assertEqual(machine._tried_by(spec)["id"], "mobile")
        spec["profiles"].append(one("variants", [1, 2, 3], "touch"))
        self.assertEqual(machine._tried_by(spec)["id"], "variants")
        v = SimpleNamespace(rc=False, source=lambda: "new", last=lambda kind: (None, None))
        self.assertEqual([p["id"] for p, *_ in machine.due(v, spec)], ["mobile"])

    def test_a_failed_check_after_the_publish_is_repaired(self):
        """The version stays with the owner, and the repair goes out as the next one."""
        failed = []
        def perform(ctx, work):
            if work.name == "scripted" and not failed:
                failed.append(self.world.calls["send.publish"])
                t = ctx.read("Trial", dict(work.refs)["trial"])
                ctx.emit("Measured", dict(self.world.check(t["build"], t["id"], t["profile"], names=t["expected"]),
                                          result="fail", observed=[], reason="broken"))
                return
            self.world(ctx, work)
        self.assertEqual(self.persist(perform)[0]["outcome"], "AWAITING_APPROVAL")
        self.assertEqual((failed, self.world.calls["send.publish"]), ([1], 2))  # The whole game is the repaired build, so it is not sent again

    def test_a_small_change_opens_studio_only_where_it_could_break(self):
        one = lambda name, clients=1: dict(id=name, clients=clients, seeds=[7], repetitions=1, input=name)
        spec = dict(profiles=[one("keyboard"), one("touch"), one("pair", 2), one("perf")],
                    criteria=[dict(gate="perf", required=True, profiles=["perf"])])
        def runs(files, rc=False, first=False):
            old = dict(files={"src/shared/Growth.luau": "a", "src/server/Save.luau": "a", "art/duck.glb": "a"})
            docs = dict(old=[dict(path=p, sha=h) for p, h in old["files"].items()],
                        new=[dict(path=p, sha="b" if p in files else h) for p, h in old["files"].items()])
            v = SimpleNamespace(rc=rc, source=lambda: "new", r=lambda kind, h: dict(files=docs[h]),
                                last=lambda kind: (None, None) if first else ("c", dict(snapshot="old")))
            return [(p["id"], mode, n) for p, _, mode, n in machine.due(v, spec)]
        phone, pair = ("touch", "scripted", 1), ("pair", "scripted", 1)
        self.assertEqual(runs(["src/shared/Growth.luau"]), [phone])
        self.assertEqual(runs(["src/server/Save.luau"]), [phone, pair])
        self.assertEqual(runs(["art/duck.glb"]), [phone])
        self.assertEqual(runs([], first=True), [phone, pair])
        self.assertEqual(len(runs([], rc=True)), 8)

    def test_a_version_made_by_hand_answers_a_repair_of_the_open_part(self):
        """The builder's work is already in the source, so the part goes on from its build and nobody builds it again."""
        real, made, folder, failed = self.world._model, [], self.game/"loop/adopt", []
        def model(ctx, job):
            data, goal, at = real(ctx, job), job["task"]["objective"], job["cursor"]
            made.append((at["segment"], job["task"]["role"]))
            if job["output"] == "Plan":
                data["segments"].append(dict(data["segments"][0], id="second", depends=[data["segments"][0]["id"]]))
            if goal == "select":
                closed = [p["status"] for p in ctx.read.state["segments"]].count("closed")
                data["subject"] = ctx.put("Segment", self.world.plan["segments"][closed])
            if goal == "repair":
                folder.mkdir()
                data.update(action="repair", recheck=["boot"], counterevidence=data["evidence"], tasks=[])
            return data
        def adopt(ctx, base, where):
            old = [f for f in ctx.read("Manifest", base)["files"] if f["path"] != "src/hand.luau"]
            text = self.log.blob(b"by hand")
            (self.game/"work/Game/src/hand.luau").write_bytes(self.log.raw(text))
            return dict(kind="source", files=[*old, self.world.file("src/hand.luau", text)])
        def perform(ctx, work):
            if work.name == "build" and ctx.read.state["cursor"]["segment"] == "second" and not failed:
                failed.append(1)
                ctx.emit("Measured", dict(self.world.check(None, "build"), result="fail", observed=[], reason="a tap falls through"))
                return
            self.world(ctx, work)
        with patch.object(self.world, "_model", model), patch("build.adopt", adopt):
            self.assertEqual(self.persist(perform)[0]["outcome"], "AWAITING_APPROVAL")
        self.assertEqual((failed, made.count(("second", "builder"))), ([1], 1), made)
        hist = self.log._history
        v = machine._View(hist.state, hist.events, hist)
        self.assertEqual([c["segment"] for _, c in v.rows("Closed")], ["second", self.world.plan["segments"][0]["id"]])
        self.assertEqual(self.log.replay(), hist.state)

    def test_a_version_made_by_hand_replaces_one_whose_upload_is_refused(self):
        """The builder's work is merged and only an upload holds it up, so the version by hand goes on from there."""
        real, made, folder, taken = self.world._model, [], self.game/"loop/adopt", []
        def model(ctx, job):
            data, goal, at = real(ctx, job), job["task"]["objective"], job["cursor"]
            made.append((at["segment"], job["task"]["role"]))
            if job["output"] == "Plan":
                data["segments"].append(dict(data["segments"][0], id="second", depends=[data["segments"][0]["id"]]))
            if goal == "select":
                closed = [p["status"] for p in ctx.read.state["segments"]].count("closed")
                data["subject"] = ctx.put("Segment", self.world.plan["segments"][closed])
            return data
        def adopt(ctx, base, where):
            taken.append(ctx.read.state["cursor"])
            old = [f for f in ctx.read("Manifest", base)["files"] if f["path"] != "src/hand.luau"]
            text = self.log.blob(b"by hand")
            (self.game/"work/Game/src/hand.luau").write_bytes(self.log.raw(text))
            return dict(kind="source", files=[*old, self.world.file("src/hand.luau", text)])
        def perform(ctx, work):
            self.world(ctx, work)
            if work.name == "merge" and ctx.read.state["cursor"]["segment"] == "second" and not taken:
                pending.append(1)
        real_next, pending = machine.next_work, []
        def next_work(ctx, state, events):
            if pending and state["cursor"]["step"] == "STAGE" and not folder.exists() and not taken:
                folder.mkdir()  # Put there while the part waits at STAGE
                return real_next(ctx, state, events)
            return real_next(ctx, state, events)
        with patch.object(self.world, "_model", model), patch("build.adopt", adopt), patch("loop.next_work", next_work):
            self.assertEqual(self.persist(perform)[0]["outcome"], "AWAITING_APPROVAL")
        self.assertEqual([(c["segment"], c["step"]) for c in taken], [("second", "STAGE")])
        self.assertEqual(made.count(("second", "builder")), 1, made)
        hist = self.log._history
        v = machine._View(hist.state, hist.events, hist)
        self.assertEqual([c["segment"] for _, c in v.rows("Closed")], ["second", self.world.plan["segments"][0]["id"]])
        self.assertEqual(self.log.replay(), hist.state)

    def test_a_repair_says_what_failed_and_keeps_good_art(self):
        real, briefs, made, failed = self.world._model, [], [], []
        def model(ctx, job):
            data = real(ctx, job)
            if job["output"] in ("Art", "Sound", "Patch"):
                made.append((job["cursor"]["segment"], job["task"]["role"]))
            if job["output"] == "Patch" and not failed:
                data["unresolved"] = ["core.trip expects 4 but the Spec says 5"]
            if job["output"] == "Review" and data["kind"] == "qa" and job["cursor"]["step"] == "JUDGE" and not failed:
                failed.append(1)
                data.update(verdict="fail", issues=[dict(id="x1", criterion="boot", severity="critical",
                            expected="the wall breaks", actual="the wall stays", repro=["hit"],
                            evidence=[self.world.anchor], owner="qa", status="open")])
            if job["output"] == "Decision" and job["task"]["objective"] == "repair":
                briefs.append(job["task"]["instructions"])
                data.update(action="repair", recheck=["boot"], tasks=[], counterevidence=data["evidence"])
            return data
        with patch.object(self.world, "_model", model):
            self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")
        self.assertEqual(len(briefs), 1, briefs)
        self.assertIn("the wall stays", briefs[0])
        self.assertIn("core.trip expects 4", briefs[0])
        self.assertEqual((made.count(("fake", "builder")), made.count(("fake", "art"))), (2, 1), made)

    def test_an_art_repair_keeps_the_finished_code_and_sound(self):
        real, made, briefs = self.world._model, [], []
        def model(ctx, job):
            data, task = real(ctx, job), job["task"]
            if job["output"] in ("Art", "Sound", "Patch"):
                made.append(task["role"])
            if job["output"] == "Decision" and task["objective"] == "approve_art":
                briefs.append(task["instructions"])
                again = lambda role: _doc("Task", self.world.sample, id=role+"-again", role=role, objective=role)
                bad = dict(data, action="repair", recheck=["boot"], counterevidence=data["evidence"], tasks=[again("judge")])
                with self.assertRaisesRegex(Fault, "settled" if len(briefs) > 2 else "repair_role"):
                    machine.admissible(ctx.read, job, bad)
                good = dict(bad, tasks=[again("art")])
                if len(briefs) < 3:
                    machine.admissible(ctx.read, job, good)
                    return good
                with self.assertRaisesRegex(Fault, "settled"):
                    machine.admissible(ctx.read, job, good)
            return data
        with patch.object(self.world, "_model", model):
            self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")
        self.assertEqual((made.count("builder"), made.count("sound"), made.count("art")), (1, 1, 3), made)
        self.assertEqual(len(briefs), 3)
        self.assertIn("Finished files", briefs[0])

    def test_a_game_nobody_can_hear_is_named_in_the_repair(self):
        def view(lufs, verdict="pass"):
            issue = dict(severity="critical", criterion="save", expected="kept", actual="lost", status="open")
            check = dict(build="b", profile="keyboard", seed=7, runId="r", anchors=[dict(file="a"*64, atMs=None, locator="x")])
            slow = dict(name="frame.p95", value=35.4, unit="ms", phase="join", n=56)
            rows = dict(Measured=[
                ("m", dict(check, id="audio.pcm", result="pass", reason="measured", expected=["audio.pcm"],
                           observed=["audio.pcm"], metrics=[dict(slow, name="integrated", value=lufs)])),
                ("p", dict(check, id="studio.perf", result="fail", reason="frame.p95", expected=["perf"], observed=[],
                           metrics=[slow, dict(slow, phase="active", value=17.5)]))])
            review = dict(subject="src", verdict=verdict, findings=[], gaps=[], issues=[issue] if verdict == "fail" else [])
            return Mock(epoch=0, start=0, build="b", source=lambda: "src", rows=lambda kind, since=0: rows.get(kind, []),
                        result=lambda kind, since=0: iter([("r", review)] if kind == "Review" and not since else []))
        self.assertIsNone(machine._quiet(view(-20)))
        self.assertIsNone(machine._quiet(view(-34)))
        self.assertIn("-50 LUFS", machine._quiet(view(-50)))
        self.assertIn("-37.5 to -29.5 LUFS as recorded", machine._quiet(view(-50)))
        with patch.object(machine, "_stuck", return_value=None):
            text = machine._fix(view(-50, "fail"), "reviews")["instructions"]
            self.assertIn("-50 LUFS", text)
            self.assertIn("frame.p95 was 35.4 ms over 56 frames in the join phase, where 33.3 is allowed", text)
            self.assertIn("Return retest, with no tasks", text)
            self.assertNotIn("active phase", text)
            self.assertIn("critical · save · Expected kept Actual lost", text)
            self.assertNotIn("LUFS", machine._fix(view(-20), "reviews")["instructions"])

    def test_store_text_and_server_size_follow_the_game(self):
        planned = dict(title="Ferry", description="Old", alt=["A"], icon=None, thumbnails=[], promise="p")
        raw = {"s": b'{"description": "New", "alt": ["B", "C"], "title": ""}', "bad": b"{"}.get
        files = {"listing/icon.png": "i", "listing/thumb-1.png": "t", "listing/store.json": "s"}
        self.assertEqual(provision.words(planned, files, raw),
                         dict(planned, description="New", icon="i", thumbnails=["t"]))
        files["listing/store.json"] = "bad"
        self.assertEqual(provision.words(planned, files, raw)["description"], "Old")
        self.assertEqual(provision.seats("Two players meet.", "Servers hold 12 players."), 12)
        self.assertEqual(provision.seats("Needs 2 players", ""), 8)

    def test_a_large_edit_does_not_close_the_tool(self):
        import bridge
        from multiprocessing.connection import Client
        seen = []
        def tool(name, args):
            seen.append(len(args["content"]))
            return launcher._block("ok")
        tool.names = ("text.edit",)
        with bridge.Bridge(tool, Path(self.log.game)) as pipe, Client(pipe.listeners[0].address, family="AF_PIPE") as conn:
            conn.recv_bytes()
            for size in (400000, 10):
                conn.send_bytes(canonical(dict(name="text.edit" if "text.edit" in pipe.servers else "edit",
                                               arguments=dict(content="x"*size))))
                while not conn.poll(0):
                    pipe.pump()
                self.assertIn("ok", conn.recv_bytes().decode())
            conn.send_bytes(b'{"name":"nothing"}')
            self.assertIn("tool_args", conn.recv_bytes().decode())
        self.assertEqual(seen, [400000, 10])

    def test_large_records_are_shortened_and_not_refused(self):
        doc = dict(edits=[dict(path="src/a.luau", content="x"*90000), dict(path="src/b.luau", content="y"*90000)])
        short = launcher._brief_doc(doc)
        self.assertLessEqual(len(launcher._block(short)[0]["text"]), 120000)
        self.assertIn("90000 characters in all", short["edits"][1]["content"])
        self.assertEqual(launcher._brief_doc(dict(a="x")), dict(a="x"))

    def test_the_whole_game_is_reviewed_when_later_specs_reword_earlier_ones(self):
        """The tests of every earlier part must still be there. The words around them may differ."""
        spec = lambda word: dict(profiles=[dict(id="touch", route=word)], suites=[], base="s1", criteria=[word], invariants=[word])
        closures = [("c2", dict(spec="b", build="b2", snapshot="s2")), ("c1", dict(spec="a", build="b1", snapshot="s1"))]
        docs = dict(a=spec("sit on the stool"), b=spec("stand in the area"))
        v = SimpleNamespace(rows=lambda kind: closures, r=lambda kind, h: docs[h], build="b2", source=lambda: "s2",
                            s=dict(lastGood="s2"))
        self.assertTrue(machine._assembly(None, v))
        docs["b"]["profiles"] = []
        with self.assertRaises(Fault):
            machine._assembly(None, v)

    def test_frame_times_are_measured_once_and_soaked_at_the_end(self):
        row = lambda gate, *profiles: dict(gate=gate, required=True, profiles=list(profiles))
        one = lambda name: dict(id=name, clients=1)
        spec = dict(profiles=[one("keyboard"), one("touch"), one("perf"), dict(id="pair", clients=2)],
                    criteria=[row("scripted", "keyboard", "touch", "pair"), row("perf", "perf")])
        self.assertEqual([machine.modes(spec, p) for p in spec["profiles"]],
                         [("scripted", "clean")] * 2 + [("perf",), ("scripted",)])
        spec["criteria"].pop()
        self.assertEqual(["perf" in machine.modes(spec, p) for p in spec["profiles"]], [True, False, False, False])

    def test_a_step_that_cannot_work_goes_to_the_director(self):
        job = dict(id="j", task=dict(objective="merge"))
        def view(*notes, verified=False, repaired=0):
            rows = dict(Dispatched=[("h", job)], Exited=[("h", dict(job="j", verified=verified, note=n)) for n in notes])
            return SimpleNamespace(start=0, rows=lambda name, since=0: rows[name] if since < 9 else [],
                                   last_seq=lambda name: repaired)
        self.assertEqual(machine._stuck(view("patch", "patch"), "merge"), "patch")
        for v in (view("patch"), view("patch", "drift"), view("interrupted", "interrupted"),
                  view("patch", "patch", verified=True), view("patch", "patch", repaired=9)):
            self.assertIsNone(machine._stuck(v, "merge"))

    def test_the_builder_can_read_what_art_and_sound_made(self):
        real, seen = self.world._model, []
        def model(ctx, job):
            if job["task"]["role"] == "builder":
                parts = ctx.blob(b'{"head":1}')
                made = ctx.put("Manifest", dict(kind="change", files=[self.world.file("art/core/parts.json", parts)]))
                read = lambda kind, h: dict(ctx.read(kind, h), files=made) if kind == "Result" else ctx.read(kind, h)
                read.events = ctx.read.events
                files = machine.readable(read, tuple(read.events), job["base"], job["spec"])
                text = lambda path: launcher._text(SimpleNamespace(read=read, raw=ctx.raw), job, "text.read", dict(path=path))
                seen.append((files.get("art/core/parts.json") == parts, "src/main.luau" in job["task"]["instructions"],
                             "head" in text("art/core/parts.json")[0]["text"]))
                with self.assertRaisesRegex(Fault, "text_scope"):
                    text("loop/events.jsonl")
            data = real(ctx, job)
            if job["output"] == "Spec":
                others = [x["id"] for x in data["tasks"] if x["role"] != "builder"]
                for x in data["tasks"]:
                    x["depends"] = others if x["role"] == "builder" else []
            return data
        with patch.object(self.world, "_model", model):
            self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")
        self.assertTrue(seen and all(all(x) for x in seen), seen)

    def test_a_cancelled_build_stays_cancelled(self):
        def perform(ctx, work):
            loop._signal(self.game, self.log.run).touch()
            raise Fault("frame_drop", "simulated")
        self.assertEqual(self.persist(perform)[0]["outcome"], "CANCELLED")
        self.assertEqual(self.persist()[0]["outcome"], "AWAITING_APPROVAL")  # Until the owner resumes it

    def test_changed_loop_files_restart_the_process(self):
        with patch.object(loop, "_fingerprint", side_effect=[canonical({"a": "b"*64})]*99), \
                self.assertRaisesRegex(Fault, "reload"):
            self.persist()
        self.assertIsNone(self.log._history.state["stop"])
        calls = []
        def child(argv, env):
            calls.append((argv[-2:], env["ROBLOX_LOOP_CHILD"]))
            return [1, 75, 0][len(calls)-1]
        with patch.object(loop, "main", return_value=loop._AGAIN), patch("time.sleep"), \
                patch("subprocess.call", child):
            self.assertEqual(loop.supervise(["resume", "ferry"]), 0)
        self.assertEqual(calls, [(["resume", "ferry"], "1")]*3)

    def test_an_interrupted_builder_is_replaced(self):
        class Died(BaseException):
            pass
        def perform(ctx, work):
            if work.name == "builder":
                raise Died
            self.world(ctx, work)
        real = loop._dispatch
        def dispatch(ctx, log, v, work, perform):
            if work.name != "builder":
                return real(ctx, log, v, work, perform)
            with patch.object(log, "append", side_effect=lambda typ, *a, **k: (_ for _ in ()).throw(Died())
                              if typ == "Exited" else journal.Journal.append(log, typ, *a, **k)):
                return real(ctx, log, v, work, perform)
        with self.assertRaises(Died), patch.object(loop, "_dispatch", dispatch), \
                contextlib.redirect_stdout(io.StringIO()):
            loop.run(self.game, self.log, self.clock, perform)
        self.assertTrue(self.log.replay()["jobs"])
        self.assertEqual(self.pump()["outcome"], "AWAITING_APPROVAL")

    def test_the_desktop_switch_is_waited_for(self):
        from studio import guard
        answers = [Fault("desktop_off", "off"), Fault("desktop_locked", "locked"), None]
        def switch():
            if answers and (fault := answers.pop(0)):
                raise fault
        with patch.object(guard, "require_on", switch), patch.object(guard, "_session"):
            stop, waits = self.flaky("desktop_off", 1)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertEqual(waits, [2, 2])

    def flaky(self, code, times, name="research"):
        """Fail the first model jobs of one role, then behave."""
        left = [times]
        def perform(ctx, work):
            if work.kind == "model" and work.name == name and left[0]:
                left[0] -= 1
                raise Fault(code, "simulated")
            self.world(ctx, work)
        waits = []
        with patch.object(loop, "_pause", lambda seconds, pulse: waits.append(seconds)), \
                contextlib.redirect_stdout(io.StringIO()):
            return loop.run(self.game, self.log, self.clock, perform), waits

    def test_failed_jobs_are_asked_again(self):
        stop, waits = self.flaky("client_exit", 3)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertEqual(waits, [5, 15, 30])
        self.assertEqual(self.log.replay(), self.log._history.state)

    def test_unusable_results_are_asked_again(self):
        stop, waits = self.flaky("schema", 2, "director")
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)
        self.assertEqual(waits, [0, 5])

    def test_retries_are_bounded(self):
        stop, waits = self.flaky("schema", 99)
        self.assertEqual((stop["outcome"], waits), ("BLOCKED", [0, 5, 15, 60]), stop)

    def test_what_is_never_retried(self):
        model, trial = Work("model", "research", ()), Work("model", "play", (("trial", "a"*64),))
        for code in ("secret", "cancel", "revoked", "policy",
                     "installation_drift", "clock_rollback"):
            for work in (model, trial):
                self.assertIsNone(loop._again(work, code, 0), code)
        for code in ("frame_nonce", "missing_chirp", "role_write", "refused.role_write", "KeyError"):
            self.assertEqual(loop._again(trial, code, 1), 5)
        for name in ("send", "reconcile"):  # A write is reconciled, never repeated
            self.assertIsNone(loop._again(Work("remote", name, ()), "client_exit", 0))
        self.assertEqual(loop._again(Work("remote", "catalog", ()), "http", 0), 0)
        stop, waits = self.flaky("secret", 1)
        self.assertEqual((stop["outcome"], waits), ("BLOCKED", []))

    def test_monitors_may_check_a_job_while_it_records(self):
        """A recorder thread pulses all through a trial, including during each journal write."""
        faults, checks = [], [0]
        def perform(ctx, work):
            if work.name != "scripted" or checks[0]:
                return self.world(ctx, work)
            done = threading.Event()
            def monitor():
                while not done.is_set():
                    try:
                        ctx.pulse()
                        checks[0] += 1
                    except BaseException as exc:
                        faults.append(repr(exc))
                        return
            thread = threading.Thread(target=monitor)
            thread.start()
            try:
                for i in range(12):
                    ctx.emit("Metered", dict(job=self.log._history("Job", self.log._history.state["jobs"][0])["id"]))
            except Fault as exc:
                self.assertEqual(exc.code, "quota")  # A trusted job has no tools. Its writes come next.
            try:
                self.world(ctx, work)
            finally:
                done.set()
                thread.join()
        stop = loop.run(self.game, self.log, self.clock, perform)
        self.assertEqual(faults, [])
        self.assertGreater(checks[0], 0)
        self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", stop)

    def test_saves_wait_for_an_open_reader(self):
        import threading
        path = self.root/"STATUS.md"
        path.write_bytes(b"old")
        reader = path.open("rb")
        self.addCleanup(reader.close)
        with patch.object(c.time, "sleep"), self.assertRaises(PermissionError):
            journal._atomic(path, b"new")
        self.assertEqual(path.read_bytes(), b"old")
        timer = threading.Timer(.2, reader.close)
        timer.start()
        self.addCleanup(timer.join)
        journal._atomic(path, b"new")
        self.assertEqual(path.read_bytes(), b"new")
        self.assertFalse(list(self.root.glob("tmp-*")))

    def test_owner_binding_and_remote_drift(self):
        self.world.public = True
        self.assertEqual(self.pump()["outcome"], "AWAITING_APPROVAL")
        log = self.log
        h = log._history.state["draft"]
        frozen = log.read("ReleaseDraft", h)
        owner = draft.approval(frozen, h, machine._OWNER)
        for key in ("run", "digest", "build", "target", "version", "owner", "verification", "dossier"):
            bad = "777" if key in ("version", "owner", "run") else self.world.sample
            with self.subTest(field=key), self.assertRaises(Fault):
                log.append("OwnerApproved", dict(owner, **{key:bad}))
        with self.assertRaisesRegex(Fault, "owner_review_required"):
            log.append("OwnerApproved", owner, actor="director", job="other", fence=2)
        loop._owner(log)
        self.world.bad = "drift"
        self.assertEqual(self.pump()["outcome"], "BLOCKED")
        self.assertEqual(self.world.calls["remote.proposal"], 0)
        self.assertEqual(self.world.calls["send.audience"], 0)
        self.assertIn("Re-review", (log.root/"STATUS.md").read_text(encoding="utf8"))

    def test_event_dispatch_roundtrip(self) -> None:
        c.Draft202012Validator.check_schema(c._BUNDLE)
        self.assertEqual(30, len(journal._BODY))
        for event, kind in journal._BODY.items():
            body = _doc(kind)
            if kind == "Job":
                body.update(effort="xhigh", model=MODEL[body["task"]["role"]])
            if kind == "Intent":
                body.update(target=None, prior=None)
            with self.subTest(event=event):
                sha = self.log.put(kind, body)
                self.assertEqual(body, self.log.read(kind, sha))
                wire = _doc("Event", sha, type=event)
                self.assertEqual(validate("Event", wire), _loads(canonical(wire)))
                self.assertTrue(c.Draft202012Validator(c.projection(kind)).is_valid(body))

    def test_strict(self) -> None:
        self.assertEqual(canonical({"z": [None, True, 1.25], "a": "\u00e9"}),
                         b'{"a":"\xc3\xa9","z":[null,true,1.25]}')
        for bad in (b'{"a":0,"a":1}', b'NaN', b'Infinity', b'1e600', b'"\\ud800"', b'['*65+b'1'+b']'*65):
            with self.assertRaises(Fault):
                _loads(bad)
        for kind, value in (("Time", "2026-02-30T03:00:00Z"), ("Url", "https://bad path"),
                            ("Id", "bad/"), ("Time", "2026-01-01T00:00:00+00:00")):
            with self.assertRaises(Fault):
                validate(kind, value)
        with self.assertRaises(Fault):
            self.log.put("Spend", dict(machine._SPEND, extra=1))

    def test_windows_paths(self) -> None:
        (self.game/"file").write_bytes(b"ok")
        self.assertEqual(safe(self.game, "file").read_bytes(), b"ok")
        for path in ("../file", "D:/foo", "NUL.txt", "aux", "file:", "foo\\file", "foo//x",
                     "file.", "file ", "CON/a", "FILE", "x~1", "/foo"):
            with self.subTest(path=path), self.assertRaises(Fault):
                safe(self.game, path, write=True)
        os.link(self.game/"file", self.game/"alias")
        with self.assertRaisesRegex(Fault, "alias"):
            safe(self.game, "file")

    def test_reader_and_lock(self) -> None:
        with self.assertRaisesRegex(Fault, "locked"):
            Journal(self.game, self.log.run, self.clock)
        with Journal(self.game, self.log.run, self.clock, readonly=True) as reader:
            self.assertEqual(reader.replay(), self.log.replay())
            with self.assertRaisesRegex(Fault, "readonly"):
                reader.blob(b"no")
        with journal._Lock(self.root/"host.lock"):
            with self.assertRaisesRegex(Fault, "locked"):
                journal._Lock(self.root/"host.lock")

    def test_a_checked_history_is_not_checked_again(self) -> None:
        installed, path = self.root/"RobloxGameLoop", self.log.root/"events.jsonl"
        (installed/"venv").mkdir(parents=True)
        folds, real = [], journal._History.fold
        def fold(hist: object, event: Doc) -> Doc:
            folds.append(event["seq"])
            return real(hist, event)
        def replay() -> tuple[Doc, list[int]]:
            folds.clear()
            with Journal(self.game, self.log.run, self.clock, readonly=True) as reader:
                state = reader.replay()
                self.assertEqual(reader._history.events, self.log._history.events)
                self.assertEqual(reader._history.lines, self.log._history.lines)
            return state, folds[:]
        with (patch.object(sys, "prefix", str(installed/"venv")), patch.object(journal._Checked, "LEAST", 1),
              patch.object(journal._History, "fold", fold)):
            for i in range(3):
                self.log.append("Metered", dict(self.log.replay()["used"], storageMiB=i + 1))
            kept, last = installed/"history"/(self.log.run + ".json.gz"), self.log._history.state["sequence"]
            kept.unlink(missing_ok=True)
            self.assertEqual(replay(), (self.log._history.state, list(range(1, last + 1))))
            self.assertEqual(replay(), (self.log._history.state, []))
            self.log.append("Metered", dict(self.log._history.state["used"], storageMiB=9))
            self.assertEqual(replay(), (self.log._history.state, [last + 1]))
            with patch.object(journal, "_code", lambda: "other rules"):
                self.assertEqual(len(replay()[1]), last + 1)
            kept.write_bytes(kept.read_bytes()[:-20])
            self.assertEqual(len(replay()[1]), last + 1)
            data = path.read_bytes()
            path.write_bytes(data.replace(b'"actor":"supervisor"', b'"actor":"supervisoR"', 1))
            with self.assertRaises(Fault):
                replay()
            path.write_bytes(data)

    def test_torn_tail_recovery(self) -> None:
        state = self.log.replay()
        path = self.log.root/"events.jsonl"
        before = path.read_bytes()
        with path.open("ab") as file:
            file.write(b'{"v":1')
        with Journal(self.game, self.log.run, self.clock, readonly=True) as reader:
            self.assertEqual(reader.replay(), state)
            self.assertNotEqual(before, path.read_bytes())
        self.assertEqual(self.log.replay(), state)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(list((self.log.root/"quarantine").iterdir())), 1)

    def test_interrupt_each_flush(self) -> None:
        actual = journal._flush
        for stage in range(1, 4):
            before = self.log.replay()
            calls = 0
            def interrupt(file: object) -> None:
                nonlocal calls
                actual(file)
                calls += 1
                if calls == stage:
                    raise _Crash()
            with patch.object(journal, "_flush", interrupt), self.assertRaises(_Crash):
                self.log.append("Metered", dict(before["used"], storageMiB=stage))
            self.assertEqual(calls, stage)
            after = self.log.replay()
            self.assertEqual(after["sequence"], before["sequence"] + int(stage >= 2))
            self.assertEqual(after, self.log.replay())
            self.assertEqual(_loads((self.log.root/"head.json").read_bytes())["sha"], after["head"])

    def test_reorder_lost_tail(self) -> None:
        self.log.append("Metered", dict(machine._SPEND, storageMiB=1))
        path = self.log.root/"events.jsonl"
        lines = path.read_bytes().splitlines(keepends=True)
        path.write_bytes(lines[1]+lines[0])
        with self.assertRaisesRegex(Fault, "genesis"):
            self.log.replay()
        path.write_bytes(lines[0])
        with self.assertRaisesRegex(Fault, "lost_tail"):
            self.log.replay()

    def test_missing_object(self) -> None:
        h = self.log._history.events[0]["body"]
        target = self.log.root/"objects"/h[:2]/h
        target.write_bytes(b"{}")
        with self.assertRaisesRegex(Fault, "object_hash"):
            self.log.replay()

    def test_corrupt_checkpoint(self) -> None:
        (self.log.root/"head.json").write_bytes(canonical(dict(seq=1, sha=ZERO)))
        with self.assertRaisesRegex(Fault, "checkpoint_hash"):
            self.log.replay()

    def test_stale_job(self) -> None:
        with self.assertRaisesRegex(Fault, "origin"):
            self.log.append("Measured", self.world.check(None, "job"), job="late", actor="runner", fence=2)
        with self.assertRaisesRegex(Fault, "origin"):
            self.log.append("Probed", _doc("Preflight", self.world.sample))
        self.assertEqual(len(self.log._history.events), 1)

    def test_rollback(self) -> None:
        self.clock.time -= timedelta(seconds=1)
        with self.assertRaisesRegex(Fault, "clock_rollback"):
            self.log.append("Metered", machine._SPEND)

    def test_no_run_cap(self) -> None:
        state = deepcopy(self.log._history.state)
        run = self.log._history("Run", self.log._history.events[0]["body"])
        state["used"] = dict(machine._SPEND, astra=9999, opus=9999, storageMiB=10**6)
        machine.reserve(state, run, NOW, machine._LIMITS["jobSec"])
        with self.assertRaisesRegex(Fault, "job_limits"):  # One job still ends
            machine.reserve(state, run, NOW, machine._LIMITS["jobSec"]+1)
        self.clock.time += timedelta(days=30)
        self.assertEqual(self.pump()["outcome"], "AWAITING_APPROVAL")

    def test_cancel_wait(self) -> None:
        self.log.append("Waiting", dict(continuation=self.log._history.state["cursor"], key="read", attempt=1,
                        wake=_time(NOW+timedelta(minutes=1)), deadline=_time(NOW+timedelta(hours=1)), reason="test"))
        loop._signal(self.game, self.log.run).touch()
        self.assertEqual(loop._CODES[self.pump()["outcome"]], 4)
        self.assertFalse(self.world.calls)

    def test_cancel_write(self) -> None:
        self.world.bad = "cancel"
        stop = self.pump()
        self.assertEqual(loop._CODES[stop["outcome"]], 4)
        self.assertEqual(stop["pending"], [])
        self.assertEqual(self.world.calls["send.create"], 1)
        self.assertEqual(self.world.calls["remote.reconcile"], 1)
        self.assertEqual(self.world.calls["send.publish"], 0)

    def test_negative_routes(self) -> None:
        job = _doc("Job", self.world.sample, effort="xhigh", model="gpt-6.3-astra")
        exe, argv, config = ZERO, ["client"], self.world.sample
        expected = dict(provider="openai", model="gpt-6.3-astra", effort="xhigh")
        runtime = dict(job=job["id"], exe=exe, argv=_sha(canonical(argv)), config=config,
                       fallback=False, complete=True, tools=[], isolated=True, calls=[expected])
        self.assertEqual(launcher._proof(job, runtime, exe, argv, config)["calls"], [expected])
        for change in (dict(fallback=True), dict(calls=[]), dict(calls=[dict(expected, effort=None)]),
                       dict(calls=[dict(expected, model="other")]), dict(tools=["shell"]), dict(complete=False)):
            with self.assertRaises(Fault):
                launcher._proof(job, dict(runtime, **change), exe, argv, config)
        job.update(model=OPUS, output="Patch")
        with self.assertRaisesRegex(Fault, "effective_route"):
            launcher._proof(job, runtime, exe, argv, config)
        served = dict(runtime, calls=[dict(provider="anthropic", model=OPUS, effort="xhigh")])
        self.assertTrue(launcher._proof(job, served, exe, argv, config)["calls"])
        good = dict(is_error=False, structured_output=_doc("Patch"))
        self.assertEqual(launcher._parse(job, canonical(good), False), good["structured_output"])
        for data in (dict(is_error=True), {}, dict(good, is_error=0), dict(good, structured_output=None)):
            with self.assertRaisesRegex(Fault, "claude_result"):
                launcher._parse(job, canonical(data), False)
        self.assertFalse(self.world.calls)

    def test_secret(self) -> None:
        marker = "sk-"+"SENTINEL"*4
        for value in (marker, "Authorization: Bearer "+marker, "PT_PAT=synthetic-fixture"):
            with self.assertRaisesRegex(Fault, "secret"):
                self.log.blob(value.encode())
            self.assertNotIn(value, str(Fault("bad", value)))
        self.assertNotIn(marker.encode(), (self.log.root/"events.jsonl").read_bytes())

    def test_secret_values(self) -> None:
        import build
        word = "sec"+"ret"
        kept = ("A "+word+" trip, 1 in 100", "the "+word+" headbutt", word+"\n\nNext PREFLIGHT", "cookie monster",
                '["universe.'+word+':read","universe.'+word+':write","universe:write"]')
        caught = (word+": hunter", word+" = 'abcd'", '"'+word+'":"trip"', "password hunter2", "password=hunter",
                  "cookie "+"a"*16, "Bearer synthetic-canary", "authorization basic", "api_key abc123",
                  word+":read-me", "universe."+word+":readable", "universe."+word+"=read")
        for value in kept:
            with self.subTest(value):
                c._clean(value)
                self.assertEqual(build._text(value.encode()), value)
        for value in caught:
            with self.subTest(value):
                with self.assertRaisesRegex(Fault, "secret"):
                    c._clean(value)
                with self.assertRaisesRegex(Exception, "secret"):
                    build._text(value.encode())

    def test_bad_grant(self) -> None:
        with patch.object(loop, "_pinned", return_value=dict(loop._policy(), validUntil=_time(NOW))), \
                patch.object(loop, "_now", return_value=NOW+timedelta(seconds=1)):
            with self.assertRaisesRegex(Fault, "revoked"):
                loop._policy()
        with patch.object(loop, "_GRANT_PATH", self.root/"not-installed"):
            self.assertEqual(self.pump()["reasons"], ["pin"])
        self.assertFalse(self.world.calls)

    def test_cli(self) -> None:
        local = self.root/"state"
        local.mkdir()
        (self.root/"AGENTS.md").write_text("Test rules")
        with patch.object(loop, "_ROOT", self.root), patch.object(loop, "_LOCAL", local), \
                patch.object(loop, "_now", self.clock), contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(loop.main(["status", "../other"]), 5)
            self.assertEqual(loop.main(["pitch", "   "]), 5)
            self.assertEqual(loop.main(["pitch", "bad\x00pitch"]), 5)
            self.assertEqual(loop.main(["pitch", "PT_PAT=not-real"]), 5)
            with journal._Lock(local/"machine.lock"):
                self.assertEqual(loop.main(["pitch", "abc"]), 2)
            (self.root/"ferry-lost-constellations").mkdir()
            denied = []
            def deny(ctx: Ctx, work: Work) -> None:
                denied.append(work.name)
                if len(denied) % 20 == 0:  # It keeps trying until the owner cancels
                    (local/("cancel-"+ctx.run)).touch()
                raise Fault("preflight_unavailable", "test")
            with patch.object(loop, "perform", deny), patch.object(loop, "_pause"):
                self.assertEqual(loop.main(["pitch", PITCH]), 4)
                self.assertEqual(loop.main(["pitch", PITCH]), 4)
                self.assertEqual(len(denied), 20)
                self.assertEqual(loop.main(["resume", "ferry-lost-constellations-2"]), 4)
                self.assertEqual(len(denied), 40)
            slug = "ferry-lost-constellations-2"
            self.assertEqual(loop.main(["cancel", slug]), 0)
            out.seek(0)
            out.truncate()
            self.assertEqual(loop.main(["status", slug, "--json"]), 0)
            state = validate("State", _loads(out.getvalue().encode()))
            self.assertEqual(state["cursor"]["phase"], "CANCELLED")
            self.assertEqual((self.root/"GAMES.md").read_text().count("]("), 1)
            self.assertEqual(loop._reserve(PITCH+"!")[0]["slug"], "ferry-lost-constellations-3")

    def blocked(self, label: str, reason: str, creates: int, uploads: int) -> None:
        self.world.bad = label
        stop = self.pump()
        self.assertEqual(stop["outcome"], "BLOCKED")
        self.assertEqual(stop["reasons"], [reason])
        self.assertEqual(self.world.calls["send.create"], creates)
        self.assertEqual(self.world.calls["send.publish"], uploads)

    def test_wrong_role(self) -> None:
        self.blocked("role", "route", 0, 0)

    def test_wrong_owner(self) -> None:
        self.blocked("owner", "reconciliation_failed", 1, 0)

    def test_forged_receipt(self) -> None:
        self.blocked("forged", "reconciliation_failed", 1, 0)

    def test_uncertain(self) -> None:
        self.blocked("uncertain", "reconciliation_failed", 1, 0)
        self.assertTrue(self.log.replay()["pending"])

    def test_drift(self) -> None:
        self.blocked("drift", "head_drift", 1, 1)

    def test_bad_panel(self) -> None:
        self.blocked("score", "play_score", 1, 1)  # The first part is already on Roblox by then

    def interruption(self, label: str) -> None:
        self.world.bad = label
        with self.assertRaises(_Crash):
            self.pump()
        interrupted = self.log.replay()
        self.assertTrue(interrupted["pending"])
        self.assertTrue(interrupted["jobs"])
        self.assertEqual(self.world.calls["send.create"], int(label == "after"))
        loop._signal(self.game, self.log.run).touch()
        stop = self.pump()
        self.assertEqual(stop["outcome"], "CANCELLED")
        self.assertEqual(stop["pending"], [])
        self.assertEqual(self.world.calls["remote.reconcile"], 1)
        self.assertEqual(self.pump(), stop)
        self.assertEqual(self.world.calls["send.create"], int(label == "after"))

    def test_before_send(self) -> None:
        self.interruption("before")

    def test_after_send(self) -> None:
        self.interruption("after")



    def test_broker_quota_keys_and_denials(self) -> None:
        task = _doc("Task", role="mechanical", tools=["build"], id="compile")
        packet = self.log.put("Manifest", self.world.manifest("packet", "packet.md"))
        job = _doc("Job", self.world.sample, task=task, model=OPUS, effort="xhigh",
                   sandbox="W", tools=1, output="Patch", packet=packet, deadline=_time(NOW+timedelta(minutes=10)))
        sequence = []
        def meter(name: str, args: Doc) -> str:
            self.assertEqual(name, "Metered")
            sequence.append("debit")
            return ZERO
        def handler(name: str, args: Doc) -> list[Doc]:
            sequence.append(name)
            return [dict(type="text", text='{"exit":0,"diagnostics":[]}')]
        ctx = Ctx(self.game, self.game, self.log.run, self.clock, self.log.read,
                  self.log.raw, self.log.put, self.log.blob, lambda: None, meter)
        policy = Role(OPUS, "xhigh", "W", ("Patch",), ("build",))
        with patch.object(self.world, "profile", return_value=policy):
            tool = launcher.bind(ctx, job, {"build.run": handler, "media.listen": handler})
            for name, args, code in (("media.listen", dict(handle="other"), "tool_denied"),
                                     ("build.run", dict(name="lune", argv="other"), "tool_keys"),
                                     ("build.run", dict(name="lune run x"), "recipe"),
                                     ("build.run", dict(name="Bearer synthetic-canary"), "secret")):
                with self.assertRaisesRegex(Fault, code):
                    tool(name, args)
            self.assertEqual(sequence, [])
            tool("build.run", dict(name="lune"))
            for code in ["tool_budget"]*10+["tool_closed"]:
                with self.assertRaisesRegex(Fault, code):
                    tool("build.run", dict(name="rojo"))
            self.assertEqual(sequence, ["debit", "build.run"])

    def test_coverage_counterexamples(self) -> None:
        x = self.world.sample
        ctx = Ctx(self.game, self.game, self.log.run, self.clock, self.log.read,
                  self.log.raw, self.log.put, self.log.blob, lambda: None, self.log.append)
        criterion = _doc("Criterion", x, id="boot", profiles=["desktop"], owner="runner",
                         rules=[dict(metric="feedbackP95", op="le", value=100, unit="ms", clock="game")])
        spec = ctx.put("Spec", _doc("Spec", x, profiles=[_doc("Profile", x, id="desktop", seeds=[1, 2])],
                                   criteria=[criterion]))
        build = ctx.put("Build", _doc("Build", x, spec=spec, clean=self.world.file("game.rbxl")))
        checks = [self.world.check(build, "check"+str(i), seed=i) for i in (1, 2)]
        hashes = tuple(ctx.put("Check", d) for d in checks)
        self.assertEqual(c.coverage(ctx, spec, build, hashes), ())
        self.assertEqual(c.coverage(ctx, spec, build, hashes[:1]), ("boot",))
        for patch_ in (dict(observed=[]), dict(result="unknown"), dict(anchors=[]), dict(result="fail"),
                       dict(metrics=[dict(checks[0]["metrics"][0], value=101)])):
            h = ctx.put("Check", dict(checks[0], **patch_))
            self.assertEqual(c.coverage(ctx, spec, build, (*hashes, h)), ("boot",))
        issue = ctx.put("Issue", _doc("Issue", x, criterion="boot", status="open"))
        self.assertEqual(c.coverage(ctx, spec, build, (*hashes, issue)), ("boot",))

    def test_head_does_not_advance_on_rejected_meter(self) -> None:
        head = self.log.root/"head.json"
        before = head.read_bytes()
        with self.assertRaisesRegex(Fault, "debit"):
            self.log.append("Metered", dict(machine._SPEND, astra=1))
        self.assertEqual(head.read_bytes(), before)
        self.assertEqual(self.log.replay()["used"]["astra"], 0)

