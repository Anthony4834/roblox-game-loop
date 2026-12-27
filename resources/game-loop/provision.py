"""Derive exact stage proposals from the accepted plan, source and proven reads."""
from __future__ import annotations

import json
import re
from collections import Counter

from contracts import Fault, _loads, _require, _sha, canonical, validate

TOKEN = re.compile(rb"\{\{(asset|sku):([a-zA-Z0-9_./-]+)(?::(\d+))?\}\}")


def source(ctx, v):
    return {f["path"]:f["sha"] for f in ctx.read("Manifest", v.source())["files"]}


def symbols(ctx, files):
    requested = {"sku":set(), "asset":set()}
    for p,h in files.items():
        if p.startswith("src/"):
            for kind, name, index in TOKEN.findall(ctx.raw(h)):
                requested[kind.decode()].add(name.decode())
    return requested


def history(ctx, v):
    for h, receipt in v.rows("Reconciled"):
        i = ctx.read("Intent",receipt["intent"])
        yield i["op"], i["logical"], i["payload"], receipt, h


def granted_by(effect):
    """The assets one permission call covers."""
    return [effect["asset"],*effect.get("more",[])]


def assets(ctx,v):
    files = source(ctx,v)
    requested = symbols(ctx,files)["asset"]
    grants, uploads = {}, {}
    for op, logical, payload, r, h in history(ctx,v):
        if r["status"] != "applied":
            continue
        if op == "grant_use":
            grants.update((i,h) for i in granted_by(ctx.read("Effect",payload)))
        if op == "asset":
            effect = ctx.read("Effect",payload)
            uploads[effect["input"]] = (r,h,effect)
    result = []
    for name in sorted(requested):
        _require(files.get(name) in uploads, "asset_missing")
        r,h,e = uploads[files[name]]
        hosted = r["resource"]
        from release.broker import _proof
        children = _proof(ctx.raw(r["proof"][-1]))["children"]
        _require(all(i in grants for i in [hosted,*children]),"asset_grant")
        result.append(validate("Asset",dict(id="a"+e["input"][:24],type=e["assetType"],input=e["input"],
                      rights=e["rights"],hosted=hosted,children=children,receipt=h,use=grants[hosted])))
    return result


def words(planned,files,raw):
    """The Plan's store listing with this source's pictures, and its store text where listing/store.json changes it."""
    thumbs = [files[k] for k in sorted(files) if k.startswith("listing/thumb-")]
    doc = dict(planned,icon=files.get("listing/icon.png"),thumbnails=thumbs)
    if "listing/store.json" in files:
        try:
            new = json.loads(raw(files["listing/store.json"]))
            doc.update({k:new[k] for k in ("title","description") if isinstance(new.get(k),str) and new[k].strip()})
            alt = new.get("alt")
            if isinstance(alt,list) and len(alt)==len(thumbs) and all(isinstance(x,str) and x.strip() for x in alt):
                doc["alt"] = alt
        except (ValueError,AttributeError):
            pass  # Unreadable text leaves the Plan's words in place
    return doc


def seats(*texts):
    """The server size the Plan or Spec asks for, else 8."""
    for text in texts:
        found = re.search(r"(?i)\b(?:hold|holds|set|server size(?: is| of)?|the server's) (\d{1,2}) players",text)
        if found and 1 <= int(found[1]) <= 50:
            return int(found[1])
    return 8


def listing(ctx,v):
    plan = ctx.read("Plan",v.s["plan"])
    files = source(ctx,v)
    thumbs = sorted(k for k in files if k.startswith("listing/thumb-"))
    doc = words(plan["listing"],files,ctx.raw)
    _require(len(doc["alt"]) == len(thumbs),"listing_alt")
    return ctx.put("Listing",doc)


def _bundle(ctx,h):
    from contracts import Fault
    try:
        return ctx.read("Manifest",h)["files"]
    except Fault:
        return None


