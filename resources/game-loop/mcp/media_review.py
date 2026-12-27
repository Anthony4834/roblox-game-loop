"""Trusted evidence reader. See design/V1_PLAN.md §M and design/interface-issues/M-media-seams.md.

The broker owns job registration and delivery receipts. Inputs are immutable object
bytes, never decoder paths. The separate stdio entry point consumes a trusted,
read-only staging directory with packet.json (Manifest) and files named by handle.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import math
import os
import re
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from bisect import bisect_right
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import av
import numpy as np
import soundfile as sf
from mcp import types
from PIL import Image

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts import Ctx, Doc, Fault, Hash, Tool, canonical, safe, validate

_MIB = 1 << 20
_PIXELS = 4096 * 2160
_MAX_MS = 1_800_000
_MAX_FRAMES = 216_000
_MAX_CLIP = 30
_MIME = {"audio": "audio/wav", "image": "image/png"}
_HANDLE = re.compile(r"(?:[0-9a-f]{32}|[0-9a-f]{12})")
_PCM = {"PCM_16", "PCM_24", "PCM_32", "FLOAT", "DOUBLE", "VORBIS", "OPUS"}


def _check(ok: object, code: str) -> None:
    if not ok:
        raise Fault(code, "Media validation failed")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _raw(ctx: Ctx, digest: Hash, limit: int) -> bytes:
    ctx.pulse()
    validate("Hash", digest)
    data = ctx.raw(digest)
    _check(0 < len(data) <= limit, "media_size")
    _check(_sha(data) == digest, "media_digest")
    return data


def _file(ctx: Ctx, file: Doc, limit: int) -> bytes:
    _check(0 < file["bytes"] <= limit, "media_size")
    data = _raw(ctx, file["sha"], limit)
    _check(len(data) == file["bytes"], "media_size")
    return data


def _json(data: bytes) -> Doc:
    def unique(pairs: list[tuple[str, Any]]) -> Doc:
        row = dict(pairs)
        _check(len(row) == len(pairs), "media_duplicate")
        return row

    try:
        row = json.loads(data.decode("utf8"), object_pairs_hook=unique)
        _check(isinstance(row, dict), "media_json")
        canonical(row)  # Shared depth, Unicode and finite-number checks.
        return row
    except (ValueError, RecursionError, OverflowError):
        raise Fault("media_json", "Invalid media record") from None


def _rows(data: bytes, limit: int) -> Iterator[Doc]:
    for i, line in enumerate(io.BytesIO(data)):
        _check(i < limit and len(line) <= 65536, "media_rows")
        yield _json(line)


def _wav_chunks(data: bytes) -> Iterator[tuple[bytes, memoryview]]:
    """Do not let a forgiving decoder silently truncate a RIFF recording."""
    _check(int.from_bytes(data[4:8], "little") + 8 == len(data), "wav_length")
    pos = 12
    for _ in range(256):
        if pos == len(data):
            return
        size = int.from_bytes(data[pos + 4:pos + 8], "little")
        end = pos + 8 + size + (size & 1)
        _check(end <= len(data), "wav_length")
        yield data[pos:pos + 4], memoryview(data)[pos:end]
        pos = end
    raise Fault("wav_chunks", "Too many WAV chunks")


def _decode(data: bytes, seconds: int, *, studio: bool = False) -> tuple[np.ndarray, int, str]:
    """Decode only allowlisted containers from memory, before any downmix or conversion."""
    wav = data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    _check(wav or (not studio and data[:4] in (b"fLaC", b"OggS")), "audio_format")
    if wav:
        chunks = [tag for tag, _ in _wav_chunks(data)]
        _check(chunks.count(b"data") == chunks.count(b"fmt ") == 1, "wav_chunks")
    try:
        with sf.SoundFile(io.BytesIO(data)) as sound:
            rate, subtype = sound.samplerate, sound.subtype
            _check(sound.format in {"WAV", "WAVEX", "FLAC", "OGG"} and subtype in _PCM, "audio_format")
            _check(sound.channels in ((2,) if studio else (1, 2)), "audio_channels")
            _check(8000 <= rate <= 96000, "audio_rate")
            _check(not studio or (rate == 48000 and subtype.startswith("PCM_")), "studio_pcm")
            _check(0 < sound.frames <= min(rate * seconds, 86_400_000), "audio_duration")
            _check(sound.frames * sound.channels <= len(data) * 512, "audio_expansion")
            dtype = "float64" if subtype in ("DOUBLE", "PCM_32") else "float32"
            pcm = sound.read(sound.frames, dtype=dtype, always_2d=True)
            _check(len(pcm) == sound.frames and not len(sound.read(1)), "audio_truncated")
    except (RuntimeError, ValueError, OSError, OverflowError):
        raise Fault("audio_decode", "Cannot decode bounded PCM") from None
    for i in range(0, len(pcm), rate * 5):
        part = pcm[i:i + rate * 5]
        _check(np.isfinite(part).all(), "audio_nonfinite")
        _check(np.max(np.abs(part)) <= 16, "audio_range")
    return pcm, rate, subtype


def _wave(pcm: np.ndarray, rate: int, subtype: str = "PCM_16") -> bytes:
    buf = io.BytesIO()
    # Rebuild the container without source comments, labels or other metadata.
    if subtype in ("VORBIS", "OPUS"):
        subtype = "PCM_16"
    sf.write(buf, pcm, rate, format="WAV", subtype=subtype)
    data = buf.getvalue()
    if subtype in ("FLOAT", "DOUBLE"):
        # libsndfile can add a timestamp and exact sample positions of peaks.
        body = b"WAVE" + b"".join(chunk for tag, chunk in _wav_chunks(data) if tag != b"PEAK")
        return b"RIFF" + len(body).to_bytes(4, "little") + body
    return data


def _convert(pcm: np.ndarray, rate: int, target: int) -> np.ndarray:
    if rate == target:
        return pcm
    layout = "stereo" if pcm.shape[1] == 2 else "mono"
    src = av.AudioFrame.from_ndarray(np.ascontiguousarray(pcm.T, dtype=np.float32),
                                     format="fltp", layout=layout)
    src.sample_rate = rate
    # libswresample uses a band-limited filter. Drain delayed samples as well.
    converter = av.AudioResampler(format="fltp", layout=layout, rate=target)
    frames = converter.resample(src) + converter.resample(None)
    _check(frames, "audio_conversion")
    out = np.concatenate([f.to_ndarray().T for f in frames])
    _check(abs(len(out) - len(pcm) * target / rate) <= 1 and np.isfinite(out).all(), "audio_conversion")
    return out


def _png(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.info.clear()
    image.save(buf, "PNG")
    return buf.getvalue()


def _clean_image(data: bytes) -> bytes:
    if data[:3] == b"\xff\xd8\xff":  # Studio saves its own screenshots as JPEG
        try:
            with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
                w, h = image.size  # Read from the header, before any pixels are decoded
                _check(0 < w <= 8192 and 0 < h <= 8192 and w * h <= _PIXELS, "image_pixels")
                return _png(image.convert("RGB"))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise Fault("image_decode", "Invalid native image") from None
    _check(data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", "image_format")
    w, h = (int.from_bytes(data[i:i + 4], "big") for i in (16, 20))
    _check(0 < w <= 8192 and 0 < h <= 8192 and w * h <= _PIXELS, "image_pixels")
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            _check(image.n_frames == 1 and image.size == (w, h), "image_frames")
            return _png(image.convert("RGBA" if image.has_transparency_data else "RGB"))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Fault("image_decode", "Invalid native image") from None


def _media(ctx: Ctx, data: bytes, kind: str, start: int, length: int) -> Doc:
    ctx.pulse()
    return validate("Media", dict(handle=secrets.token_hex(16), file=ctx.blob(data),
                                  kind=kind, startMs=start, lengthMs=length))


def _timeline(data: bytes, samples: int, drift: float) -> list[int]:
    pts: list[int] = []
    wall0 = index0 = wall = index = 0
    error = abs(drift * 1000)
    for i, row in enumerate(_rows(data, _MAX_FRAMES)):
        _check(row.keys() == {"frame", "ptsUs", "wallUs", "sampleIndex"}
               and all(type(x) is int and 0 <= x < 2**63 for x in row.values()), "pts_row")
        tick, stamp, sample = row["ptsUs"], row["wallUs"], row["sampleIndex"]
        _check(row["frame"] == i and tick <= _MAX_MS * 1000 and sample < samples, "pts_range")
        if not i:
            wall0, index0 = stamp, sample
        else:
            _check(tick // 1000 > pts[-1] // 1000 and stamp > wall and sample > index, "pts_order")
        pts.append(tick)
        wall, index = stamp, sample
        error = max(error, abs(stamp - wall0 - tick + pts[0]),
                    abs(sample * 1000 / 48 - tick), abs((sample - index0) * 1000 / 48 - stamp + wall0))
    _check(len(pts) >= 3, "pts_missing")
    gaps = np.diff(pts)
    frame = statistics.median(gaps)
    _check(frame <= 100000 and min(gaps) >= 1000 and max(gaps) <= 2 * frame, "frame_drop")
    _check(error <= frame + 1 and pts[0] <= frame and (samples - index) * 1000 / 48 <= 2 * frame + 1,
           "clock_drift")
    return pts


def _indices(pts: list[int], events: tuple[int, ...],
             disputed: tuple[tuple[int, int], ...]) -> set[int]:
    """Use the actual frame on display at each target instant, including VFR holds."""
    last = pts[-1] // 1000
    _check(len(events) <= _MAX_FRAMES and len(disputed) <= _MAX_FRAMES, "sample_count")
    selected = {0, len(pts) - 1}
    for t in range(0, pts[-1] + 1, 5_000_000):
        selected.add(max(0, bisect_right(pts, t) - 1))
    _check(all(type(ms) is int and 0 <= ms <= last for ms in events), "event_range")
    for ms in set(events):
        for offset in range(-24, 25):
            tick = ms * 1000 + offset * 1_000_000 // 12
            if 0 <= tick <= pts[-1]:
                selected.add(max(0, bisect_right(pts, tick) - 1))
    end = -1
    _check(all(isinstance(pair, tuple) and len(pair) == 2 and all(type(n) is int for n in pair)
               and 0 <= pair[0] <= pair[1] <= last for pair in disputed), "dispute_range")
    for a, b in sorted(disputed):
        start = max(0, bisect_right(pts, a * 1000) - 1)
        stop = bisect_right(pts, b * 1000 + 999)
        selected.update(range(max(start, end), stop))
        end = max(end, stop)
    return selected


def _frames(ctx: Ctx, data: bytes, pts: list[int], selected: set[int]) -> Iterator[Doc]:
    _check(data[4:8] == b"ftyp", "video_format")
    options = {"protocol_whitelist": "none", "enable_drefs": "0", "use_absolute_path": "0",
               "max_streams": "1", "max_pixels": str(_PIXELS), "err_detect": "explode"}
    try:
        with av.open(io.BytesIO(data), mode="r", format="mov", options=options) as movie:
            _check(len(movie.streams) == len(movie.streams.video) == 1, "video_stream")
            stream = movie.streams.video[0]
            w, h = stream.codec_context.width, stream.codec_context.height
            _check(stream.codec_context.name in {"h264", "mpeg4", "mjpeg", "hevc"}
                   and 0 < w <= 8192 and 0 < h <= 8192 and w * h <= _PIXELS, "video_format")
            stream.codec_context.thread_count = 2
            stream.codec_context.options = {"max_pixels": str(_PIXELS), "err_detect": "explode"}
            count = 0
            for i, frame in enumerate(movie.decode(stream)):
                ctx.pulse()
                _check(i < len(pts) and frame.pts is not None and not frame.is_corrupt
                       and (frame.width, frame.height) == (w, h), "frame_invalid")
                actual = frame.pts * frame.time_base * 1_000_000
                _check(abs(actual - pts[i]) <= 1, "frame_pts")
                if i in selected:
                    yield _media(ctx, _png(frame.to_image()), "image", pts[i] // 1000, 0)
                count += 1
            _check(count == len(pts), "frame_count")
    except (av.FFmpegError, ValueError, OSError, OverflowError):
        raise Fault("video_decode", "Invalid or unsupported local MP4") from None


def sample(ctx: Ctx, capture: Hash, events_ms: tuple[int, ...],
           disputed: tuple[tuple[int, int], ...], images: int | None = None,
           sound: bool = True) -> tuple[Doc, ...]:
    """Sample verified presentation clocks and contiguous, unnormalized native stereo.

    A caller that needs few pictures says how many, so a long session is not turned into thousands of files.
    """
    ctx.pulse()
    cap = validate("Capture", ctx.read("Capture", capture))
    _check(cap["verified"] and not cap["drops"]
           and (cap["derivative"] is None) == (cap["delta"] is None), "capture_unverified")
    pcm, rate, fmt = _decode(_file(ctx, cap["audio"], 768 * _MIB), _MAX_MS // 1000, studio=True)
    _check(np.any(pcm), "capture_silent")
    pts = _timeline(_file(ctx, cap["pts"], 32 * _MIB), len(pcm), cap["driftMs"])
    trace = _file(ctx, cap["trace"], 64 * _MIB)
    for row in _rows(trace, 500_000):
        _check(row.keys() == {"kind", "data"} and row["kind"] in ("Sample", "Action", "Control"), "trace")
        validate(row["kind"], row["data"])
    selected = _indices(pts, events_ms, disputed)
    if images is not None and images < len(selected):
        order = sorted(selected)
        selected = {order[round(i * (len(order) - 1) / max(1, images - 1))] for i in range(images)}
    entries = list(_frames(ctx, _file(ctx, cap["video"], 2048 * _MIB), pts, selected)) if images != 0 else []
    for start in range(0, len(pcm) if sound else 0, 28 * rate):
        part = pcm[start:start + _MAX_CLIP * rate]
        entries.append(_media(ctx, _wave(part, rate, fmt), "audio", start * 1000 // rate,
                              math.ceil(len(part) * 1000 / rate)))
        if start + len(part) == len(pcm):
            break
    return tuple(sorted(entries, key=lambda item: item["startMs"]))


# The installed library imports its sibling catalog builder by name. Use one
# isolated interpreter per invocation, never alter the supervisor's environment.
_LIBRARY = Path(__file__).resolve().parents[2] / "sound-library-mcp"
_PINS = {
    "server.py": "f1e754a18df9c84d3c515162300116288d3f2fc6cbaad43e0b425a90498909cd",
    "build_catalog.py": "e5db1cb2e2662c0fec9260a4190ea31d390722eba83b8c3c5822ed27b034b46d",
    "catalog.json.gz": "802623ec5d4b060c96e93f79ecfeb3538b2dc191d1f19e3c593fc173c5f74a2e",
}
_LIBRARY_CALL = """
import asyncio, json, sys
from jsonschema import ValidationError, validate
from mcp.server.fastmcp.exceptions import ToolError
sys.path.insert(0, sys.argv[1])
from server import mcp

