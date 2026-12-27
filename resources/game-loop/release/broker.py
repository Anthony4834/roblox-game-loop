"""One-shot publisher. Only grant, intent and call are supervisor entry points.

See design/V1_PLAN.md (R, recovery, release), policy/grants.json, and
../../collect-the-fallen-stars/work/{publish,audio_access}.py for provenance.
No game code, HTTP bodies, credentials or session state cross this protocol.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import plistlib
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_HOME = Path(__file__).resolve().parents[1]
_ROOT = _HOME.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(_HOME))
    sys.modules["release.broker"] = sys.modules[__name__]

import draft
import host
from contracts import ASTRA, EFFORTS, OPUS, Ctx, Doc, Fault, Hash, canonical, safe, validate

_POLICY = host.GRANT_FILE
_PIN = host.GRANT
_OWNER = host.OWNER
_OLD = {"10787483421", "137099706052321"}
_PYTHON = host.PYTHON
# Installation policy, covered by the live fingerprint. No worker or IPC override.
_DPAPI_ON_VAULT_MISS = "RobloxPersonalPublishing/full-access.dpapi"
_LINE = 8 << 20
_TOTAL = 32 << 20
_ACTION = dict(publish="approve_private", test="approve_private", sale="approve_sale",
               declaration="approve_public", audience="approve_public")
_REFS = dict(preflight=(), inspect=("binding",), eligibility=(), proposal=("dossier",), catalog=("target",),
             send=("intent",), reconcile=("intent",), verify=("intent", "receipt", "tests"))
_EVENTS = dict(preflight=("Probed",), inspect=("Inspected",), eligibility=("Probed",), proposal=("Probed",),
               catalog=("CatalogRead",), send=("Received",), reconcile=("Reconciled",),
               verify=("Inspected", "Verified"))
_TYPES = dict(Probed="Preflight", Inspected="Target", Received="Receipt", Reconciled="Receipt",
              CatalogRead="Catalog", Measured="Check", Verified="Verification")
# A replayed intent is never a send permit. Survives neither consumption nor restart.
_armed: set[tuple[Path, str, Hash]] = set()


def _require(ok: object, code: str) -> None:
    if not ok:
        raise Fault(code, "Release gate denied")


def _hash(raw: bytes) -> Hash:
    return hashlib.sha256(raw).hexdigest()


_PROOFS = tuple(frozenset(k.split()) for k in (
    "publisher policy files", "publisher policy files access", "at capability result reason", "canManage canCloudEdit",
    "place universe listing", "payload operation version resource", "denied", "children",
    "published", "view action proof", "dossier observed at", "observed at", "prior catalog item",
))


def _evidence(data: Doc) -> bytes:
    """Bytes is reserved for binary evidence. Never relay an untyped JSON or HTTP body."""
    _require(data.keys() in _PROOFS, "evidence_shape")
    canonical(data)
    return plistlib.dumps(data, fmt=plistlib.FMT_BINARY, sort_keys=True)


def _proof(raw: bytes) -> Doc:
    try:
        doc = plistlib.loads(raw, fmt=plistlib.FMT_BINARY)
        _require(isinstance(doc, dict) and _evidence(doc) == raw, "evidence_bytes")
        return doc
    except Exception:
        raise Fault("evidence_bytes", "Invalid binary release evidence") from None


def _time(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _json(data: bytes) -> Doc:
    def unique(pairs: list[tuple[str, Any]]) -> Doc:
        _require(len(dict(pairs)) == len(pairs), "duplicate_key")
        return dict(pairs)
    try:
        v = json.loads(data.decode("utf8"), object_pairs_hook=unique)
        _require(isinstance(v, dict), "invalid_object")
        canonical(v)
        return v
    except (ValueError, RecursionError, OverflowError):
        raise Fault("invalid_object", "Malformed record") from None


def _user_owned(path: Path) -> bool:
    if os.name != "nt":
        return path.stat().st_uid == os.getuid()
    import win32api
    import win32security as ws
    token = ws.OpenProcessToken(win32api.GetCurrentProcess(), 8)
    sid = ws.GetTokenInformation(token, ws.TokenUser)[0]
    security = ws.GetFileSecurity(str(path), ws.OWNER_SECURITY_INFORMATION)
    return security.GetSecurityDescriptorOwner() == sid


def grant(path: Path, expected: Hash) -> Doc:
    """Policy is an installation pin, never a caller-selected replacement."""
    _require(str(path) == str(_POLICY) and expected == _PIN, "policy_pin")
    try:
        fixed = safe(_POLICY.parent, _POLICY.name)
        _require(_user_owned(fixed), "policy_owner")
        data = fixed.read_bytes()
        _require(_hash(data) == _PIN, "policy_changed")
        doc = validate("Policy", _json(data))
        _require(doc["enabled"] and doc["owner"] == _OWNER, "policy_disabled")
        until = doc["validUntil"]
        _require(until is None or datetime.fromisoformat(until) > datetime.now(UTC), "policy_expired")
        return doc
    except Fault:
        raise
    except Exception:
        raise Fault("policy_unavailable", "Cannot validate installed policy") from None


@dataclass
class _Session:
    events: tuple[Doc, ...]
    state: Doc
    api: Any = None
    channel: Any = None
    facts: list[tuple[str, Doc]] = field(default_factory=list)
    sent: bool = False
    inventory: set[str] = field(default_factory=set)
    looks: dict[str, Doc] = field(default_factory=dict)  # Assets read side by side, each used once
    shot: Any = None  # One look at the live game serves every upload of a round
    index: tuple[int, dict[str, list[Doc]]] = (-1, {})

    def answers(self, ctx: Ctx, key: str) -> list[Doc]:
        """The receipts of one intent or of one resource, oldest first. Every record is read once, not once per question."""
        if self.index[0] != len(self.events):
            found: dict[str, list[Doc]] = {}
            for e in self.rows("Received", "Reconciled"):
                r = ctx.read("Receipt", e["body"])
                for name in {r["intent"], r["resource"]} - {None}:
                    found.setdefault(name, []).append(e)
            self.index = (len(self.events), found)
        return self.index[1].get(key, [])

    def rows(self, *names: str) -> Iterator[Doc]:
        return (e for e in self.events if e["type"] in names)

    def has(self, kind: str, sha: Hash) -> bool:
        return any(e["body"] == sha for e in self.rows(kind))

    def latest(self, name: str) -> Hash | None:
        return next((e["body"] for e in reversed(self.events) if e["type"] == name), None)


_active: ContextVar[_Session] = ContextVar("publisher")


def _replay(game: Path, run: str, now: Callable[[], datetime]) -> tuple[Any, _Session]:
    from journal import Journal
    log = Journal(game, run, now, readonly=True)
    state = log.replay()
    events = tuple(log._history.events)
    _require(events and events[0]["type"] == "Admitted" and state["run"] == run
             and state["sequence"] == events[-1]["seq"] and state["stop"] is None, "run_inactive")
    head = _json(safe(game, "loop/head.json").read_bytes())
    _require(head == {"seq": state["sequence"], "sha": _hash(canonical(events[-1]))},
             "checkpoint_unflushed")
    return log, _Session(events, state)


def _origin(ctx: Ctx, sha: Hash, kind: str, role: str) -> None:
    s = _active.get()
    for event in s.rows("Reported"):
        result = ctx.read("Result", event["body"])
        if result["data"] != sha or result["kind"] != kind or result["role"] != role:
            continue
        route = ctx.read("Route", result["route"])
        if (s.has("Exited", result["route"]) and route["verified"] and route["exit"] == 0
                and route["job"] == result["job"] == event["job"] and route["attestation"]
                and route["model"] in (ASTRA, OPUS) and route["effort"] in EFFORTS):
            ctx.raw(route["attestation"])
            return
    raise Fault("decision_origin", "Missing committed result")


def _files(ctx: Ctx, sha: Hash) -> dict[str, Hash]:
    files = ctx.read("Manifest", sha)["files"]
    result = {}
    for f in files:
        raw = ctx.raw(f["sha"])
        _require(len(raw) == f["bytes"] and _hash(raw) == f["sha"], "manifest_bytes")
        _require(f["path"].casefold() not in result, "manifest_duplicate")
        result[f["path"].casefold()] = f["sha"]
    return result


def _receipts(ctx: Ctx, digest: Hash, *, final: bool = False) -> Iterator[tuple[Hash, Doc]]:
    for e in _active.get().answers(ctx, digest):
        r = ctx.read("Receipt", e["body"])
        if r["intent"] == digest and (e["type"] == "Reconciled" or not final):
            _require(r["key"] == ctx.read("Intent", digest)["key"], "receipt_key")
            yield e["body"], r


def _binding(ctx: Ctx) -> Hash:
    hits = []
    for e in _active.get().rows("IntentSaved"):
        i = ctx.read("Intent", e["body"])
        if i["op"] == "create" and i["run"] == ctx.run:
            hits.extend(h for h, r in _receipts(ctx, e["body"], final=True) if r["status"] == "applied")
    _require(bool(hits), "no_creation_proof")
    return hits[-1]


def _target(ctx: Ctx, digest: Hash) -> Doc:
    s = _active.get()
    t = ctx.read("Target", digest)
    _require(t["owner"] == _OWNER and not {t["root"], t["universe"]} & _OLD, "foreign_target")
    r = ctx.read("Receipt", _binding(ctx))
    _require(r["operation"] == f"universes/{t['universe']}/places/{t['root']}"
             and r["resource"] == t["universe"] and s.has("Inspected", digest), "target_unbound")
    return t


def _owner_approval(ctx: Ctx, target: Doc, *, dossier=None, catalog=None) -> Doc:
    """Independent replay gate, including at the boundary of the one-shot child."""
    s = _active.get()
    h = s.state.get("approval")
    _require(h and s.latest("OwnerApproved") == h and s.latest("Drafted") == s.state.get("draft"),
             "owner_approval_required")
    event = next(e for e in reversed(s.events) if e["type"] == "OwnerApproved")
    _require(event["actor"] == "supervisor" and event["job"] is None and not event["fence"],
             "owner_approval_origin")
    frozen = ctx.read("ReleaseDraft", s.state["draft"])
    private = ctx.read("Target", frozen["target"])
    d = ctx.read("Dossier", frozen["dossier"])
    _require(ctx.read("OwnerApproval", h) == draft.approval(frozen, s.state["draft"], _OWNER)
             and frozen["run"] == ctx.run == s.state["run"] and private["visibility"] == "private"
             and frozen["build"] == s.state["candidate"] == d["build"] and frozen["target"] == d["target"]
             and frozen["version"] == private["version"] and _hash(ctx.raw(frozen["digest"])) == frozen["digest"]
             and all(private[k] == target[k] for k in ("owner", "universe", "root", "version", "settings", "permissions"))
             and (dossier is None or dossier == frozen["dossier"])
             and (catalog is None or catalog == d["commerce"]), "owner_approval_scope")
    return frozen


def _authorize(ctx: Ctx, i: Doc, *, saved: Hash | None = None) -> None:
    s = _active.get()
    run = draft.active_run(ctx.read("Run", s.events[0]["body"]), s.state)
    policy = grant(_POLICY, run["policy"])
    op = i["op"]
    effect = ctx.read("Effect", i["payload"])
    _require(op == effect["op"] and op in policy["actions"] and i["policy"] == _PIN
             and i["owner"] == policy["owner"] and i["run"] == ctx.run == s.state["run"],
             "intent_scope")
    _require(ctx.now() < datetime.fromisoformat(i["expires"]) <= datetime.fromisoformat(run["deadline"]),
             "intent_expired")
    _require(s.latest("Decided") == i["decision"], "decision_stale")
    _origin(ctx, i["decision"], "Decision", "director")
    d = ctx.read("Decision", i["decision"])
    _require((i["target"] is None) == (op == "create"), "target_required")
    target = _target(ctx, i["target"]) if i["target"] else {}
    _require(s.state["target"] == i["target"] and i["prior"] == target.get("version"), "target_stale")
    action = _ACTION.get(op, "approve_stage")
    if op == "test" and target["visibility"] == "public":
        action = "approve_public"
    _require(d["action"] == action and d["build"] == i["build"], "decision_scope")
    if op != "test":
        _require(d["target"] == i["target"], "decision_target")
    if target:
        _require(target["visibility"] == ("public" if op == "sale" or
                 (op == "test" and action == "approve_public") else "private"), "exposure_changed")
    if action in ("approve_public", "approve_sale"):
        _owner_approval(ctx, target, dossier=effect.get("dossier"), catalog=effect.get("catalog"))
    if action != "approve_stage":
        _require(i["build"] and s.has("Built", i["build"]) and
                 s.state["candidate"] == i["build"], "build_stale")
    specific = ((op in ("publish", "test") and d["subject"] == i["build"])
                or (op in ("declaration", "audience") and d["subject"] == effect["dossier"]
                    and i["payload"] in d["evidence"])
                or (op == "sale" and d["subject"] == effect["catalog"] and i["payload"] in d["evidence"]))
    if not specific and d["subject"] != i["payload"]:
        files = _files(ctx, d["subject"])
        if op == "test":
            _require(effect["suite"] in files.values(), "suite_unapproved")
        else:
            _require(files.get(i["logical"].casefold() + ".json") == i["payload"], "effect_unapproved")
    if op == "test":
        approved = _target(ctx, d["target"])
        build = ctx.read("Build", i["build"])
        _require(build["suite"] == effect["suite"] and effect["version"] == target["version"]
                 and all(approved[k] == target[k] for k in ("universe", "root", "settings", "permissions")),
                 "test_scope")
        published = [r for ev in s.rows("Reconciled") if
                     (r := ctx.read("Receipt", ev["body"]))["status"] == "applied" and
                     (issued := ctx.read("Intent", r["intent"]))["op"] == "publish" and
                     issued["run"] == ctx.run and issued["build"] == i["build"] and
                     r["version"] == effect["version"]]
        _require(len(published) == 1 and
                 _target(ctx, published[0]["target"])["version"] == effect["version"], "test_unpublished")
    if op == "publish":
        build = ctx.read("Build", i["build"])
        _require(build["clean"]["sha"] == effect["clean"], "clean_mismatch")
    key = [ctx.run, _OWNER, op, i["logical"], target.get("universe"), target.get("root"),
           i["prior"], i["payload"]]
    _require(i["key"] == _hash(canonical(key)), "intent_key")
    previous = 0
    for e in s.rows("IntentSaved"):
        if e["body"] == saved:
            _require(e["actor"] == "supervisor" and not e["job"] and e["fence"] == 0, "intent_actor")
            continue
        old = ctx.read("Intent", e["body"])
        if saved and e["body"] in s.state["pending"]:  # Another upload of the same round
            _require(op == old["op"] == "asset" and i["logical"] != old["logical"] and
                     ctx.read("Effect", old["payload"])["input"] != effect["input"], "effect_pending")
            continue
        final = list(_receipts(ctx, e["body"], final=True))
        _require(final and final[-1][1]["status"] in ("applied", "absent", "rejected"), "effect_pending")
        if old["op"] != op:
            continue
        prior = ctx.read("Effect", old["payload"])
        same = (op == "create" or i["logical"] == old["logical"]
                # A version that only changes store pictures has the same place file. Each build is published once.
                or old["payload"] == i["payload"] and op != "publish"
                or op in ("sale", "catalog_off") and prior["item"] == effect["item"]
                or op == "asset" and prior["input"] == effect["input"] and is_open(prior) >= is_open(effect)
                or op == "test" and prior["nonce"] == effect["nonce"])
        if same:
            last = final[-1][1]
            # Setting a value to what it should be can be sent again. A second upload or publish cannot.
            _require(last["status"] == "absent" or op in ("configure", "listing") and last["status"] == "rejected" or (last["status"] == "rejected" and
                     last["reason"] == "authorization_denied"), "effect_applied")
            previous += 1
    _require(i["attempt"] == previous + 1, "attempt_sequence")
    if saved:
        _require(saved in s.state["pending"] and s.latest("IntentSaved") == s.state["pending"][-1] and
                 not list(_receipts(ctx, saved)), "intent_consumed")


def intent(ctx: Ctx, op: str, logical: str, effect: Doc, decision: Hash,
           target: Hash | None, build: Hash | None, attempt: int) -> Doc:
    """Arm just this process for a first send, subject to a subsequent durable commit."""
    ctx.pulse()
    s = _active.get(None)
    if not s and hasattr(ctx.read,"events") and ctx.read.log.run==ctx.run:
        s = _Session(tuple(ctx.read.events),ctx.read.state)
    if not s:
        s = _replay(ctx.game, ctx.run, ctx.now)[1]
    token = _active.set(s)
    try:
        validate("Effect", effect)
        run = draft.active_run(ctx.read("Run", s.events[0]["body"]), s.state)
        t = ctx.read("Target", target) if target else {}
        payload = ctx.put("Effect", effect)
        fields = [ctx.run, _OWNER, op, logical, t.get("universe"), t.get("root"), t.get("version"), payload]
        deadline = min(datetime.fromisoformat(run["deadline"]), ctx.now() + timedelta(minutes=15))
        i = validate("Intent", dict(key=_hash(canonical(fields)), op=op, logical=logical, target=target,
                    prior=t.get("version"), owner=_OWNER, payload=payload, decision=decision, build=build,
                    policy=_PIN, attempt=attempt, run=ctx.run, expires=_time(deadline),
                    expected=f"{op} confirmed by independent read-back of approved effect {payload}"))
        _authorize(ctx, i)
        _armed.add((ctx.game, ctx.run, _hash(canonical(i))))
        return i
    finally:
        _active.reset(token)


def is_open(asset: Doc) -> bool:
    """Roblox takes only Open Use images as a game's icon or store pictures. Everything else stays restricted."""
    return asset["assetType"] == "Image" and asset["name"].startswith(("listing thumb-", "listing store-icon"))


