"""Single writer, immutable objects and a checkpointed JSONL chain. See design/V1_PLAN.md."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import secrets
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from contracts import (_ordinary, _GRANT, Clock, Doc, Fault, Hash, Read, _DEFS, _clean, _component,
                       _loads, _require, _settled, _sha, canonical, safe, validate)

_BODY = dict(zip(_DEFS["Event"]["properties"]["type"]["enum"],
                 "Run Preflight Job Route Result Manifest Build Check Capture Decision Issue "
                 "Move Wait Intent Receipt Receipt Verification Closure Stop Spend Target "
                 "Challenge Trial Catalog Choice Completion ReleaseDraft OwnerApproval OwnerRevision Repair".split(), strict=True))


def _time(now: datetime) -> str:
    _require(now.tzinfo is not None, "clock")
    return now.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _flush(file: BinaryIO) -> None:
    file.flush()
    os.fsync(file.fileno())


def _atomic(path: Path, data: bytes) -> None:
    temp = path.with_name("tmp-" + secrets.token_hex(16))
    try:
        with temp.open("xb") as f:
            f.write(data)
            _flush(f)
        _settled(lambda: os.replace(temp, path))
    finally:
        temp.unlink(missing_ok=True)


class _Lock:
    """Lock a byte outside the file data so concurrent status can still read."""
    def __init__(self, path: Path):
        self.file = path.open("a+b")
        try:
            os.set_inheritable(self.file.fileno(), False)
            if os.name == "nt":
                import msvcrt
                self.file.seek(1 << 40)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise Fault("locked", "A writer already owns this run") from None

    def __enter__(self) -> _Lock:
        return self

    def __exit__(self, *exc: object) -> None:
        self.file.close()


# Check nested references independent of the reducer's use of individual fields.
_TYPED = {
    "Choice": dict(trial="Trial"), "Completion": dict(trial="Trial", checks="Check", captures="Capture"),
    "Run": dict(policy="Policy"), "Job": dict(packet="Manifest", spec="Spec", build="Build", base="Manifest"),
    "Result": dict(route="Route", files="Manifest"), "Plan": dict(pitch="Run", previous="Plan", research="Research"),
    "Spec": dict(previous="Spec", plan="Plan", base="Manifest", suites="Manifest"),
    "Build": dict(source="Manifest", spec="Spec", suite="Manifest", archive="Manifest", catalog="Catalog"),
    "Check": dict(build="Build"), "Capture": dict(build="Build", delta="Manifest"),
    "Play": dict(build="Build", spec="Spec", capture="Capture"), "Review": dict(build="Build", spec="Spec"),
    "Decision": dict(plan="Plan", spec="Spec", build="Build", target="Target"),
    "Dossier": dict(build="Build", target="Target", commerce="Catalog"),
    "Intent": dict(policy="Policy", decision="Decision", target="Target", payload="Effect", build="Build"),
    "Receipt": dict(intent="Intent", target="Target"),
    "Verification": dict(intent="Intent", receipt="Receipt", target="Target", build="Build",
                         tests="Check", catalog="Catalog"),
    "Closure": dict(spec="Spec", build="Build", accept="Decision", verification="Verification", snapshot="Manifest"),
    "Stop": dict(latest="Verification", pending="Intent", catalog="Catalog"),
    "Trial": dict(spec="Spec"), "Asset": dict(receipt="Receipt"), "Item": dict(receiptTests="Manifest"),
    "Answer": dict(reviewer="Review"),
    "ReleaseDraft": dict(previous="ReleaseDraft", build="Build", verification="Verification",
                         target="Target", dossier="Dossier"),
    "OwnerApproval": dict(draft="ReleaseDraft", build="Build", verification="Verification",
                          target="Target", dossier="Dossier"),
    "OwnerRevision": dict(draft="ReleaseDraft"),
}


def _refs(kind: str, body: Doc, read: Read, raw: Callable[[Hash], bytes]) -> None:
    targets = _TYPED.get(kind, {})
    if kind in ("Capture","Check") and body.get("build") and hasattr(read,"events"):
        tid=body.get("trial",body.get("runId"))
        if any(t["mode"]=="reference" and t["build"]==body["build"] and t["id"]==tid
               for e in reversed(read.events) if e["type"]=="Tried" for t in [read("Trial",e["body"])]):
            targets={**targets,"build":"Manifest"}
    if kind == "Trial":
        targets = {**targets, "build": "Manifest" if body["mode"] == "reference" else "Build"}
    elif kind == "Result":
        targets = {**targets, "data": body["kind"]}
    elif kind == "Manifest":
        names = set()
        for f in body["files"]:
            for name in f["path"].split("/"):
                _component(name)
            _require(f["path"].lower() not in names, "manifest_alias")
            names.add(f["path"].lower())
    elif kind == "File":
        _require(len(raw(body["sha"])) == body["bytes"], "file_size")
        return
    elif kind == "Effect":
        for k, v in body.items():
            if k in ("input", "rights", "suite", "listing", "clean", "screen", "catalog", "dossier"):
                raw(v)
        return

    def visit(schema: Doc, key: str, value: object) -> None:
        if value is None:
            return
        if "anyOf" in schema:
            visit(schema["anyOf"][0], key, value)
        elif "items" in schema:
            for item in value:
                visit(schema["items"], key, item)
        elif "$ref" in schema:
            typ = schema["$ref"].split("/")[-1]
            if typ == "Hash":
                if (kind, key) in {("Intent", "key"), ("Receipt", "key"), ("Challenge", "commitment"),
                                   ("Edit", "before")}:
                    return
                if key in targets:
                    read(targets[key], value)
                else:
                    raw(value)
            elif isinstance(value, dict):
                _refs(typ, value, read, raw)
    for key, field in _DEFS[kind].get("properties", {}).items():
        visit(field, key, body[key])


class _History:
    """Validated immutable prefix for the pure fold. Cache typed reads within one sweep only."""
    def __init__(self, journal: Journal):
        self.log = journal
        self.events: list[Doc] = []
        self.lines: dict[str, Doc] = {}
        self.docs: dict[tuple[str, str], Doc] = {}
        self.seen: set[tuple[str, str]] = set()
        self.state: Doc | None = None
        self.size = 0

    def __call__(self, kind: str, sha: str) -> Doc:
        if kind == "Event" and sha in self.lines:
            return self.lines[sha]
        key = (kind, sha)
        if key not in self.docs:
            doc = self.log.read(kind, sha)
            _require(key not in self.seen and len(self.seen) < 128, "object_cycle")
            self.seen.add(key)
            try:
                _refs(kind, doc, self, self.log.raw)
            finally:
                self.seen.remove(key)
            self.docs[key] = doc
        return self.docs[key]

    def fold(self, event: Doc) -> Doc:
        from machine import reduce
        _require(event["run"] == self.log.run, "wrong_run")
        _require(not self.events or datetime.fromisoformat(event["at"]) >=
                 datetime.fromisoformat(self.events[-1]["at"]), "clock_rollback")
        return reduce(self.state, event, self)

    def advance(self, event: Doc, state: Doc, size: int) -> None:
        self.events.append(event)
        self.lines[state["head"]] = event
        self.state = state
        self.size += size


def _code() -> str:
    """The rules that checked a history. Other rules check it again from the start."""
    home, h = Path(__file__).parent, hashlib.sha256()
    for path in sorted([*home.glob("*.py"), *home.glob("release/*.py"), *home.glob("schemas/*"), *home.glob("policy/*")]):
        if path.is_file():
            h.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


class _Checked:
    """A long history that was checked once, kept beside the installed Python. Only the entries after it are checked again.
    It counts only for the very same bytes under the very same rules, and anything unreadable about it means a full check."""
    LEAST = 500  # New entries that make it worth writing again

    def __init__(self, run: str):
        base = Path(sys.prefix).parent
        self.path = base/"history"/(run + ".json.gz") if base.name == "RobloxGameLoop" else None
        self.count = 0

    def load(self, hist: _History, path: Path) -> None:
        if not self.path or not self.path.is_file():
            return
        try:
            kept = json.loads(gzip.decompress(self.path.read_bytes()))
            with path.open("rb") as file:
                data = file.read(kept["size"])
            if kept["code"] != _code() or len(data) != kept["size"] or _sha(data) != kept["sha"]:
                return
            lines = data.splitlines()
            events, docs = [json.loads(line) for line in lines], {(k, h): d for k, h, d in kept["docs"]}
            names = {_sha(line): event for line, event in zip(lines, events, strict=True)}
            if events[-1]["seq"] != len(events) or list(names)[-1] != kept["state"]["head"]:
                return
        except (OSError, ValueError, KeyError, IndexError, TypeError, EOFError):
            return
        hist.events, hist.lines, hist.docs = events, names, docs
        hist.state, hist.size, self.count = kept["state"], kept["size"], len(events)

    def save(self, hist: _History, path: Path) -> None:
        if not self.path or len(hist.events) - self.count < self.LEAST:
            return
        with path.open("rb") as file:
            sha = _sha(file.read(hist.size))
        kept = dict(code=_code(), size=hist.size, sha=sha, state=hist.state, docs=[[*key, doc] for key, doc in hist.docs.items()])
        try:
            self.path.parent.mkdir(exist_ok=True)
            _atomic(self.path, gzip.compress(json.dumps(kept, separators=(",", ":")).encode(), 1))
        except OSError:
            pass


class Journal:
    def __init__(self, game: Path, run: str, now: Clock, *, readonly: bool = False) -> None:
        validate("Id", run)
        self.game, self.run, self.now, self.readonly = game, run, now, readonly
        self.root = safe(game, "loop", write=not readonly)
        self._lock = None
        self._history: _History | None = None
        if not readonly:
            self.root.mkdir(exist_ok=True)
            self._lock = _Lock(safe(self.root, "events.jsonl", write=True))
            safe(self.root, "objects", write=True).mkdir(exist_ok=True)

    def __enter__(self) -> Journal:
        return self

    def __exit__(self, *exc: object) -> None:
        if self._lock:
            self._lock.file.close()

    def _writer(self) -> None:
        _require(self._lock and not self._lock.file.closed, "readonly")

    def put(self, kind: str, doc: Doc) -> Hash:
        validate(kind, doc)
        return self.blob(canonical(doc))

    def blob(self, data: bytes) -> Hash:
        self._writer()
        _require(type(data) is bytes, "bytes")
        try:
            _clean(data.decode())
        except UnicodeError:
            pass
        sha = _sha(data)
        dest = safe(self.root, f"objects/{sha[:2]}/{sha}", write=True)
        dest.parent.mkdir(exist_ok=True)
        if not dest.exists():
            temp = dest.with_name("tmp-" + secrets.token_hex(16))
            try:
                with temp.open("xb") as file:
                    file.write(data)
                    _flush(file)
                if os.name == "nt":
                    _settled(lambda: temp.rename(dest))  # no replace
                else:
                    os.link(temp, dest)
            except FileExistsError:
                pass
            finally:
                temp.unlink(missing_ok=True)
        self.raw(sha)
        return sha

    def raw(self, sha: Hash) -> bytes:
        _require(isinstance(sha,str) and re.fullmatch("[0-9a-f]{64}",sha),"object_hash")
        path = self.root/"objects"/sha[:2]/sha
        try:
            # Digest paths have no user-selected components. Recheck ancestry, aliases and
            # exact casing without enumerating every name in a large bucket on each read.
            for part in (self.root,path.parent.parent,path.parent,path):
                _ordinary(part)
            _require(str(path.resolve(strict=True))==str(path),"alias")
            data = path.read_bytes()
        except OSError:
            raise Fault("missing","Object unavailable") from None
        _require(_sha(data) == sha, "object_hash")
        return data

    def read(self, kind: str, sha: Hash) -> Doc:
        data = self.raw(sha)
        value = validate(kind, _loads(data))
        _require((kind == "Policy" and sha == _GRANT) or canonical(value) == data, "noncanonical")
        return value

    def _checkpoint(self, state: Doc) -> None:
        _atomic(safe(self.root, "head.json", write=True),
                canonical(dict(seq=state["sequence"], sha=state["head"])))

    def _scan(self) -> _History:
        hist = _History(self)
        path = safe(self.root, "events.jsonl")
        head = safe(self.root, "head.json", write=True)
        checkpoint = _loads(head.read_bytes()) if head.exists() else None
        if checkpoint is not None:
            _require(isinstance(checkpoint, dict) and set(checkpoint) == {"seq", "sha"}, "checkpoint")
            validate("Pos", checkpoint["seq"])
            validate("Hash", checkpoint["sha"])
        tail = b""
        checked = _Checked(self.run)
        checked.load(hist, path)
        if checkpoint and checkpoint["seq"] <= len(hist.events):
            _require(checkpoint["sha"] == _sha(canonical(hist.events[checkpoint["seq"] - 1])), "checkpoint_hash")
        with path.open("rb") as file:
            file.seek(hist.size)
            for line in file:
                if not line.endswith(b"\n"):
                    tail = line
                    break
                event = validate("Event", _loads(line))
                _require(canonical(event) + b"\n" == line, "line")
                state = hist.fold(event)
                hist.advance(event, state, len(line))
                if checkpoint and checkpoint["seq"] == len(hist.events):
                    _require(checkpoint["sha"] == state["head"], "checkpoint_hash")
        _require(not checkpoint or checkpoint["seq"] <= len(hist.events), "lost_tail")
        checked.save(hist, path)
        if not self.readonly:
            self._writer()
            if tail:
                quarantine = safe(self.root, "quarantine/torn-" + _sha(tail), write=True)
                quarantine.parent.mkdir(exist_ok=True)
                _atomic(quarantine, tail)
                with path.open("r+b") as f:
                    f.truncate(hist.size)
                    _flush(f)
            if hist.state and (not checkpoint or checkpoint["seq"] < len(hist.events)):
                with path.open("ab") as f:
                    _flush(f)
                self._checkpoint(hist.state)
        self._history = hist
        return hist

    def append(self, event_type: str, body: Doc, *, actor: str = "supervisor",
               job: str | None = None, fence: int = 0) -> Doc:
        self._writer()
        _require(event_type in _BODY, "event_type")
        hist = self._history or self._scan()
        path = safe(self.root, "events.jsonl")
        _require(path.stat().st_size == hist.size, "log_drift")
        event = dict(v=3, seq=len(hist.events) + 1, run=self.run, at=_time(self.now()),
                     prev=hist.state["head"] if hist.state else None, actor=actor,
                     job=job, fence=fence, type=event_type, body=self.put(_BODY[event_type], body))
        # New facts are checked again, even if their bytes were used in an earlier event.
        hist.docs.pop((_BODY[event_type], event["body"]), None)
        state = hist.fold(event)
        line = canonical(event) + b"\n"
        self._history = None
        with path.open("ab") as file:
            _require(file.write(line) == len(line), "short_write")
            _flush(file)
        self._checkpoint(state)
        hist.advance(event, state, len(line))
        self._history = hist
        return event.copy()

    def replay(self) -> Doc:
        from copy import deepcopy
        state = self._scan().state
        _require(state, "empty", "No admission event")
        return deepcopy(state)

    def events(self) -> Iterator[Doc]:
        yield from (event.copy() for event in self._scan().events)

