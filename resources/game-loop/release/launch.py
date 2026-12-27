"""Conditional public channel and off-sale catalog. No login, checkout, or activation API.

See design/V1_PLAN.md, https://create.roblox.com/docs/cloud/openapi.json,
https://create.roblox.com/docs/production/publishing/publish-games-and-places
and https://create.roblox.com/docs/production/monetization/developer-products.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from contracts import Ctx, Doc, Fault, Hash, canonical, validate
from release import cloud
from release.broker import (
    _OWNER, _PIN, _POLICY, _active, _authorize, _files, _hash, _json, _origin,
    _owner_approval, _evidence, _receipt, _require, _target, _time, grant,
)

_KINDS = {"pass": ("game-passes", "v1", "gamePasses", "gamePassId", "game-pass"),
          "product": ("developer-products", "v2", "developerProducts", "productId", "developer-product")}
_ORIGIN = "https://create.roblox.com"
_BASE = ("standing", "account_age", "age_check", "content_eligible")
_KIDS = ("verification", "two_factor", "existing_qualification", "rating_eligible")
_RECEIPTS = {"cancel", "duplicate", "storage_failure", "disconnect", "retry", "unknown_product",
             "forged_input", "reconnect", "restore", "price_mismatch"}


def _channel(ctx: Ctx, target: Doc, dossier=None):
    _owner_approval(ctx, target, dossier=dossier)
    policy = grant(_POLICY, _PIN)
    channel = _active.get().channel
    _require(policy["public"]["hubPermission"] == "owner_authorized_for_approved_game_only"
             and channel is not None and channel.mediated is True, "hub_step_unmediated")
    return channel


def eligibility(ctx: Ctx, target: Hash | None) -> tuple[Doc, ...]:
    try:
        _require(target and _active.get().state.get("approval"), "hub_ai_permission_unproven")
        t = _target(ctx, target)
        channel = _channel(ctx, t)
        checks = channel.eligibility(t)
    except Fault as exc:
        return (cloud._cap(ctx, "hub_permission", "PUBLIC_CHECK", "unknown", exc.code),
                *(cloud._cap(ctx, k, "PUBLIC_CHECK", "unknown", k + "_unknown") for k in _BASE + _KIDS))
    result = [cloud._cap(ctx, "hub_permission", "PUBLIC_CHECK", "pass", "owner_authorized")]
    for k in _BASE + _KIDS:
        answer = checks.get(k)
        status = "pass" if answer is True else "fail" if answer is False else "unknown"
        reason = k + "_" + status
        if k == "existing_qualification" and checks.get("fee_required") is True:
            status, reason = "fail", "fee_required"
        result.append(cloud._cap(ctx, k, "optional" if k in _KIDS else "PUBLIC_CHECK", status, reason))
    return tuple(result)


def _verified(ctx: Ctx, build: Hash | None, target: Hash, lane: str) -> Doc:
    s = _active.get()
    h = s.latest("Verified")
    _require(h is not None, lane + "_required")
    v = ctx.read("Verification", h)
    _require(v["result"] == "pass" and v["remote"] == "verified_" + lane and
             v["target"] == target and (not build or v["build"] == build) and
             _target(ctx, target)["version"] == v["version"], lane + "_required")
    return v


def check_public(ctx: Ctx, dossier: Hash, review: Hash, decision: Hash) -> None:
    s = _active.get()
    d = ctx.read("Dossier", dossier)
    _channel(ctx, _target(ctx, d["target"]), dossier)
    r = ctx.read("Review", review)
    a = ctx.read("Decision", decision)
    _origin(ctx, review, "Review", "judge")
    _origin(ctx, decision, "Decision", "director")
    _require(s.latest("Decided") == decision and a["action"] == "approve_public" and
             a["build"] == r["build"] == d["build"] and a["target"] == d["target"] and
             review in a["evidence"] and a["cursor"]["phase"] in ("PUBLIC_CHECK", "PUBLIC_WRITE"),
             "public_scope")
    _verified(ctx, d["build"], d["target"], "private")
    _require(r["kind"] == "release" and r["verdict"] == "pass" and not r["issues"] and not r["gaps"],
             "release_review")
    draft = dict(d, answers=[dict(x, reviewer=None) for x in d["answers"]])
    _require(ctx.read("Dossier", r["subject"]) == draft and
             len({x["question"] for x in d["answers"]}) == len(d["answers"]) and
             all(x["reviewer"] == review and x["response"] for x in d["answers"]), "answer_changed")
    for answer in d["answers"]:
        for anchor in answer["basis"]:
            ctx.raw(anchor["file"])
    for name in ("form", "inventory", "listing", "recovery"):
        ctx.raw(d[name])
    _require(s.has("Probed", d["eligibility"]), "eligibility_unsealed")
    # The pre-owner snapshot documents unproved access. Only post-approval evidence can clear it.
    owner_seq = max(e["seq"] for e in s.rows("OwnerApproved"))
    previous = next((p["capabilities"] for e in reversed(s.events) if e["type"] == "Probed"
                     and e["seq"] > owner_seq for p in [ctx.read("Preflight", e["body"])]
                     if any(c["id"] == "hub_permission" for c in p["capabilities"])), None)
    _require(previous, "eligibility_unsealed")
    required = {"hub_permission", *_BASE}
    if d["audience"] != "16plus":
        required.update(_KIDS)
    for caps in (previous, eligibility(ctx, d["target"])):
        for cap in caps:
            if cap["id"] in required:
                _require(cap["result"] == "pass", "fee_required" if cap["note"] == "fee_required"
                         else cap["id"] + "_unproven")
        _require(required <= {c["id"] for c in caps}, "eligibility_incomplete")
    build = ctx.read("Build", d["build"])
    _require(bool(d["commerce"]) == bool(build["catalog"]), "commerce_missing")
    if d["commerce"]:
        _offers(ctx, d["commerce"], d["build"])


def screen(view):
    _require(set(view) <= {"origin","signedIn","owner","universe","root","version","challenge","form","step",
             "listing","devices","settings","permissions","moderated","sales","visibility","saved","control",
             "question","lastAction"} and isinstance(view["saved"], dict), "hub_plan")
    validate("Id", view["step"])
    return view


def proposal(ctx, subject):
    """Only the trusted, permission-checked transport can supply a redacted screen plan."""
    d=ctx.read("Dossier",subject)
    t=_target(ctx,d["target"])
    channel=_channel(ctx,t,subject)
    _verified(ctx,d["build"],d["target"],"private")
    _require(_active.get().api is None and callable(getattr(channel,"planned_views",None)),"hub_step_unmediated")
    views=channel.planned_views(t,d)
    _require(1<=len(views)<=len(d["answers"])+2,"hub_plan")
    effects=[]
    seen=set()
    saved = None
    submitted = False
    for index,view in enumerate(views):
        _require(screen(view)["step"] not in seen,"hub_plan")
        seen.add(view["step"])
        e=dict(op="audience" if index==len(views)-1 else "declaration",dossier=subject,
               screen=ctx.blob(canonical(view)),step=view["step"])
        action = _action(d,e,view)
        _require(saved is None or view["saved"] == saved, "hub_answer_sequence")
        saved = dict(view["saved"])
        if action["control"] == "answer":
            _require(not submitted, "hub_answer_sequence")
            saved[action["question"]] = action["value"]
        if action["control"] == "submit":
            _require(not submitted, "hub_answer_sequence")
            submitted = True
        if index==0:
            _view(ctx,e,d,t,after=False)
        effects.append(ctx.put("Effect",e))
    return dict(host="hub",environment=subject,capabilities=[dict(id="hub_steps",gate="PUBLIC_CHECK",
               result="pass",version="v2",evidence=effects,note="Step proposals require approval and fresh readback")])


def _view(ctx: Ctx, e: Doc, d: Doc, t: Doc, *, after: bool) -> Doc:
    view = _channel(ctx, t, e["dossier"]).observe(t["universe"], e["step"])
    _require(view.get("origin") == _ORIGIN and view.get("owner") == _OWNER and view.get("signedIn") is True
             and view.get("universe") == t["universe"] and view.get("root") == t["root"]
             and view.get("version") == t["version"] and view.get("challenge") is False, "hub_identity")
    _require(view.get("form") == d["form"] and view.get("step") == e["step"]
             and view.get("listing") == d["listing"] and view.get("devices") == d["devices"]
             and view.get("settings") == t["settings"] and view.get("permissions") == t["permissions"]
             and view.get("moderated") is True and view.get("sales") == [], "hub_form_changed")
    if not after:
        _require(view.get("visibility") == "private", "already_exposed")
        _require(view == _json(ctx.raw(e["screen"])) and _hash(canonical(view)) == e["screen"],
                 "screen_changed")
    return view


def _action(d: Doc, e: Doc, view: Doc) -> Doc:
    answers = {x["question"]: x["response"] for x in d["answers"]}
    _require(all(k in answers and answers[k] == v for k, v in view["saved"].items()), "answer_changed")
    if e["op"] == "audience":
        _require(view["saved"] == answers and view["control"] == "audience", "answers_incomplete")
        return dict(control="audience", value=d["audience"])
    if view["control"] == "submit":
        _require(view["saved"] == answers, "answers_incomplete")
        return dict(control="submit", value=True)
    q = view.get("question")
    _require(view["control"] == "answer" and q in answers and q not in view["saved"], "unknown_question")
    return dict(control="answer", question=q, value=answers[q])


def _step(request: Doc) -> Doc:
    """A qualified interposer compares view and commits one action atomically."""
    return _active.get().channel.compare_and_act(request)


def hub(ctx: Ctx, intent: Hash, step: Callable[[Doc], Doc]) -> Doc:
    s = _active.get()
    _require(s.api is None, "hub_credentials")
    i = ctx.read("Intent", intent)
    _authorize(ctx, i, saved=intent)
    e = ctx.read("Effect", i["payload"])
    _require(e["op"] in cloud._BROWSER, "hub_action")
    d = ctx.read("Dossier", e["dossier"])
    check_public(ctx, e["dossier"], d["answers"][0]["reviewer"], i["decision"])
    t = _target(ctx, i["target"])
    view = _view(ctx, e, d, t, after=False)
    action = _action(d, e, view)
    _require(not s.sent, "intent_consumed")
    ctx.pulse()
    _channel(ctx, t, e["dossier"])
    s.sent = True
    try:
        result = step(dict(screen=e["screen"], expected=view, action=action))
        _require(set(result) == {"screen", "action", "proof"} and result["screen"] == e["screen"]
                 and result["action"] == action and result["proof"] == _hash(canonical([view, action])),
                 "step_unconfirmed")
        proof = ctx.blob(_evidence(dict(view=e["screen"],
                         action=_hash(canonical(action)), proof=result["proof"])))
        return _receipt(ctx, intent, "pending", "step_acknowledged", operation=e["step"], proof=(proof,))
    except Exception:
        return _receipt(ctx, intent, "uncertain", "hub_click_uncertain")


def _after_step(ctx: Ctx, digest: Hash, ack: Hash) -> Doc:
    i = ctx.read("Intent", digest)
    e = ctx.read("Effect", i["payload"])
    d = ctx.read("Dossier", e["dossier"])
    t = _target(ctx, i["target"])
    view = _view(ctx, e, d, t, after=True)
    before = _json(ctx.raw(e["screen"]))
    action = _action(d, e, before)
    saved = dict(before["saved"])
    if action["control"] == "answer":
        saved[action["question"]] = action["value"]
    _require(view["saved"] == saved and view.get("lastAction") == action, "step_not_saved")
    _require(view["visibility"] in ("private", "public"), "exposure_unknown")
    if view["visibility"] == "public":
        _require(view["audience"] == d["audience"] and view["reach"] == d["reach"] and
                 view["rating"] in cloud._RATINGS and len(saved) == len(d["answers"]), "reach_mismatch")
        t = dict(t, visibility="public", audience=d["audience"], rating=view["rating"])
    proof = ctx.blob(_evidence(dict(dossier=e["dossier"], observed=_hash(canonical(view)), at=_time(ctx.now()))))
    return _receipt(ctx, digest, "applied", "step_confirmed", target=cloud._observed(ctx, t),
                    version=t["version"], operation=e["step"], proof=(ack, proof))


def _reach(ctx: Ctx, target: Doc) -> Doc:
    api = _active.get().api
    _require(callable(getattr(api, "reach", None)), "reach_read_unqualified")
    reach = api.reach(target["universe"])
    _require(target["visibility"] == "public" and reach["public"] is True and
             reach["version"] == target["version"] and reach["rating"] == target["rating"]
             and target["rating"] and reach["moderated"] is True, "public_unproven")
    target["audience"] = reach["audience"]
    return reach


def _public_proof(ctx: Ctx, proof: Hash, build: Hash, target: Doc) -> Hash:
    files = _files(ctx, proof)
    steps = []
    for event in _active.get().rows("Reconciled"):
        r = ctx.read("Receipt", event["body"])
        i = ctx.read("Intent", r["intent"])
        if i["op"] in cloud._BROWSER and r["status"] == "applied":
            steps.append((event["body"], r, ctx.read("Effect", i["payload"])["dossier"]))
    _require(steps, "public_steps")
    dossier = files.get("dossier.json", steps[-1][2])
    d = ctx.read("Dossier", dossier)
    _require(d["build"] == build, "public_build")
    reach = _reach(ctx, target)
    _require(reach["audience"] == d["audience"] and reach["reach"] == d["reach"] and
             reach["devices"] == d["devices"] and reach["listing"] == d["listing"], "reach_mismatch")
    exposed = False
    for h, r, subject in steps:
        _require(h in files.values() and subject == dossier, "public_steps")
        if ctx.read("Target", r["target"]) == target:
            _require((ctx.now() - datetime.fromisoformat(r["at"])).total_seconds() >= 300, "health_wait")
            exposed = True
    _require(exposed, "public_steps")
    files = {"dossier.json": dossier, "steps.json": proof, "target.json": ctx.put("Target", target),
             "health.plist": ctx.blob(_evidence(dict(at=_time(ctx.now()), observed=_hash(canonical(reach)))))}
    return ctx.put("Manifest", dict(kind="evidence", files=[
        dict(path=k, sha=h, bytes=len(ctx.raw(h)), media="application/octet-stream" if k.endswith(".plist")
             else "application/json") for k, h in files.items()]))


def _route(u: str, kind: str) -> str:
    service, version = _KINDS[kind][:2]
    return f"/{service}/{version}/universes/{u}/{service}"


def _inventory(u: str) -> list[Doc]:
    rows = []
    for kind, (_, _, page, key, _) in _KINDS.items():
        path = _route(u, kind)
        for row in cloud._pages(path + "/creator", page, pageSize=50):
            hosted = cloud._rid(row[key])
            detail = cloud._read(path + "/" + hosted + "/creator")
            _require(detail == row and (kind == "pass" or str(row["universeId"]) == u)
                     and str(row.get("universeId", u)) == u and row.get("isManagedPricingEnabled") is False
                     and row.get("isTrialEnabled", False) is False and type(row["isForSale"]) is bool
                     and row["priceInformation"]["enabledFeatures"] == [], "item_configuration")
            price = row["priceInformation"]["defaultPriceInRobux"]
            _require(type(price) is int and price > 0, "price_unknown")
            rows.append(dict(kind=kind, hosted=hosted, name=row["name"], description=row["description"],
                             defaultRobux=price, forSale=row["isForSale"]))
    _require(len({(x["kind"], x["hosted"]) for x in rows}) == len(rows), "duplicate_item")
    return rows


def _items(ctx: Ctx, digest: Hash, u: str) -> list[Doc]:
    cat = ctx.read("Catalog", digest)
    items = cat["items"]
    _require(cat["universe"] == u and len({x["key"] for x in items}) == len(items)
             and len({x["name"].casefold() for x in items}) == len(items), "catalog_identity")
    return items


def _compare(rows: list[Doc], local: list[Doc], *, exact: bool = True) -> list[Doc]:
    lookup = {(x["kind"], x["hosted"]): x for x in local if x["hosted"]}
    _require(len(rows) == len(lookup), "inventory_drift")
    for row in rows:
        x = lookup.get((row["kind"], row["hosted"]))
        _require(x and all(x[k] == v for k, v in row.items() if k != "forSale"), "item_drift")
        _require(not exact or row["forSale"] == x["forSale"], "sale_drift")
        lookup[row["kind"], row["hosted"]] = dict(x, forSale=row["forSale"])
    return [lookup[x["kind"], x["hosted"]] for x in local if x["hosted"]]


def catalog(ctx: Ctx, target: Hash) -> Doc:
    t = _target(ctx, target)
    cloud._identity(ctx)
    u = t["universe"]
    current = _active.get().state["catalog"]
    items = _items(ctx, current, u) if current else []
    return validate("Catalog", dict(universe=u, items=_compare(_inventory(u), items, exact=False)))


def _offers(ctx: Ctx, digest: Hash, build: Hash) -> list[Doc]:
    b = ctx.read("Build", build)
    cat = ctx.read("Catalog", digest)
    original = _items(ctx, b["catalog"], cat["universe"])
    items = _items(ctx, digest, cat["universe"])
    _require(original == [dict(x, receiptTests=None) for x in items], "catalog_changed")
    for item in items:
        _require(item["hosted"] and not item["forSale"] and item["receiptTests"], "receipts_missing")
        for anchor in item["priceBasis"]:
            ctx.raw(anchor["file"])
        coverage = set()
        for check in _files(ctx, item["receiptTests"]).values():
            c = ctx.read("Check", check)
            _require(_active.get().has("Measured", check) and c["build"] == build and c["result"] == "pass"
                     and c["id"] == "receipts" and c["observed"] == c["expected"] and c["anchors"]
                     and item["key"] in c["expected"],
                     "receipt_forged")
            for anchor in c["anchors"]:
                ctx.raw(anchor["file"])
            coverage.update(c["observed"])
        required = (_RECEIPTS-{"duplicate","unknown_product"} if item["kind"]=="pass"
                    else _RECEIPTS-{"restore"})
        _require(required <= coverage, "receipt_coverage")
    return items


def _verified_catalog(ctx: Ctx, t: Doc, build: Doc) -> Doc:
    u = t["universe"]
    items = _items(ctx, build["catalog"], u) if build["catalog"] else []
    _require(all(x["hosted"] and not x["forSale"] and not x["receiptTests"] for x in items), "build_catalog")
    current = _active.get().state["catalog"]
    if current:
        snapshot = _items(ctx, current, u)
        _require(items == [dict(x, receiptTests=None, forSale=False) for x in snapshot], "catalog_changed")
        items = [dict(x, forSale=False) for x in snapshot]
    if t["visibility"] == "public":
        for row in _active.get().rows("Reconciled"):
            receipt = ctx.read("Receipt", row["body"])
            i = ctx.read("Intent", receipt["intent"])
            if i["op"] == "sale" and receipt["status"] == "applied":
                items = [dict(x, forSale=True) if x["hosted"] == receipt["resource"] else x for x in items]
    return dict(universe=u, items=_compare(_inventory(u), items))


def commerce(ctx: Ctx, intent: Hash) -> Doc:
    i = ctx.read("Intent", intent)
    _authorize(ctx, i, saved=intent)
    e = ctx.read("Effect", i["payload"])
    t = _target(ctx, i["target"])
    u = t["universe"]
    items = _items(ctx, e["catalog"], u)
    item = next((x for x in items if x["key"] == e["item"]), None)
    _require(item and not item["forSale"], "item_unapproved")
    for anchor in item["priceBasis"]:
        ctx.raw(anchor["file"])
    kind = item["kind"]
    path = _route(u, kind)
    scope = _KINDS[kind][-1]
    scopes = {scope + ":write", "game-pass:read", "developer-product:read"}
    cloud._identity(ctx, scopes)
    rows = _inventory(u)
    sale = i["op"] == "sale"
    if sale:
        v = _verified(ctx, i["build"], i["target"], "public")
        _require(v["publicProof"] and item["hosted"] == e["hosted"], "sale_scope")
        dossier = ctx.read("Dossier", _files(ctx, v["publicProof"])["dossier.json"])
        _require(dossier["commerce"] == e["catalog"], "sale_catalog")
        _offers(ctx, e["catalog"], i["build"])
        current = _items(ctx, _active.get().state["catalog"] or e["catalog"], u)
        _compare(rows, current)
        observed = _compare(rows, items, exact=False)
        _require(not any(x["forSale"] and x["key"] == item["key"] for x in observed), "already_sold")
        _require(callable(getattr(_active.get().api, "effective", None)), "sale_read_unqualified")
        path += "/" + e["hosted"]
        files = {"isForSale": (None, "true")}
    else:
        _verified(ctx, None, i["target"], "private")
        _require(i["op"] == "catalog_off" and not item["hosted"] and not item["receiptTests"] and
                 all(not x["forSale"] for x in items) and not any(
                     x["name"].casefold() == item["name"].casefold() for x in rows), "item_exists")
        _compare(rows, items)
        fields = dict(name=item["name"], description=item["description"], price=str(item["defaultRobux"]),
                      isForSale="false", isManagedPricingEnabled="false")
        if kind == "pass":
            fields["isTrialEnabled"] = "false"
        files = {k: (None, v) for k, v in fields.items()}
        if item["image"]:
            raw = ctx.raw(item["image"])
            _require(raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) <= 5_000_000, "item_image")
            files["imageFile"] = ("image.png", raw, "image/png")
    proof = ctx.blob(_evidence(dict(prior=_hash(canonical(rows)), catalog=e["catalog"], item=e["item"])))
    reply = cloud._mutate(ctx, intent, "PATCH" if sale else "POST", path, {"files": files}, scopes)
    remote = e["hosted"] if sale else cloud._rid(reply[_KINDS[kind][3]])
    return _receipt(ctx, intent, "pending", "item_acknowledged", resource=remote, proof=(proof,))


def _after_item(ctx: Ctx, digest: Hash, ack: Hash, t: Doc) -> Doc:
    s = _active.get()
    r = ctx.read("Receipt", ack)
    i = ctx.read("Intent", digest)
    e = ctx.read("Effect", i["payload"])
    u = t["universe"]
    rejected = r["status"] == "rejected"
    sale = i["op"] == "sale"
    expected = _items(ctx, e["catalog"], u)
    if sale and s.state["catalog"]:
        expected = _items(ctx, s.state["catalog"], u)
    if not rejected:
        expected = [dict(x, hosted=r["resource"], forSale=sale) if x["key"] == e["item"] else x for x in expected]
    observed = _compare(_inventory(u), expected)
    if sale:
        item = next(x for x in observed if x["key"] == e["item"])
        _require(s.api.effective(u, item["kind"], item["hosted"]) ==
                 (item["defaultRobux"], not rejected), "sale_unknown")
    cat = validate("Catalog", dict(universe=u, items=observed))
    s.facts.append(("CatalogRead", cat))
    return _receipt(ctx, digest, "rejected" if rejected else "applied",
                    "authorization_denied" if rejected else "item_confirmed", resource=r["resource"],
                    target=ctx.put("Target", t), proof=(ack, ctx.put("Catalog", cat)))