def _receipt(ctx: Ctx, digest: Hash, status: str, reason: str, *, operation: str | None = None,
             resource: str | None = None, version: str | None = None, target: Hash | None = None,
             proof: tuple[Hash, ...] = ()) -> Doc:
    i = ctx.read("Intent", digest)
    return validate("Receipt", dict(intent=digest, key=i["key"], status=status, reason=reason,
                    at=_time(ctx.now()), operation=operation, resource=resource, version=version,
                    target=target, proof=list(proof)))


def _clean_env() -> dict[str, str]:
    return {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ}


def _credential() -> str:
    """Only reachable in the isolated API child. Never evaluate a profile."""
    _require(__name__ == "__main__" and sys.flags.isolated and sys.argv[1:] == ["--child"],
             "publisher_only")
    home = host.profile()
    export = re.compile(r"""^\s*export\s+PT_PAT=(['"]?)([A-Za-z0-9._+/=-]+)\1\s*$""")
    cli = [r"C:\Program Files\nodejs\node.exe", str(home / "Documents/code/pw-manager/dist/cli.js")]
    try:
        with (home / ".bashrc").open(encoding="utf8") as stream:
            matches = [m[2] for line in stream if (m := export.fullmatch(line))]
    except FileNotFoundError:
        matches = []
    # A PC that has no vault at all has only the file. If any part of a vault is there, it must answer.
    alone = not matches and not Path(cli[1]).exists()
    _require(alone or len(matches) == 1, "vault_auth_unavailable")
    env = dict(_clean_env(), USERPROFILE=str(home), PT_PAT="".join(matches),
               APPDATA=str(home / "AppData/Roaming"), LOCALAPPDATA=str(home / "AppData/Local"))

    def vault(*args: str) -> bytes:
        p = subprocess.run([*cli, *args], env=env, cwd=_HOME, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        _require(p.returncode == 0 and len(p.stdout) <= _LINE, "vault_unavailable")
        return p.stdout

    key = "roblox-open-cloud-" + _OWNER
    # pw-manager/src/cli.ts printEntries emits a pretty-printed JSON array.
    record = None if alone else _vault_id(vault("list", "--agent"), key)
    if record is None:
        # Only an authenticated, unambiguous miss permits the installed fallback.
        # The isolated child does not inherit LOCALAPPDATA.
        import win32crypt
        try:
            path = safe(home / "AppData/Local", _DPAPI_ON_VAULT_MISS)
            _require(_user_owned(path) and 0 < path.stat().st_size <= 65536, "dpapi_file")
            value = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1].decode("ascii")
            _require(re.fullmatch(r"[!-~]{12,8192}", value), "dpapi_invalid")
            return value
        except Exception:
            raise Fault("dpapi_unavailable", "Publishing credential unavailable") from None
    data = _json(vault("show", record, "--json"))
    _require(data.get("key") == key and data.get("uuid") == record and isinstance(data.get("password"), str) and
             re.fullmatch(r"[!-~]{12,8192}", data["password"]), "vault_record_invalid")
    return data["password"]


