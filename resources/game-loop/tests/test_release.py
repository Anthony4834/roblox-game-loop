"""Offline release acceptance. No remote, browser, vault or installation writes."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from types import SimpleNamespace
from unittest.mock import Mock, patch

from contracts import Ctx, Doc, Fault, canonical, validate
import roles
from release import broker as b, cloud as c, launch as l

U, P = "90012", "90034"
PATH = f"universes/{U}/places/{P}"
NOW = datetime(2026, 12, 21, 5, tzinfo=UTC)
SENTINEL = "SECRET_CANARY_DO_NOT_FORWARD_4147021"
EXPECTED = ["boot", "content", "interaction", "assets", "regression"]
OPS = ("create", "configure", "asset", "grant_use", "listing", "catalog_off", "publish",
       "test", "declaration", "audience", "sale")


class Remote:
    """Real request shapes, state transitions and independent collection/detail reads."""

    def __init__(self) -> None:
        self.user = b._OWNER
        self.scopes = c._REQUIRED | {"asset:write", "asset-permissions:write", "game-pass:write",
                                     "developer-product:write", "game-pass:read", "developer-product:read"}
        self.u = dict(user="users/" + self.user, path="universes/" + U, visibility="PRIVATE", createTime=b._time(NOW),
                      rootPlace=PATH, displayName="Free", description="Original",
                      **{x + "Enabled": x == "desktop" for x in c._DEVICES})
        self.p = dict(path=PATH, root=True, displayName="Free", description="Original", serverSize=8)
        self.art = dict(assetId=P, icon=None, previews=[])
        self.versions = ["1"]
        self.live = b""
        self.grants: set[tuple[str, str]] = set()
        self.assets: dict[str, Doc] = {}
        self.items: dict[str, list[Doc]] = {"product": [], "pass": []}
        self.writes: list[tuple[str, str, Doc]] = []
        self.reads: list[str] = []
        self.crash = ""
        self.denied = False
        self.task = PATH + "/versions/1/luau-execution-sessions/session-1/tasks/1"
        self.result = dict(runId="nonce", observed=list(EXPECTED), success=True)
        self.task_state = "COMPLETE"
        self.log_error = False
        self.visibility = "private"
        self.moderation = "Approved"
        self.platform_permission = True
        self.mediated = True
        self.qual: Doc = {k: True for k in l._BASE + l._KIDS}
        self.screen: Doc = {}
        self.autosave = True
        self.age = "AGE_RATING_ALL"
        self.exposure: Doc = {}
        self.bad_effective = False
        self.op_done = True

    def identity(self) -> Doc:
        scopes = []
        for scope in self.scopes:
            name, op = scope.split(":")
            scopes.append(dict(name=name, operations=[op], universeIds=["*"], userIds=[b._OWNER]))
        return dict(authorizedUserId=self.user, scopes=scopes, enabled=True, expired=False,
                    expirationTimeUtc=None, secret=SENTINEL)

    def request(self, method: str, route: str, **kw: Any) -> Doc:
        if method == "GET":
            self.reads.append(route)
            if self.crash == "postread":
                raise RuntimeError(SENTINEL)
            if self.crash == "429":
                raise Fault("rate_limited", SENTINEL)
            return self.read(route, kw["params"])
        if self.crash == "before":
            raise TimeoutError(SENTINEL)
        self.writes.append((method, route, kw))
        if self.denied:
            raise c._Denied()
        reply = self.write(route, kw)
        if self.crash == "sent":
            raise TimeoutError(SENTINEL)
        return reply

    def read(self, route: str, params: Doc) -> Doc:
        page = params.get("pageToken")
        if route.endswith("/games"):
            return dict(data=[dict(id=555, rootPlace=dict(id=666))], nextPageCursor=None)
        if route == "/cloud/v2/universes/" + U:
            return self.u
        if route == "/cloud/v2/" + PATH:
            return self.p
        if route == f"/legacy-develop/v1/universes/{U}/permissions":
            return dict(canManage=True, canCloudEdit=True)
        if route == f"/assets/v1/assets/{P}/versions":
            assert params["filter"] == "published == true"
            return dict(assetVersions=[dict(path=f"assets/{P}/versions/{v}", published=True)
                       for v in (self.versions[1:] if page else self.versions[:1])],
                        nextPageToken=None if page else "second")
        if route == f"/assets/v1/assets/{P}":
            return self.art
        if route.startswith("/assets/v1/operations/"):
            aid = route.rsplit("/", 1)[-1]
            return dict(path="operations/" + aid, done=self.op_done, response=self.assets.get(aid, self.art))
        if route.startswith("/assets/v1/assets/"):
            return self.assets[route.split("/")[-1]]
        if route == "/cloud/v2/" + self.task:
            return dict(path=self.task, state=self.task_state)
        if route == "/cloud/v2/" + self.task + "/logs":
            assert params["view"] == "STRUCTURED"  # Roblox leaves structuredMessages out without it
            msg = ("LOOP_RESULT " + json.dumps(self.result)) if page else SENTINEL
            return dict(luauExecutionSessionTaskLogs=[dict(structuredMessages=[
                dict(message=msg, messageType="ERROR" if self.log_error and not page else "OUTPUT")])],
                        nextPageToken=None if page else "next")
        for kind, (_, _, name, ident, _) in l._KINDS.items():
            p = l._route(U, kind)
            if route == p + "/creator":
                return {name: self.items[kind] if page else [], "nextPageToken": None if page else "next"}
            if route.startswith(p + "/") and route.endswith("/creator"):
                return next(r for r in self.items[kind] if str(r[ident]) == route.split("/")[-2])
        raise AssertionError("unexpected read")

    def write(self, route: str, kw: Doc) -> Doc:
        if route == "/universes/v1/universes/create":
            assert kw == {"json": {"templatePlaceId": 95206881, "isPublish": False}}
            return dict(universeId=U, rootPlaceId=P)
        if route == "/cloud/v2/" + PATH or route == "/cloud/v2/universes/" + U:
            assert kw["params"]["updateMask"] == ",".join(kw["json"])
            if "/places/" in route:
                self.p.update(kw["json"])
                self.u.update({k: v for k, v in kw["json"].items() if k != "serverSize"})
            else:  # Like Roblox, take the name and description without an error and ignore them
                self.u.update({k: v for k, v in kw["json"].items() if k not in ("displayName", "description")})
            return {}
        if route == "/assets/v1/assets":
            data = json.loads(kw["files"]["request"][1])
            assert data["creationContext"] == dict(creator=dict(userId=b._OWNER), expectedPrice=0,
                assetPrivacy="OpenUse" if data["displayName"].startswith("listing ") else "Restricted")
            aid = str(31 + len(self.assets))
            self.assets[aid] = dict(data, assetId=aid, revisionId="1",
                                     moderationResult=dict(moderationState=self.moderation))
            return dict(path="operations/" + aid)
        if route == "/asset-permissions-api/v1/assets/permissions":
            aids = [r["assetId"] for r in kw["json"]["requests"]]
            assert kw["json"] == dict(subjectType="Universe", subjectId=U, action="Use",
                                      requests=[dict(assetId=aid) for aid in aids])
            self.grants.update((U, str(aid)) for aid in aids)
            return dict(successAssetIds=aids, errors=[])
        if route == "/assets/v1/assets/" + P:
            data = json.loads(kw["files"]["request"][1])
            assert data.pop("assetId") == P and kw["params"]["updateMask"] == ",".join(data)
            shown = [data["icon"]] if "icon" in data else [x["asset"] for x in data["previews"]]
            if any(self.assets[a[7:]]["creationContext"]["assetPrivacy"] != "OpenUse" for a in shown):
                raise c._Refused("http_400 icon must be Open Use")
            self.art.update(data)
            return dict(path="operations/list")
        if route == f"/universes/v1/{U}/places/{P}/versions":
            assert kw["params"] == {"versionType": "Published"} and kw["content"].startswith(b"<roblox!")
            if kw["content"] != self.live:  # The same file again makes no new version
                self.live = kw["content"]
                self.versions.insert(0, str(int(self.versions[0]) + 1))
            return dict(versionNumber=self.versions[0])
        if route.endswith("/luau-execution-session-tasks"):
            assert not route.endswith("/places/" + P + "/luau-execution-session-tasks")
            assert "{{REQUEST_JSON}}" not in kw["json"]["script"]
            self.task = route[10:].rsplit("/", 1)[0] + "/luau-execution-sessions/session-1/tasks/1"
            return dict(path=self.task)
        for kind, (_, _, _, key, _) in l._KINDS.items():
            path = l._route(U, kind)
            if route == path:
                f = {k: v[1] for k, v in kw["files"].items()}
                assert f["isForSale"] == f["isManagedPricingEnabled"] == "false"
                row = {key: 401 if kind == "pass" else 402, "universeId": U, "isForSale": False,
                       "name": f["name"], "description": f["description"], "isManagedPricingEnabled": False,
                       "priceInformation": dict(defaultPriceInRobux=int(f["price"]), enabledFeatures=[])}
                self.items[kind].append(row)
                return row
            if route.startswith(path + "/"):
                assert kw["files"] == {"isForSale": (None, "true")}
                self.items[kind][0]["isForSale"] = True
                return {}
        raise AssertionError("unexpected write")

    def can_use(self, universe: str, aid: str) -> bool:
        return (universe, aid) in self.grants

    def eligibility(self, target: Doc | None) -> Doc:
        return self.qual

    def observe(self, universe: str, step: str) -> Doc:
        if self.crash == "postread":
            raise TimeoutError(SENTINEL)
        return self.screen

    def compare_and_act(self, req: Doc) -> Doc:
        view, action = req["expected"], req["action"]
        assert view == self.screen and req["screen"] == b._hash(canonical(view))
        if self.crash == "before":
            raise TimeoutError(SENTINEL)
        self.writes.append(("HUB", view["step"], req))
        self.screen = dict(view, lastAction=action, saved={"Violence": "None"})
        if self.autosave or action["control"] == "audience":
            self.screen.update(visibility="public", rating=self.age, reach="US", audience="all_ages")
            self.u.update(visibility="PUBLIC", ageRating=self.age)
            self.exposure = dict(public=True, rating=self.age, moderated=True, reach="US", audience="all_ages",
                                 listing=view["listing"], devices=["desktop"], version=view["version"])
        if self.crash == "sent":
            raise TimeoutError(SENTINEL)
        return dict(screen=req["screen"], action=action, proof=b._hash(canonical([view, action])))

    def reach(self, u: str) -> Doc:
        return self.exposure

    def effective(self, u: str, kind: str, hosted: str) -> tuple[int, bool]:
        item = self.items[kind][0]
        return item["priceInformation"]["defaultPriceInRobux"], item["isForSale"] != self.bad_effective


class World:
    def __init__(self, path: Path):
        self.raw: dict[str, bytes] = {}
        self.now = NOW
        self.ctx = Ctx(path, path, "fake-run", lambda: self.now, self.read, self.raw.__getitem__,
                       self.put, self.blob, lambda: None, self.record)
        self.remote = Remote()
        self.s = b._Session((), dict(run=self.ctx.run, candidate=None, target=None, pending=[], catalog=None),
                            api=self.remote, channel=self.remote)
        b._active.set(self.s)
        self.record("Admitted", dict(start=b._time(NOW), deadline=b._time(NOW + timedelta(days=1)), policy=b._PIN))
        self.proof = self.blob(b"approved provenance")
        self.anchor = dict(file=self.proof, atMs=None, locator="evidence")
        self.png = self.blob(b"\x89PNG\r\n\x1a\noriginal")
        self.listing = self.put("Listing", dict(title="New title", description="Free game", promise="Fun",
                                                icon=self.png, thumbnails=[self.png], alt=["Hero"]))
        self.constants = dict(cases=dict(interaction=[[1]], regression=[[1]]), assets=[],
                              instances={"Workspace.Light": "Part"}, fingerprint=self.proof)
        self.build = self.make_build()
        self.final = None
        self.target = None
        self.kind = "pass"
        self.public_proof = None

    def blob(self, data: bytes) -> str:
        h = b._hash(data)
        self.raw[h] = data
        return h

    def put(self, kind: str, value: Doc) -> str:
        if kind != "Admitted":
            validate(kind, value)
        return self.blob(canonical(value))

    def read(self, kind: str, h: str) -> Doc:
        data = json.loads(self.raw[h])
        return data if kind == "Run" else validate(kind, data)

    def record(self, name: str, data: Doc, job: str | None = None) -> str:
        h = self.put(b._TYPES.get(name, dict(Built="Build", IntentSaved="Intent", Decided="Decision",
                                            OwnerApproved="OwnerApproval", Drafted="ReleaseDraft",
                                            Reported="Result", Exited="Route").get(name, name)), data)
        self.s.events += (dict(type=name, body=h, job=job, actor="supervisor" if not job else "director",
                               fence=0, seq=len(self.s.events) + 1),)
        if name == "Inspected":
            self.s.state["target"] = self.target = h
        if name == "Built":
            self.s.state["candidate"] = h
        if name == "CatalogRead":
            self.s.state["catalog"] = h
        if name == "IntentSaved":
            self.s.state["pending"] = [h]
        if name == "Reconciled" and data["status"] in ("applied", "rejected", "absent"):
            self.s.state["pending"] = []
        return h

    def manifest(self, **files: str) -> str:
        return self.put("Manifest", dict(kind="evidence", files=[
            dict(path=k, sha=h, bytes=len(self.raw[h]), media="application/json") for k, h in files.items()]))

    def make_build(self, catalog: str | None = None) -> str:
        self.suite = self.manifest(**{"hosted.json": self.blob(canonical(self.constants))})
        raw = b"<roblox!\x89\xff\r\n\x1a\n" + bytes(64)
        self.clean = self.blob(raw)
        return self.record("Built", dict(suite=self.suite, clean=dict(path="game.rbxl", bytes=len(raw),
                    sha=self.clean, media="application/octet-stream"), spec=self.proof, source=self.proof,
                    archive=self.proof, tools=self.proof, assets=[], catalog=catalog))

    def origin(self, kind: str, data: Doc) -> str:
        role = "judge" if kind == "Review" else "director"
        job = role + str(len(self.s.events))
        h = self.put(kind, data)
        route = self.record("Exited", dict(job=job, model=roles.profile(role).model, effort="xhigh", verified=True,
                exit=0, cli="codex exec", config=self.proof, usedTools=0, elapsedMs=1, note="pass",
                attestation=self.proof), job)
        self.record("Reported", dict(job=job, role=role, route=route, kind=kind, data=h, files=None), job)
        if kind == "Decision":
            self.record("Decided", data, job)
        return h

    def approve(self, e: Doc) -> str:
        op = e["op"]
        action = b._ACTION.get(op, "approve_stage")
        phase = {"approve_stage": "SEGMENT", "approve_private": "PRIVATE_CHECK",
                 "approve_sale": "PUBLIC_WRITE", "approve_public": "PUBLIC_CHECK"}[action]
        cursor = dict(phase=phase, segment=None, milestone="rc", step=None)
        effect = self.put("Effect", e)
        subject = self.build if op in ("publish", "test") else e.get("dossier", effect)
        if op == "sale":
            subject = e["catalog"]
        return self.origin("Decision", dict(action=action, subject=subject, plan=None, spec=None,
                    target=self.target, build=self.build, evidence=[effect, getattr(self, "review", self.proof)],
                    reason="Approved", counterevidence=[], tasks=[], recheck=[], cursor=cursor))

    def arm(self, e: Doc, *, flush: bool = True, logical: str = "") -> str:
        self.s.sent = False
        self.s.api = None if e["op"] in c._BROWSER else self.remote
        self.current = e
        self.decision = self.approve(e)
        i = b.intent(self.ctx, e["op"], logical or e["op"], e, self.decision, self.target, self.build, 1)
        return self.record("IntentSaved", i) if flush else self.put("Intent", i)

    def invoke(self, verb: str, digest: str, *, commit: bool = True) -> Doc:
        results = b._dispatch(self.ctx, verb, {"intent": digest})
        if commit:
            for n, d in results:
                self.record(n, d)
        return results[0][1]

    def apply(self, e: Doc, logical: str = "") -> str:
        h = self.arm(e, logical=logical)
        ack = self.invoke("send", h)
        assert ack["status"] in ("pending", "applied"), (e["op"], ack)
        result = self.invoke("reconcile", h)
        assert result["status"] == "applied", (e["op"], result)
        return self.put("Receipt", result)

    def verification(self, public: bool = False) -> str:
        t = self.read("Target", self.target)
        v = dict(intent=self.proof, receipt=self.proof, target=self.target, build=self.build,
                 version=t["version"], history=self.proof, tests=[self.proof], time=b._time(self.now),
                 result="pass", remote="verified_public" if public else "verified_private",
                 limitations=[], catalog=self.final, publicProof=self.public_proof)
        return self.record("Verified", v)

    def item(self, kind: str) -> Doc:
        return dict(key=kind + "-gift", kind=kind, name=kind + " gift", description="Cosmetic only",
                    priceRationale="Comparable gift", priceBasis=[self.anchor], defaultRobux=12, hosted=None, forSale=False, image=None,
                    benefit="Cosmetic", freePath="All play is free", receiptTests=None)

    def catalog_setup(self, kinds: tuple[str, ...]) -> None:
        self.verification()
        items = []
        for k in kinds:
            item = self.item(k)
            items.append(item)
            self.remote.items[k].append({l._KINDS[k][3]: 401 if k == "pass" else 402, "universeId": U,
                "isForSale": False, "name": item["name"], "description": item["description"],
                "isManagedPricingEnabled": False, "priceInformation": dict(defaultPriceInRobux=12, enabledFeatures=[])})
            item["hosted"] = "401" if k == "pass" else "402"
        ids = self.put("Catalog", dict(universe=U, items=items))
        self.build = self.make_build(ids)
        for item in items:
            checks = [item["key"], *sorted(l._RECEIPTS)]
            check = self.record("Measured", dict(id="receipts", profile="local", build=self.build,
                    seed=0, runId="test", expected=checks, observed=checks, result="pass",
                    metrics=[], anchors=[self.anchor], reason="receipt and entitlement checks"))
            item["receiptTests"] = self.manifest(check=check)
        self.final = self.record("CatalogRead", dict(universe=U, items=items))

    def browser(self, op: str) -> Doc:
        private = self.verification()
        t = self.read("Target", self.target)
        caps = self.record("Probed", dict(host="publisher", environment=self.proof,
                                           capabilities=list(l.eligibility(self.ctx, self.target))))
        answer = dict(question="Violence", response="None", basis=[self.anchor], reviewer=None)
        draft = dict(build=self.build, target=self.target, listing=self.listing, inventory=self.proof,
                     answers=[answer], audience="all_ages", devices=["desktop"], eligibility=caps,
                     commerce=self.final, recovery=self.proof, ratingBasis="No violence", maturity="Minimal", changes="Initial", untested=[], form=self.proof, reach="US")
        finding = dict(criterion="release", result="pass", observed="complete", counterexample=None,
                       metrics=[], anchors=[self.anchor])
        self.review = self.origin("Review", dict(kind="release", subject=self.put("Dossier", draft), spec=None,
                       build=self.build, findings=[finding], triggers=[], issues=[], gaps=[], verdict="pass"))
        answer["reviewer"] = self.review
        self.dossier = self.put("Dossier", draft)
        import draft as proposals
        frozen = dict(run=self.ctx.run, build=self.build, version=t["version"], digest=self.proof,
                      verification=private, target=self.target, dossier=self.dossier, previous=None)
        self.s.state["draft"] = self.record("Drafted", frozen)
        self.s.state["approval"] = self.record("OwnerApproved",
                                  proposals.approval(frozen, self.s.state["draft"], b._OWNER))
        self.record("Probed", dict(host="publisher", environment=self.proof,
                                   capabilities=list(l.eligibility(self.ctx, self.target))))
        self.remote.screen = dict(origin=l._ORIGIN, signedIn=True, owner=b._OWNER, universe=U, root=P,
               version=t["version"], challenge=False, form=self.proof, step="answer1", listing=self.listing,
               devices=["desktop"], settings=t["settings"], permissions=t["permissions"],
               moderated=True, sales=[], visibility="private", saved={} if op == "declaration" else {"Violence": "None"},
               control="answer" if op == "declaration" else "audience", question="Violence")
        return dict(op=op, dossier=self.dossier, screen=self.blob(canonical(self.remote.screen)), step="answer1")

    def expose(self) -> None:
        receipt = self.apply(self.browser("declaration"))
        self.public_proof = self.manifest(**{"dossier.json": self.dossier, "receipt.json": receipt})
        self.now += timedelta(minutes=5)
        self.s.api = self.remote
        self.verification(True)

    def effect(self, op: str) -> Doc:
        if op == "create":
            return dict(op=op, template="95206881", isPublish=False)
        if not self.target:
            self.apply(self.effect("create"))
        if op == "configure":
            return dict(op=op, field="place", listing=self.listing, seats=16, devices=["desktop"])
        if op == "asset":
            return dict(op=op, input=self.png, rights=self.proof, assetType="Image", name="Original")
        if op in ("grant_use", "listing"):
            self.apply(self.effect("asset") if op == "grant_use" else
                       dict(self.effect("asset"), name="listing store-icon.png"))
            if op == "grant_use":
                return dict(op=op, asset="31")
            return dict(op=op, listing=self.listing, field="icon", assets=["31"])
        if op == "publish":
            return dict(op=op, clean=self.clean)
        if op == "test":
            if self.remote.versions == ["1"]:
                self.apply(self.effect("publish"))
            return dict(op=op, suite=self.suite, expected=EXPECTED, nonce="nonce",
                        version=self.read("Target", self.target)["version"])
        if op in c._BROWSER:
            return self.browser(op)
        if op == "catalog_off":
            self.verification()
            item = self.item(self.kind)
            return dict(op=op, catalog=self.put("Catalog", dict(universe=U, items=[item])), item=item["key"])
        if not self.public_proof:
            self.catalog_setup(("pass", "product"))
            self.expose()
        return dict(op=op, catalog=self.final, item=self.kind + "-gift",
                    hosted="401" if self.kind == "pass" else "402", forSale=True)


class Release(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        token = b._active.set(None)
        self.addCleanup(b._active.reset, token)
        self.w = World(self.path)
        self.addCleanup(b._armed.clear)

    def fault(self, code: str, fn: Any, *args: Any) -> None:
        with self.assertRaises(Fault) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code, code)

    def boundary(self, op: str, stage: str) -> None:
        w = self.w
        e = w.effect(op)
        digest = w.arm(e, flush=stage != "unflushed")
        count = len(w.remote.writes)
        if stage == "unflushed":
            self.fault("intent_consumed", w.invoke, "send", digest)
            self.assertEqual(len(w.remote.writes), count)
            return
        w.remote.crash = "" if stage == "postread" else stage
        ack = w.invoke("send", digest, commit=stage != "result")
        w.remote.crash = stage
        self.assertEqual(ack["status"], "uncertain" if stage in ("before", "sent") else
                         "applied" if op == "create" else "pending")
        self.assertEqual(len(w.remote.writes), count + (stage != "before"))
        w.s.sent = False
        if stage == "result":
            b._armed.clear()  # crash after result before persistence
            self.fault("send_not_armed", b.call, w.ctx, "send", {"intent": digest})
        else:
            self.fault("intent_consumed", w.invoke, "send", digest)
        read = w.invoke("reconcile", digest)
        # Reading a setting shows whether a lost write landed. A lost test or upload is sent again.
        settled = {"before": "absent", "sent": "applied", "result": "applied"}.get(
            stage) if op in ("configure", "listing") else "absent" if op in ("test", "asset") and stage in (
            "before", "sent", "result") else "absent" if (op, stage) == ("publish", "before") else None
        self.assertEqual(read["status"], "applied" if stage == "control" else settled or "uncertain", read["reason"])
        w.remote.crash = ""
        if stage != "control" and not settled:
            again = w.invoke("reconcile", digest)
            self.assertEqual(again["status"], "applied" if stage == "postread" else "uncertain")
        self.assertEqual(len(w.remote.writes), count + (stage != "before"))


for operation in OPS:
    for boundary in ("unflushed", "before", "sent", "result", "postread", "control"):
        setattr(Release, f"test_{operation}_{boundary}",
                lambda self, op=operation, stage=boundary: self.boundary(op, stage))


class Gates(unittest.TestCase):
    setUp = Release.setUp
    fault = Release.fault

    def test_policy_pin_and_paid_path(self) -> None:
        w = self.w
        policy = b.grant(b._POLICY, b._PIN)
        for field, value in (("enabled", False), ("owner", "77"), ("validUntil", "2000-01-01T00:00:00Z"),
                             ("actions", ["sale", "spend"])):
            data = canonical(dict(policy, **{field: value}))
            with patch.object(Path, "read_bytes", return_value=data):
                self.fault("policy_changed", b.grant, b._POLICY, b._PIN)
                self.fault("policy_pin", b.grant, b._POLICY, b._hash(data))
        self.fault("policy_pin", b.grant, self.path / "grants.json", b._PIN)
        with patch.object(b, "_user_owned", return_value=False):
            self.fault("policy_owner", b.grant, b._POLICY, b._PIN)
        self.fault("schema", w.arm, dict(w.effect("create"), cost=20))
        self.fault("schema", w.arm, dict(w.effect("create"), isPublish=True))
        self.assertFalse(w.remote.writes)

    def test_revocation_before_send(self) -> None:
        w = self.w
        h = w.arm(w.effect("create"))
        with patch.object(Path, "read_bytes", return_value=b"{}"):
            self.fault("policy_changed", w.invoke, "send", h)
        self.assertFalse(w.remote.writes)

    def test_vault_format_without_vault(self) -> None:
        uid = "abc12344-0000-4000-8000-123456789000"
        rows = [dict(key="unrelated", type="password", uuid="bad"),
                dict(key="fake", type="password", uuid=uid)]
        self.assertEqual(b._vault_id(json.dumps(rows, indent=2).encode(), "fake"), uid)
        self.fault("vault_record_ambiguous", b._vault_id, canonical(rows * 2), "fake")
        self.assertIsNone(b._vault_id(canonical(rows), "none"))
        for bad in ({}, [None], [{"key": "other"}]):
            self.fault("vault_record_invalid", b._vault_id, canonical(bad), "none")

    @contextlib.contextmanager
    def fake_child(self):
        # Neither credential provider can touch a real user profile, even on a failed assertion.
        home = self.path
        real_open = Path.open
        def open_fixture(path, *args, **kwargs):
            if path == home / ".bashrc":
                return io.StringIO("export PT_PAT=fake-vault-access\n")
            return real_open(path, *args, **kwargs)
        directory = home / "AppData/Local/RobloxPersonalPublishing"
        directory.mkdir(parents=True)
        (directory / "full-access.dpapi").write_bytes(b"fake ciphertext")
        crypt = Mock(return_value=("", SENTINEL.encode()))
        isolated = SimpleNamespace(flags=SimpleNamespace(isolated=True), argv=["broker.py", "--child"])
        with patch.object(Path, "open", open_fixture), patch.object(b.host, "profile", lambda: home), \
                patch.object(b, "sys", isolated), \
                patch.object(b, "__name__", "__main__"), patch.dict(b.os.environ, LOCALAPPDATA="ignored"), \
                patch.dict(sys.modules, win32crypt=SimpleNamespace(CryptUnprotectData=crypt)), \
                patch.object(b.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=b"[]")) as vault:
            yield vault, crypt
            self.assertNotIn(SENTINEL, repr(vault.call_args_list) + repr(isolated.argv) + repr(b._clean_env()))

    def test_only_clean_vault_miss_can_decrypt(self):
        self.fault("publisher_only", b._credential)
        row = dict(key="roblox-open-cloud-" + b._OWNER, type="password",
                   uuid="abc12344-0000-4000-8000-123456789000")
        def reply(data):
            return SimpleNamespace(returncode=0, stdout=canonical(data))
        with self.fake_child() as (vault, crypt):
            vault.side_effect = [reply([row]), reply(dict(row, password=SENTINEL)), reply([row, row]),
                                 reply({}), SimpleNamespace(returncode=1, stdout=b"[]"),
                                 reply([row]), reply(dict(row, password="bad")), reply([])]
            self.assertEqual(b._credential(), SENTINEL)
            for reason in ("vault_record_ambiguous", "vault_record_invalid", "vault_unavailable",
                           "vault_record_invalid"):
                self.fault(reason, b._credential)
            crypt.assert_not_called()
            crypt.side_effect = RuntimeError(SENTINEL)
            self.fault("dpapi_unavailable", b._credential)
            crypt.assert_called_once_with(b"fake ciphertext", None, None, None, 1)

    def test_dpapi_step_seven_roundtrip(self):
        import commission
        from dataclasses import replace
        w = self.w
        ctx = replace(w.ctx, run="commission-" + "1" * 24)
        w.s.state.update(sequence=1, head=w.proof)
        fake = SimpleNamespace(read=lambda *_: dict(game=self.path.name, policy=b._PIN))
        head = SimpleNamespace(read_bytes=lambda: canonical(dict(seq=1, sha=w.proof)))
        real_safe = b.safe
        def resolve(root, relative):
            return head if relative == "loop/head.json" else real_safe(root, relative)

        doc = w.remote.identity()
        doc.pop("secret")
        doc.update(name="private key label", expirationTimeUtc="2099-01-01T00:00:00Z")
        body = canonical(doc)
        @contextlib.contextmanager
        def stream(method, url, **kw):
            self.assertEqual((method, url), ("POST", "https://apis.roblox.com/api-keys/v1/introspect"))
            self.assertEqual(kw["json"], {"apiKey": SENTINEL})
            self.assertEqual(kw["headers"], {})
            self.assertFalse(kw["follow_redirects"] or kw["trust_env"])
            yield SimpleNamespace(status_code=200, iter_bytes=lambda size: [body])

        def exchange(ctx, request):
            b.sys.stdin = SimpleNamespace(buffer=io.BytesIO(request))
            b.sys.stdout = SimpleNamespace(buffer=io.BytesIO())
            status = b._child()
            output = b.sys.stdout.buffer.getvalue()
            self.assertNotIn(SENTINEL.encode(), request + output)
            return status, output

        output, matrix = io.StringIO(), {}
        with self.fake_child() as (vault, crypt), patch.object(b, "_exchange", exchange), \
                patch.object(b, "_admitted", return_value=self.path), patch.object(b, "safe", resolve), \
                patch.object(b, "_replay", return_value=(fake, w.s)), patch.object(c.httpx, "stream", stream), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            rows = commission._publisher(ctx, matrix)
            crypt.assert_called_once_with(b"fake ciphertext", None, None, None, 1)
            self.assertEqual(vault.call_count, 1)
            access = matrix["publisher"]
            self.assertEqual(set(access), {"ownerMatch", "scopes", "restrictedScopes", "newUniverses",
                                           "expirationTimeUtc", "operations", "missingRequired"})
            self.assertEqual(access["missingRequired"], [])
            self.assertTrue(access["ownerMatch"])
            self.assertEqual(access["expirationTimeUtc"], doc["expirationTimeUtc"])
            self.assertEqual(access["scopes"], sorted(w.remote.scopes))
            self.assertTrue(access["newUniverses"])
            self.assertEqual(set(access["operations"]), set(OPS))
            for op, result in access["operations"].items():
                self.assertEqual(result["result"], "unknown" if op in c._BROWSER else "pass")
            evidence = canonical([rows, matrix])
            body = canonical(dict(doc, name=SENTINEL))
            self.fault("reflected_credential", commission._publisher, ctx, matrix)
            self.assertFalse(matrix["publisher"]["newUniverses"])
            crypt.side_effect = RuntimeError(SENTINEL)
            self.fault("vault_unavailable", commission._publisher, ctx, matrix)
        persisted = b"".join(p.read_bytes() for p in self.path.rglob("*") if p.is_file())
        actual = evidence + canonical(matrix) + output.getvalue().encode() + b"".join(w.raw.values()) + persisted
        for hidden in (SENTINEL, "private key label", "fake-vault-access"):
            self.assertFalse(hidden.encode() in actual, "Credential or private metadata escaped")

    def test_introspection_without_expiration_time(self):
        # Reduced HTTP 200 shape. Fake label, policy-derived ID, no expirationTimeUtc.
        import commission
        rows = [
            dict(name="asset", operations=["read", "write"], userIds=["*"], groupIds=["*"]),
            dict(name="asset-permissions", operations=["write"]),
            dict(name="legacy-universe", operations=["manage"]),
            dict(name="universe-places", operations=["write"], universeIds=["*"]),
            dict(name="universe-datastores.objects", operations=["read"],
                 universeDatastores=[dict(universeId="42", datastoreName="fixture")]),
        ]
        rows.extend(dict(name=name, operations=["read", "write"], universeIds=["*"])
                    for name in ("universe", "universe.place", "universe.place.luau-execution-session",
                                 "game-pass", "developer-product"))
        principal = dict(name="fixture label", authorizedUserId=int(b._OWNER), enabled=True,
                         expired=False, scopes=rows)
        w, matrix = self.w, {}
        with patch.object(b, "call", side_effect=b._dispatch), \
                patch.object(w.remote, "identity", return_value=principal) as identity:
            commission._publisher(w.ctx, matrix)
            identity.assert_called_once()
            access = matrix["publisher"]
            self.assertTrue(access["ownerMatch"])
            self.assertTrue(access["newUniverses"])
            self.assertIsNone(access["expirationTimeUtc"])
            self.assertEqual(access["missingRequired"], [])
            self.assertEqual(access["restrictedScopes"], [])
            self.assertEqual(access["scopes"], sorted(r["name"] + ":" + op
                                                      for r in rows for op in r["operations"]))
            self.assertEqual({op: row["result"] for op, row in access["operations"].items()},
                             {op: "unknown" if op in ("declaration", "audience") else "pass" for op in OPS})
            self.assertTrue(c._REQUIRED <= c._identity(w.ctx))
            for flags, code in ((dict(enabled=False), "key_expired"), (dict(expired=True), "key_expired"),
                                (dict(authorizedUserId=44444), "wrong_principal"),
                                (dict(expirationTimeUtc="bad"), "expiry_invalid"),
                                (dict(expirationTimeUtc="2099-01-01T00:00:00"), "expiry_invalid"),
                                (dict(expirationTimeUtc=0), "expiry_invalid")):
                identity.return_value = dict(principal, **flags)
                self.fault(code, commission._publisher, w.ctx, matrix)
                self.assertFalse(matrix["publisher"]["newUniverses"])
                self.fault(code, c._identity, w.ctx)
            for field in ("enabled", "expired"):
                identity.return_value = {k: v for k, v in principal.items() if k != field}
                self.fault("key_expired", commission._publisher, w.ctx, matrix)
        for private in (b._OWNER, "44444", "fixture label", "datastoreName"):
            self.assertNotIn(private.encode(), b"".join(w.raw.values()))
        self.assertFalse(w.remote.writes)

    def test_scope_diagnosis_survives_failed_step(self):
        import commission
        w = self.w
        matrix = {}
        with patch.object(b, "call", side_effect=b._dispatch), patch.object(w.remote, "identity") as identity:
            doc = Remote().identity()
            identity.return_value = doc
            for row in doc["scopes"]:
                if row["name"] in ("universe", "universe-places"):
                    row["universeIds"] = ["764321987"]
            self.fault("scope_missing", commission._publisher, w.ctx, matrix)
            identity.assert_called_once()
            access = matrix["publisher"]
            self.assertFalse(access["newUniverses"])
            self.assertNotIn(b"764321987", canonical(access) + b"".join(w.raw.values()))
            self.assertEqual(access["restrictedScopes"], ["universe-places:write", "universe:write"])
            self.assertIn("extend universe-places:write", access["operations"]["publish"]["fix"])
            doc["scopes"] = [r for r in doc["scopes"] if r["name"] not in ("universe", "universe-places")]
            self.fault("scope_missing", commission._publisher, w.ctx, matrix)
            ops = matrix["publisher"]["operations"]
            for op, scope in (("create", "universe:write"), ("publish", "universe-places:write")):
                self.assertEqual(ops[op]["result"], "fail")
                self.assertIn("Creator Hub, add " + scope, ops[op]["fix"])
            self.assertEqual(ops["test"]["result"], "pass")
            doc = Remote().identity()
            doc["scopes"] = [r for r in doc["scopes"] if r["name"] != "legacy-universe"
                            and not (r["name"] == "game-pass" and r["operations"] == ["write"])]
            identity.return_value = doc
            self.fault("scope_missing", commission._publisher, w.ctx, matrix)
            self.assertEqual(matrix["publisher"]["missingRequired"], ["legacy-universe:manage"])
            for op in ("catalog_off", "sale"):
                self.assertEqual(matrix["publisher"]["operations"][op]["kinds"], ["developer-product"])
            for fields, reason in ((dict(authorizedUserId=777), "wrong_principal"),
                                   (dict(expirationTimeUtc="2020-01-01T00:00:00Z"), "key_expired"),
                                   (dict(enabled=False), "key_expired"),
                                   (dict(scopes=[dict(name="universe", operations=["write"], universeIds="*")]),
                                    "scope_invalid")):
                identity.return_value = dict(Remote().identity(), **fields)
                self.fault(reason, commission._publisher, w.ctx, matrix)
                self.assertFalse(matrix["publisher"]["newUniverses"])
                self.assertFalse(any(r["result"] == "pass" for r in matrix["publisher"]["operations"].values()))
        self.assertFalse(w.remote.writes)
        self.assertNotIn(SENTINEL.encode(), b"".join(w.raw.values()))

    def test_universe_settings_do_not_wait_for_a_name_roblox_ignores(self) -> None:
        w = self.w
        both = dict(w.effect("configure"), devices=["desktop", "mobile"], seats=8)
        w.apply(dict(both, field="universe"), logical="universe")
        self.assertEqual((w.remote.u["displayName"], w.remote.u["mobileEnabled"]), ("Free", True))
        w.apply(dict(both, field="place"), logical="place")
        self.assertNotEqual(w.remote.p["displayName"], "Free")
        self.assertEqual(w.remote.u["displayName"], w.remote.p["displayName"])
        w.apply(dict(w.effect("asset"), name="listing thumb-1.png"), logical="thumb")

    def test_a_refused_icon_is_uploaded_again_as_open_use(self) -> None:
        w = self.w
        closed = dict(w.effect("asset"), name="listing icon.png")
        with patch.object(b, "is_open", return_value=False), patch.object(c, "is_open", return_value=False):
            w.remote.write, real = lambda route, kw: dict(path="operations/31") if route == "/assets/v1/assets" \
                else real(route, kw), w.remote.write
            w.remote.assets["31"] = dict(assetId="31", assetType="Image", revisionId="1", creationContext=dict(
                creator=dict(userId=b._OWNER), assetPrivacy="Restricted"),
                moderationResult=dict(moderationState="Approved"))
            w.apply(closed, logical="closed")
            w.remote.write = real
        icon = dict(op="listing", listing=w.listing, field="icon", assets=["31"])
        h = w.arm(icon, logical="icon-31")
        sent = w.invoke("send", h)
        self.assertEqual((sent["status"], sent["reason"]), ("rejected", "http_400 icon must be Open Use"))
        self.assertEqual(w.invoke("reconcile", h)["status"], "absent")
        self.fault("effect_applied", w.arm, dict(closed, name="listing icon again.png"))
        w.apply(dict(closed, name="listing store-icon.png"), logical="open")
        w.apply(dict(icon, assets=["32"]), logical="icon-32")
        self.assertEqual(w.remote.art["icon"], "assets/32")
        self.fault("effect_applied", w.arm, dict(closed, name="listing store-icon.png"))

    def round(self, count: int = 3) -> list[str]:
        """Several uploads approved together, saved one by one and not yet sent."""
        w = self.w
        first = w.effect("asset")
        effects = [dict(first, input=w.blob(b"\x89PNG\r\n\x1a\n" + bytes([n])), name=f"Part {n}") for n in range(count)]
        named = {f"part-{n}.json": w.put("Effect", e) for n, e in enumerate(effects)}
        cursor = dict(phase="SEGMENT", segment=None, milestone="rc", step=None)
        w.decision = w.origin("Decision", dict(action="approve_stage", subject=w.manifest(**named), plan=None, spec=None,
                    target=w.target, build=w.build, evidence=[w.proof], reason="Approved", counterevidence=[], tasks=[],
                    recheck=[], cursor=cursor))
        w.s.sent, w.s.api = False, w.remote
        intents = [b.intent(w.ctx, "asset", f"part-{n}", e, w.decision, w.target, w.build, 1) for n, e in enumerate(effects)]
        saved = [w.record("IntentSaved", i) for i in intents]
        w.s.state["pending"] = list(saved)
        w.remote.writes.clear()
        return saved

    def settle(self, verb: str, first: str) -> list[Doc]:
        w = self.w
        w.s.shot = None
        rows = b._dispatch(w.ctx, verb, {"intent": first})
        for name, body in rows:
            left = list(w.s.state["pending"])
            w.record(name, body)
            if name == "Reconciled":
                done = body["status"] in ("applied", "absent", "rejected")
                w.s.state["pending"] = [h for h in left if not done or h != body["intent"]]
        return rows

    def test_several_uploads_go_together(self) -> None:
        w = self.w
        saved = self.round()
        for h in saved:
            b._authorize(w.ctx, w.read("Intent", h), saved=h)
        rows = self.settle("send", saved[0])
        self.assertEqual([(n, r["intent"], r["status"]) for n, r in rows], [("Received", h, "pending") for h in saved])
        self.assertEqual(len(w.remote.writes), 3)
        sent = {kw["files"]["fileContent"][1] for _, _, kw in w.remote.writes}
        self.assertEqual(len(sent), 3)
        for _, r in rows:  # Each answer belongs to the file it was sent for
            got = w.remote.assets[r["operation"].split("/")[1]]["displayName"]
            self.assertEqual(w.read("Effect", w.read("Intent", r["intent"])["payload"])["name"], got)
        self.fault("intent_consumed", c.send_round, w.ctx, saved)
        rows = self.settle("reconcile", saved[0])
        self.assertEqual([n for n, _ in rows], ["Reconciled"] * 3 + ["Inspected"])  # One look at the game for all
        self.assertEqual({r["status"] for n, r in rows if n == "Reconciled"}, {"applied"})
        self.assertEqual(w.s.state["pending"], [])
        self.assertEqual(len({r["resource"] for _, r in rows[:3]}), 3)

    def test_a_round_that_is_half_ready_keeps_only_the_rest(self) -> None:
        w = self.w
        saved = self.round()
        self.settle("send", saved[0])
        real = w.remote.read
        late = w.remote.assets and max(w.remote.assets, key=int)
        w.remote.read = lambda route, params: dict(path="operations/" + late, done=False) \
            if route == "/assets/v1/operations/" + late else real(route, params)
        rows = self.settle("reconcile", saved[0])
        self.assertEqual(sorted(r["status"] for n, r in rows if n == "Reconciled"), ["applied", "applied", "pending"])
        self.assertEqual(len(w.s.state["pending"]), 1)
        w.remote.read = real
        self.assertEqual(self.settle("reconcile", w.s.state["pending"][0])[0][1]["status"], "applied")
        self.assertEqual(len(w.remote.writes), 3)

    def test_assets_are_read_side_by_side_and_a_missed_one_again(self) -> None:
        w = self.w
        saved = self.round()
        self.settle("send", saved[0])
        self.settle("reconcile", saved[0])
        aids, real, tries = list(w.remote.assets), w.remote.read, []
        def read(route: str, params: Doc) -> Doc:
            tries.append(route)
            if route.endswith("/" + aids[0]) and tries.count(route) == 1:
                raise RuntimeError("line lost")
            return real(route, params)
        w.remote.read = read
        c._look(aids)
        for aid in aids:
            c._asset_proof(w.ctx, aid)
        self.assertEqual(sorted(tries.count("/assets/v1/assets/" + a) for a in aids), [1, 1, 2])
        self.assertFalse(w.s.looks)  # Nothing old is used later
        w.remote.assets[aids[1]]["moderationResult"] = dict(moderationState="Rejected")
        c._look(aids)
        self.fault("asset_revision", c._asset_proof, w.ctx, aids[1])

    def test_a_file_that_could_not_be_read_back_is_read_again(self) -> None:
        w = self.w
        saved = self.round()
        self.settle("send", saved[0])
        real, late = w.remote.read, max(w.remote.assets, key=int)
        for problem in (Fault("asset_download", ""), RuntimeError("line lost"), Fault("asset_identity", "")):
            def read(route: str, params: Doc, problem: Exception = problem) -> Doc:
                if route == "/assets/v1/assets/" + late:
                    raise problem
                return real(route, params)
            w.remote.read = read
            left = [r for n, r in self.settle("reconcile", w.s.state["pending"][0]) if n == "Reconciled" and
                    r["status"] != "applied"]
            self.assertEqual([r["status"] for r in left],  # Something wrong with the file itself still stops here
                             ["uncertain" if getattr(problem, "code", "") == "asset_identity" else "pending"])
        w.remote.read = real
        self.assertEqual(self.settle("reconcile", w.s.state["pending"][0])[0][1]["status"], "applied")
        self.assertEqual(len(w.remote.writes), 3)

    def test_a_round_whose_answer_was_lost_is_read_back_and_can_go_again(self) -> None:
        w = self.w
        saved = self.round()
        rows = self.settle("reconcile", saved[0])
        self.assertEqual({r["status"] for n, r in rows if n == "Reconciled"}, {"absent"})
        self.assertFalse(w.remote.writes)
        self.assertEqual(w.s.state["pending"], [])

    def test_a_round_holds_uploads_only_and_no_file_twice(self) -> None:
        w = self.w
        saved = self.round(2)
        twin = dict(w.read("Intent", saved[1]))
        first = w.read("Intent", saved[0])
        other = w.put("Intent", dict(twin, payload=first["payload"], key=b._hash(canonical([w.ctx.run, b._OWNER, "asset",
            twin["logical"], U, P, twin["prior"], first["payload"]]))))
        w.s.events = tuple(dict(e, body=other) if e["body"] == saved[1] else e for e in w.s.events)
        w.s.state["pending"] = [saved[0], other]
        with self.assertRaises(Fault):
            b._authorize(w.ctx, w.read("Intent", saved[0]), saved=saved[0])

    def test_the_same_place_file_publishes_again_for_a_new_build(self) -> None:
        w = self.w
        w.apply(w.effect("publish"), logical="publish-one")
        first = w.read("Target", w.target)["version"]
        self.fault("effect_applied", lambda: w.arm(w.effect("publish"), logical="publish-one"))
        w.apply(w.effect("publish"), logical="publish-two")  # Only the store pictures differ
        self.assertEqual(w.read("Target", w.target)["version"], first)  # Roblox makes no second version of one file

    def test_a_publish_that_never_landed_is_sent_again(self) -> None:
        w = self.w
        h = w.arm(w.effect("publish"))
        w.remote.crash = "before"
        w.invoke("send", h)
        r = w.invoke("reconcile", h)
        self.assertEqual((r["status"], r["reason"]), ("absent", "unchanged_on_roblox"))

    def test_foreign_ids_and_old_owner(self) -> None:
        w = self.w
        for old in b._OLD:
            self.fault("foreign_target", c._ids, f"universes/{old}/places/{P}")
            self.fault("foreign_target", c._ids, f"universes/{U}/places/{old}")
        h = w.arm(w.effect("configure"))
        w.remote.u["user"] = "users/999"
        self.fault("owner_or_root", w.invoke, "send", h)
        w.remote.u["user"] = "users/" + b._OWNER
        w.remote.p["root"] = False
        self.fault("owner_or_root", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 1)

    def test_wrong_user_role_and_scopes(self) -> None:
        w = self.w
        h = w.arm(w.effect("create"))
        self.assertEqual(c._preflight(w.ctx)[0]["result"], "pass")
        w.remote.user = "41"
        self.fault("wrong_principal", w.invoke, "send", h)
        w.remote.user = b._OWNER
        w.remote.scopes.remove("universe:write")
        self.fault("scope_missing", w.invoke, "send", h)
        w.s.events = tuple(e for e in w.s.events if e["type"] != "Exited")
        self.fault("decision_origin", w.invoke, "send", h)
        self.assertFalse(w.remote.writes)

    def test_unacknowledged_create_blocks_renamed_attempt(self) -> None:
        w = self.w
        h = w.arm(w.effect("create"))
        w.remote.crash = "sent"
        w.invoke("send", h)
        w.invoke("reconcile", h)
        e = dict(w.effect("create"), template="991")
        self.fault("effect_pending", b.intent, w.ctx, "create", "alternate", e, w.approve(e), None, w.build, 1)
        self.assertEqual(len(w.remote.writes), 1)

    def test_rate_limited_no_retry(self) -> None:
        w = self.w
        h = w.arm(w.effect("create"))
        w.remote.crash = "429"
        self.fault("rate_limited", w.invoke, "send", h)
        self.assertEqual(len(w.remote.reads), 1)
        self.assertFalse(w.remote.writes)

    def test_a_used_up_allowance_is_an_answer(self) -> None:
        """Too many calls in a minute may pass. A monthly allowance that is used up does not, so it goes to the Director."""
        for said, kind in ((b'{"message":"slow down"}', Fault), (b'{"code":"RESOURCE_EXHAUSTED","message":"no quota"}', c._Refused)):
            @contextlib.contextmanager
            def stream(method, url, **kw):
                yield SimpleNamespace(status_code=429, iter_bytes=lambda size: [said])
            with patch.object(c.httpx, "stream", stream), self.assertRaises(kind) as caught:
                c._API("key-not-in-the-answer").request("POST", "/assets/v1/assets", files={})
            self.assertIn("http_429", str(caught.exception))

    def test_moderation(self) -> None:
        w = self.w
        w.remote.moderation = "Reviewing"
        h = w.arm(w.effect("asset"))
        w.invoke("send", h)
        w.remote.op_done = False
        self.assertEqual(w.invoke("reconcile", h)["reason"], "upload_pending")
        w.remote.op_done = True
        self.assertEqual(w.invoke("reconcile", h)["reason"], "moderation_reviewing")
        w.remote.assets["31"]["moderationResult"]["moderationState"] = "Rejected"
        r = w.invoke("reconcile", h)
        self.assertEqual((r["status"], r["reason"]), ("rejected", "moderation_rejected"))
        self.assertEqual(len(w.remote.writes), 2)

    def test_permission_and_listing_mismatch(self) -> None:
        w = self.w
        h = w.arm(w.effect("grant_use"))
        w.invoke("send", h)
        w.remote.grants.clear()
        self.assertEqual(w.invoke("reconcile", h)["reason"], "use_unconfirmed")
        self.assertEqual(len(w.remote.writes), 3)

    def test_one_permission_call_covers_several_assets(self) -> None:
        w = self.w
        first = w.effect("grant_use")["asset"]
        w.apply(dict(w.effect("asset"), input=w.ctx.blob(b"\x89PNG\r\n\x1a\nsecond"), name="Second"), logical="second")
        second = next(aid for aid in w.remote.assets if aid != first)
        w.apply(dict(op="grant_use", asset=first, more=[second]))
        self.assertEqual(w.remote.grants, {(U, first), (U, second)})
        h = w.arm(dict(op="grant_use", asset=first, more=["999"]), logical="unknown")
        writes = len(w.remote.writes)
        self.fault("asset_unapproved", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), writes)

    def test_unsupported_instance(self) -> None:
        w = self.w
        w.constants["instances"]["Workspace.Model"] = "SurfaceAppearance"
        w.build = w.make_build()
        h = w.arm(w.effect("publish"))
        self.fault("unsupported_change", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 1)

    def test_exposure_prevents_private_upload(self) -> None:
        w = self.w
        h = w.arm(w.effect("publish"))
        w.remote.u["visibility"] = "PUBLIC"
        self.fault("target_drift", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 1)

    def test_task_assertions_and_errors(self) -> None:
        w = self.w
        h = w.arm(w.effect("test"))
        w.invoke("send", h)
        w.remote.task_state = "QUEUED"
        self.assertEqual(w.invoke("reconcile", h)["status"], "pending")
        w.remote.task_state = "COMPLETE"
        w.remote.result["observed"].pop()
        def failed(reason):
            read = w.invoke("reconcile", h, commit=False)
            self.assertEqual(read["status"], "absent")  # It changed nothing, so it can run again
            self.assertIn(reason, read["reason"])
        failed("4 of 5 checks passed. The next one, regression, failed")
        w.remote.result["observed"] = EXPECTED
        w.remote.result["runId"] = "wrong"
        failed("task_result")
        w.remote.log_error = True
        failed("task_error " + SENTINEL.split()[0][:8])  # The Director reads what Roblox said
        self.assertIsNone(w.s.latest("Measured"))
        self.assertEqual(len(w.remote.writes), 3)

    def test_hosted_check_loads_only_sounds_as_sounds(self) -> None:
        w = self.w
        kinds = {"11": "Audio", "12": "Image", "13": "Model", "14": "Audio"}
        built = dict(assets=[dict(hosted=k, type=t) for k, t in kinds.items()])
        spec = dict(w.constants, assets=list(kinds))
        with patch.object(c, "_build", lambda *_: (built, spec)):
            script = c._script(w.ctx, dict(build="b"), dict(expected=EXPECTED, nonce="n", version="2"),
                                   dict(universe=U, root=P))
        line = next(x for x in script.splitlines() if "JSONDecode" in x)
        sent = json.loads(json.loads(line[line.index('("') + 1:line.rindex(")")]))
        self.assertEqual(sent["constants"]["assets"], ["11", "14"])

    def test_verify_real_ack_and_fresh_private(self) -> None:
        w = self.w
        publish = w.apply(w.effect("publish"))
        i = w.read("Receipt", publish)["intent"]
        w.apply(w.effect("test"))
        check = w.s.latest("Measured")
        refs = dict(intent=i, receipt=publish, tests=w.manifest(check=check))
        events = b._dispatch(w.ctx, "verify", refs)
        self.assertEqual([name for name, _ in events], ["Inspected", "Verified"])
        self.assertEqual(events[-1][1]["remote"], "verified_private")
        self.assertEqual(events[-1][1]["version"], "2")
        self.assertNotIn(SENTINEL.encode(), b"".join(w.raw.values()))
        w.remote.u["visibility"] = "PUBLIC"
        self.fault("private_unproven", b._dispatch, w.ctx, "verify", refs)
        w.remote.versions.append("3")  # a superseding V only visible on page two
        self.fault("superseded_version", b._dispatch, w.ctx, "verify", refs)
        self.assertEqual(len(w.remote.writes), 3)

    def test_disabled_and_unmediated_browser(self) -> None:
        w = self.w
        h = w.arm(w.effect("declaration"))
        w.remote.platform_permission = False
        self.assertEqual(l.eligibility(w.ctx, w.target)[0]["note"], "owner_authorized")
        owner = w.s.state.pop("approval")
        self.fault("owner_approval_required", w.invoke, "send", h)
        w.s.state["approval"] = owner
        caps = l.eligibility(w.ctx, None)
        self.assertEqual(caps[0]["note"], "hub_ai_permission_unproven")
        self.assertEqual(next(x for x in caps if x["id"] == "age_check")["result"], "unknown")
        w.remote.platform_permission = True
        w.remote.mediated = False
        self.fault("hub_step_unmediated", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 1)

    def test_codex_transport_guards_every_step(self):
        from release import hub
        w = self.w
        w.apply(w.effect("create"))
        w.catalog_setup(("pass",))
        w.browser("audience")
        frozen = w.read("ReleaseDraft", w.s.state["draft"])
        channel = hub.CodexHub(w.ctx, frozen)
        target = w.read("Target", w.target)
        seen = []

        def guarded(ctx, fn):
            self.assertIs(ctx, w.ctx)
            seen.append("guard")
            return fn()

        def exchange(argv, **options):
            self.assertEqual(argv[-1], "--one-step")
            req = json.loads(options["input"])
            self.assertNotIn(SENTINEL.encode(), options["input"])
            self.assertEqual(req["draft"], frozen["digest"])
            self.assertEqual(seen[-1], "guard")
            seen.append(req["method"])
            answer = dict(eligibility=w.remote.qual, observe=w.remote.screen,
                          plan=dict(questions=["Violence"], attestationRequired=False, views=[w.remote.screen]),
                          compare_and_act={"accepted": True}, reach={"public":True},
                          effective=dict(price=12, forSale=True))[req["method"]]
            output = dict(request=b._hash(options["input"]), channel=hub._CHANNEL,
                          target=req["target"], result=answer)
            return SimpleNamespace(stdout=canonical(output), stderr=b"", returncode=0)

        with patch.object(channel,"_host",return_value=self.path/"fixture.exe"), \
                patch.object(hub.guard,"guarded",side_effect=guarded), \
                patch.object(hub.subprocess,"run",side_effect=exchange) as run:
            channel.eligibility(target)
            channel.planned_views(target,channel.dossier)
            view = channel.observe(U,"answer1")
            channel.compare_and_act(dict(expected=view,screen=b._hash(canonical(view)),
                                         action=dict(control="audience",value="all_ages")))
            channel.reach(U)
            self.assertEqual(channel.effective(U,"pass","401"),(12,True))
            self.assertEqual(seen.count("guard"),6)
            with patch.object(hub.guard, "guarded", side_effect=Fault("desktop_off","fixture")):
                self.fault("desktop_off", channel.observe, U, "answer1")
            self.assertEqual(run.call_count,6)

    def test_owner_bound_sale_and_replay(self):
        w = self.w
        h = w.arm(w.effect("sale"))
        owner = w.s.state.pop("approval")
        self.fault("owner_approval_required", w.invoke, "send", h)
        w.s.state["approval"] = owner
        other = dict(w.read("OwnerApproval", owner), run="other-game")
        w.s.state["approval"] = w.record("OwnerApproved", other)
        self.fault("owner_approval_scope", w.invoke, "send", h)
        self.assertFalse(any(row["isForSale"] for row in w.remote.items["pass"]))

    def test_browser_age_fee_identity_and_changed_form(self) -> None:
        w = self.w
        h = w.arm(w.effect("audience"))
        w.remote.qual["account_age"] = None
        self.fault("account_age_unproven", w.invoke, "send", h)
        w.remote.qual["account_age"] = True
        w.remote.qual["fee_required"] = True
        self.fault("fee_required", w.invoke, "send", h)
        w.remote.qual["fee_required"] = False
        w.remote.screen["owner"] = "77"
        self.fault("hub_identity", w.invoke, "send", h)
        w.remote.screen["owner"] = b._OWNER
        w.remote.screen["challenge"] = True
        self.fault("hub_identity", w.invoke, "send", h)
        w.remote.screen["challenge"] = False
        w.remote.screen["saved"]["Violence"] = "Often"
        self.fault("screen_changed", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 1)

    def test_edited_dossier(self) -> None:
        w = self.w
        e = w.effect("declaration")
        d = w.read("Dossier", e["dossier"])
        d["answers"][0]["response"] = "Frequent"
        self.fault("owner_approval_scope", w.arm, dict(e, dossier=w.put("Dossier", d)))
        self.assertEqual(len(w.remote.writes), 1)

    def test_autosave_public_health_without_extra_click(self) -> None:
        w = self.w
        w.apply(w.effect("create"))
        w.expose()
        t = w.read("Target", w.target)
        self.assertEqual(t["visibility"], "public")
        w.now -= timedelta(seconds=1)
        self.fault("health_wait", l._public_proof, w.ctx, w.public_proof, w.build, t)
        w.now += timedelta(seconds=1)
        l._public_proof(w.ctx, w.public_proof, w.build, t)
        self.assertEqual(len(w.remote.writes), 2)

    def test_item_kinds_and_private_denial(self) -> None:
        for kind in l._KINDS:
            w = World(self.path)
            w.kind = kind
            w.apply(w.effect("catalog_off"))
            item = l.catalog(w.ctx, w.target)["items"][0]
            self.assertEqual(item["kind"], kind)
            self.assertFalse(item["forSale"])
            self.assertEqual(len(w.remote.writes), 2)
        w = World(self.path)
        h = w.arm(w.effect("catalog_off"))
        w.remote.denied = True
        w.invoke("send", h)
        self.assertEqual(w.invoke("reconcile", h)["status"], "rejected")
        self.assertFalse(l.catalog(w.ctx, w.target)["items"])
        self.assertEqual(len(w.remote.writes), 2)

    def test_sale_before_public(self) -> None:
        w = self.w
        w.apply(w.effect("create"))
        w.catalog_setup(("pass",))
        self.fault("exposure_changed", w.arm, dict(op="sale", item="pass-gift", hosted="401",
                                                forSale=True, catalog=w.final))
        self.assertEqual(len(w.remote.writes), 1)

    def test_forged_receipts_and_price_drift(self) -> None:
        w = self.w
        h = w.arm(w.effect("sale"))
        events = w.s.events
        w.s.events = tuple(e for e in events if e["type"] != "Measured")
        self.fault("receipt_forged", w.invoke, "send", h)
        w.s.events = events
        w.remote.items["pass"][0]["priceInformation"]["defaultPriceInRobux"] = 99
        self.fault("item_drift", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 2)

    def test_partial_activation_and_effective_price(self) -> None:
        w = self.w
        w.apply(w.effect("sale"))
        w.verification(True)
        w.kind = "product"
        w.remote.denied = True
        e = w.effect("sale")
        w.s.sent = False
        i = b.intent(w.ctx, "sale", e["item"], e, w.approve(e), w.target, w.build, 1)
        h = w.record("IntentSaved", i)
        w.invoke("send", h)
        self.assertEqual(w.invoke("reconcile", h)["status"], "rejected")
        self.assertEqual([x["forSale"] for x in l.catalog(w.ctx, w.target)["items"]], [True, False])
        self.assertEqual(len(w.remote.writes), 4)

    def test_uncertain_sale_blocks_further_changes(self) -> None:
        w = self.w
        h = w.arm(w.effect("sale"))
        w.invoke("send", h)
        w.remote.bad_effective = True
        r = w.invoke("reconcile", h)
        self.assertEqual((r["status"], r["reason"], r["resource"]), ("uncertain", "sale_unknown", "401"))
        w.kind = "product"
        self.fault("effect_pending", w.arm, w.effect("sale"))
        self.assertEqual(len(w.remote.writes), 3)


    def test_windows_one_shot_permit(self) -> None:
        run, digest = "offline", self.w.proof
        self.fault("send_not_armed", b._claim, run, digest)
        with b._permit(run, digest):
            b._claim(run, digest)
            self.fault("send_not_armed", b._claim, run, digest)
        self.fault("send_not_armed", b._claim, run, digest)

    def test_send_interlock_and_corrupt_ipc(self) -> None:
        w = self.w
        h = w.arm(w.effect("create"))
        with patch.object(b, "_exchange", return_value=(0, b'{"type":"event"}\n')) as invoke:
            refs = {"intent": h}
            with patch.object(b,"_send_binding",return_value=dict(fence=10,job=h)):
                events = b.call(w.ctx, "send", refs)
            self.assertEqual(events[0][1]["status"], "uncertain")
            self.fault("send_not_armed", b.call, w.ctx, "send", refs)
            self.assertEqual(invoke.call_count, 1)
        self.fault("refs", b.call, w.ctx, "send", {"intent": h, "extra": h})
        self.assertFalse(w.remote.writes)

    def test_frame_hash_and_order(self) -> None:
        w = self.w
        data = canonical(dict(published=["1"]))
        obj = dict(type="object", sha=w.proof, kind="Bytes", data=base64.b64encode(data).decode())
        end = dict(type="end", ok=True, code="ok")
        frames = lambda *rows: b"".join(canonical(r) + b"\n" for r in rows)
        self.fault("ipc_digest", b._import, w.ctx, "preflight", {}, 0, frames(obj, end))
        self.fault("ipc_facts", b._import, w.ctx, "send", {}, 0, frames(end))
        self.fault("ipc_incomplete", b._import, w.ctx, "preflight", {}, 0, b"")
        self.fault("duplicate_key", b._json, b'{"v":1,"v":1}')
        self.assertNotIn(b._hash(data), w.raw)

    def test_child_protocol_exits_and_no_leak(self) -> None:
        w = self.w
        req = canonical(b._request("fake-run", "preflight", {})) + b"\n"
        for side, expected in ((RuntimeError(SENTINEL), 5), (Fault("missing_scope", SENTINEL), 2), (None, 0)):
            stdin, stdout = io.BytesIO(req), io.BytesIO()
            stderr = io.StringIO()
            with patch.object(b.sys, "stdin") as r, patch.object(b.sys, "stdout") as p, \
                    contextlib.redirect_stderr(stderr), patch.object(b, "_serve", side_effect=side,
                    return_value=b'{"code":"ok","ok":true,"type":"end"}\n'):
                r.buffer, p.buffer = stdin, stdout
                code = b._child()
            self.assertEqual(code, expected)
            self.assertEqual(json.loads(stdout.getvalue())["ok"], expected == 0)
            self.assertNotIn(SENTINEL, stdout.getvalue().decode() + stderr.getvalue())
        self.assertFalse(w.remote.writes)

    def test_child_roundtrip_with_stateful_api(self) -> None:
        w = self.w
        # Committed journal and clock are fakes, the request/response protocol and checks are real.
        h = w.arm(w.effect("create"))
        refs = dict(intent=h)
        packet = w.manifest(**{"refs.json": w.blob(canonical(refs))})
        task = dict(id="trusted", objective="send", instructions="remote", role="publisher", write=[],
                    forbidden=[], depends=[], tools=[], expect=["send"])
        cursor = dict(phase="SEGMENT", segment="intro", step="STAGE", milestone="segment")
        job = dict(id="publisher", task=task, cursor=cursor, packet=packet, base=None, attempt=1,
                   spec=None, build=None, output="none", model="none", effort="none", sandbox="T",
                   prompt=w.proof, schema=w.proof, deadline="2099-01-01T00:00:00Z", tools=0)
        w.s.events += (dict(type="Dispatched", body=w.put("Job", job), seq=100, job=job["id"]),)
        w.s.state.update(generation=100, sequence=100, head=w.proof)
        w.s.events = (dict(w.s.events[0], body=w.blob(canonical(dict(policy=b._PIN, game=self.path.name, start=b._time(NOW),
                      deadline=b._time(NOW + timedelta(days=1)))))), *w.s.events[1:])
        self.fault("publisher_packet", b._job, w.ctx, "send", dict(intent=w.proof))
        fake = type("Store", (), {"read": staticmethod(w.read), "_history": staticmethod(w.read), "raw": staticmethod(w.raw.__getitem__)})
        head = type("Head", (), {"read_bytes": lambda self: canonical(dict(seq=100, sha=w.proof))})
        real_safe = b.safe
        fake_safe = lambda root, relative: head() if relative == "loop/head.json" else real_safe(root, relative)
        class Clock(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> datetime:
                return NOW

        def exchange(ctx: Ctx, data: bytes) -> tuple[int, bytes]:
            self.assertEqual(json.loads(data), dict(run=ctx.run, verb="send", refs=refs, v=2,binding=b._send_binding(w.s)))
            with self.assertRaisesRegex(Fault,"publisher_fence"):
                b._serve(dict(json.loads(data),binding=dict(fence=101,job=w.proof)))
            return 0, b._serve(json.loads(data))

        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(b, "_admitted", return_value=self.path), patch.object(b, "_replay",
                return_value=(fake(), w.s)), patch.object(b, "safe", fake_safe), patch.object(b, "datetime", Clock), \
                patch.object(b, "_credential", return_value=SENTINEL), patch.object(c, "_API", return_value=w.remote), \
                patch.object(b, "_exchange", exchange), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            from dataclasses import replace
            class DispatchReader:
                events=w.s.events
                state=w.s.state
                __call__=staticmethod(w.read)
            result = b.call(replace(w.ctx,read=DispatchReader()), "send", refs)
        self.assertEqual(result[0][1]["status"], "applied")
        self.assertEqual(len(w.remote.writes), 1)
        self.assertNotIn(SENTINEL, stdout.getvalue() + stderr.getvalue())
        self.assertNotIn(SENTINEL.encode(), canonical(dict(result)) + b"".join(w.raw.values()))
        self.assertEqual(list(self.path.iterdir()), [])  # no job files, archives, reports or logs

    def test_permission_absent_never_opens_hub(self) -> None:
        w = self.w
        h = w.arm(w.effect("declaration"))
        w.s.channel = None
        self.fault("hub_step_unmediated", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 1)

    def test_delayed_moderation_is_read_only(self) -> None:
        w = self.w
        h = w.arm(w.effect("asset"))
        w.invoke("send", h)
        w.remote.op_done = False
        for _ in range(2):
            self.assertEqual(w.invoke("reconcile", h)["status"], "pending")
        w.remote.op_done = True
        self.assertEqual(w.invoke("reconcile", h)["status"], "applied")
        self.assertEqual(len(w.remote.writes), 2)


    def test_old_universe_even_under_same_owner(self) -> None:
        w = self.w
        h = w.arm(w.effect("configure"))
        w.remote.u["createTime"] = b._time(w.now - timedelta(hours=1))
        self.fault("predates_run", w.invoke, "send", h)
        self.assertEqual(len(w.remote.writes), 1)

    def test_task_on_template_head_is_not_authorized(self) -> None:
        w = self.w
        w.apply(w.effect("create"))
        self.fault("test_unpublished", w.arm, dict(op="test", nonce="nonce", version="1",
                                                suite=w.suite, expected=EXPECTED))
        self.assertEqual(len(w.remote.writes), 1)

    def test_lost_exposure_ack_records_public_incident(self) -> None:
        w = self.w
        h = w.arm(w.effect("declaration"))
        w.remote.crash = "sent"
        w.invoke("send", h)
        read = w.invoke("reconcile", h)
        self.assertEqual(read["status"], "uncertain")
        self.assertEqual(w.read("Target", read["target"])["visibility"], "public")
        self.assertEqual(w.s.state["pending"], [h])
        self.assertEqual(len(w.remote.writes), 2)

    def test_lost_sale_ack_reports_actual_flags(self) -> None:
        w = self.w
        h = w.arm(w.effect("sale"))
        w.remote.crash = "sent"
        w.invoke("send", h)
        r = w.invoke("reconcile", h)
        self.assertEqual((r["status"], r["resource"]), ("uncertain", "401"))
        self.assertEqual([x["forSale"] for x in w.read("Catalog", r["proof"][0])["items"]], [True, False])
        self.assertEqual(len(w.remote.writes), 3)

    def test_full_private_public_and_sale_reverification(self) -> None:
        w = self.w
        w.apply(w.effect("create"))
        w.catalog_setup(("pass", "product"))
        publish = w.apply(w.effect("publish"))
        w.apply(w.effect("test"))
        refs = dict(intent=w.read("Receipt", publish)["intent"], receipt=publish,
                    tests=w.manifest(check=w.s.latest("Measured")))

        def verified(lane: str) -> Doc:
            events = b._dispatch(w.ctx, "verify", refs)
            for name, body in events:
                w.record(name, body)
            v = events[-1][1]
            self.assertEqual(v["remote"], "verified_" + lane)
            self.assertEqual(v["target"], w.target)
            return v

        verified("private")
        step = w.apply(w.browser("declaration"))
        w.s.api = w.remote
        w.now += timedelta(minutes=5)
        refs["publicProof"] = w.manifest(receipt=step)
        w.public_proof = verified("public")["publicProof"]
        sealed = b._files(w.ctx, w.public_proof)
        self.assertEqual(set(sealed), {"dossier.json", "steps.json", "target.json", "health.plist"})
        w.apply(w.effect("sale"))
        post = verified("public")
        self.assertEqual([x["forSale"] for x in w.read("Catalog", post["catalog"])["items"]], [True, False])
        self.assertEqual(len(w.remote.writes), 5)
        self.assertEqual(sum(route.endswith("/versions") for _, route, _ in w.remote.writes), 1)


    def test_optional_scopes_do_not_block_free_release(self) -> None:
        w = self.w
        w.remote.scopes -= {"game-pass:write", "developer-product:write", "asset-permissions:write"}
        caps = b._dispatch(w.ctx, "preflight", {})[0][1]["capabilities"]
        self.assertTrue(all(x["result"] == "pass" for x in caps if x["gate"] == "STAGE"))
        self.assertEqual(next(x["gate"] for x in caps if x["id"] == "products"), "sales")
        w.remote.scopes.remove("game-pass:read")
        caps = c._preflight(w.ctx)
        self.assertTrue(any(x["note"] == "catalog_read_missing" and x["gate"] == "STAGE" for x in caps))
        self.assertEqual(len(w.remote.writes), 0)

    def test_untyped_http_body_cannot_cross_binary_pipe(self) -> None:
        self.fault("evidence_bytes", b._proof, canonical(dict(error=SENTINEL)))
        self.fault("evidence_shape", b._evidence, dict(raw=SENTINEL))
        data = dict(published=["2", "1"])
        self.assertEqual(b._proof(b._evidence(data)), data)
