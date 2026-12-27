"""Blinded sensory qualification. The supervisor commits Challenge before launch.

The key is private, disposable memory. Only C can bind an attested Astra Route to
the active job, enforce a single attempt, and invalidate it after profile drift.
See design/V1_PLAN.md §M and design/interface-issues/M-media-seams.md.
"""
from __future__ import annotations

import importlib.util
from importlib.metadata import version
import secrets
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

import numpy as np
from PIL import Image

import host
import roles
from contracts import Ctx, Doc, Fault, Hash, canonical, validate


def _reader() -> ModuleType:
    path = Path(__file__).resolve().with_name("media_review.py")
    spec = importlib.util.spec_from_file_location("loop_media_review", path)
    if not spec or not spec.loader:
        raise Fault("media_install", "Missing media adapter")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_m = _reader()
_RATE = 48000
_COUNT = 12
_ORDER = ("low-high", "high-low")
_AUDIO = "audio/wav"
_IMAGE = "image/png"


def _installation(profile: Hash, rate: int) -> bytes:
    """Bind adapter bytes and local decoder versions to C's approved CLI profile."""
    try:
        scripts = [Path(__file__), Path(_m.__file__), Path(_m.av.audio.resampler.__file__)]
        return canonical(dict(profile=profile, model=roles.profile("listen").model, effort=host.EFFORT, rate=rate,
                              code={path.name: _m._sha(path.read_bytes()) for path in scripts},
                              ffmpeg={k: list(v) for k, v in _m.av.library_versions.items()},
                              packages={p: version(p) for p in ("mcp", "numpy", "soundfile", "av", "pillow")},
                              catalog=_m._PINS))
    except (OSError, ImportError):
        raise Fault("media_install", "Cannot pin media installation") from None


def _profile(ctx: Ctx, profile: Hash) -> tuple[str, int, Doc | None]:
    manifest = validate("Manifest", ctx.read("Manifest", profile))
    files = {f["path"]: f for f in manifest["files"]}
    _m._check(len(files) == len(manifest["files"]), "media_profile")
    options = files.get("media/receiver.json")
    mode, rate = "cold", _RATE
    if options:
        config = _m._json(_m._file(ctx, options, 1024))
        _m._check(config.keys() == {"mode", "rate"}, "media_profile")
        mode, rate = config["mode"], config["rate"]
    preview = files.get("media/preview.wav")
    _m._check(mode in ("cold", "production", "preview") and type(rate) is int
              and rate in (24000, _RATE) and (mode == "preview") == bool(preview), "media_profile")
    return mode, rate, preview