def _vault_id(listing: bytes, key: str) -> str | None:
    try:
        from contracts import _loads
        rows = _loads(listing)
        _require(isinstance(rows, list) and all(isinstance(r, dict) and isinstance(r.get("key"), str)
                 and isinstance(r.get("type"), str) and isinstance(r.get("uuid"), str) for r in rows),
                 "vault_record_invalid")
        matches = [r for r in rows if r["key"] == key]
        if not matches:
            return None
        _require(len(matches) == 1, "vault_record_ambiguous")
        _require(matches[0]["type"] != "credit-card", "vault_record_invalid")
        return str(uuid.UUID(matches[0]["uuid"]))
    except (ValueError, AttributeError, KeyError, TypeError):
        raise Fault("vault_record_invalid", "Malformed vault metadata") from None


def _request(run: str, verb: str, refs: dict[str, Hash]) -> Doc:
    _require(verb in _REFS and isinstance(refs, dict), "verb")
    opt = {"eligibility": {"target"}, "verify": {"publicProof"}}.get(verb, set())
    _require(set(_REFS[verb]) <= refs.keys() <= set(_REFS[verb]) | opt, "refs")
    validate("Id", run)
    for digest in refs.values():
        validate("Hash", digest)
    return dict(v=1, run=run, verb=verb, refs=refs)