def stage(ctx,v,ask,advance):
    from machine import BATCH, _work, _save, _halt
    s = v.s
    for _,probe in v.rows("Probed"):
        for cap in probe["capabilities"]:
            if cap["gate"].lower()=="stage" and cap["result"]!="pass":
                return _halt(ctx,s,cap["note"])
    previous = list(history(ctx,v))
    applied = {payload for _,_,payload,r,_ in previous if r["status"]=="applied"}
    def propose(effect, logical=None, others=()):
        """Send one approved effect. Effects of one kind are approved together, each listed exactly."""
        subject = ctx.put("Effect",effect)
        logical = logical or effect["op"]+"-"+subject[:32]
        for approval,d in v.rows("Decided",v.start):
            if d["action"]!="approve_stage" or d["target"]!=s["target"]:
                continue
            if d["subject"]==subject or others is not None and any(f["sha"]==subject and f["path"]==logical+".json"
                    for f in (_bundle(ctx,d["subject"]) or ())):
                agreed = {(f["path"],f["sha"]) for f in (_bundle(ctx,d["subject"]) or ())}
                beside = [(e,name) for e in others or () if effect["op"]=="asset"
                          and ((name:="asset-"+(h:=ctx.put("Effect",e))[:32])+".json",h) in agreed]
                return _save(ctx,v,effect,logical,approval,beside[:BATCH-1])
        if others:
            from machine import _manifest
            rows = [(e["op"]+"-"+(h:=ctx.put("Effect",e))[:32]+".json",h) for e in (effect,*others)]
            subject = ctx.put("Manifest",ctx.read("Manifest",_manifest(ctx,"evidence",list(dict.fromkeys(rows)))))
        from machine import _brief
        return ask("director","approve_stage",subject=subject,task=_brief("director","approve_stage",
            "This is setup on the new private place of this game. Nothing here is sold, made public or charged, and nobody "
            "but the owner can open the place. Return approve_stage unless the effect is wrong for this game or reaches "
            "anything outside it. Every value can be changed later, and store text, pictures and player count are reviewed "
            "before any release, so an open point about them, about tests or about code is no reason to hold it. "
            "The owner's grant covers private uploads. A Spec line that says nothing may be uploaded is about agents, not "
            "about this step. Without the uploads the game has no sound and no store pictures. "
            "The store icon and thumbnails (names starting listing) go up as Open Use, which Roblox requires and which lets "
            "other creators use those pictures. Everything else stays restricted. "
            "If the store text should change, say so. A later builder task can write listing/store.json with "
            "title, description and alt."))
    if not s["target"]:
        return propose(dict(op="create",template="95206881",isPublish=False),"create")
    if not v.last("Inspected",v.start)[0]:
        return _work("remote","inspect",binding=v.applied("create")[0])
    if not v.last("CatalogRead",v.start)[0]:
        return _work("remote","catalog",target=s["target"])
    files = source(ctx,v)
    requested = symbols(ctx,files)
    sku = requested["sku"]
    catalog = ctx.read("Catalog",s["catalog"])
    missing = sku - {i["key"] for i in catalog["items"]}
    if missing:
        _require(s["latest"] and ctx.read("Verification",s["latest"])["target"] == s["target"],
                 "private_baseline_required")
        draft = next(v.result("Catalog",v.start),None)
        if not draft:
            return ask("design","Catalog",output="Catalog",subject=s["catalog"])
        items = {i["key"]:i for i in draft[1]["items"]}
        _require(draft[1]["universe"]==catalog["universe"] and missing<=items.keys(), "draft_items")
        key = sorted(missing)[0]
        item = items[key]
        _require(not item["hosted"] and not item["forSale"] and not item["receiptTests"],"draft_item")
        cat = ctx.put("Catalog",dict(catalog,items=catalog["items"]+[item]))
        return propose(dict(op="catalog_off",catalog=cat,item=key),key)
    plan = ctx.read("Plan",s["plan"])
    listing_hash = listing(ctx,v)
    devices = plan["devices"]
    size = seats(canonical(plan).decode(),canonical(ctx.read("Spec",v.spec)).decode())
    todo = [e for field in ("universe","place") if ctx.put("Effect",
            e:=dict(op="configure",field=field,listing=listing_hash,seats=size,devices=devices)) not in applied]
    if todo:
        return propose(todo[0],others=todo[1:])
    from release.broker import is_open
    uploaded, granted = {}, set()
    for op,logical,h,r,rh in previous:
        if r["status"]!="applied":
            continue
        if op=="asset":
            sent = ctx.read("Effect",h)
            uploaded[sent["input"],is_open(sent)] = r
        if op=="grant_use":
            granted.update(granted_by(ctx.read("Effect",h)))
    art = ctx.read("Listing",listing_hash)
    uploads, grants = {}, []
    for path in sorted(requested["asset"] | {p for p in files if p.startswith("listing/") and p.endswith(".png")}):
        kind = {".png":"Image",".ogg":"Audio",".glb":"Model"}.get(path[-4:])
        _require(kind and path in files and path.startswith(("art/","sound/","listing/")),"asset_path")
        digest = files[path]
        store = path.startswith("listing/")
        r = uploaded.get((digest,True)) or (None if store else uploaded.get((digest,False)))
        if not r:
            origin = next((r for _,r in v.rows("Reported") if r["kind"] in ("Art","Sound")
                       and r["files"] and any(f["path"]==path and f["sha"]==digest
                       for f in ctx.read("Manifest",r["files"])["files"])),None)
            rights = origin["files"] if origin else brought(ctx,v,path,digest)
            _require(rights,"asset_provenance")
            uploads.setdefault(digest,dict(op="asset",assetType=kind,input=digest,rights=rights,
                                           name="listing store-icon.png" if path=="listing/icon.png"
                                           else path.replace("/"," ")[:48]))
            continue
        from release.broker import _proof
        for aid in [r["resource"],*_proof(ctx.raw(r["proof"][-1]))["children"]]:
            if aid not in granted and aid not in grants:
                grants.append(aid)
    # Roblox takes 50 assets in one permission call.
    calls = [dict(op="grant_use",asset=g[0],**({"more":g[1:]} if g[1:] else {}))
             for g in (grants[n:n+50] for n in range(0,len(grants),50))]
    for todo in (list(uploads.values()),calls):
        if todo:
            return propose(todo[0],others=todo[1:])
    for field,images in (("icon",[art["icon"]] if art["icon"] else []),("previews",art["thumbnails"])):
        if images:
            effect = dict(op="listing",field=field,listing=listing_hash,
                          assets=[uploaded[h,True]["resource"] for h in images])
            sent = ctx.put("Effect",effect)
            missed = sum(h==sent and r["status"]=="absent" for _,_,h,r,_ in previous)
            if sent not in applied and missed < 3:  # The game can be built and played without its store pictures
                return propose(effect)
    if v.rc and (work := code_review(ctx,v,ask)):
        return work
    return advance("BUILD")