def _tone(answer: str, rate: int) -> bytes:
    n, gap, ramp = 350 * 48, 100 * 48, 15 * 48
    t = np.arange(n) / _RATE
    edge = np.sin(np.linspace(0, np.pi / 2, ramp)) ** 2
    envelope = np.ones(n) * .22
    envelope[:ramp] *= edge
    envelope[-ramp:] *= edge[::-1]
    pcm = np.zeros((2 * n + gap, 2), dtype=np.float32)
    if answer != "silence":
        freqs = {"low-high": (330, 990), "high-low": (990, 330),
                 "left": (660, 660), "right": (660, 660)}[answer]
        for start, hz in zip((0, n + gap), freqs, strict=True):
            pcm[start:start + n] = (np.sin(2 * np.pi * hz * t) * envelope)[:, None]
        if answer in ("left", "right"):
            pcm[:, int(answer == "left")] = 0
    # Preserve the original stereo signal first. Receivers may fold stereo to mono,
    # so audition each channel separately too. Same transform for every control,
    # including silence. No labels, level measurements or extra calls cross the pipe.
    pcm = _m._convert(pcm, _RATE, rate)
    pause = np.zeros((rate // 4, 2), dtype=pcm.dtype)
    left, right = (np.repeat(channel, 2, axis=1) for channel in np.split(pcm, 2, axis=1))
    return _m._wave(np.vstack((pcm, pause, left, pause, right)), rate)


def _fixtures(ctx: Ctx, route: str, rate: int, preview: Doc | None) -> list[tuple[str, bytes, int]]:
    if route == "visual":
        return [(label, _m._png(Image.new("RGB", (256, 256), label)), 0) for label in ("red", "blue")]
    if preview:
        _m._check(route in ("library","listen") and preview["media"] == _AUDIO, "preview_route")
        data = _m._file(ctx, preview, 16 << 20)
        _m._check(data[:4] == b"RIFF", "preview_format")
        pcm, source_rate, subtype = _m._decode(data, 20)
        # Catalog previews may be 44.1 kHz. Native delivery must preserve them.
        if rate == _RATE:
            rate = source_rate
        else:
            pcm = _m._convert(pcm, source_rate, rate)
        _m._check(np.max(np.abs(pcm)) > .001, "preview_silent")
        length = round(len(pcm) * 1000 / rate)
        return [("sound", _m._wave(pcm, rate, subtype), length),
                ("silence", _m._wave(np.zeros_like(pcm), rate, subtype), length)]
    # Sample each order independently. Forcing an equal split would leak answers.
    labels = [_ORDER[secrets.randbits(1)] for _ in range(_COUNT)]
    labels.extend(("silence", "left", "right"))
    return [(label, _tone(label, rate), 2900) for label in labels]


def issue(ctx: Ctx, profile: Hash, route: str) -> tuple[Doc, tuple[Doc, ...], bytes]:
    """Return a public commitment, trusted packet and private key. Never persist the key."""
    ctx.pulse()
    _m._check(route in ("listen", "library", "visual"), "challenge_route")
    mode, rate, preview = _profile(ctx, profile)
    _m._check(not preview or route in ("library","listen"), "preview_route")
    trial = secrets.token_hex(16)
    fixtures = _fixtures(ctx, route, rate, preview)
    secrets.SystemRandom().shuffle(fixtures)
    media: list[Doc] = []
    answers: list[str] = []
    sizes: list[int] = []
    for answer, raw, duration in fixtures:
        row = _m._media(ctx, raw, "image" if route == "visual" else "audio", 0, duration)
        if route == "library":
            row["handle"] = secrets.token_hex(6)  # installed MCP sound_id schema
        answers.append(answer)
        sizes.append(len(raw))
        media.append(row)
    _m._packet(tuple(media), True)
    key = canonical(dict(salt=secrets.token_hex(32), run=ctx.run, profile=profile, trial=trial,
                         route=route, mode=mode, rate=rate, media=media, answers=answers, sizes=sizes,
                         installation=_m._sha(_installation(profile, rate)),
                         issued=ctx.now().astimezone(timezone.utc).isoformat()))
    challenge = dict(trial=trial, profile=profile, commitment=_m._sha(key), route=route)
    return validate("Challenge", challenge), tuple(media), key


def _deliveries(ctx: Ctx, private: Doc, receipts: tuple[Doc, ...]) -> str | None:
    if len(receipts) != len(private["media"]):
        return "delivery_count"
    job = None
    when = datetime.fromisoformat(private["issued"])
    now = ctx.now()
    for row, size, receipt in zip(private["media"], private["sizes"], receipts, strict=True):
        if not isinstance(receipt, dict) or receipt.keys() != {"handle", "mime", "sha", "bytes", "job", "at"}:
            return "delivery_fields"
        if receipt["handle"] != row["handle"]:
            return "delivery_order"
        if receipt["mime"] != (_IMAGE if row["kind"] == "image" else _AUDIO):
            return "delivery_mime"
        if (receipt["sha"] != row["file"] or type(receipt["bytes"]) is not int
                or receipt["bytes"] != size or len(_m._raw(ctx, row["file"], size)) != size):
            return "delivery_digest"
        try:
            validate("Id", receipt["job"])
            validate("Time", receipt["at"])
            at = datetime.fromisoformat(receipt["at"])
        except (ValueError, Fault):
            return "delivery_origin"
        if (job is not None and job != receipt["job"]) or not when <= at <= now:
            return "delivery_origin"
        job = receipt["job"]
    return None


def score(ctx: Ctx, challenge: Doc, key: bytes, probe: Doc,
          deliveries: tuple[Doc, ...], slips: int = 0) -> Doc:
    """Check the entire blinded sequence and ordered protected delivery receipts.

    A qualifying probe allows no slips. A long review with dozens of real clips between the controls may allow a few.
    """
    ctx.pulse()
    validate("Challenge", challenge)
    validate("Probe", probe)
    _m._check(type(key) is bytes and 0 < len(key) <= 65536
              and secrets.compare_digest(_m._sha(key), challenge["commitment"]), "challenge_commitment")
    private = _m._json(key)
    _m._check(private.keys() == {"salt", "run", "profile", "trial", "route", "mode", "rate",
                                 "media", "answers", "sizes", "issued", "installation"}
              and private["run"] == ctx.run
              and all(private[k] == challenge[k] for k in ("trial", "profile", "route")),
              "challenge_binding")
    mode, rate, _ = _profile(ctx, challenge["profile"])
    _m._check(mode == private["mode"] and rate == private["rate"], "challenge_binding")
    installation = _installation(challenge["profile"], rate)
    _m._check(private["installation"] == _m._sha(installation), "media_drift")
    route = challenge["route"]
    expected = 2 if mode == "preview" or route == "visual" else _COUNT + 3
    _m._check(len(private["media"]) == len(private["answers"]) == len(private["sizes"]) == expected,
              "challenge_count")
    evidence = [ctx.put("Challenge", challenge), challenge["profile"], ctx.blob(installation)]
    result = "fail"
    if probe["trial"] != challenge["trial"]:
        note = "probe_trial"
    elif probe["unavailable"]:
        if probe["answers"]:
            note = "probe_contradiction"
        else:
            result, note = "unknown", "transport_unavailable"
    elif error := _deliveries(ctx, private, deliveries):
        note = error
    else:
        # C retains the original protected receipt Manifest. This projection binds
        # precisely the subset checked here, including any production controls.
        raw = canonical(list(deliveries))
        evidence.append(ctx.put("Manifest", {"kind": "evidence", "files": [
            dict(path="deliveries.json", sha=ctx.blob(raw), bytes=len(raw), media="application/json")
        ]}))
        wrong = sum(a != b for a, b in zip(probe["answers"], private["answers"]))
        if len(probe["answers"]) != len(private["answers"]) or wrong > slips:
            note = "probe_answers"
        else:
            result, note = "pass", f"{expected-wrong}_of_{expected}_controls_correct" if wrong else "all_controls_correct"
            evidence.append(ctx.put("Probe", probe))
    transport = "native" if rate == _RATE else "24000"
    return validate("Capability", dict(id=f"media.{route}.{mode}", gate=route, result=result,
                                       version=f"v1/{transport}/{challenge['profile']}",
                                       evidence=evidence, note=note))