def _send_binding(history):
    dispatch = next((e for e in reversed(history.events) if e["type"]=="Dispatched"),None)
    _require(dispatch and history.state["generation"]==dispatch["seq"],"dispatch_inactive")
    return dict(fence=dispatch["seq"],job=dispatch["body"])


def _permit_name(run: str, digest: Hash) -> str:
    return "Local\\RobloxGameLoop-" + _hash(canonical([run, digest]))


@contextmanager
def _permit(run: str, digest: Hash | None) -> Iterator[None]:
    """Only the living parent can arm the child. Never re-signal an existing permit."""
    if digest is None:
        yield
        return
    import win32api
    import win32event
    import winerror
    event = win32event.CreateEvent(None, False, True, _permit_name(run, digest))
    try:
        _require(win32api.GetLastError() != winerror.ERROR_ALREADY_EXISTS, "send_already_armed")
        yield
    finally:
        event.Close()


def _claim(run: str, digest: Hash) -> None:
    import win32event
    try:
        event = win32event.OpenEvent(0x00100000, False, _permit_name(run, digest))  # SYNCHRONIZE
        try:
            _require(win32event.WaitForSingleObject(event, 0) == win32event.WAIT_OBJECT_0, "send_not_armed")
        finally:
            event.Close()
    except Exception:
        raise Fault("send_not_armed", "Missing or consumed publisher permit") from None