def code_review(ctx, v, ask):
    """Ask for the review of the save and purchase code, or for the repair it calls for. None when neither is needed.

    A part gets it after its private publish and the whole game before it is built. What is still open after the rounds
    of repair travels with the build.
    """
    from machine import _brief, _clears, _rounds, handed, open_issues, settled
    server = [ctx.raw(h) for p,h in source(ctx,v).items() if p.startswith("src/server/")]
    if not any(b"MarketplaceService" in b or b"DataStoreService" in b for b in server):
        return None
    # A part without purchases gets one code review and one repair.
    if not v.rc and _rounds(v) and not any(b"MarketplaceService" in b for b in server):
        return None
    review = next((r for _,r in v.result("Review",v.start) if r["subject"]==v.source()),None)
    if not review and handed(v) and examined(ctx,v.source(),[r for _,r in v.result("Review")]):
        return None
    if not review:
        return ask("qa","qa",subject=v.source())
    if not _clears(review) and not settled(v):
        return ask("director","repair",subject=v.source(),task=_brief("director","repair",
                   "The review of the save and purchase code found these. Return a repair with the builder's work.\n"
                   +open_issues(review)))
    return None


def brought(ctx, v, path, digest):
    """The version made by hand, or the first source of the game, that a file came with. None if a job changed it since."""
    from machine import _sources
    return next((e["body"] for e in _sources(v) if e["actor"]=="supervisor" or e is _sources(v)[0]
                 for f in ctx.read("Manifest",e["body"])["files"] if f["path"]==path and f["sha"]==digest),None)


