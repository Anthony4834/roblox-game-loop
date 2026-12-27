"""Child-side Open Cloud adapter. One mutation, no redirects or automatic retries.

https://create.roblox.com/docs/cloud/openapi.json
https://create.roblox.com/docs/cloud/auth/api-keys
https://create.roblox.com/docs/cloud/guides/experience-icons-and-thumbnails
https://create.roblox.com/docs/cloud/reference/features/luau-execution
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import datetime
from typing import Any

import httpx

from contracts import Ctx, Doc, Fault, Hash, canonical, safe, validate
from release.broker import (
    is_open,
    _HOME, _OLD, _OWNER, _active, _authorize, _evidence, _files,
    _hash, _json, _proof, _receipt, _receipts, _require, _target, _time,
)

_LUA = "universe.place.luau-execution-session"
_REQUIRED = {"universe:write", "universe.place:write", "asset:read", "universe-places:write",
             _LUA + ":read", _LUA + ":write", "legacy-universe:manage"}
_DEVICES = ("desktop", "mobile", "tablet", "console", "vr")
_HOSTED = "bd0fcd4aa0fd588819891464da98591a8fa989a2f445d0342b9ca4ca37a32749"
_DENY = {"EditableImage", "EditableMesh", "PartOperation", "UnionOperation", "NegateOperation",
         "IntersectOperation", "SurfaceAppearance", "BaseWrap", "WrapLayer", "WrapTarget"}
_BROWSER = {"declaration", "audience"}
_RATINGS = {"AGE_RATING_ALL", "AGE_RATING_9_PLUS", "AGE_RATING_13_PLUS", "AGE_RATING_17_PLUS"}


class _Denied(Exception):
    """Definitive authorization denial, never a timeout or throttling response."""


class _Refused(Exception):
    """Roblox read the request and turned it down, so nothing changed."""


_MISSED = {"asset_download", "transport", "rate_limited", "remote_status", "model_inventory"}


class _API:
    def __init__(self, key: str):
        self.__key = key

    def request(self, method: str, route: str, **kwargs: Any) -> Doc:
        _require(method in ("GET", "PATCH", "POST") and route.startswith("/") and
                 not any(x in route for x in ("//", "..", "\\", "#", "?")), "api_path")
        host = "https://apis.roblox.com"
        headers = {}
        if route == "/api-keys/v1/introspect":
            kwargs = {"json": {"apiKey": self.__key}}
        elif route == f"/v2/users/{_OWNER}/games":
            _require(method == "GET", "inventory_read_only")
            host = "https://games.roblox.com"
        else:
            headers["x-api-key"] = self.__key
        if "content" in kwargs:
            headers["Content-Type"] = "application/octet-stream"
        try:
            with httpx.stream(method, host + route, headers=headers, timeout=90, trust_env=False,
                              follow_redirects=False, **kwargs) as response:
                if response.status_code in (401, 403):
                    raise _Denied()
                _require(response.status_code != 429 or method != "GET", "rate_limited")
                if response.status_code not in range(200, 300) and method != "GET":
                    said = b""
                    for part in response.iter_bytes(4096):
                        said += part
                        if len(said) > 4096:
                            break
                    _require(self.__key.encode() not in said, "reflected_credential")
                    text = re.sub(r"[^\w .,:'()/-]+", " ", said[:4096].decode("utf8", "replace"))
                    said = f"http_{response.status_code} {' '.join(text.split())[:200]}".strip()
                    # A used-up monthly allowance is an answer too. Sending the same thing again tomorrow changes nothing.
                    if response.status_code in (400, 404, 413, 415, 422) or response.status_code == 429 and re.search(
                            "quota|RESOURCE_EXHAUSTED", said, re.I):
                        raise _Refused(said)
                    raise Fault("rate_limited" if response.status_code == 429 else "remote_status", said)
                _require(200 <= response.status_code < 300, "remote_status")
                body = bytearray()
                for part in response.iter_bytes(65536):
                    body.extend(part)
                    _require(len(body) <= 8 << 20, "response_limit")
                _require(self.__key.encode() not in body, "reflected_credential")
                return _json(bytes(body)) if body else {}
        except httpx.HTTPError:
            raise Fault("transport", "Open Cloud request incomplete") from None

    def children(self, aid):
        import tempfile
        import subprocess
        from pathlib import Path
        from urllib.parse import urlsplit
        import build
        url = self.request("GET","/asset-delivery-api/v1/assetId/"+_rid(aid))["location"]
        uri = urlsplit(url)
        if not (uri.scheme=="https" and not uri.username and not uri.password and not uri.port
                and re.fullmatch(r"[a-z0-9-]+[.]rbxcdn[.]com|contentdelivery[.]roblox[.]com",uri.hostname or "")):
            # The host alone says what changed. The rest of the address is a key to the file.
            raise Fault("asset_cdn", re.sub(r"[^a-z0-9.:-]", "", f"{uri.scheme}:{uri.hostname}:{uri.port}".lower())[:120])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with httpx.stream("GET",url,headers={"Accept-Encoding":"gzip"},trust_env=False,
                              follow_redirects=False,timeout=30) as res:
                _require(res.status_code==200,"asset_download")
                with (root/"model.rbxm").open("xb") as out:
                    for block in res.iter_bytes(65536):
                        _require(out.tell()+len(block)<=32<<20,"asset_limit")
                        out.write(block)
            script = safe(_HOME,"checks/children.luau")
            build._pin(script,"7b5ecc0df52f576160fa9db943789fcf12c960ecac568e6aeacc1b6901a6756c")
            exe = _HOME.parent/"tools/lune.exe"
            build._pin(exe,build._PINS["tools/lune.exe"])
            reply = subprocess.run([exe,"run",script],env=build._environment(root),cwd=root,
                    stdin=subprocess.DEVNULL,capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
            _require(reply.returncode==0 and len(reply.stdout)<65536,"model_inventory")
            return [(kind,_rid(asset)) for asset,kind in sorted(_json(reply.stdout).items())]

    def identity(self) -> Doc:
        return self.request("POST", "/api-keys/v1/introspect")


def _rid(value: Any) -> str:
    result = str(value)
    _require(re.fullmatch("[1-9][0-9]{0,19}", result), "remote_id")
    return result


def _read(route: str, **params: Any) -> Doc:
    try:
        return _active.get().api.request("GET", route, params=params)
    except _Denied:
        raise Fault("read_denied", "Missing read authority") from None


def _pages(route: str, field: str, **params: Any) -> Iterator[Doc]:
    public = field == "data"
    seen = set()
    for _ in range(100):
        value = _read(route, **params)
        page = value.get(field)
        _require(isinstance(page, list) and all(isinstance(x, dict) for x in page), "page_shape")
        yield from page
        token = value.get("nextPageCursor" if public else "nextPageToken")
        if token in (None, ""):
            return
        _require(isinstance(token, str) and len(token) < 4096 and token not in seen, "page_cycle")
        seen.add(token)
        params["cursor" if public else "pageToken"] = token
    raise Fault("page_limit", "Incomplete remote inventory")


def _key_expiry(principal: Doc) -> datetime | None:
    # Introspection omits the timestamp when there is no scheduled expiry.
    # The separate enabled and expired flags are mandatory in either case.
    value = principal.get("expirationTimeUtc")
    if value is None:
        return None
    try:
        instant = datetime.fromisoformat(value)
        _require(instant.tzinfo is not None, "expiry_invalid")
        return instant
    except (TypeError, ValueError, OverflowError):
        raise Fault("expiry_invalid", "Invalid key expiry") from None


def _identity(ctx: Ctx, extra: set[str] | None = None) -> set[str]:
    api = _active.get().api
    _require(api is not None, "vault_unavailable")
    try:
        principal = api.identity()
    except _Denied:
        raise Fault("key_denied", "Publisher access denied") from None
    _require(str(principal.get("authorizedUserId")) == _OWNER, "wrong_principal")
    expiry = _key_expiry(principal)
    _require(principal.get("enabled") is True and principal.get("expired") is False
             and (expiry is None or expiry > ctx.now()), "key_expired")
    scopes = set()
    for row in principal.get("scopes", ()):
        name = row["name"]
        if name == "asset":
            eligible = bool({"*", _OWNER}.intersection(map(str, row.get("userIds", ()))))
        elif name in ("asset-permissions", "legacy-universe") and "universeIds" not in row:
            eligible = not any(k in row for k in ("userIds", "groupIds", "universeDatastores"))
        else:
            eligible = "*" in row.get("universeIds", ())
        if eligible:
            scopes.update(name + ":" + action for action in row["operations"])
    _require((_REQUIRED | (extra or set())) <= scopes, "scope_missing")
    return scopes


def _cap(ctx: Ctx, name: str, gate: str, result: str, reason: str) -> Doc:
    proof = ctx.blob(_evidence(dict(at=_time(ctx.now()), capability=name, result=result, reason=reason)))
    return validate("Capability", dict(id=name, gate=gate, result=result, version="v1",
                    note=reason, evidence=[proof]))


def _preflight(ctx: Ctx) -> tuple[Doc, ...]:
    try:
        scopes = _identity(ctx)
        caps = [_cap(ctx, "creator", "STAGE", "pass", "principal_and_future_scopes")]
        inventory = {"game-pass:read", "developer-product:read"} <= scopes
        caps.append(_cap(ctx, "catalog_read", "STAGE", "pass" if inventory else "fail",
                         "inventory_authorized" if inventory else "catalog_read_missing"))
        for name, scope in (("upload", "asset:write"), ("use", "asset-permissions:write"),
                            ("passes", "game-pass:write"), ("products", "developer-product:write")):
            ok = scope in scopes
            gate = "sales" if name in ("passes", "products") else "optional"
            caps.append(_cap(ctx, name, gate, "pass" if ok else "fail",
                             "scope_present" if ok else "scope_missing"))
        caps.append(_cap(ctx, "quota", "optional", "unknown", "quota_unconfirmed"))
        for method in ("children", "can_use", "effective", "reach"):
            qualified = callable(getattr(_active.get().api, method, None))
            caps.append(_cap(ctx, method, "optional", "pass" if qualified else "unknown",
                             "readback_available" if qualified else method + "_unqualified"))
        return tuple(caps)
    except Fault as exc:
        return (_cap(ctx, "creator", "STAGE", "fail", exc.code),)
    except Exception:
        return (_cap(ctx, "creator", "STAGE", "unknown", "identity_unavailable"),)


def _ids(path: str) -> tuple[str, str]:
    match = re.fullmatch(r"universes/([1-9][0-9]{0,19})/places/([1-9][0-9]{0,19})", path or "")
    _require(match and not _OLD.intersection(match.groups()), "foreign_target")
    return match[1], match[2]


def _history(root: str) -> list[str]:
    result = []
    for entry in _pages(f"/assets/v1/assets/{root}/versions", "assetVersions", filter="published == true"):
        prefix = f"assets/{root}/versions/"
        _require(entry.get("published") is True and entry["path"].startswith(prefix), "version_history")
        result.append(_rid(entry["path"][len(prefix):]))
    _require(len(set(result)) == len(result), "duplicate_history")
    return sorted(result, key=int, reverse=True)


def _snapshot(ctx: Ctx, path: str) -> tuple[Doc, Doc, list[str]]:
    u, p = _ids(path)
    base = f"universes/{u}"
    universe = _read("/cloud/v2/" + base)
    place = _read("/cloud/v2/" + path)
    admission = ctx.read("Run", _active.get().events[0]["body"])
    _require(universe.get("createTime") and
             datetime.fromisoformat(universe["createTime"]) >= datetime.fromisoformat(admission["start"]),
             "predates_run")
    _require(universe.get("user") == "users/" + _OWNER and not universe.get("group")
             and universe["path"] == base and universe["rootPlace"] == place["path"] == path
             and place.get("root") is True, "owner_or_root")
    perm = _read(f"/legacy-develop/v1/universes/{u}/permissions")
    _require(perm.get("canManage") is True and isinstance(perm.get("canCloudEdit"), bool), "permissions")
    versions = _history(p)
    v = versions[0] if versions else None
    if place.get("versionNumber") is not None:
        _require(_rid(place["versionNumber"]) == v, "head_disagreement")
    art = _read(f"/assets/v1/assets/{p}", readMask="assetId,icon,previews")
    _require(_rid(art["assetId"]) == p, "listing_root")
    settings = dict(universe={},
                    place={k: place[k] for k in ("displayName", "description", "serverSize")},
                    listing={k: art.get(k) for k in ("icon", "previews")})
    for device in _DEVICES:
        key = device + "Enabled"
        _require(type(universe.get(key)) is bool, "devices_unknown")
        settings["universe"][key] = universe[key]
    vis = universe.get("visibility", "").lower()
    _require(vis in ("private", "public"), "visibility_unknown")
    summary = {name: {k: _hash(canonical(value)) for k, value in values.items()}
               for name, values in settings.items()}
    permissions = {k: perm[k] for k in ("canManage", "canCloudEdit")}
    rating = universe.get("ageRating")
    if rating == "AGE_RATING_UNSPECIFIED":
        rating = None
    _require(rating is None or rating in _RATINGS, "rating_unknown")
    target = validate("Target", dict(ownerType="user", owner=_OWNER, universe=u, root=p,
                      visibility=vis, version=v, permissions=ctx.blob(_evidence(permissions)),
                      settings=ctx.blob(_evidence(summary)), audience=None, rating=rating))
    return target, settings, versions


def inspect(ctx: Ctx, binding: Hash) -> Doc:
    s = _active.get()
    r = ctx.read("Receipt", binding)
    i = ctx.read("Intent", r["intent"])
    _require(i["run"] == ctx.run and i["op"] == "create" and r["status"] == "applied" and
             s.has("IntentSaved", r["intent"]) and any(h == binding for h, _ in _receipts(ctx, r["intent"])),
             "no_creation_proof")
    _identity(ctx)
    t, _, _ = _snapshot(ctx, r["operation"])
    _require(t["universe"] == r["resource"], "creation_ids")
    return t


def _path(t: Doc) -> str:
    return f"universes/{t['universe']}/places/{t['root']}"


def _settings(ctx: Ctx, e: Doc) -> Doc:
    listing = ctx.read("Listing", e["listing"])
    if e["op"] == "listing":
        ids = e["assets"]
        if e["field"] == "icon":
            _require(len(ids) == 1, "listing_count")
            return {"icon": "assets/" + ids[0]}
        _require(len(ids) == len(listing["alt"]) == len(listing["thumbnails"]), "listing_count")
        return {"previews": [dict(asset="assets/" + a, altText=alt)
                             for a, alt in zip(ids, listing["alt"])]}
    _require(set(e["devices"]) <= set(_DEVICES), "unsupported_device")
    if e["field"] == "place":
        return dict(displayName=listing["title"], description=listing["description"], serverSize=e["seats"])
    # Roblox accepts a universe's name and description here and ignores them. It copies both from the root place.
    return {d + "Enabled": d in e["devices"] for d in _DEVICES}


def _moderated(asset: Doc, kind: str, aid: str) -> str:
    _require(_rid(asset["assetId"]) == aid and asset["assetType"] == kind and
             str(asset["creationContext"]["creator"]["userId"]) == _OWNER, "asset_identity")
    _rid(asset["revisionId"])
    state = asset.get("moderationResult", {}).get("moderationState")
    _require(state in ("Approved", "Rejected", "Reviewing"), "moderation_unknown")
    return state


def _look(aids: Any) -> None:
    """Read many assets side by side. One that could not be read is read again by itself when its turn comes."""
    from concurrent.futures import ThreadPoolExecutor
    s = _active.get()

    def one(aid: str) -> None:
        try:
            s.looks[aid] = s.api.request("GET", "/assets/v1/assets/" + aid, params={})
        except Exception:
            s.looks.pop(aid, None)

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, dict.fromkeys(map(_rid, aids))))


def _asset_proof(ctx: Ctx, aid: str, source: Hash | None = None) -> tuple[Hash, Doc]:
    for ev in _active.get().answers(ctx, aid):
        r = ctx.read("Receipt", ev["body"])
        if ev["type"] == "Reconciled" and r["status"] == "applied" and r["resource"] == aid:
            i = ctx.read("Intent", r["intent"])
            e = ctx.read("Effect", i["payload"])
            if e["op"] != "asset":
                continue
            _require(i["run"] == ctx.run and (source is None or
                     (e["input"] == source and e["assetType"] == "Image")), "asset_unapproved")
            asset = _active.get().looks.pop(aid, None) or _read("/assets/v1/assets/" + aid)
            _require(_moderated(asset, e["assetType"], aid) == "Approved" and
                     _rid(asset["revisionId"]) == r["version"], "asset_revision")
            return ev["body"], e
    raise Fault("asset_unapproved", "No current run asset receipt")


def _build(ctx: Ctx, digest: Hash) -> tuple[Doc, Doc]:
    build = ctx.read("Build", digest)
    suite = _files(ctx, build["suite"])
    _require("hosted.json" in suite, "hosted_suite")
    spec = _json(ctx.raw(suite["hosted.json"]))
    _require(set(spec) == {"instances", "cases", "assets", "fingerprint"} and
             spec["instances"] and {"interaction", "regression"} <= spec["cases"].keys()
             and re.fullmatch("[0-9a-f]{64}", spec["fingerprint"]), "hosted_constants")
    _require(not _DENY.intersection(spec["instances"].values()), "unsupported_change")
    ids = set()
    _look(a["hosted"] for a in build["assets"])
    for a in build["assets"]:
        h, e = _asset_proof(ctx, a["hosted"])
        receipt = ctx.read("Receipt", h)
        _require(h == a["receipt"] and a["input"] == e["input"] and a["rights"] == e["rights"] and
                 a["type"] == e["assetType"] and a["children"] == _proof(ctx.raw(receipt["proof"][-1]))["children"],
                 "asset_build")
        if a["use"]:
            use = ctx.read("Receipt", a["use"])
            _require(_active.get().has("Reconciled", a["use"]) and use["status"] == "applied" and
                     (use_intent := ctx.read("Intent", use["intent"]))["op"] == "grant_use" and
                     a["hosted"] in _shared(ctx.read("Effect", use_intent["payload"])), "use_proof")
        own, named = {a["hosted"], *a["children"]}, set(spec["assets"])
        # The game names the mesh inside a model, not the model or a picture that came with it.
        _require(own & named if a["type"] == "Model" else own <= named, "hosted_assets")
        ids.update(own)
    _require(set(spec["assets"]) <= ids, "hosted_assets")
    return build, spec


def _script(ctx: Ctx, i: Doc, e: Doc, t: Doc) -> str:
    build, spec = _build(ctx, i["build"])
    _require(set(e["expected"]) == {"boot", "content", "assets", *spec["cases"]}, "hosted_assertions")
    template = safe(_HOME, "checks/hosted.luau").read_bytes()
    literal = '"{{REQUEST_JSON}}"'
    _require(_hash(template) == _HOSTED and template.count(literal.encode()) == 1, "hosted_pin")
    # The script loads each asset as a sound. Loading a picture that way logs an error, which fails the check.
    sounds = {a["hosted"] for a in build["assets"] if a["type"] == "Audio"}
    spec = dict(spec, assets=[a for a in spec["assets"] if a in sounds])
    request = dict(runId=e["nonce"], universe=t["universe"], root=t["root"], version=e["version"],
                   expected=e["expected"], constants=spec)
    data = canonical(request).decode()
    _require(data.isascii() and len(data) < 100000, "hosted_payload")
    return template.decode().replace(literal, json.dumps(data))


def _shared(effect: Doc) -> list[str]:
    """The assets one permission call covers."""
    return [effect["asset"], *effect.get("more", [])]


def _multipart(data: Doc) -> Doc:
    return {"request": (None, canonical(data), "application/json")}


def _prepare(ctx: Ctx, i: Doc, e: Doc, t: Doc) -> tuple[str, str, Doc]:
    op = e["op"]
    if op == "create":
        for row in _pages(f"/v2/users/{_OWNER}/games", "data", accessFilter="Public", limit=50):
            _active.get().inventory.update((_rid(row["id"]), _rid(row["rootPlace"]["id"])))
        _require(e["template"] not in _OLD, "foreign_target")
        return "POST", "/universes/v1/universes/create", {"json": dict(templatePlaceId=int(e["template"]),
                                                                     isPublish=False)}
    u, p = t["universe"], t["root"]
    if op == "configure":
        changes = _settings(ctx, e)
        path = _path(t) if e["field"] == "place" else "universes/" + u
        return "PATCH", "/cloud/v2/" + path, dict(params={"updateMask": ",".join(changes)}, json=changes)
    if op == "asset":
        raw = ctx.raw(e["input"])
        _require(ctx.raw(e["rights"]) and _hash(raw) == e["input"], "asset_rights")
        kind = e["assetType"]
        if kind == "Model":
            _require(callable(getattr(_active.get().api, "children", None)), "model_children_unqualified")
        magic, mime, suffix = {"Audio": (b"OggS", "audio/ogg", "ogg"),
                               "Image": (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
                               "Model": (b"glTF", "model/gltf-binary", "glb")}[kind]
        _require(raw.startswith(magic) and len(raw) <= 20_000_000, "asset_bytes")
        files = _multipart(dict(assetType=kind, displayName=e["name"], description=e["name"],
                     creationContext=dict(creator={"userId": _OWNER}, expectedPrice=0, assetPrivacy="OpenUse"
                                          if is_open(e) else "Restricted")))
        return "POST", "/assets/v1/assets", {"files": {**files, "fileContent": ("asset." + suffix, raw, mime)}}
    if op == "grant_use":
        parents = {}
        for ev in _active.get().rows("Reconciled"):
            r = ctx.read("Receipt",ev["body"])
            if r["status"]=="applied" and ctx.read("Intent",r["intent"])["op"]=="asset":
                for aid in (r["resource"],*_proof(ctx.raw(r["proof"][-1]))["children"]):
                    parents.setdefault(aid,r["resource"])
        _require(all(aid in parents for aid in _shared(e)),"asset_unapproved")
        _look({parents[aid] for aid in _shared(e)})
        for parent in {parents[aid] for aid in _shared(e)}:
            _asset_proof(ctx,parent)
        api = _active.get().api
        _require(isinstance(api,_API) or callable(getattr(api,"can_use",None)), "use_read_unqualified")
        return "PATCH", "/asset-permissions-api/v1/assets/permissions", {
            "json": dict(subjectType="Universe", subjectId=u, action="Use", requests=[{"assetId": int(aid)} for aid in _shared(e)])}
    if op == "listing":
        changes = _settings(ctx, e)
        listing = ctx.read("Listing", e["listing"])
        images = [listing["icon"]] if e["field"] == "icon" else listing["thumbnails"]
        for aid, source in zip(e["assets"], images, strict=True):
            _require(source, "image_missing")
            _asset_proof(ctx, aid, source)
        return "PATCH", f"/assets/v1/assets/{p}", dict(params={"updateMask": e["field"]}, files=_multipart(dict(changes, assetId=p)))
    if op == "publish":
        build, _ = _build(ctx, i["build"])
        raw = ctx.raw(e["clean"])
        _require(raw.startswith(b"<roblox!\x89\xff\r\n\x1a\n") and
                 32 < len(raw) == build["clean"]["bytes"] <= 100_000_000 and _hash(raw) == e["clean"],
                 "clean_binary")
        return "POST", f"/universes/v1/{u}/places/{p}/versions", dict(params={"versionType": "Published"}, content=raw)
    _require(op == "test", "unsupported_write")
    path = f"/cloud/v2/{_path(t)}/versions/{e['version']}/luau-execution-session-tasks"
    return "POST", path, {"json": dict(script=_script(ctx, i, e, t), timeout="90s")}


def _mutate(ctx: Ctx, digest: Hash, method: str, route: str, kwargs: Doc,
            scopes: set[str] | None = None) -> Doc:
    s = _active.get()
    _ready(ctx, digest, scopes)
    s.sent = True
    return s.api.request(method, route, **kwargs)


def _ready(ctx: Ctx, digest: Hash, scopes: set[str] | None = None) -> None:
    """The last look before something is sent."""
    s = _active.get()
    i = ctx.read("Intent", digest)
    t = _target(ctx, i["target"]) if i["target"] else None
    _identity(ctx, scopes)
    if t:
        current = _snapshot(ctx, _path(t))[0]
        if t["visibility"] == "public":
            from release.launch import _reach
            _reach(ctx, current)
        _require(current == t, "target_drift")
    _authorize(ctx, i, saved=digest)
    ctx.pulse()
    _require(not s.sent, "intent_consumed")


def _task_path(path: str, t: Doc, version: str) -> str:
    prefix = _path(t) + "/versions/" + version
    _require(re.fullmatch(prefix + r"/luau-execution-sessions/[a-zA-Z0-9_-]{1,96}/tasks/[a-zA-Z0-9_-]{1,96}",
                          path), "task_path")
    return path


def _operation(path: str) -> str:
    _require(re.fullmatch("operations/[a-zA-Z0-9_-]{1,96}", path), "operation_path")
    return path


def send_round(ctx: Ctx, intents: list[Hash]) -> list[Doc]:
    """Several uploads at once. Each was approved and saved by itself, and each gets its own answer."""
    from concurrent.futures import ThreadPoolExecutor
    s = _active.get()
    _require(not s.sent, "intent_consumed")
    calls = []
    for h in intents:
        i = ctx.read("Intent", h)
        _require(i["op"] == "asset", "round_uploads_only")
        _authorize(ctx, i, saved=h)
        calls.append(_prepare(ctx, i, ctx.read("Effect", i["payload"]), _target(ctx, i["target"])))
    _ready(ctx, intents[0], {"asset:write"})
    s.sent = True
    with ThreadPoolExecutor(6) as pool:
        replies = [pool.submit(s.api.request, method, route, **kwargs) for method, route, kwargs in calls]
    return [send(ctx, h, reply.result) for h, reply in zip(intents, replies, strict=True)]


def reconcile_round(ctx: Ctx, intents: list[Hash]) -> list[Doc]:
    """Read several uploads back. One look at the game itself serves them all."""
    from concurrent.futures import ThreadPoolExecutor
    from contextvars import copy_context
    from dataclasses import replace
    from threading import RLock
    s = _active.get()
    _require(all(ctx.read("Intent", h)["op"] == "asset" for h in intents), "round_uploads_only")
    try:
        _identity(ctx)
        t = _target(ctx, ctx.read("Intent", intents[0])["target"])
        s.shot = (_path(t), _snapshot(ctx, _path(t)))
    except Exception:
        s.shot = None  # Each then looks for itself and records what went wrong
    lock, read = RLock(), ctx.read

    def one_at_a_time(kind: str, digest: Hash) -> Doc:
        with lock:
            return read(kind, digest)

    calm = replace(ctx, read=one_at_a_time)
    with ThreadPoolExecutor(4) as pool:
        rows = [pool.submit(copy_context().run, reconcile, calm, h) for h in intents]
    seen = {canonical([name, body]): (name, body) for name, body in s.facts}
    s.facts[:] = seen.values()
    return [row.result() for row in rows]


def send(ctx: Ctx, intent: Hash, answer: Any = None) -> Doc:
    """Send one saved effect. An upload of a round was sent already, and answer gives what Roblox said to it."""
    from release import launch
    s = _active.get()
    i = ctx.read("Intent", intent)
    if not answer:
        _require(not s.sent, "intent_consumed")
        _authorize(ctx, i, saved=intent)
    e = ctx.read("Effect", i["payload"])
    op = i["op"]
    try:
        if op in _BROWSER:
            return launch.hub(ctx, intent, launch._step)
        if op in ("catalog_off", "sale"):
            return launch.commerce(ctx, intent)
        t = _target(ctx, i["target"]) if i["target"] else {}
        extra = {"asset": {"asset:write"}, "listing": {"asset:write"},
                 "grant_use": {"asset-permissions:write"}}.get(op)
        if answer:
            reply = answer()
        else:
            _identity(ctx, extra)
            method, route, kwargs = _prepare(ctx, i, e, t)
            reply = _mutate(ctx, intent, method, route, kwargs, extra)
        path = resource = version = None
        if op == "create":
            resource, root = _rid(reply["universeId"]), _rid(reply["rootPlaceId"])
            path = f"universes/{resource}/places/{root}"
            _require(not s.inventory.intersection(_ids(path)), "existing_game")
        elif op in ("asset", "listing"):
            if "path" not in reply:
                raise Fault("reply_shape", "Roblox answered with " + ", ".join(sorted(map(str, reply)))[:150])
            path = _operation(reply["path"])
        elif op == "test":
            version = e["version"]
            path = _task_path(reply["path"], t, version)
        elif op == "publish":
            version = _rid(reply["versionNumber"])
            # A file that is the same as the live one makes no new version. Roblox answers with the live one.
            _require(int(version) >= int(i["prior"] or 0), "stale_version")
        elif op == "grant_use":
            resource = e["asset"]
            _require(not reply.get("errors") and sorted(map(str, reply["successAssetIds"])) == sorted(_shared(e)),
                     "use_ack")
        proof = ctx.blob(_evidence(dict(payload=i["payload"], operation=path, version=version, resource=resource)))
        return _receipt(ctx, intent, "applied" if op == "create" else "pending", "acknowledged",
                        operation=path, resource=resource, version=version, proof=(proof,))
    except _Denied:
        return _receipt(ctx, intent, "rejected", "authorization_denied",
                        proof=(ctx.blob(_evidence(dict(denied=i["payload"]))),))
    except _Refused as exc:
        return _receipt(ctx, intent, "rejected", str(exc),
                        proof=(ctx.blob(_evidence(dict(denied=i["payload"]))),))
    except Exception as exc:
        if s.sent:  # What went wrong is worth keeping. Only our own errors carry text, and it holds no key.
            why = f" {exc.code} {getattr(exc, 'detail', '')}" if isinstance(exc, Fault) else " " + type(exc).__name__
            return _receipt(ctx, intent, "uncertain", ("write_unconfirmed" + why)[:300].strip())
        raise


def _poll(path: str) -> Doc | None:
    op = _read("/assets/v1/" + _operation(path))
    _require(op.get("path") == path, "operation_path")
    if op.get("done") is not True:
        return None
    if op.get("error"):
        text = re.sub(r"[^\w .,:'()/-]+", " ", str(op["error"]))
        raise _Refused("operation_failed " + " ".join(text.split())[:300])
    _require(isinstance(op.get("response"), dict), "operation_failed")
    return op["response"]


def _task(ctx: Ctx, i: Doc, e: Doc, t: Doc, ack: Hash, path: str) -> Doc | None:
    path = _task_path(path, t, e["version"])
    route = "/cloud/v2/" + path
    task = _read(route)
    _require(task["path"] == path, "task_path")
    if task["state"] in ("QUEUED", "PROCESSING"):
        return None
    _require(task["state"] == "COMPLETE" and not task.get("error"), "task_failed")
    results, notes = [], []
    for page in _pages(route + "/logs", "luauExecutionSessionTaskLogs", view="STRUCTURED"):
        messages = page.get("structuredMessages")
        _require(isinstance(messages, list), "task_logs")
        for line in messages:
            msg = line["message"]
            if line["messageType"] not in ("OUTPUT", "INFO", "WARNING", "MESSAGE_TYPE_UNSPECIFIED"):
                raise Fault("task_error", " ".join(re.sub(r"[^\w .,:'()/-]+", " ", msg).split())[:200])
            if msg.startswith("LOOP_RESULT "):
                results.append(_json(msg[12:].encode()))
            if re.fullmatch(r"LOOP_NOTE [\w .-]{1,80}", msg):
                notes.append(msg[10:])
    _require(len(results) == 1, "task_result")
    row = results[0]
    _require(set(row) == {"runId", "observed", "success"} and row["runId"] == e["nonce"], "task_result")
    if row["success"] is not True or row["observed"] != e["expected"]:
        raise Fault("task_assertions", f"{len(row['observed'])} of {len(e['expected'])} checks passed. The next one, "
                    f"{(e['expected'][len(row['observed']):] or ['none'])[0]}, failed")
    return validate("Check", dict(id="hosted", profile="hosted", runId=e["nonce"], seed=0,
                    build=i["build"], expected=e["expected"], observed=row["observed"], result="pass",
                    metrics=[], anchors=[dict(file=ack, atMs=None, locator=path)], reason=" · ".join(["exact_version_task", *notes])[:300]))


def _observed(ctx: Ctx, t: Doc) -> Hash:
    h = ctx.put("Target", t)
    _active.get().facts.append(("Inspected", t))
    return h


def _wanted(ctx: Ctx, e: Doc, before: Doc) -> Hash:
    """The settings record that shows this change and no other."""
    old = _proof(ctx.raw(before["settings"]))
    for k in ("displayName", "description"):
        old["universe"].pop(k, None)  # Recorded before these were known to be copies
    for k, value in _settings(ctx, e).items():
        old["listing" if e["op"] == "listing" else e["field"]][k] = _hash(canonical(value))
    return _hash(_evidence(old))


def _investigate(ctx: Ctx, digest: Hash, i: Doc) -> Doc:
    """A changed remote state is incident evidence, never an acknowledgement."""
    from release import launch
    details: Doc = {}
    s = _active.get()
    try:
        e = ctx.read("Effect", i["payload"])
        if i["op"] == "create":
            # No IDs can be attributed from a name, time window or public inventory.
            return _receipt(ctx, digest, "uncertain", "creation_unattributed")
        t = _target(ctx, i["target"])
        if i["op"] in _BROWSER:
            d = ctx.read("Dossier", e["dossier"])
            view = launch._view(ctx, e, d, t, after=True)
            visible = view["visibility"]
            _require(visible in ("private", "public"), "exposure_unknown")
            if visible == "public":
                t = dict(t, visibility=visible, audience=None, rating=None)
            validate("Target", t)
        else:
            _identity(ctx)
            before, t = t, (s.shot[1] if s.shot and s.shot[0] == _path(t) else _snapshot(ctx, _path(t)))[0]
        details["target"] = _observed(ctx, t)
        if i["op"] in ("test", "asset"):
            # A test changes nothing on Roblox, so a lost one is simply run again. A lost upload is sent again too:
            # nothing says whether it landed, and a second private copy that no game uses does no harm.
            _require(t == before, "target_drift")
            return _receipt(ctx, digest, "absent", "test_not_started" if i["op"] == "test" else "upload_unconfirmed", proof=(ctx.blob(_evidence(dict(
                payload=i["payload"], operation=None, version=None, resource=None))),), **details)
        if i["op"] == "publish" and t == before:
            return _receipt(ctx, digest, "absent", "unchanged_on_roblox", proof=(ctx.blob(_evidence(dict(
                payload=i["payload"], operation=None, version=None, resource=None))),), **details)
        if i["op"] in ("configure", "listing"):
            # These only set a value, so the value itself settles it and sending again does no harm.
            details["proof"] = (ctx.blob(_evidence(dict(payload=i["payload"], operation=None,
                                                             version=None, resource=None))),)
            if t == dict(before, settings=_wanted(ctx, e, before)):
                return _receipt(ctx, digest, "applied", "readback_confirmed", **details)
            if t == before:
                return _receipt(ctx, digest, "absent", "unchanged_on_roblox", **details)
        if i["op"] == "sale":
            details["resource"] = e["hosted"]
            cat = launch.catalog(ctx, i["target"])
            _active.get().facts.append(("CatalogRead", cat))
            details["proof"] = (ctx.put("Catalog", cat),)
    except Exception:
        return _receipt(ctx, digest, "uncertain", "investigation_incomplete", **details)
    return _receipt(ctx, digest, "uncertain", "acknowledgement_missing", **details)


def reconcile(ctx: Ctx, intent: Hash) -> Doc:
    """No POST or PATCH for lost effects. Preserve the original operation even on read loss."""
    from release import launch
    s = _active.get()
    i = ctx.read("Intent", intent)
    _require(i["run"] == ctx.run and s.has("IntentSaved", intent)
             and intent in s.state["pending"], "intent_unflushed")
    ack = next(((h, r) for h, r in _receipts(ctx, intent) if s.has("Received", h)), None)
    if not ack or ack[1]["status"] == "uncertain":
        return _investigate(ctx, intent, i)
    h, r = ack
    e = ctx.read("Effect", i["payload"])
    op = e["op"]
    details = dict(operation=r["operation"], resource=r["resource"], version=r["version"], proof=(h,))
    try:
        if op in _BROWSER:
            return launch._after_step(ctx, intent, h)
        if not s.shot:
            _identity(ctx)
        if op == "create" and r["status"] == "rejected":
            return _receipt(ctx, intent, "rejected", r["reason"], **details)
        before = _target(ctx, i["target"]) if i["target"] else {}
        path = _path(before) if before else r["operation"]
        t, settings, _ = s.shot[1] if s.shot and s.shot[0] == path else _snapshot(ctx, path)
        if t["visibility"] == "public" and before.get("visibility") == "public":
            launch._reach(ctx, t)
        details["target"] = _observed(ctx, t)
        if op == "create":
            _require(t["visibility"] == "private" and t["universe"] == r["resource"], "creation_exposed")
        else:
            expected = dict(before)
            if op == "publish" and r["status"] != "rejected":
                expected["version"] = r["version"]
            if op in ("configure", "listing") and r["status"] != "rejected":
                if op == "listing" and _poll(r["operation"]) is None:
                    _require(t == before, "target_drift")
                    return _receipt(ctx, intent, "pending", "listing_pending", **details)
                field = "listing" if op == "listing" else e["field"]
                for k, value in _settings(ctx, e).items():
                    _require(settings[field][k] == value, "settings_mismatch")
                expected["settings"] = _wanted(ctx, e, before)
            _require(t == expected, "target_drift")
        if op in ("catalog_off", "sale"):
            return launch._after_item(ctx, intent, h, t)
        if r["status"] == "rejected":
            # A refused store picture is tried again, then left for the owner. It never needs new game work.
            return _receipt(ctx, intent, "absent" if op == "listing" and r["reason"] != "authorization_denied"
                            else "rejected", r["reason"], **details)
        if op == "asset":
            result = _poll(r["operation"])
            if result is None:
                return _receipt(ctx, intent, "pending", "upload_pending", **details)
            aid = _rid(result["assetId"])
            _require(result["assetType"] == e["assetType"] and
                     str(result["creationContext"]["creator"]["userId"]) == _OWNER, "asset_identity")
            asset = _read("/assets/v1/assets/" + aid)
            moderation = _moderated(asset, e["assetType"], aid)
            details.update(resource=aid, version=_rid(asset["revisionId"]))
            if moderation != "Approved":
                return _receipt(ctx, intent, "pending" if moderation == "Reviewing" else "rejected",
                                "moderation_" + moderation.lower(), **details)
            children = []
            if e["assetType"] == "Model":
                _require(callable(getattr(s.api, "children", None)), "model_children_unqualified")
                for kind, child in s.api.children(aid):
                    _require(kind in ("Mesh", "Image") and _moderated(_read("/assets/v1/assets/" + _rid(child)),
                             kind, child) == "Approved", "child_unapproved")
                    children.append(child)
                _require(children, "model_children_missing")
            details["proof"] = (h, ctx.blob(_evidence(dict(children=children))))
        if op == "grant_use":
            if isinstance(s.api,_API):
                _require(r["status"]=="pending" and r["resource"]==e["asset"]
                         and _proof(ctx.raw(r["proof"][0]))["payload"]==i["payload"],"use_ack")
                return _receipt(ctx,intent,"applied","grant_ack_requires_hosted_load",**details)
            _require(all(s.api.can_use(t["universe"], aid) is True for aid in _shared(e)), "use_unconfirmed")
        if op == "test":
            try:
                check = _task(ctx, i, e, t, h, r["operation"])
            except Fault as exc:
                if exc.code not in ("task_failed", "task_error", "task_result", "task_assertions"):
                    raise
                return _receipt(ctx, intent, "absent", f"hosted {exc.code} {exc.detail}"[:300], **details)
            if not check:
                return _receipt(ctx, intent, "pending", "task_pending", **details)
            details["proof"] = (h, ctx.put("Check", check))
            s.facts.append(("Measured", check))
        return _receipt(ctx, intent, "applied", "readback_confirmed", **details)
    except _Refused as exc:
        return _receipt(ctx, intent, "absent" if op == "listing" else "rejected", str(exc), **details)
    except Exception as exc:
        # Roblox took the file. A read that failed on the way changes nothing, so the file is read again a little later.
        if op == "asset" and "target" in details and (exc.code in _MISSED if isinstance(exc, Fault) else True):
            return _receipt(ctx, intent, "pending", "read_again_" + (exc.code if isinstance(exc, Fault) else "lost"), **details)
        return _receipt(ctx, intent, "uncertain", (f"asset_cdn {exc.detail}" if exc.code == "asset_cdn" else exc.code)
                        if isinstance(exc, Fault) else "postread_lost", **details)


def verify(ctx: Ctx, intent: Hash, receipt: Hash, tests: tuple[Hash, ...],
           public_proof: Hash | None) -> Doc:
    from release import launch
    s = _active.get()
    i = ctx.read("Intent", intent)
    _require(i["run"] == ctx.run and i["op"] == "publish" and s.has("IntentSaved", intent)
             and i["build"] == s.state["candidate"] and not s.state["pending"], "verification_scope")
    receipts = list(_receipts(ctx, intent, final=True))
    _require(receipts and receipts[-1][1]["status"] == "applied" and
             receipt == receipts[-1][0], "publish_receipt")
    r = receipts[-1][1]
    ack = ctx.read("Receipt", r["proof"][0])
    _require(s.has("Received", r["proof"][0]) and ack["intent"] == intent and
             ack["version"] == r["version"] and ack["status"] == "pending", "publish_ack")
    _identity(ctx)
    t, _, history = _snapshot(ctx, _path(_target(ctx, i["target"])))
    _require(t["version"] == r["version"] and history[0] == r["version"], "superseded_version")
    before = _target(ctx, r["target"])
    _require(t["permissions"] == before["permissions"] and t["settings"] == before["settings"],
             "configuration_drift")
    if public_proof:
        public_proof = launch._public_proof(ctx, public_proof, i["build"], t)
    else:
        _require(t == before and t["visibility"] == "private", "private_unproven")
    build, _ = _build(ctx, i["build"])
    _require(tests and len(tests) == len(set(tests)), "test_manifest")
    for digest in tests:
        c = ctx.read("Check", digest)
        _require(s.has("Measured", digest) and c["result"] == "pass" and c["build"] == i["build"]
                 and len(c["anchors"]) == 1, "test_check")
        ack = c["anchors"][0]["file"]
        a = ctx.read("Receipt", ack)
        ti = ctx.read("Intent", a["intent"])
        e = ctx.read("Effect", ti["payload"])
        final = list(_receipts(ctx, a["intent"], final=True))
        _require(s.has("Received", ack) and s.has("IntentSaved", a["intent"]) and ti["run"] == ctx.run
                 and ti["op"] == "test" and ti["build"] == i["build"] and e["suite"] == build["suite"]
                 and e["version"] == t["version"] and final and final[-1][1]["status"] == "applied"
                 and final[-1][1]["proof"] == [ack, digest], "test_receipt")
        _require(_task(ctx, ti, e, t, ack, a["operation"]) == c, "test_changed")
    target = ctx.put("Target", t)
    cat = launch._verified_catalog(ctx, t, build)
    final, _, versions = _snapshot(ctx, _path(t))
    if public_proof:
        launch._reach(ctx, final)
    _require(final == t and versions == history, "final_drift")
    return validate("Verification", dict(intent=intent, receipt=receipt, target=target, build=i["build"],
                    version=t["version"], history=ctx.blob(_evidence(dict(published=history))), tests=list(tests),
                    time=_time(ctx.now()), result="pass", remote="verified_public" if public_proof else "verified_private",
                    limitations=["Upload acknowledgement and versioned assertions only. Remote binary digest unavailable.",
                                 "No automated Player join or real purchase."],
                    catalog=ctx.put("Catalog", cat), publicProof=public_proof))