class _ScopeProbe:
    """Observe the same introspection used by cloud._identity, including on scope denial."""

    def __init__(self, api: Any):
        self.api = api
        self.access: Doc | None = None
        self.eligible: set[str] = set()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.api, name)

    def identity(self) -> Doc:
        from release import cloud
        principal = self.api.identity()
        owner = cloud._rid(principal.get("authorizedUserId"))
        expiry = cloud._key_expiry(principal)
        granted, restricted, eligible = set(), set(), set()
        rows = principal.get("scopes")
        _require(isinstance(rows, list) and len(rows) <= 4096, "scope_invalid")
        for row in rows:
            _require(isinstance(row, dict), "scope_invalid")
            name, actions = row.get("name"), row.get("operations")
            _require(isinstance(actions, list) and actions and all(
                isinstance(part, str) and re.fullmatch(r"[a-z][a-z0-9._-]{0,127}", part)
                for part in (name, *actions)), "scope_invalid")
            scopes = {name + ":" + action for action in actions}
            granted.update(scopes)
            for field in ("userIds", "groupIds", "universeIds"):
                ids = row.get(field, [])
                _require(isinstance(ids, list) and all(x == "*" or cloud._rid(x) for x in ids), "scope_invalid")
            # Match the adapter's target rules. Never retain resource lists.
            if "universeIds" in row and "*" not in row["universeIds"]:
                restricted.update(scopes)
            if name == "asset":
                allowed = bool({"*", _OWNER}.intersection(map(str, row.get("userIds", ()))))
            elif name in ("asset-permissions", "legacy-universe") and "universeIds" not in row:
                allowed = not any(k in row for k in ("userIds", "groupIds", "universeDatastores"))
            else:
                allowed = "*" in row.get("universeIds", ())
            if allowed:
                eligible.update(scopes)
        self.eligible = eligible
        self.access = dict(ownerMatch=owner == _OWNER, expirationTimeUtc=_time(expiry) if expiry else None,
                           scopes=sorted(granted), restrictedScopes=sorted(restricted - eligible))
        return principal