async def main():
    name, args = json.load(sys.stdin.buffer)
    tool = next(t for t in await mcp.list_tools() if t.name == name)
    try:
        validate(args, {**tool.inputSchema, 'additionalProperties':False})
        blocks = await mcp.call_tool(name, args)
    except (ValidationError, ToolError) as exc:
        where = '.'.join(map(str, getattr(exc, 'path', ())))
        print(json.dumps(dict(refused=(where + ' ' + getattr(exc, 'message', str(exc))).strip()[:400])))
        return
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    print(json.dumps([b.model_dump(exclude_none=True, by_alias=True) for b in blocks]))

asyncio.run(main())
"""
_VERBS = {"browse_sounds", "search_sounds", "get_sound", "play_sound", "download_sound"}


def _invoke(ctx: Ctx, verb: str, args: Doc, root: Path) -> list[Doc]:
    for filename, digest in _PINS.items():
        _check(_sha(safe(_LIBRARY, filename).read_bytes()) == digest, "library_pin")
    env = {"LOCALAPPDATA": str(root), "SOUND_LIBRARY_DIR": str(root),
           "SYSTEMROOT": os.environ["SYSTEMROOT"], "TEMP": str(root), "TMP": str(root)}
    cmd = [sys.executable, "-I", "-B", "-c", _LIBRARY_CALL, str(_LIBRARY)]
    ctx.pulse()
    with subprocess.Popen(cmd, cwd=_LIBRARY, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        payload = canonical([verb, args])
        deadline = time.monotonic() + 45
        try:
            while True:
                try:
                    out, _ = proc.communicate(payload, timeout=.25)
                    break
                except subprocess.TimeoutExpired:
                    payload = None
                    ctx.pulse()
                    _check(time.monotonic() < deadline, "library_timeout")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    ctx.pulse()
    _check(proc.returncode == 0 and 0 < len(out) < 16 * _MIB, "library_call")
    said = json.loads(out)
    if isinstance(said, dict):
        raise Fault("library_arguments", str(said["refused"]))
    return said


def _download(ctx: Ctx, root: Path, info: Doc) -> None:
    """Copy the verified original plus adjacent credit without exposing host paths."""
    source = Path(info["path"])
    _check(source.parent == root and re.fullmatch(r"[0-9a-zA-Z_.#-]+", source.name)
           and info["metadata"] == str(source) + ".json"
           and source.suffix.lower() in (".wav", ".ogg"), "library_path")
    # Some catalog names contain '#'. Paths from the child never enter the job API.
    sidecar = Path(info["metadata"])
    for path in (source, sidecar):
        _check(path.is_file() and not path.is_symlink() and not path.is_junction()
               and path.stat().st_nlink == 1 and path.resolve().parent == root.resolve(), "library_path")
    _check(source.stat().st_size == info["bytes"] <= 128 * _MIB and sidecar.stat().st_size <= 65536,
           "library_size")
    data = source.read_bytes()
    _check(_sha(data) == info["sha256"] and len(data) == info["bytes"], "library_digest")
    credit = {k: v for k, v in info.items() if k not in ("path", "metadata")}
    metadata = sidecar.read_bytes()
    _check(_json(metadata) == credit and info["license"] == "CC0 1.0", "library_credit")
    name = "sound/" + info["sound_id"] + source.suffix.lower()
    for relative, raw in [(name + ".json", metadata), (name, data)]:
        dest = safe(ctx.work, relative, write=True)
        dest.parent.mkdir(exist_ok=True)
        if dest.exists():
            _check(safe(ctx.work, relative).read_bytes() == raw, "library_conflict")
        else:
            with safe(ctx.work, relative, write=True).open("xb") as stream:
                stream.write(raw)
    info.update(path=name, metadata=name + ".json")


def _inline(kind: str, data: bytes) -> Doc:
    cls = types.AudioContent if kind == "audio" else types.ImageContent
    block = cls(type=kind, mimeType=_MIME[kind], data=base64.b64encode(data).decode("ascii"))
    return block.model_dump(by_alias=True, exclude_none=True)


def _library(ctx: Ctx, name: str, args: Doc, issued: dict[str, bool]) -> list[Doc]:
    verb = name.removeprefix("sound_library.")
    _check(name.startswith("sound_library.") and verb in _VERBS, "media_verb")
    _check(len(canonical(args)) <= 4096, "library_arguments")
    args = {k: v for k, v in args.items() if v not in (None, "")}  # An empty optional field means not given
    if verb in {"get_sound", "play_sound", "download_sound"}:
        _check(isinstance(args.get("sound_id"), str) and args["sound_id"] in issued, "library_id")
    if verb == "play_sound":
        _check(args.get("output", "inline") == "inline", "library_output")
        args = {**args, "output": "inline"}
    if verb in {"play_sound", "download_sound"}:
        _check(issued[args["sound_id"]], "library_unverified")
    try:
        with tempfile.TemporaryDirectory(dir=ctx.work) as tmp:
            root = safe(ctx.work, Path(tmp).name)
            result = _invoke(ctx, verb, args, root)
            if verb == "play_sound":
                _check([b["type"] for b in result] == ["text", "audio"]
                       and result[1]["mimeType"] == "audio/wav", "library_transport")
                wav = base64.b64decode(result[1]["data"], validate=True)
                _check(wav[:4] == b"RIFF", "library_transport")
                return [_inline("audio", _wave(*_decode(wav, 20)))]
            _check(len(result) == 1 and result[0]["type"] == "text", "library_transport")
            info = _json(result[0]["text"].encode())
            if verb == "search_sounds":
                for entry in info["sounds"]:
                    _check(re.fullmatch("[0-9a-f]{12}", entry["sound_id"]), "library_id")
                    issued.setdefault(entry["sound_id"], False)
            if verb == "get_sound":
                _check(info["sound_id"] == args["sound_id"] and info["channels"] in (1, 2)
                       and 8000 <= info["rate"] <= 96000 and info["license"] == "CC0 1.0",
                       "library_source")
                issued[info["sound_id"]] = True
            if verb == "download_sound":
                _check(info["sound_id"] == args["sound_id"], "library_id")
                _download(ctx, root, info)
            return [{"type": "text", "text": canonical(info).decode()}]
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        raise Fault("library_call", "Installed catalog call unavailable") from None


def _packet(media: tuple[Doc, ...], blind: bool) -> dict[str, Doc]:
    packet: dict[str, Doc] = {}
    for item in media:
        row = validate("Media", item).copy()
        handle = row["handle"]
        _check(handle not in packet and (not blind or (_HANDLE.fullmatch(handle)
               and (len(handle) == 32 or row["kind"] == "audio"))), "media_handle")
        _check((row["kind"] == "image" and row["lengthMs"] == 0)
               or (row["kind"] == "audio" and 0 < row["lengthMs"] <= 30000), "media_duration")
        packet[handle] = row
    return packet


def _content(row: Doc, data: bytes) -> Doc:
    if row["kind"] == "image":
        return _inline("image", _clean_image(data))
    pcm, rate, fmt = _decode(data, _MAX_CLIP)
    _check(abs(len(pcm) * 1000 / rate - row["lengthMs"]) < 1, "media_duration")
    return _inline("audio", _wave(pcm, rate, fmt))


def serve(ctx: Ctx, media: tuple[Doc, ...], *, blind: bool) -> Tool:
    """Bind a job-local snapshot. C registers only the permitted verbs for that job."""
    packet = _packet(media, blind)
    catalog: dict[str, bool] = {}

    def call(name: str, args: Doc) -> list[Doc]:
        ctx.pulse()
        _check(isinstance(args, dict) and isinstance(name, str), "media_arguments")
        if name.startswith("sound_library.") and not blind:
            return _library(ctx, name, args, catalog)
        if name == "sound_library.play_sound":
            _check(args.keys() == {"sound_id", "output"} and args["output"] == "inline", "media_arguments")
            handle = args["sound_id"]
            _check(isinstance(handle, str) and len(handle) == 12, "media_handle")
            kind = "audio"
        else:
            _check(name in ("media.frame", "media.listen"), "media_verb")
            _check(args.keys() == {"handle"}, "media_arguments")
            handle = args["handle"]
            _check(not blind or (isinstance(handle, str) and len(handle) == 32), "media_handle")
            kind = "image" if name == "media.frame" else "audio"
        _check(isinstance(handle, str) and handle in packet and packet[handle]["kind"] == kind,
               "media_handle")
        row = packet[handle]
        block = _content(row, _raw(ctx, row["file"], 40 * _MIB))
        ctx.pulse()
        return [block]

    return call


def _staged(root: Path) -> dict[str, Doc]:
    """Materialize once from a broker-only, read-only root. Never enumerate it."""
    _check(root.is_absolute() and not str(root).startswith(("//", "\\\\")), "stage_root")
    path = safe(root, "packet.json")
    _check(path.stat().st_size <= _MIB, "stage_size")
    files = validate("Manifest", _json(path.read_bytes()))
    _check(files["kind"] == "packet" and len(files["files"]) <= 120, "stage_packet")
    blocks: dict[str, Doc] = {}
    size = 0
    for item in files["files"]:
        handle = item["path"]
        size += item["bytes"]
        _check(_HANDLE.fullmatch(handle) and handle not in blocks, "media_handle")
        _check(item["media"] in _MIME.values() and 0 < item["bytes"] <= 40 * _MIB
               and size <= 256 * _MIB, "stage_size")
        path = safe(root, handle)
        _check(path.stat().st_size == item["bytes"], "media_size")
        data = path.read_bytes()
        _check(_sha(data) == item["sha"], "media_digest")
        if item["media"] == "audio/wav":
            _check(data.startswith(b"RIFF"), "audio_format")
            blocks[handle] = _inline("audio", _wave(*_decode(data, _MAX_CLIP)))
        else:
            blocks[handle] = _inline("image", _clean_image(data))
    return blocks


async def _stdio() -> None:
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    blocks = _staged(Path(os.environ.get("MEDIA_REVIEW_ROOT", "")))
    server = Server("media_review")
    names = {"listen": "audio", "frame": "image"}
    schema = {"type": "object", "additionalProperties": False, "required": ["handle"],
              "properties": {"handle": {"type": "string", "pattern": "^" + _HANDLE.pattern + "$"}}}

    @server.list_tools()
    async def tools() -> list[types.Tool]:
        return [types.Tool(name=n, description=f"Return one assigned inline {k} block.",
                           inputSchema=schema, annotations=types.ToolAnnotations(readOnlyHint=True))
                for n, k in names.items() if any(b["type"] == k for b in blocks.values())]

    @server.call_tool()
    async def call(name: str, arguments: Doc) -> list[types.AudioContent | types.ImageContent]:
        block = blocks.get(arguments.get("handle"))
        if not block or block["type"] != names.get(name) or arguments.keys() != {"handle"}:
            raise ValueError("Unassigned media")
        cls = types.AudioContent if block["type"] == "audio" else types.ImageContent
        return [cls.model_validate(block)]

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())



def _db(amplitude: float) -> float:
    return 20 * math.log10(max(amplitude, 1e-12))


def _levels(ctx: Ctx, pcm: np.ndarray, rate: int) -> tuple[float, float, list[float]]:
    """BS.1770 via libavfilter ebur128. Keep a conservative bound on rounded peak metadata.

    https://www.itu.int/rec/R-REC-BS.1770/en
    https://ffmpeg.org/ffmpeg-filters.html#ebur128-1
    """
    layout = "stereo" if pcm.shape[1] == 2 else "mono"
    graph = av.filter.Graph()
    src = graph.add_abuffer(sample_rate=rate, format="dblp", layout=layout)
    meter = graph.add("ebur128", "metadata=1:peak=true")
    dst = graph.add("abuffersink")
    graph.link_nodes(src, meter, dst)
    graph.configure()
    energy = np.zeros(pcm.shape[1])
    peak = 0.
    integrated = None
    # A short zero tail drains the peak resampler even for sub-block impulses.
    for i in range(0, len(pcm), rate):
        ctx.pulse()
        part = pcm[i:i + rate].astype(np.float64)
        energy += np.sum(part * part, axis=0)
        peak = max(peak, float(np.abs(part).max()))
        last = i + len(part) == len(pcm)
        if last:
            part = np.pad(part, ((0, rate // 10), (0, 0)))
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(part.T), format="dblp", layout=layout)
        frame.pts, frame.sample_rate = i, rate
        src.push(frame)
        if last:
            src.push(None)
        while True:
            try:
                block = dst.pull()
            except (av.error.BlockingIOError, av.error.EOFError):
                break
            tags = block.metadata
            if "lavfi.r128.true_peak" in tags:
                peak = max(peak, float(tags["lavfi.r128.true_peak"]) + .0005)
                if integrated is None or block.pts + block.samples <= len(pcm):
                    integrated = float(tags["lavfi.r128.I"])
    _check(integrated is not None and math.isfinite(integrated + peak), "audio_meter")
    return _db(peak), integrated, [_db(math.sqrt(v / len(pcm))) for v in energy]


def _match(pcm: np.ndarray, cue: np.ndarray, rate: int, center: int,
           floor: float) -> int | None:
    """Locate a post-pan cue in the actual mix, using a bounded stereo matched filter."""
    length = len(cue)
    first = max(0, center - rate // 4)
    window = pcm[first:center + length + rate // 4].astype(np.float64)
    if len(window) < length:
        return None
    n = 1 << (len(window) + length - 2).bit_length()
    product = np.fft.rfft(window, n, axis=0) * np.fft.rfft(cue[::-1], n, axis=0)
    dot = np.fft.irfft(product.sum(axis=1), n)[length - 1:len(window)]
    power = np.cumsum(np.r_[0., np.sum(window * window, axis=1)])
    energy = power[length:] - power[:-length]
    ref = float(np.sum(cue.astype(np.float64) ** 2))
    _check(ref > 1e-9, "cue_silent")
    correlation = dot / np.sqrt(ref * np.maximum(energy, 1e-12))
    best = int(np.argmax(correlation))
    # A loud unrelated sound, an inaudible trace, and an equally plausible second
    # onset are all insufficient proof. Never choose the closest convenient peak.
    projected = dot[best] / math.sqrt(ref * cue.size)
    other = np.abs(np.arange(len(correlation)) - best) > rate // 100
    if (correlation[best] < .55 or _db(projected) < floor
            or np.any(correlation[other] >= .99 * correlation[best])):
        return None
    if cue.shape[1] == 2 and np.sum((cue[:, 0] - cue[:, 1]) ** 2) > .01 * ref:
        reverse = float(np.sum(window[best:best + length] * cue[:, ::-1]))
        if reverse >= dot[best]:  # Swapped stereo or a collapsed spatial cue.
            return None
    return first + best


def _seam(pcm: np.ndarray, rate: int, point: int, period: int) -> tuple[float, bool]:
    """Compare each channel's jump with its internal p99 and test loop recurrence."""
    radius = min(rate // 10, period // 2, point, len(pcm) - point)
    _check(radius >= rate // 100 and point >= period, "seam_range")
    left, right = pcm[point - radius:point], pcm[point:point + radius]
    diff = np.abs(np.diff(np.stack((left, right)), axis=1))
    bound = np.quantile(diff, .99, axis=(0, 1)) + 2 / 32768
    jump = float(np.max(np.abs(right[0] - left[-1]) / bound))
    former = pcm[point - period:point - period + radius]
    energy = float(np.sum(right ** 2) + np.sum(former ** 2))
    recurrent = energy > 1e-9 and float(np.sum((right - former) ** 2)) <= .05 * energy
    return jump, recurrent and jump <= 1.1


def _active(pcm: np.ndarray, cue: np.ndarray, rate: int, start: int, at: int) -> bool:
    """An observed attack does not prove the voice survived pool pressure."""
    if not start <= at < start + len(cue):
        return False
    a = max(start, at - rate // 100)
    b = min(start + len(cue), at + rate // 100)
    part = cue[a - start:b - start]
    energy = float(np.sum(part * part))
    # At least a quarter of the reference amplitude in a 20 ms local window.
    return energy > 1e-9 and float(np.sum(pcm[a:b] * part)) >= .25 * energy


def _expectations(ctx: Ctx, events: Hash, source: Hash) -> tuple[Doc, Doc, list[Doc], bytes]:
    manifest = validate("Manifest", ctx.read("Manifest", events))
    files = {f["path"]: f for f in manifest["files"]}
    sources = [files[p] for p in ("source.wav", "source.flac", "source.ogg") if p in files]
    _check(manifest["kind"] == "evidence" and len(files) == len(manifest["files"])
           and {"trial.json", "events.jsonl"} <= files.keys() and len(sources) == 1
           and sources[0]["sha"] == source, "audio_manifest")
    trial = validate("Trial", _json(_file(ctx, files["trial.json"], _MIB)))
    rows: list[Doc] = []
    units = {"warning": "dBFS", "contact": "dBFS", "overlap": "voices", "seam": "samples"}
    event_file = files["events.jsonl"]
    empty = event_file["bytes"] == 0 and event_file["sha"] == _sha(b"") and ctx.raw(event_file["sha"])==b""
    for tagged in _rows(b"" if empty else _file(ctx,event_file,4*_MIB),4096):
        _check(tagged.keys() == {"kind", "data"} and tagged["kind"] == "Sample", "audio_event")
        row = validate("Sample", tagged["data"])
        name, value = row["name"], row["value"]
        _check(units.get(name) == row["unit"] and (not rows or row["wallMs"] >= rows[-1]["wallMs"]),
               "audio_event")
        if name in ("warning", "contact"):
            _check(-90 <= value <= 0, "cue_level")
        else:
            _check(type(value) is int and value >= 2, "audio_event")
        rows.append(row)
    return trial, files, rows, _file(ctx, sources[0], 768 * _MIB)


def audio_checks(ctx: Ctx, source: Hash, events: Hash) -> tuple[Doc, ...]:
    """Measure actual PCM against protected expectations. No model or playback device."""
    trial, files, rows, raw = _expectations(ctx, events, source)
    pcm, rate, _ = _decode(raw, _MAX_MS // 1000)
    _check(len(pcm) * 1000 <= rate * trial["durationMs"], "audio_trial")
    try:
        peak, loudness, channels = _levels(ctx, pcm, rate)
    except (av.FFmpegError, ValueError, TypeError, OverflowError):
        raise Fault("audio_meter", "Peak and loudness meter unavailable") from None

    checks: list[Doc] = []

    def add(name: str, passed: bool | None, reason: str, metrics: list[tuple[str, float, str, int]],
            at: int | None = None) -> None:
        cid = "audio." + name
        result = "unknown" if passed is None else "pass" if passed else "fail"
        measures = [dict(name=k, value=float(v), unit=u, n=n, phase="mix") for k, v, u, n in metrics if n]
        anchors = [dict(file=source, atMs=at, locator=cid), dict(file=events, atMs=None, locator="events.jsonl")]
        checks.append(validate("Check", dict(
            id=cid, build=trial["build"], profile=trial["profile"], seed=trial["seed"], runId=trial["id"],
            expected=[cid], observed=[cid] if passed else [], result=result, metrics=measures,
            anchors=anchors, reason="measured" if passed else reason)))

    levels = [(f"rms{i}", level, "dBFS", len(pcm)) for i, level in enumerate(channels)]
    if len(pcm) >= .4 * rate:
        levels.append(("integrated", loudness, "LUFS", len(pcm)))
    add("pcm", max(channels) > -90, "silent_stream", levels)
    add("peak", peak <= -1, "true_peak", [("truePeak", peak, "dBTP", len(pcm))])

    starts: set[tuple[str, int]] = set()
    offsets: list[tuple[float, int]] = []
    missed: list[Doc] = []
    joins: list[tuple[float, bool, int]] = []
    loops: dict[str, list[tuple[int, int]]] = {}
    overlap = [(round(e["wallMs"] * rate / 1000), e["value"], e["wallMs"])
               for e in rows if e["name"] == "overlap"]
    active = [0] * len(overlap)
    for event in rows:
        ctx.pulse()
        name, phase, ms = event["name"], event["phase"], event["wallMs"]
        point = round(ms * rate / 1000)
        _check(point < len(pcm), "audio_event_time")
        if name == "overlap":
            continue
        elif name == "seam":
            period = event["value"]
            loop = loops.setdefault(phase, [])
            jump, ok = _seam(pcm, rate, point, period)
            if loop:
                last, prior = loop[-1]
                ok &= prior == period and abs(point - last - period) <= 1
            loop.append((point, period))
            joins.append((jump, ok, ms))
        else:
            path = f"cues/{phase}.wav"
            _check(path in files, "cue_missing")
            cue, sr, _ = _decode(_file(ctx, files[path], 4 * _MIB), 2)
            _check(sr == rate and cue.shape[1] == pcm.shape[1] and len(cue) >= sr // 100, "cue_format")
            when = _match(pcm, cue, rate, point, event["value"])
            if when is None or (files[path]["sha"], when) in starts:
                missed.append(event)
            else:
                starts.add((files[path]["sha"], when))
                for i, (at, _, _) in enumerate(overlap):
                    active[i] += int(_active(pcm, cue, rate, when, at))
                offsets.append((abs(when - point) * 1000 / rate, ms))
    count = len(starts) + len(missed)
    warnings = [e for e in missed if e["name"] == "warning"]
    add("starts", not missed if count else None,
        "missed_warning" if warnings else "missing_or_ambiguous_start" if missed else "no_cues",
        [("missed", len(missed), "cues", count), ("missedWarnings", len(warnings), "cues", count)],
        (warnings or missed)[0]["wallMs"] if missed else None)
    worst, at = max(offsets, default=(0., None))
    add("sync", False if worst > 50 else True if count and not missed else None,
        "timing_offset" if worst > 50 else "unmeasured_start",
        [("maxOffset", worst, "ms", len(offsets))], at)
    bad = [ms for _, ok, ms in joins if not ok]
    enough = bool(loops) and all(len(group) >= 3 for group in loops.values())
    add("seams", False if bad else True if enough else None, "loop_seam" if bad else "insufficient_seams",
        [("maxJumpP99", max((j[0] for j in joins), default=0.), "ratio", len(joins))],
        bad[0] if bad else None)
    deficits = [(need - active[i], ms) for i, (_, need, ms) in enumerate(overlap)]
    deficit, at = max(deficits, default=(0, None))
    add("overlap", deficit <= 0 if deficits else None, "voice_shortfall" if deficits else "no_overlap",
        [("missingVoices", max(0, deficit), "voices", len(deficits))], at)
    return tuple(checks)


if __name__ == "__main__":
    try:
        asyncio.run(_stdio())
    except (Fault, OSError, ValueError):
        sys.exit("Invalid or unavailable media packet")

