"""V1 wire contracts. Source: design/V1_PLAN.md and schemas/loop.schema.json."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import operator
import os
import re
import time
import stat
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

import host

Doc = dict[str, Any]
Hash = str
Clock = Callable[[], datetime]
Read = Callable[[str, Hash], Doc]
Tool = Callable[[str, Doc], list[Doc]]

_SCHEMA = "17de59258004633c031810e9b32de843518e046bb7a948e84b6edd2d42eac43a"
_GRANT = host.GRANT
_HOME = Path(__file__).resolve().parent
# Peers. With both, Opus takes text and code roles and Astra takes native audio, video and live play. With one, separate
# sessions of that one take every role.
ASTRA, OPUS = "gpt-6.3-astra", "claude-opus-5-6"
EFFORTS = ("high", "xhigh")
_SECRET = re.compile(
    r"(?i)(?:\.ROBLOSECURITY|_\|WARNING:|-----BEGIN .*PRIVATE KEY|"
    # The scope names universe.secret:read and universe.secret:write are not values.
    r"(?:authorization|bearer|password|api[_-]?key|secret(?!(?<=universe\.secret):(?:read|write)\b)|access[_-]?token|"
    r"pt_pat|cfs_key|cookie|sessionid|x-csrf-token)['\"]?\s*[:=]\s*['\"]?[^\s'\"]{4,}|"
    r"(?:authorization|bearer)['\"]?\s+['\"]?[^\s'\"]{4,}|"
    # Prose says "secret trip". After a bare space the next word must look like a value.
    r"(?:password|api[_-]?key|secret|access[_-]?token|pt_pat|cfs_key|cookie|sessionid|x-csrf-token)"
    r"['\"]?\s+['\"]?(?=[^\s'\"]{16,}|[^\s'\"]*\d)[^\s'\"]{6,}|(?:sk-|gh[pousr]_|github_pat_|AKIA|eyJ)[\w.-]{12,}|"
    r"https?://[^/\s]+:[^\s/]+@|[?&](?:sig|token|key|signature|x-amz-signature)=)"
)


class Fault(Exception):
    def __init__(self, code: str, detail: str) -> None:
        self.code = code if re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}", code) else "invalid_error"
        self.detail = "redacted" if _SECRET.search(detail) else " ".join(detail.split())[:320]
        super().__init__(self.code, self.detail)


@dataclass(frozen=True)
class Ctx:
    game: Path
    work: Path
    run: str
    now: Clock
    read: Read
    raw: Callable[[Hash], bytes]
    put: Callable[[str, Doc], Hash]
    blob: Callable[[bytes], Hash]
    pulse: Callable[[], None]
    emit: Callable[[str, Doc], Hash]
    challenges: tuple = ()


@dataclass(frozen=True)
class Role:
    model: str
    effort: str
    sandbox: str
    outputs: tuple[str, ...]
    tools: tuple[str, ...]


@dataclass(frozen=True)
class Work:
    kind: str
    name: str
    refs: tuple[tuple[str, Hash], ...]


def _require(ok: object, code: str, detail: str = "Contract violation") -> None:
    if not ok:
        raise Fault(code, detail)


def _settled(move: Callable[[], object]) -> None:
    """Windows refuses a move while a reader, scanner or indexer holds the file. Wait briefly, then fail."""
    for delay in (.01, .03, .1, .3, 1, 2):
        try:
            move()
            return
        except PermissionError:
            time.sleep(delay)
    move()


def _sha(data: bytes) -> Hash:
    return hashlib.sha256(data).hexdigest()


def _clean(text: str) -> None:
    _require(not _SECRET.search(text), "secret", "Suspected credential rejected")


def _strict(value: object, depth: int = 0) -> None:
    _require(depth <= 64, "depth", "JSON exceeds depth limit")
    if type(value) is dict:
        for key, item in value.items():
            _require(type(key) is str, "json_key")
            _strict(key, depth)
            _strict(item, depth + 1)
    elif type(value) is list:
        for item in value:
            _strict(item, depth + 1)
    elif type(value) is str:
        try:
            value.encode()
        except UnicodeError:
            raise Fault("unicode", "Invalid UTF-8") from None
    elif type(value) in (int, float):
        try:
            _require(math.isfinite(value), "overflow")
        except OverflowError:
            raise Fault("overflow", "Number out of range") from None
    else:
        _require(value is None or type(value) is bool, "json_type")


def canonical(value: object) -> bytes:
    _strict(value)
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()


def _loads(data: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> Doc:
        result = dict(pairs)
        _require(len(result) == len(pairs), "duplicate_key")
        return result

    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        _strict(value)
        return value
    except (ValueError, RecursionError, OverflowError):
        raise Fault("json", "Invalid JSON") from None


def _pinned(path: Path, digest: Hash) -> Doc:
    try:
        data = path.read_bytes()
    except OSError:
        raise Fault("pin", "Missing installed file") from None
    _require(_sha(data) == digest, "pin", "Installed bytes changed")
    return _loads(data)


_BUNDLE = _pinned(_HOME / "schemas/loop.schema.json", _SCHEMA)
_DEFS = _BUNDLE["$defs"]
_FORMATS = FormatChecker()


@_FORMATS.checks("uri")
def _uri(value: object) -> bool:
    from urllib.parse import urlsplit
    if not isinstance(value, str):
        return True
    try:
        u = urlsplit(value)
        return bool(u.hostname and u.scheme == "https" and u.username is None
                    and u.port != 0 and not re.search(r"[\s\\\x00-\x1f]|%(?![\da-fA-F]{2})", value))
    except ValueError:
        return False


@cache
def _validator(kind: str) -> Draft202012Validator:
    _require(kind in _DEFS, "schema_kind")
    return Draft202012Validator({**_BUNDLE, "$ref": "#/$defs/" + kind}, format_checker=_FORMATS)


# Cache successes by immutable byte identity only. Never retain untrusted values.
_VALID: set[tuple[str, str]] = set()


def validate(kind: str, value: Doc) -> Doc:
    key = (kind, _sha(canonical(value)))
    if key in _VALID:
        return value
    error = next(_validator(kind).iter_errors(value), None)
    if error:
        raise Fault("schema", f"{kind} {error.json_path} violates {error.validator}")
    if len(_VALID) >= 8192:
        _VALID.clear()
    _VALID.add(key)
    return value


def projection(kind: str) -> Doc:
    _validator(kind)
    root = copy.deepcopy(_DEFS[kind])
    _require(root.get("type") == "object", "projection", "Object root required")
    refs: Doc = {}

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                if name not in refs:
                    refs[name] = copy.deepcopy(_DEFS[name])
                    visit(refs[name])
            for field in node.values():
                visit(field)
        elif isinstance(node, list):
            for entry in node:
                visit(entry)
    visit(root)
    return {**root, "$defs": refs}


def _component(name: str) -> None:
    _require(bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. -]{0,254}", name))
             and name[-1] not in ". " and not os.path.isreserved(name)
             and not re.fullmatch(r"(?i:con|prn|aux|nul|com\d|lpt\d)", name.split(".")[0].rstrip()),
             "path", "Unsafe Windows path component")


def _ordinary(path: Path) -> os.stat_result:
    info = path.lstat()
    _require(not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0)
                  & stat.FILE_ATTRIBUTE_REPARSE_POINT), "link", "Link or reparse point")
    _require(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
             "alias", "Hard link or special file")
    return info


def safe(root: Path, relative: str, *, write: bool = False) -> Path:
    _require(root.is_absolute() and ".." not in root.parts and isinstance(relative, str)
             and 0 < len(relative) <= 480, "path")
    path = root
    try:
        for ancestor in (*reversed(root.parents), root):
            _require(stat.S_ISDIR(_ordinary(ancestor).st_mode), "root")
        for name in relative.split("/"):
            _component(name)
            path /= name
            try:
                _ordinary(path)
            except FileNotFoundError:
                _require(write, "missing", "Missing input")
            else:
                _require(name in os.listdir(path.parent), "alias", "Path spelling mismatch")
        _require(path.resolve().is_relative_to(root.resolve()), "escape")
        return path
    except (ValueError, OSError, RuntimeError):
        raise Fault("path", "Invalid or inaccessible path") from None


_OPS = dict(lt=operator.lt, le=operator.le, eq=operator.eq, ge=operator.ge, gt=operator.gt)


def _metrics(criterion: Doc, fact: Doc) -> bool:
    for rule in criterion["rules"]:
        rows = [m for m in fact["metrics"] if m["name"] == rule["metric"]]
        if not rows or any(m["unit"] != rule["unit"] or not _OPS[rule["op"]](
                m["value"], rule["value"]) for m in rows):
            return False
    return True


def coverage(ctx: Ctx, spec: Hash, build: Hash, facts: tuple[Hash, ...]) -> tuple[str, ...]:
    """Recompute the frozen matrix. The caller supplies only authenticated current facts."""
    plan = ctx.read("Spec", spec)
    _require(ctx.read("Build", build)["spec"] == spec, "stale_build")
    profiles = {p["id"]: p for p in plan["profiles"]}
    rows: list[Doc] = []
    issues: dict[str, Doc] = {}
    for h in dict.fromkeys(facts):
        value = _loads(ctx.raw(h))
        if "status" in value and "criterion" in value:
            issue = ctx.read("Issue", h)
            issues[issue["id"]] = issue
        elif value.get("build") == build and value.get("spec", spec) == spec:
            if "runId" in value:
                rows.append(ctx.read("Check", h))
            elif "verdict" in value:
                rows.append(ctx.read("Play" if "persona" in value else "Review", h))
    bad = {i["criterion"] for i in issues.values() if i["status"] != "closed"}
    for criterion in plan["criteria"]:
        if not criterion["required"]:
            continue
        cid = criterion["id"]
        for profile in criterion["profiles"]:
            _require(profile in profiles, "profile")
            p = profiles[profile]
            for seed in set(p["seeds"]):
                distinct = set()
                for row in rows:
                    if row.get("profile", profile) != profile or row.get("seed", seed) != seed:
                        continue
                    if "runId" in row:
                        if cid not in row["expected"] and cid != row["id"]:
                            continue
                        ok = (row["result"] == "pass" and Counter(row["expected"]) == Counter(row["observed"])
                              and len(set(row["expected"])) == len(row["expected"]))
                        findings = [row]
                        key = row["runId"]
                    else:
                        findings = [f for f in row["findings"] if f["criterion"] == cid]
                        if not findings:
                            continue
                        ok = row["verdict"] == "pass" and not row["gaps"]
                        key = row.get("trial", row.get("subject"))
                        if "persona" in row:
                            ok &= row["smooth"] == row["engaging"] == 4 and bool(row["actions"])
                            clients = {ctx.read("Capture", c)["client"] for c in row["capture"]}
                            ok &= len(clients) >= p["clients"]
                        elif len(criterion["profiles"]) * len(p["seeds"]) * p["clients"] > 1:
                            ok = False  # unscoped review cannot fill multiple cells
                    for finding in findings:
                        ok &= (finding["result"] == "pass" and not finding.get("counterexample")
                               and bool(finding["anchors"]) and _metrics(criterion, finding))
                        for anchor in finding["anchors"]:
                            ok &= bool(ctx.raw(anchor["file"])) and bool(anchor["locator"].strip())
                    if not ok:
                        bad.add(cid)
                    elif (criterion["owner"] == "runner" and "runId" in row
                          or criterion["owner"] == "play" and "persona" in row
                          or row.get("kind") in {"judge":("assessment","art","release","adjudication"),
                              "copy":("copy",),"listen":("mix",),"qa":("qa",)}.get(criterion["owner"],())):
                        distinct.add(key)
                if len(distinct) < max(criterion["repeats"], p["repetitions"]):
                    bad.add(cid)
    return tuple(sorted(bad))