def _publisher_preflight(ctx: Ctx) -> tuple[tuple[Doc, ...], Doc]:
    from release import cloud
    session = _active.get()
    probe = _ScopeProbe(session.api)
    if probe.api is not None:
        session.api = probe
    try:
        caps = cloud._preflight(ctx)
    finally:
        session.api = probe.api
    passed = {c["id"] for c in caps if c["result"] == "pass"}
    access = dict(probe.access or {}, newUniverses={"creator", "catalog_read"} <= passed)
    # Per-operation scope coverage is diagnostic. The full creator gate still
    # applies before every API write, including when a single scope is present.
    catalog = {"game-pass:read", "developer-product:read"}
    if probe.access:
        access["missingRequired"] = sorted((cloud._REQUIRED | catalog) - probe.eligible)
    requirements = {
        "create": {"universe:write"},
        "configure": {"universe:write", "universe.place:write"},
        "asset": {"asset:read", "asset:write"},
        "grant_use": {"asset-permissions:write"},
        "listing": {"asset:read", "asset:write"},
        "catalog_off": catalog,
        "publish": {"universe-places:write"},
        "test": {cloud._LUA + ":read", cloud._LUA + ":write"},
        "declaration": None, "audience": None, "sale": catalog,
    }
    creator = next(c for c in caps if c["id"] == "creator")
    valid = creator["result"] == "pass" or creator["note"] == "scope_missing"
    operations = {}
    for op, scopes in requirements.items():
        if scopes is None:
            operations[op] = dict(result="unknown", note="Separate Creator Hub eligibility required")
            continue
        if not probe.access:
            operations[op] = dict(result="unknown", note=creator["note"])
            continue
        missing = scopes - probe.eligible
        if op in ("catalog_off", "sale"):
            writes = {"game-pass:write", "developer-product:write"}
            if not writes & probe.eligible:
                missing.update(writes)
        row = dict(result="pass" if valid and not missing else "fail", missing=sorted(missing))
        if op in ("catalog_off", "sale"):
            row["kinds"] = [kind for kind in ("game-pass", "developer-product")
                            if row["result"] == "pass" and kind + ":write" in probe.eligible]
        if not valid:
            row["note"] = creator["note"]
        if op in ("create", "publish") and missing:
            scope = next(iter(missing))
            action = "extend" if scope in access["scopes"] else "add"
            row["fix"] = f"In Creator Hub, {action} {scope} for all experiences."
        operations[op] = row
    access["operations"] = operations
    return caps, access


def _round(ctx: Ctx, refs: dict[str, Hash], state: Doc | None = None) -> list[Hash]:
    """The saved uploads that go together with this one, or only this one."""
    pending = (state or {}).get("pending") or []
    return list(pending) if refs["intent"] in pending else [refs["intent"]]


def _dispatch(ctx: Ctx, verb: str, refs: dict[str, Hash]) -> tuple[tuple[str, Doc], ...]:
    from release import cloud, launch
    s = _active.get()
    _request(ctx.run, verb, refs)
    s.facts.clear()
    if verb in ("preflight", "eligibility"):
        if "target" in refs:
            _target(ctx, refs["target"])
        proof = dict(publisher=1, policy=_PIN,
                     files=[_hash(Path(m).read_bytes()) for m in (__file__, cloud.__file__, launch.__file__)])
        if verb == "preflight":
            caps, proof["access"] = _publisher_preflight(ctx)
        else:
            caps = launch.eligibility(ctx, refs.get("target"))
        environment = ctx.blob(_evidence(proof))
        result = dict(host="publisher", environment=environment, capabilities=list(caps))
    elif verb=="proposal":
        result=launch.proposal(ctx,refs["dossier"])
    elif verb == "inspect":
        result = cloud.inspect(ctx, refs["binding"])
    elif verb == "catalog":
        result = launch.catalog(ctx, refs["target"])
    elif verb in ("send", "reconcile"):
        together = _round(ctx, refs, s.state)
        if len(together) > 1:
            rows = (cloud.send_round if verb == "send" else cloud.reconcile_round)(ctx, together)
            return (*((_EVENTS[verb][0], r) for r in rows), *s.facts)
        result = getattr(cloud, verb)(ctx, refs["intent"])
    else:
        tests = tuple(_files(ctx, refs["tests"]).values())
        v = cloud.verify(ctx, refs["intent"], refs["receipt"], tests, refs.get("publicProof"))
        return (("Inspected", ctx.read("Target", v["target"])), ("Verified", v))
    return ((_EVENTS[verb][0], result), *s.facts)


def _admitted(run: str) -> Path:
    if re.fullmatch("commission-[a-f0-9]{24}",run):
        return safe(_HOME/".runs",run)
    games = []
    for game in _ROOT.iterdir():
        if game.name in {"resources", "collect-the-fallen-stars"} or not re.fullmatch("[a-z0-9-]+", game.name):
            continue
        try:
            path = safe(_ROOT, game.name + "/loop/events.jsonl")
        except Fault:
            continue
        with path.open("rb") as f:
            line = f.readline(_LINE + 1)
        if line and len(line) <= _LINE and _json(line).get("run") == run:
            games.append(game)
    _require(len(games) == 1, "admission_unbound")
    return games[0]


def _job(ctx: Ctx, verb: str, refs: dict[str, Hash]) -> Doc | None:
    s = _active.get()
    if verb in ("preflight", "eligibility") and not refs:
        return None
    dispatch = next((e for e in reversed(s.events) if e["type"] == "Dispatched"), None)
    _require(dispatch and dispatch["seq"] == s.state["generation"] and
             not any(e["seq"] > dispatch["seq"] for e in s.rows("Exited")), "dispatch_inactive")
    job = ctx.read("Job", dispatch["body"])
    _require(job["task"]["role"] == "publisher" and job["task"]["objective"] == verb and job["sandbox"] == "T" and
             job["output"] == job["model"] == job["effort"] == "none" and
             job["id"] == dispatch["job"], "publisher_dispatch")
    packet = _files(ctx, job["packet"])
    _require(packet == {"refs.json": _hash(canonical(refs))}, "publisher_packet")
    if verb == "send":
        saved = next((e for e in s.rows("IntentSaved") if e["body"] == refs["intent"]), None)
        _require(saved and saved["seq"] < dispatch["seq"] and
                 not any(saved["seq"] < e["seq"] < dispatch["seq"]
                                   for e in s.rows("Dispatched")), "intent_unflushed")
        for h in _round(ctx, refs, s.state):
            _authorize(ctx, ctx.read("Intent", h), saved=h)
    return job