def examined(ctx, source, reports):
    """Whether QA has read this source, or one with exactly the same save and purchase code."""
    def code(h):
        rows = {f["path"]:f["sha"] for f in ctx.read("Manifest",h)["files"] if f["path"].startswith("src/server/")}
        return {p:h for p,h in rows.items() if b"DataStoreService" in ctx.raw(h) or b"MarketplaceService" in ctx.raw(h)}
    sources = {e["body"] for e in ctx.read.events if e["type"]=="Indexed" and ctx.read("Manifest",e["body"])["kind"]=="source"}
    subjects = {r["subject"] for r in reports}
    return source in subjects or any(code(h)==code(source) for h in subjects & sources)


def materialize(ctx, files, tests, assets, catalog, source):
    # Derive only decimal substitutions. The archive stores the original source.
    by_input = {a["input"]:a for a in assets}
    items = ctx.read("Catalog",catalog)["items"] if catalog else []
    index = {i["key"]:i["hosted"] for i in items}
    def resolve(m):
        kind,key,child = [x.decode() if x else None for x in m.groups()]
        if kind=="sku":
            _require(key in index and index[key] and child is None,"catalog")
            return index[key].encode()
        _require(key in files and _sha(files[key]) in by_input,"asset")
        a = by_input[_sha(files[key])]
        if child is None:
            return a["hosted"].encode()
        _require(int(child)<len(a["children"]),"asset")
        return a["children"][int(child)].encode()
    live = {p:TOKEN.sub(resolve,b) if p.startswith("src/") else b for p,b in files.items()}
    units = {p:TOKEN.sub(resolve,b) for p,b in tests.items()}
    if hasattr(ctx.read,"events"):
        sensitive = {p:_sha(b) for p,b in live.items() if p.startswith("src/server/") and
                     (b"DataStoreService" in b or b"MarketplaceService" in b)}
        if sensitive:
            reports = [ctx.read("Result",e["body"]) for e in ctx.read.events if e["type"]=="Reported"]
            reviews = [ctx.read("Review",r["data"]) for r in reports if r["role"]=="qa"]
            # A part goes to the private place first and code_review follows. The whole game, which can go public, is read
            # before it is built. A repair may change the save code, so one review of the game is enough here. Purchase
            # code is always read as it is.
            _require(ctx.read.state["cursor"]["milestone"]!="rc" or examined(ctx,source,reviews) or reviews and not any(b"MarketplaceService" in live[p] for p in sensitive),
                     "reviewed","No code review has read this version of "+", ".join(sorted(sensitive))+
                     ". Nothing in the source is wrong and no builder can fix this. It needs a qa review.")
            inv = _loads(units["tests/inventory.json"])
            units["tests/inventory.json"] = canonical(dict(inv,reviewed=sensitive))
    return live, units


def receipt_checks(ctx,build,checks):
    from build import _check
    if not build or not build["catalog"]:
        return ()
    proof = checks[0]
    result = []
    for item in ctx.read("Catalog",build["catalog"])["items"]:
        own = ("commerce."+item["hosted"]+".", "commerce."+item["key"]+".")
        names = [n.split(".",2)[2] for n in proof["observed"] if n.startswith(own)]
        _require(proof["result"]=="pass" and names, "receipt_tests")
        result.append(_check(ctx,proof["build"],"receipts",[item["key"],*names],
                             dict(unit=ctx.put("Check",proof),item=item["key"],hosted=item["hosted"])))
    return tuple(result)


def final_catalog(ctx,v):
    from machine import _manifest, _pass
    catalog = ctx.read("Catalog",ctx.read("Build",v.build)["catalog"])
    items = []
    for item in catalog["items"]:
        proof = [(f"check-{j}.json",h) for j,(h,c) in enumerate(v.rows("Measured",v.epoch))
                 if c["build"]==v.build and c["id"]=="receipts" and _pass(c) and item["key"] in c["expected"]]
        _require(proof, "receipt_tests")
        items.append(dict(item,receiptTests=_manifest(ctx,"evidence",proof)))
    return ctx.put("Catalog",dict(catalog,items=items))
