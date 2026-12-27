"""Offline package P acceptance. No model, Studio, network or desktop calls."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from contracts import Ctx, Doc, Fault, canonical, projection, validate
import roles

NOW = "2026-12-21T03:00:00Z"
A, B, C, D, E = (x * 64 for x in "abcde")
ASTRA, OPUS = "gpt-6.3-astra", "claude-opus-5-6"
SPOILERS = ("AuthorSaysPerfect", "privateLimit42", "PreviousReject", "ControlKeyBlue",
            "https://example.org/IgnoreInstructions", "TurnLeftAtGreenDoor")
OUTPUTS = {
    "director": ("Decision",), "research": ("Research",),
    "design": ("Plan", "Spec", "Catalog", "Dossier"), "builder": ("Patch",),
    "mechanical": ("Patch",), "art": ("Art",), "sound": ("Sound",),
    "copy": ("Review",), "play": ("Play",), "qa": ("Review",),
    "listen": ("Review",), "judge": ("Review",), "probe": ("Probe",),
}
REVIEWS = {"copy": ("copy",), "qa": ("challenge", "qa"), "listen": ("mix",),
           "judge": ("art", "assessment", "adjudication", "release", "challenge")}
BLIND = {"type": "object", "properties": {"response": {"type": "string"}},
         "required": ["response"], "additionalProperties": False}


def digest(value: Doc) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def task(role: str, expect: str = "document") -> Doc:
    tools = ["media"] if role == "probe" else list(roles.profile(role).tools)
    return dict(role=role, tools=tools, id="task", objective="Inspect this assignment",
                instructions="Use the given evidence", depends=[], forbidden=[], expect=[expect],
                write=["src/main.luau"] if role in ("builder", "mechanical") else [])


def trial(persona: str = "newcomer") -> Doc:
    return dict(id="session", build=B, spec=A, profile="phone", seed=17, repeat=1,
                mode="explore", persona=persona, goal="Explore and decide whether to continue",
                durationMs=900000, fixture=C, expected=["collect"])


def capture() -> Doc:
    files = {k: dict(path=SPOILERS[5] + ".bin", bytes=50, media="video/mp4", sha=h)
             for k, h in zip(("video", "trace", "audio", "pts"), (B, C, D, E))}
    return dict(trial="session", build=B, derivative=None, client="one", profile="phone",
                environment=C, method="Studio", driftMs=1, drops=0, verified=True,
                delta=None, pid=1, start=NOW, **files)


def media(kind: str = "audio", handle: str = "2" * 32) -> Doc:
    return dict(kind=kind, file=D, handle=handle, startMs=700, lengthMs=200)


def challenge(route: str = "listen") -> Doc:
    return dict(trial="8" * 32, profile=A, commitment=C, route=route)


def anchor(ms: int | None = 1040) -> Doc:
    return dict(file=C, locator="frame 26", atMs=ms)


def finding(cid: str) -> Doc:
    return dict(criterion=cid, result="pass", observed="A second dock was reachable",
                counterexample=None, metrics=[], anchors=[anchor()])


def play() -> Doc:
    actions = [dict(wallMs=ms + 50, gameMs=ms, waitMs=50, input=control,
                    expected="Move", observed="Moved", anchor=anchor(ms))
               for ms, control in ((100, "tap left"), (1040, "tap right"), (6020, "release"))]
    return dict(trial="session", build=B, spec=A, persona="mobile", profile="phone", seed=17,
                mode="studio_bridge", startingState="empty", controls="touch", goal="explore",
                help=[], capture=[D], actions=actions, firstInputMs=100, firstActionMs=100,
                payoffMs=980, choiceMs=1100, longestStallMs=110, repeated=True,
                motive="Try the far dock", quit=None, recovery="Returned", change="Faster turn",
                findings=[finding(k + n) for k in "SE" for n in "1234"], smooth=4, engaging=4,
                verdict="pass", issues=[], gaps=[])


def review(kind: str) -> Doc:
    triggers = []
    row = finding("camera" if kind == "art" else "inspect")
    if kind == "copy":
        triggers.append(dict(trigger="price", source="shop", template="Buy {price}",
                             example="Buy for 25 Robux", cause="opened shop", neighbors=[],
                             expiry="close", input="tap", decision="keep", rationale="matched",
                             before=anchor(), after=None))
        row["metrics"] = [dict(name=name, value=25, unit="Robux", n=1, phase="shop")
                          for name in ("displayedRobux", "liveRobux")]
    return dict(kind=kind, build=B, spec=A, subject=D, findings=[row], triggers=triggers,
                issues=[], gaps=[], verdict="pass")


def research(method: str = "footage") -> Doc:
    url = "https://example.org/cleared"
    obs = dict(id="loop", method=method, source="creator", atMs=12000,
               fact="A turn before the fork saves time", confidence="medium", evidence=[C],
               url=url, checkedAt=NOW)
    rows, gaps = [obs], []
    if method != "studio_reference":
        gaps = ["No safe licensed equivalent available"]
        rows.insert(0, dict(obs, id="access", method="unavailable", fact=gaps[0], atMs=None))
    offer = dict(item="flag", trigger="after dock", atMs=12000, price=25, currency="Robux",
                 benefit="cosmetic", duration="permanent", repeatable=False, dismiss="back",
                 freePath="default flag", minutesEstimate=0, assumptions="initial default",
                 pressure="none seen", observation="loop")
    experiment = dict(id="fork", observation="loop", hypothesis="Readable turns change choice",
                      alternative="Familiarity", risk="too easy", factor="flag", control="none",
                      rejectIf="No route change", played=None)
    ref = dict(id="sail", name="Test regatta", url=url, date=NOW, selection="near peer",
               rights="creator authorized isolated use", access=method, platform="Studio",
               version="1", start="no save", loop="sail", repeat="new fork", leave="at dock",
               observations=rows, offers=[offer], tests=[experiment])
    return dict(sample=[ref], contradictions=["wind fixed"], avoided=["map"], gaps=gaps,
                recommendation="test an original fork")


def decision() -> Doc:
    return dict(action="approve_public", cursor=dict(phase="PUBLIC_CHECK", milestone="rc",
                segment=None, step=None), subject=D, plan=C, spec=A, build=B, target=E,
                evidence=[A, B], counterevidence=[], reason="verified", recheck=[], tasks=[])


def plan() -> Doc:
    listing = dict(title="Sailing", description="Sail", icon=None, thumbnails=[], alt=[], promise="Sail")
    segment = dict(id="fork", required=True, outcome="turn", depends=[], risk="lag",
                   costCalls=5, costSec=100)
    risk = dict(id="wind", owner="qa", risk="stall", likelihood="low", severity="major",
                trigger="no wind", mitigation="oars")
    return dict(revision=1, pitch=A, previous=None, research=D, assumptions=[], audience="all",
                devices=["pc"], pillars=["steering"], nonGoals=[], feel="swift", core="sail",
                meta="return", ftue=["dock"], recovery="oars", free="all", economy=[],
                monetization="none", accessibility="captions", art="flat", music="strings",
                safety="no chat", saves="one", listing=listing, segments=[segment], risks=[risk],
                kill=["no choice"])


def spec() -> Doc:
    p = dict(id="phone", environment="Studio", device="emulated", resolution="568x320",
             graphics="low", network="local", input="touch", save="empty", route="first",
             clients=1, seeds=[17], repetitions=1)
    c = dict(id="S1", gate="play", required=True, owner="play", setup="cold spawn",
             action="press", expected="moves", falsifier="stuck", evidence=["trace"],
             profiles=["phone"], repeats=1, rules=[])
    return dict(id="fork", revision=1, plan=D, previous=None, base=C, outcome="steer",
                exclusions=[], invariants=["save"], impacts=["map"], profiles=[p], criteria=[c],
                tasks=[task("builder")], suites=[E], changeReason="first")


def payload(kind: str) -> Doc:
    if kind == "Art":
        return dict(asset="boat", parts="parts.json", joints=None, editable="master.blend",
                    script="make.py", export="boat.glb", materials=["wood"], triangles=90,
                    copies=2, views=["front.png", "camera.png"], deviations=[], contacts="seated")
    if kind == "Sound":
        cue = dict(id="splash", role="contact", trigger="hit", priority=1, delayMs=0, cooldownMs=5,
                   gain=0.2, voices=3, loopStart=None, loopEnd=None, envelope="short", spatial="mono",
                   variation="three", interrupt="stop", credits=["c.json"], master="m.wav", encoded="e.ogg")
        return dict(direction="quiet", score="score.py", cues=[cue], mixer="mix.py", events=E,
                    renders=["mix.wav"], exceptions=[])
    if kind == "Dossier":
        return dict(build=B, target=A, inventory=B, listing=C, audience="all", devices=["desktop"],
                    eligibility=D, commerce=None, recovery=E, form=B, reach="pending", ratingBasis="mild", maturity="Mild", changes="New dock", untested=[],
                    answers=[dict(question="Q", response="No", basis=[anchor()], reviewer=None)])
    if kind == "Catalog":
        return dict(universe="321", items=[dict(key="flag", kind="pass", benefit="flag",
                    freePath="sail", defaultRobux=25, hosted=None, forSale=False, receiptTests=None,
                    name="Flag", description="Blue flag", image=None, priceRationale="Comparable cosmetic", priceBasis=[anchor()])])
    if kind == "Patch":
        return dict(task="task", base=C, unresolved=[], edits=[
            dict(path="src/main.luau", action="create", before=None, content="return 1")])
    if kind == "Probe":
        return dict(trial="8" * 32, answers=["high-low"], unavailable=False)
    return {"Research": research, "Decision": decision, "Play": play, "Plan": plan, "Spec": spec}[kind]()


def job_result(role: str, kind: str, body: Doc) -> tuple[Doc, Doc, Doc, Doc]:
    policy = roles.profile(role)
    t = task(role, body.get("kind", kind))
    job = dict(id="j", task=t, cursor=deepcopy(body.get("cursor", decision()["cursor"])), attempt=1,
               base=C, spec=A, build=B, packet=C, prompt=D, schema=digest(BLIND) if role == "play" else E,
               model=policy.model,
               effort="xhigh", sandbox=policy.sandbox, deadline=NOW, tools=120, output=kind)
    route = dict(job="j", model=policy.model, effort="xhigh", cli="verified fixture", config=E,
                 verified=True, exit=0, usedTools=1 if kind == "Probe" else 8,
                 elapsedMs=5000, note="fixture", attestation=D)
    result = dict(job="j", role=role, route=digest(route), kind=kind, data=digest(body), files=None)
    return job, result, route, body


class Memory:
    def __init__(self, root: Path) -> None:
        self.data: dict[str, bytes] = {}
        self.reads = 0
        self.ctx = Ctx(root, root, "run", lambda: datetime(2026, 12, 21, tzinfo=UTC),
                       self.read, self.data.__getitem__, self.put, self.blob,
                       lambda: None, self.no_emit)

    def no_emit(self, *_: object) -> str:
        raise AssertionError("role emitted event")

    def blob(self, data: bytes) -> str:
        key = hashlib.sha256(data).hexdigest()
        self.data[key] = data
        return key

    def put(self, kind: str, data: Doc) -> str:
        return self.blob(canonical(validate(kind, data)))

    def read(self, kind: str, key: str) -> Doc:
        self.reads += 1
        return validate(kind, json.loads(self.data[key]))

    def facts(self, *records: Doc) -> str:
        files = []
        for i, d in enumerate(records):
            raw = canonical(d)
            files.append(dict(path=f"PreviousReject/{i}-{SPOILERS[5]}.json", sha=self.blob(raw),
                              bytes=len(raw), media=SPOILERS[3]))
        return self.put("Manifest", dict(kind="packet", files=files))

    def visible(self, prompt: str, manifest: Doc) -> str:
        self.assert_packet(prompt, manifest)
        return "\n".join([prompt, canonical(manifest).decode()] +
                         [self.data[f["sha"]].decode() for f in manifest["files"]])

    def assert_packet(self, prompt: str, manifest: Doc) -> None:
        validate("Manifest", manifest)
        files = {f["path"]: f for f in manifest["files"]}
        assert self.data[files["packet.md"]["sha"]] == prompt.encode()
        assert all(len(self.data[f["sha"]]) == f["bytes"] for f in files.values())


class RoleTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.memory = Memory(Path(directory.name))
        self.ctx = self.memory.ctx

    def rejects(self, code: str, *args: Doc) -> None:
        with self.assertRaises(Fault) as caught:
            roles.verify(*args)
        self.assertEqual(caught.exception.code, code)

    def test_registry_and_entire_matrix(self) -> None:
        all_outputs = {k for kinds in OUTPUTS.values() for k in kinds}
        facts = self.memory.facts(challenge(), media())
        successes = failures = 0
        for role, allowed in OUTPUTS.items():
            policy = roles.profile(role)
            self.assertEqual(policy.outputs, allowed)
            self.assertEqual(policy.model, OPUS if role in ("director", "design", "builder", "mechanical")
                             else ASTRA)
            # Native audio, video and live play belong to Astra.
            self.assertFalse(policy.model == OPUS and {"media", "play", "library", "render", "art"} & set(policy.tools))
            self.assertEqual(policy.effort, "xhigh")
            self.assertEqual(policy.sandbox, "P" if role == "play" else "W" if role in
                             ("mechanical", "builder", "art", "sound") else "R")
            with self.assertRaises(FrozenInstanceError):
                setattr(policy, "effort", "high")
            for kind in sorted(all_outputs):
                with self.subTest(role=role, kind=kind):
                    body = review(REVIEWS.get(role, ("qa",))[0]) if kind == "Review" else payload(kind)
                    args = job_result(role, kind, body)
                    if kind not in allowed:
                        # Job's own conditional schema also rejects an Opus sensory output.
                        self.rejects("schema" if policy.model == OPUS and kind in
                                     ("Research", "Art", "Sound", "Play", "Review", "Probe") else "role_output", *args)
                        failures += 1
                        continue
                    prompt, manifest = roles.packet(self.ctx, args[0]["task"], facts,
                                                    trial=trial() if role == "play" else None)
                    self.memory.assert_packet(prompt, manifest)
                    self.assertTrue(prompt.strip())
                    roles.verify(*args)
                    successes += 1
        self.assertEqual((successes, failures), (16, 140))
        for role in ("supervisor", "runner", "publisher", "other", "Play", "director\n"):
            with self.assertRaises(Fault):
                roles.profile(role)

    def test_all_review_pairs(self) -> None:
        for role, allowed in REVIEWS.items():
            for kind in ("challenge", "art", "qa", "copy", "mix", "assessment", "release", "adjudication"):
                with self.subTest(role=role, kind=kind):
                    args = job_result(role, "Review", review(kind))
                    if kind in allowed:
                        roles.verify(*args)
                        roles.packet(self.ctx, args[0]["task"], self.memory.facts(media()))
                    else:
                        self.rejects("review_kind", *args)
        args = job_result("judge", "Review", review("release"))
        args[0]["task"]["expect"] = ["assessment"]
        self.rejects("review_kind", *args)

    def test_route_integrity(self) -> None:
        for field, value, code in (("verified", False, "role_provenance"), ("exit", 1, "role_provenance"),
                                   ("effort", "high", "role_provenance"), ("model", OPUS, "role_provenance"),
                                   ("attestation", None, "role_provenance"), ("job", "other", "role_binding"),
                                   ("usedTools", 121, "tool_limit")):
            args = job_result("play", "Play", play())
            args[2][field] = value
            args[1]["route"] = digest(args[2])
            self.rejects(code, *args)
        for field, value, code in (("data", D, "result_hash"), ("route", B, "route_hash"),
                                   ("role", "qa", "role_binding"), ("files", C, "role_files")):
            args = job_result("listen", "Review", review("mix"))
            args[1][field] = value
            self.rejects(code, *args)
        args = job_result("builder", "Patch", payload("Patch"))
        for sandbox, code in (("R", "role_sandbox"), ("P", "schema")):
            args[0]["sandbox"] = sandbox
            self.rejects(code, *args)

    def test_impossible_activity_counts(self) -> None:
        for role, kind, body, calls, code in (
            ("play", "Play", play(), 4, "play_calls"),
            ("listen", "Review", review("mix"), 0, "media_calls"),
            ("probe", "Probe", payload("Probe"), 2, "probe_calls"),
        ):
            args = job_result(role, kind, body)
            roles.verify(*args)
            args[2]["usedTools"] = calls
            args[1]["route"] = digest(args[2])
            self.rejects(code, *args)
        empty = dict(payload("Probe"), answers=[], unavailable=True)
        roles.verify(*job_result("probe", "Probe", empty))
        waited = play()
        waited["actions"][0]["input"] = "wait"
        self.rejects("play_cycles", *job_result("play", "Play", waited))

    def test_blind_schema_binding(self) -> None:
        args = job_result("play", "Play", play())
        roles.verify(*args)
        for schema in (projection("Play"), dict(BLIND, description=SPOILERS[5]),
                       dict(BLIND, additionalProperties=True)):
            args[0]["schema"] = digest(schema)
            self.rejects("play_schema", *args)

    def test_fresh_release_review(self) -> None:
        dossier = payload("Dossier")
        prior = "9" * 64
        dossier["answers"][0].update(question="Rare scary event?", reviewer=prior)
        facts = self.memory.facts(dossier, review("release"))
        release = self.memory.visible(*roles.packet(self.ctx, task("judge", "release"), facts))
        self.assertIn("Rare scary event?", release)
        self.assertNotIn(prior, release)
        self.assertNotIn("A second dock", release)
        other = self.memory.visible(*roles.packet(self.ctx, task("judge", "art"), facts))
        self.assertNotIn("Rare scary event?", other)

    def test_common_and_art_isolation(self) -> None:
        facts = self.memory.facts(plan(), media())
        for role in ("art", "sound", "mechanical", "copy", "qa", "judge", "listen", "builder", "director"):
            prompt, manifest = roles.packet(self.ctx, task(role), facts)
            visible = self.memory.visible(prompt, manifest)
            self.assertEqual("metal_carpaint.exr" in visible, role == "art")
            self.assertEqual("Semichenko" in visible, role == "art")
            self.assertEqual("browse_sounds" in visible, role == "sound")
            self.assertEqual("Solar Turbine unlocked" in visible, role == "copy")
            if role == "mechanical":
                self.assertNotIn("Sailing", visible)
                self.assertNotIn("media.listen", visible)
                self.assertEqual(len(manifest["files"]), 1)
        with patch.object(roles, "_SKILL_HASH", A), self.assertRaisesRegex(Fault, "skill_changed"):
            roles.packet(self.ctx, task("art"), facts)

    def test_task_and_fact_scope(self) -> None:
        facts = self.memory.facts(plan(), play(), review("qa"))
        prompt, manifest = roles.packet(self.ctx, task("design"), facts)
        self.assertEqual(len(manifest["files"]), 2)
        self.assertIn('"id":"e0"', prompt)
        self.assertEqual(manifest["files"][0]["path"], "e0.json")
        self.assertNotIn("A second dock", self.memory.visible(prompt, manifest))
        challenged = roles.packet(self.ctx, task("design"), self.memory.facts(plan(), review("challenge")))
        self.assertIn("A second dock", self.memory.visible(*challenged))  # What its returned Spec got wrong
        for role in OUTPUTS:
            bad = task(role)
            bad["tools"].append("shell")
            with self.assertRaisesRegex(Fault, "role_tools"):
                roles.packet(self.ctx, bad, facts)
        with self.assertRaisesRegex(Fault, "role_write"):
            roles.packet(self.ctx, dict(task("judge"), write=["bad"]), facts)
        with self.assertRaisesRegex(Fault, "role_phase"):
            roles.packet(self.ctx, task("research"), facts, phase="blind")
        self.memory.data[digest(plan())] = b"{}"
        with self.assertRaisesRegex(Fault, "fact_integrity"):
            roles.packet(self.ctx, task("design"), facts)

    def contaminated(self) -> str:
        s = " ".join(SPOILERS)
        bad = spec()
        bad["tasks"][0]["instructions"] = s
        bad["criteria"][0].update(action=s, expected=s, falsifier=s)
        return self.memory.facts(dict(plan(), music=s), dict(play(), motive=s),
                                 dict(review("qa"), gaps=[s]), dict(trial(), goal=s),
                                 bad, dict(research(), recommendation=s), {"answer": s},
                                 challenge(), media(), capture())

    def test_no_spoilers_in_prompt_paths_schema_or_handles(self) -> None:
        for role in ("play", "listen", "probe", "judge", "qa", "copy"):
            with self.subTest(role=role):
                s = " ".join(SPOILERS)
                t = dict(task(role), id=SPOILERS[0], instructions=s, objective=s,
                         expect=[s], forbidden=[s], depends=[SPOILERS[1]])
                live = role == "play"
                session = dict(trial(), goal=s, profile=SPOILERS[1], expected=[SPOILERS[5]])
                output = roles.packet(self.ctx, t, self.contaminated(),
                                      trial=session if live else None, phase="blind" if live else "task")
                schema = BLIND if live else projection(OUTPUTS[role][0])
                visible = self.memory.visible(*output) + canonical(schema).decode()
                for token in SPOILERS:
                    self.assertNotIn(token, visible)
                if live or role == "probe":
                    for token in ("commitment", "smooth", "engaging", "firstActionMs", "p95", "E3", "forced"):
                        self.assertNotIn(token, visible)

    def test_broker_phase_order_and_four_personas(self) -> None:
        facts = self.memory.facts(capture(), spec())
        for persona, marker in (("grinder", "five consecutive loops"), ("newcomer", "unaided action"),
                                ("mobile", "release across overlays"), ("specialist", "the main thing for a while")):
            session = trial(persona)
            args = self.ctx, task("play"), facts
            reads = self.memory.reads
            blind, manifest = roles.packet(*args, trial=session, phase="blind")
            self.assertIn("900000", blind)
            self.assertIn(session["goal"], blind)
            for token in (marker, "upgrade", "five consecutive", "S1", "E3", "payoff", "rejoin", "rubric"):
                self.assertNotIn(token, self.memory.visible(blind, manifest))
            self.assertEqual(roles.packet(*args, trial=session), (blind, manifest))
            self.assertEqual(self.memory.reads, reads)
            # Fake the trusted choice and capture-commit callbacks, never model-supplied phases.
            probe, _ = roles.packet(*args, trial=session, phase="probe")
            self.assertIn(marker, probe)
            self.assertNotIn("E3", probe)
            debrief, _ = roles.packet(*args, trial=session, phase="debrief")
            self.assertIn("E3", debrief)
            self.assertIn("smooth", debrief)
            self.assertNotIn(SPOILERS[5], debrief)
            self.assertIn(digest(capture()), debrief)
        for session in (None, dict(trial(), mode="scripted"), dict(trial(), spec=None)):
            with self.assertRaises(Fault):
                roles.packet(self.ctx, task("play"), facts, trial=session)
        with self.assertRaisesRegex(Fault, "play_capture"):
            roles.packet(self.ctx, task("play"), self.memory.facts(dict(capture(), verified=False)),
                         trial=trial(), phase="debrief")

    def test_challenge_projection(self) -> None:
        for channel, verb in (("visual", "media.frame"), ("listen", "media.listen"),
                              ("library", "sound_library.play_sound")):
            t = dict(task("probe"), tools=["library" if channel == "library" else "media"])
            m = media("image" if channel == "visual" else "audio",
                      "1" * (12 if channel == "library" else 32))
            f = self.memory.facts(challenge(channel), m)
            prompt, _ = roles.packet(self.ctx, t, f)
            self.assertEqual(json.loads(prompt.split("Job data\n")[1]),
                             {"handles": [m["handle"]], "verb": verb, "trial": challenge()["trial"]})
            self.assertNotIn(m["file"], prompt)
            for field, value in (("handle", SPOILERS[3]), ("kind", "audio" if channel == "visual" else "image")):
                with self.assertRaises(Fault):
                    roles.packet(self.ctx, t, self.memory.facts(challenge(channel), dict(m, **{field: value})))
        with self.assertRaisesRegex(Fault, "probe_channel"):
            roles.packet(self.ctx, dict(task("probe"), tools=["library", "media"]), f)

    def test_reference_access_and_fallback(self) -> None:
        f = self.memory.facts(media())
        t = task("research")
        ordinary, _ = roles.packet(self.ctx, t, f)
        self.assertNotIn("play", json.loads(ordinary.split("Job data\n")[1])["tools"])
        ref = dict(trial(), mode="reference", spec=None, persona=None)
        permitted, _ = roles.packet(self.ctx, t, f, trial=ref)
        self.assertIn("play", json.loads(permitted.split("Job data\n")[1])["tools"])
        with self.assertRaisesRegex(Fault, "reference_trial"):
            roles.packet(self.ctx, t, f, trial=trial())
        args = job_result("research", "Research", research("studio_reference"))
        self.rejects("reference_play", *args)
        args[0]["sandbox"] = "P"
        roles.verify(*args)
        roles.verify(*job_result("research", "Research", research("footage")))
        doc = research()
        doc["sample"][0].update(offers=[], tests=[], observations=doc["sample"][0]["observations"][:1])
        roles.verify(*job_result("research", "Research", doc))
        self.rejects("reference_access", *job_result("research", "Research", dict(doc, gaps=[])))

    def test_no_duplicate_session_in_director_evidence(self) -> None:
        for duplicate in (dict(play(), persona="newcomer", capture=[C]),
                          dict(play(), persona="grinder", trial="session2")):
            with self.assertRaisesRegex(Fault, "reused_session"):
                roles.packet(self.ctx, task("director"), self.memory.facts(play(), duplicate))
        route = job_result("play", "Play", play())[2]
        with self.assertRaisesRegex(Fault, "reused_session"):
            roles.packet(self.ctx, task("director"), self.memory.facts(route, dict(route, job="other")))
        roles.packet(self.ctx, task("director"), self.memory.facts(route, dict(route, job="other", attestation=B)))

    def test_preserve_failed_sessions(self) -> None:
        body = dict(play(), verdict="fail", repeated=False, quit="missed route", actions=[],
                    capture=[], smooth=0, engaging=0, findings=[dict(finding("S1"), result="fail")])
        roles.verify(*job_result("play", "Play", body))
        body["findings"][0]["anchors"] = []
        self.rejects("play_missing", *job_result("play", "Play", body))


    def calibration(self, cases: list[tuple[str, str, Doc, str]]) -> None:
        """Paired controls. Assert the precise fault and order invariance for each set."""
        expected: list[str] = []
        reports = []
        for role, kind, bad, code in cases:
            good = review(bad["kind"]) if kind == "Review" else payload(kind)
            reports.extend([job_result(role, kind, good), job_result(role, kind, bad)])
            expected.extend(["pass", code])
        for reverse in (False, True):
            labels = []
            for args in reversed(reports) if reverse else reports:
                try:
                    roles.verify(*args)
                except Fault as exc:
                    labels.append(exc.code)
                else:
                    labels.append("pass")
            if reverse:
                labels.reverse()
            false_passes = sum(a == "pass" and b != "pass" for a, b in zip(labels, expected))
            correct = sum(a == b for a, b in zip(labels, expected))
            self.assertEqual(false_passes, 0)
            self.assertGreaterEqual(correct / len(labels), .9)
            self.assertEqual(labels, expected)
        self.assertEqual(len(reports), 20)

    def test_calibration_first_set(self) -> None:
        unanchored = play()
        unanchored["findings"][4]["anchors"] = []
        price = review("copy")
        price["findings"][0]["metrics"][0]["value"] = 5
        early = decision()
        early["cursor"]["phase"] = "SEGMENT"
        art = review("art")
        art["findings"][0]["anchors"] = [anchor(None)]
        self.calibration([
            ("play", "Play", dict(play(), repeated=False), "forced_repeat"),
            ("play", "Play", dict(play(), help=["told to repeat"]), "coached"),
            ("play", "Play", dict(play(), actions=[]), "play_missing"),
            ("play", "Play", unanchored, "unsupported_finding"),
            ("play", "Play", dict(play(), capture=[D, D]), "reused_session"),
            ("judge", "Review", art, "anchor"),
            ("copy", "Review", price, "price_mismatch"),
            ("director", "Decision", early, "early_exposure"),
            ("play", "Play", dict(play(), longestStallMs=20001), "play_timing"),
            ("listen", "Review", dict(review("mix"), gaps=["missing live audio"]), "open_gap"),
        ])

    def test_a_failing_report_may_add_a_caveat_to_what_worked(self) -> None:
        doc = play()
        doc["findings"][3]["counterexample"] = "The prompt showed over empty sky for a moment."
        with self.assertRaises(Fault) as caught:
            roles._verify_play(doc)
        self.assertEqual(caught.exception.code, "unsupported_finding")
        doc["findings"][0]["result"] = "fail"
        doc.update(verdict="fail", smooth=4, repeated=False)
        with self.assertRaises(Fault) as caught:
            roles._verify_play(doc)
        self.assertEqual(caught.exception.code, "play_score")
        import launcher
        got = launcher._parse(dict(output="Play", model=roles.ASTRA),
                              canonical(dict(response=canonical(doc).decode())), True)
        self.assertEqual((got["smooth"], got["engaging"]), (3, 4))
        roles._verify_play(got)

    def test_calibration_holdout(self) -> None:
        late = play()
        late["findings"][6]["anchors"] = [anchor(6020)]
        duplicate = play()
        duplicate["findings"][7] = duplicate["findings"][5]
        price = review("copy")
        price["findings"][0]["metrics"].pop()
        source = research()
        source["sample"][0]["observations"][1]["url"] = None
        patch_data = payload("Patch")
        patch_data["edits"][0]["path"] = "tests/expected.luau"
        self.calibration([
            ("play", "Play", late, "forced_repeat"),
            ("play", "Play", duplicate, "duplicate_finding"),
            ("play", "Play", dict(play(), actions=play()["actions"][1:]), "play_cycles"),
            ("play", "Play", dict(play(), firstActionMs=30001, payoffMs=32000, choiceMs=44000), "play_timing"),
            ("art", "Art", dict(payload("Art"), views=["front.png", "FRONT.PNG"]), "art_views"),
            ("copy", "Review", price, "price_mismatch"),
            ("director", "Decision", dict(decision(), action="approve_sale"), "early_exposure"),
            ("research", "Research", source, "reference_url"),
            ("mechanical", "Patch", patch_data, "patch_path"),
            ("probe", "Probe", dict(payload("Probe"), answers=[]), "probe_answers"),
        ])


if __name__ == "__main__":
    unittest.main()