def _serve(req: Doc) -> bytes:
    from release.cloud import _API
    expected = _request(req["run"],req["verb"],req["refs"])
    if req["verb"]=="send" and not req["run"].startswith("commission-"):
        expected.update(v=2,binding=req.get("binding"))
    _require(type(req["v"]) is int and req == expected,"request")
    run, verb, refs = req["run"], req["verb"], req["refs"]
    now = lambda: datetime.now(UTC)
    if run.startswith("commission-"):
        _require(verb in ("preflight","eligibility") and not refs,"commission_read_only")
    game = _admitted(run)
    log, session = _replay(game, run, now)
    _active.set(session)
    admission = log.read("Run", session.events[0]["body"])
    _require(admission["game"] == game.name, "game_mismatch")
    grant(_POLICY, admission["policy"])
    objects: dict[Hash, tuple[str, bytes]] = {}

    def store(kind: str, data: bytes) -> Hash:
        h = _hash(data)
        objects[h] = (kind, data)
        return h

    def pulse() -> None:
        head = _json(safe(game, "loop/head.json").read_bytes())
        _require(head == dict(seq=session.state["sequence"], sha=session.state["head"]), "dispatch_changed")
        if job:
            _require(now() < datetime.fromisoformat(job["deadline"]), "dispatch_expired")

    def deny(*args: Any) -> Hash:
        raise Fault("child_emit", "No direct journal writes")

    job = None
    ctx = Ctx(game, _HOME, run, now,
              # The replay has checked these already. A copy keeps its record of them unchanged.
              lambda k, h: validate(k, _json(objects[h][1])) if h in objects else deepcopy(log._history(k, h)),
              lambda h: objects[h][1] if h in objects else log.raw(h),
              lambda k, d: store(k, canonical(validate(k, d))),
              lambda b: store("Bytes", b), pulse, deny)
    job = _job(ctx, verb, refs)
    pulse()
    if verb == "send":
        _require(req["binding"]==_send_binding(session),"publisher_fence")
        _claim(run, _hash(canonical(req)))
    ui = ("intent" in refs and verb in ("send", "reconcile") and
          ctx.read("Intent", refs["intent"])["op"] in ("declaration", "audience"))
    if session.state.get("approval"):
        from release.hub import CodexHub
        frozen = _owner_approval(ctx, _target(ctx, session.state["target"]))
        session.channel = CodexHub(ctx, frozen)
    secret = None
    if not ui and verb not in ("eligibility","proposal"):
        try:
            secret = _credential()
        except Exception:
            if verb != "preflight":
                raise Fault("vault_unavailable", "Credential unavailable") from None
        if secret:
            session.api = _API(secret)
            if session.channel:
                session.api.reach = session.channel.reach
                session.api.effective = session.channel.effective
    try:
        events = _dispatch(ctx, verb, refs)
    finally:
        session.api = None
    frames = []
    for h, (kind, data) in objects.items():
        _require(not secret or secret.encode() not in data, "unsafe_evidence")
        if verb == "proposal" and kind == "Bytes":
            kind = "Screen"
        frames.append(dict(type="object", kind=kind, sha=h, data=base64.b64encode(data).decode("ascii")))
    for name, body in events:
        validate(_TYPES[name], body)
        frames.append(dict(type="event", name=name, body=body))
    frames.append(dict(type="end", ok=True, code="ok"))
    lines = [canonical(f) + b"\n" for f in frames]
    _require(all(len(line) <= _LINE for line in lines) and sum(map(len, lines)) <= _TOTAL, "ipc_size")
    output = b"".join(lines)
    _require(not secret or secret.encode() not in output, "unsafe_reply")
    return output


def _child() -> int:
    try:
        line = sys.stdin.buffer.readline(_LINE + 1)
        _require(0 < len(line) <= _LINE and line.endswith(b"\n") and not sys.stdin.buffer.read(1), "ipc")
        out = _serve(_json(line))
        code = 0
    except Fault as exc:
        session = _active.get(None)
        code = 5 if session and session.sent else 2
        out = canonical(dict(type="end", ok=False, code=exc.code if code == 2 else "publisher_protocol")) + b"\n"
    except BaseException:
        out = canonical(dict(type="end", ok=False, code="publisher_protocol")) + b"\n"
        code = 5
    sys.stdout.buffer.write(out)
    return code


def _exchange(ctx: Ctx, data: bytes) -> tuple[int, bytes]:
    _require(Path(sys.executable).resolve() == _PYTHON and len(data) <= _LINE, "publisher_installation")
    with subprocess.Popen([str(_PYTHON), "-I", "-B", str(_HOME / "release/broker.py"), "--child"],
                          cwd=_HOME, env=_clean_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW) as p:
        deadline = time.monotonic() + 240
        chunk = data
        try:
            while True:
                ctx.pulse()
                _require(time.monotonic() < deadline, "publisher_timeout")
                try:
                    output, _ = p.communicate(input=chunk, timeout=0.4)
                    return p.returncode, output
                except subprocess.TimeoutExpired:
                    chunk = None
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()


def _import(ctx: Ctx, verb: str, refs: dict[str, Hash], status: int, data: bytes,
            together: list[Hash] | None = None) -> tuple[tuple[str, Doc], ...]:
    _require(len(data) <= _TOTAL and data.endswith(b"\n"), "ipc_incomplete")
    frames = []
    for line in data.splitlines():
        _require(len(line) < _LINE, "ipc_size")
        frames.append(_json(line))
    end = frames.pop()
    _require(set(end) == {"type", "ok", "code"} and end["type"] == "end", "ipc_incomplete")
    if status == 2 and not frames and end["ok"] is False:
        validate("Id", end["code"])
        raise Fault(end["code"], "Publisher denied operation")
    _require(status == 0 and end["ok"] is True and end["code"] == "ok", "ipc_exit")
    staged = {}
    events = []
    for f in frames:
        if f["type"] == "object":
            _require(not events and set(f) == {"type", "kind", "sha", "data"}, "ipc_order")
            raw = base64.b64decode(f["data"], validate=True)
            _require(_hash(raw) == f["sha"] and f["sha"] not in staged, "ipc_digest")
            types = {"Effect", "Screen"} if verb == "proposal" else {"Target", "Catalog", "Check", "Manifest", "Bytes"}
            _require(f["kind"] in types, "ipc_kind")
            if f["kind"] == "Screen":
                from release.launch import screen
                _require(canonical(screen(_json(raw))) == raw, "ipc_screen")
            elif f["kind"] == "Bytes":
                _proof(raw)
            else:
                doc = _json(raw)
                _require(canonical(doc) == raw, "ipc_evidence")
                validate(f["kind"], doc)
            staged[f["sha"]] = (f["kind"], raw)
        else:
            _require(f["type"] == "event" and set(f) == {"type", "name", "body"}
                     and f["name"] in _TYPES, "ipc_frame")
            events.append((f["name"], validate(_TYPES[f["name"]], f["body"])))
    names = tuple(n for n, _ in events)
    if verb in ("send", "reconcile"):
        together = together or [refs.get("intent")]
        _require(names[:len(together)] == _EVENTS[verb] * len(together), "ipc_facts")
        for h, (_, record) in zip(together[1:], events[1:]):
            _require(record["intent"] == h and record["key"] == ctx.read("Intent", h)["key"], "ipc_binding")
        names = names[len(together)-1:]
    _require(names == _EVENTS[verb] or verb == "reconcile" and names[:1] == ("Reconciled",)
             and names[1:] == tuple(k for k in ("Inspected", "CatalogRead", "Measured") if k in names),
             "ipc_facts")
    if verb in ("send", "reconcile", "verify"):
        record = events[verb == "verify"][1]
        _require(record["intent"] == refs["intent"], "ipc_binding")
        if verb == "verify":
            _require(record["receipt"] == refs["receipt"] and record["target"] == _hash(canonical(events[0][1])),
                     "ipc_verification")
        else:
            _require(record["key"] == ctx.read("Intent", refs["intent"])["key"], "ipc_key")
    for sha, (kind, raw) in staged.items():
        h = ctx.blob(raw) if kind in ("Bytes", "Screen") else ctx.put(kind, _json(raw))
        _require(h == sha, "ipc_import")
    return tuple(events)


def call(ctx: Ctx, verb: str, refs: dict[str, Hash]) -> tuple[tuple[str, Doc], ...]:
    """The supervisor must append this batch before requesting another operation."""
    request = _request(ctx.run, verb, refs)
    ctx.pulse()
    together = _round(ctx, refs, getattr(ctx.read, "state", None)) if "intent" in refs else []
    if verb == "send":
        tickets = {(ctx.game, ctx.run, h) for h in together}
        _require(tickets <= _armed, "send_not_armed")
        _armed.difference_update(tickets)
        grant(_POLICY, _PIN)
    try:
        if verb=="send":
            request.update(v=2,binding=_send_binding(ctx.read))
        data=canonical(request)
        with _permit(ctx.run, _hash(data) if verb=="send" else None):
            status, output = _exchange(ctx, data+b"\n")
        if status == 2:
            # Only a complete pre-send denial is definitive.
            end = _json(output)
            if (end.get("type") == "end" and end.get("ok") is False and
                    set(end) == {"type", "ok", "code"} and output == canonical(end) + b"\n"):
                validate("Id", end["code"])
                raise _PreSend(end["code"], "Publisher denied operation")
        return _import(ctx, verb, refs, status, output, together)
    except _PreSend:
        raise
    except Exception as exc:
        if verb == "send":
            return tuple(("Received", _receipt(ctx, h, "uncertain", "publisher_reply_lost")) for h in together)
        if isinstance(exc, Fault):
            raise
        raise Fault("publisher_protocol", "Incomplete publisher reply") from None


class _PreSend(Fault):
    pass


if __name__ == "__main__":
    if sys.argv[1:] != ["--child"] or not sys.flags.isolated:
        sys.exit(5)
    sys.exit(_child())
