"""Window-only VFR recording, process-tree audio and optical clock verification.

See work/copy-020-motion/record.py and work/whale-lab/record.py in the star game.
All paths, handles, roles and launch metadata come from the trusted play session.
"""
from __future__ import annotations

import base64
import ctypes as ct
import io
import secrets
import statistics
import struct
import subprocess
import threading
import time
import wave
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import soundfile as sf
from PIL import Image

from contracts import Ctx, Doc, Fault, canonical, safe, validate
from studio import guard

_LISTENER = Path(__file__).with_name("listen.exe")
_RATE = 48_000
_TICK = Fraction(1, 1_000_000)


def _require(condition: object, code: str) -> None:
    if not condition:
        raise Fault(code, "Studio capture rejected")


@dataclass(frozen=True)
class _Source:
    target: guard._Binding
    exe: Path
    derivative: str
    delta: str
    environment: str
    paired: bool = False


# A PID/HWND alone never authorizes a new recording.
_sources: dict[tuple[int, str, str], _Source] = {}


def _bind(ctx: Ctx, source: _Source) -> None:
    t = source.target
    key = id(ctx), t.trial, t.client
    _require(key not in _sources and t.play and len(t.nonce) == 32, "capture_binding")
    _sources[key] = source


def _pixels(target: guard._Binding) -> Image.Image:
    """Use the child DC only. Never read a desktop DC or the whole Studio window."""
    import win32con
    import win32gui as gui
    from ctypes import wintypes as wt

    w, h = target.size
    dc = gui.GetDC(target.hwnd)
    _require(dc, "capture_dc")
    dest = gui.CreateCompatibleDC(dc)
    try:
        gdi = ct.WinDLL("gdi32")
        gdi.CreateDIBSection.restype = wt.HBITMAP
        info = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        pixels = ct.c_void_p()
        bitmap = gdi.CreateDIBSection(wt.HDC(dc), info, 0, ct.byref(pixels), None, 0)
        _require(bitmap and pixels.value, "capture_buffer")
        old = gui.SelectObject(dest, bitmap)
        try:
            gui.BitBlt(dest, 0, 0, w, h, dc, 0, 0, win32con.SRCCOPY)
            _require(gdi.GdiFlush(), "capture_buffer")
            return Image.frombytes("RGB", (w, h), ct.string_at(pixels, 4*w*h), "raw", "BGRX")
        finally:
            gui.SelectObject(dest, old)
            gui.DeleteObject(bitmap)
    finally:
        gui.DeleteDC(dest)
        gui.ReleaseDC(target.hwnd, dc)


def _optical(image: Image.Image, target: guard._Binding) -> tuple[int, int]:
    x = target.marker_x
    _require(image.size == target.size and 0 <= x <= image.width - 180, "viewport")
    bits = 0
    for i in range(60):
        r, g, b = image.getpixel((x + i * 3 + 1, 1))
        # Roblox tints the whole screen red when a player is hurt. Magenta still has more
        # blue than green and green less, so compare the two instead of exact colors.
        _require(abs(b - g) > 24, "frame_marker")
        bits |= (b > g) << i
    _require(bits & 0xffffffff == int(target.nonce[:8], 16)
             and "c" + str(bits >> 58) == target.client, "frame_nonce")
    game = (bits >> 32) & 0xffffff
    mark = (bits >> 56) & 3
    _require(mark < 3, "frame_marker")
    image.paste((255, 255, 255) if mark else (0, 0, 0), (x, 0, x+180, 3))
    extent = image.crop((0, 3, *image.size)).resize((32, 24)).getextrema()
    _require(max(high for _, high in extent) > 5, "black_frame")
    return game, mark


def _wav(data: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((2, 2, _RATE, 0, "NONE", ""))
        out.writeframes(data)
    return buf.getvalue()


def _pcm(raw: bytes) -> np.ndarray:
    try:
        with wave.open(io.BytesIO(raw)) as f:
            frames = f.getnframes()
            data = f.readframes(frames)
            _require(f.getparams()[:3] == (2, 2, _RATE) and len(data) == 4 * frames
                     and frames > 0 and len(raw) == 44 + len(data), "missing_pcm")
    except (wave.Error, EOFError, ValueError):
        raise Fault("missing_pcm", "Invalid or missing stereo WAV") from None
    pcm = np.frombuffer(data, "<i2").reshape(-1, 2)
    _require(pcm.any(), "missing_pcm")
    return pcm


def _chirp(pcm: np.ndarray, tone: np.ndarray, at: int) -> int:
    """Near a flash, locate the actual bundled sound by normalized correlation."""
    lo = max(0, at - _RATE)
    data = pcm[lo:at + len(tone) + _RATE].mean(axis=1)
    n = len(tone)
    _require(len(data) >= n >= 480 and np.any(tone), "missing_chirp")
    length = 1 << (len(data) + n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(data, length) * np.fft.rfft(tone[::-1], length), length)
    if np.abs(data).max() <= 1:
        raise Fault("missing_chirp", "The client played no sound at all")
    energy = np.cumsum(np.r_[0., data * data])
    score = corr[n - 1:len(data)] / np.sqrt(np.maximum(1., energy[n:] - energy[:-n]) * (tone @ tone))
    peak = int(score.argmax())
    # Loud game sound over the chirp lowers its score, but nothing else in the window comes close to it.
    rest = np.r_[0., score[:max(0, peak-_RATE//5)], score[peak+_RATE//5:]].max()
    _require(score[peak] >= .35 or score[peak] >= max(.16, 2*rest), "missing_chirp")
    return peak + lo


def _quality(pts: list[Doc], clocks: list[tuple[int, int]], pcm: np.ndarray,
             tone: np.ndarray) -> float:
    _require(len(clocks) == len(pts) >= 3, "missing_video")
    gaps = np.diff([row["ptsUs"] for row in pts])
    frame = statistics.median(gaps)
    _require(0 < frame <= 100_000 and min(gaps) >= 1000, "frame_drop")
    drops = np.flatnonzero(gaps > 2 * frame)
    marks: list[tuple[int, int]] = []
    last, tag = -1, 0
    for i, (row, (game, flash)) in enumerate(zip(pts, clocks)):
        tick = row["ptsUs"]
        _require(game > last, "stale_frame")
        _require(row["frame"] == i and row["wallUs"] - pts[0]["wallUs"] == tick
                 and row["sampleIndex"] == round(tick * .048), "pts_clock")
        if flash and flash != tag:
            marks.append((flash, i))
        last, tag = game, flash
    _require([n for n, _ in marks] == [1, 2] and clocks[0][1] == clocks[-1][1] == 0,
             "sync_markers")
    _require(pts[-1]["sampleIndex"] < len(pcm) <= pts[-1]["sampleIndex"] + frame * .096,
             "pcm_length")
    start, end = (i for _, i in marks)
    if len(drops):
        last_gap = int(drops[-1])+1
        _require(last_gap < start and pts[last_gap]["ptsUs"] < 1_000_000, "frame_drop")
    offsets = []
    for i in (start, end):
        at = pts[i]["sampleIndex"]
        offsets.append((_chirp(pcm, tone, at) - at) / .048)
    elapsed = pts[end]["ptsUs"] - pts[start]["ptsUs"]
    drift = max(abs(offsets[0]), abs(offsets[1]), abs(offsets[1] - offsets[0]),
                abs(elapsed - (clocks[end][0] - clocks[start][0]) * 1000))
    _require(drift <= frame, "capture_drift")
    # Still reject the entire recording, even a gap before calibration.
    _require(not len(drops), "capture_startup_gap")
    return float(drift / 1000)


def _sample(wall: int, game: int, name: str, value: float, unit: str, phase: str) -> Doc:
    return dict(wallMs=wall, gameMs=game, name=name, value=value, unit=unit, phase=phase)


def _pair_due(gap_us: int, last_game: int, game: int, edge: bool) -> bool:
    # A poll can sample the same scanout twice. Do not encode duplicates.
    # A stuck clock or reversal still fails, including during calibration. A shorter pause is for _quality to judge.
    _require(game >= last_game and (game != last_game or gap_us < 1_000_000), "stale_frame")
    return game > last_game and (edge or gap_us >= 66_667)


@dataclass
class _Recording:
    ctx: Ctx
    trial: Doc
    source: _Source
    root: Path
    audio: subprocess.Popen[bytes] | None = None
    stop: threading.Event = field(default_factory=threading.Event)
    ready: threading.Event = field(default_factory=threading.Event)
    failed: Fault | None = None
    first_us: int = 0
    sample_us: int = 0
    pts: list[Doc] = field(default_factory=list)
    clocks: list[tuple[int, int]] = field(default_factory=list)
    trace: list[Doc] = field(default_factory=list)
    latest: tuple[Image.Image, int, int] | None = None
    thread: threading.Thread | None = None
    monitor: threading.Thread | None = None
    pipe_lock: threading.Lock = field(default_factory=threading.Lock)

    def log(self, kind: str, data: Doc) -> None:
        validate(kind, data)
        self.trace.append(dict(kind=kind, data=data))

    def check(self) -> None:
        if self.failed:
            raise self.failed
        guard._fence(self.ctx).check()

    def _pipe(self, abort: bool) -> None:
        with self.pipe_lock:
            proc = self.audio
            if proc and proc.stdin and not proc.stdin.closed:
                try:
                    proc.stdin.write(b"ABORT\n" if abort else b"STOP\n")
                    proc.stdin.close()
                except OSError:
                    pass

    def watch(self) -> None:
        # Remain revocable even while waiting for WASAPI activation or a blocked encoder.
        try:
            while not self.stop.wait(.15):
                guard._check(self.ctx)
        except BaseException:
            guard._fence(self.ctx).set()
            self.stop.set()
            self._pipe(True)
            self.ready.set()

    def run(self) -> None:
        try:
            self._record()
        except BaseException as exc:
            try:
                # A partner's fault closes this pipe too. Report the first one.
                guard._fence(self.ctx).check()
                self.failed = exc if isinstance(exc, Fault) else Fault("capture_lost", "Capture interrupted")
                raise self.failed
            except Fault as first:
                self.failed = first
                guard._fence(self.ctx).set()
        finally:
            self._pipe(bool(self.failed))
            self.ready.set()

    def _record(self) -> None:
        target = self.source.target
        proc = self.audio
        assert proc and proc.stdout
        first = proc.stdout.readline(32)
        _require(first.strip().isdigit(), "missing_pcm")
        self.sample_us = int(first) // 10
        with av.open(str(self.root / "video.mp4"), "w", options={"video_track_timescale": "1000000"}) as mux:
            stream = mux.add_stream("libx264", rate=15, options={"preset": "veryfast", "crf": "15",
                                                               "tune": "zerolatency"})
            stream.codec_context.width, stream.codec_context.height = target.size
            stream.codec_context.pix_fmt = "yuv444p"
            stream.time_base = stream.codec_context.time_base = _TICK
            seen = 0
            first_flash = None
            while not self.stop.is_set():
                now = time.monotonic()
                _require(proc.poll() is None, "audio_gap" if proc.returncode == 3 else "audio_lost")
                # Check between every frame, including when the player callback is idle.
                guard._check(self.ctx)
                guard._session()
                guard._window(target, self.source.exe)
                guard._check(self.ctx)
                if self.stop.is_set():
                    break
                image = _pixels(target)
                stamp = time.perf_counter_ns() // 1000
                game, flash = _optical(image, target)
                # The two clients scan out independently. Between scheduled
                # frames, latch the first observed calibration edge as a
                # real VFR frame with its actual capture time. No re-timing.
                self.first_us = self.first_us or stamp
                tick = stamp - self.first_us
                # One client keeps its pace and only skips a repeat. A pair also spaces its samples.
                if self.pts and not _pair_due(tick-self.pts[-1]["ptsUs"], self.clocks[-1][0], game,
                                              not self.source.paired or flash > seen):
                    self.stop.wait(.006)
                    continue
                if flash == 1 and not seen:
                    first_flash = now
                seen = max(seen,flash)
                _require(not self.clocks or game > self.clocks[-1][0], "stale_frame")
                frame = av.VideoFrame.from_image(image)
                frame.pts, frame.time_base = tick, _TICK
                mux.mux(stream.encode(frame))
                self.pts.append(dict(frame=len(self.pts), ptsUs=tick, wallUs=stamp,
                                     sampleIndex=round(tick * .048)))
                self.clocks.append((game, flash))
                self.log("Sample", _sample(tick // 1000, game, "flash", flash, "marker", "capture"))
                self.latest = (image, tick, game)
                self.ready.set()
                wait = max(0., now + 1/15 - time.monotonic())
                # Both edges are outside the fixed six-turn route. Poll
                # near calibration only, leaving gameplay at its normal rate.
                fast = self.source.paired and (seen == 0 or
                       (seen == 1 and first_flash is not None and now-first_flash > 5))
                self.stop.wait(min(.012,wait) if fast else wait)
            mux.mux(stream.encode())

    def inline(self) -> tuple[int, int, list[Doc]]:
        self.check()
        _require(self.latest is not None, "missing_video")
        image, tick, game = self.latest
        _require(0 <= time.perf_counter_ns() // 1000 - self.first_us - tick < 250_000, "stale_frame")
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        end = round((self.first_us + tick - self.sample_us) * .048)
        n = min(_RATE, end)
        _require(n >= 4800, "missing_pcm")
        # The recorder owns DELETE access so it can discard aborted streams.
        # A normal CRT read handle would deny that share and fail on Windows.
        import win32file
        from contextlib import closing
        with closing(win32file.CreateFile(str(self.root / "raw.wav"), win32file.GENERIC_READ,
                                  win32file.FILE_SHARE_READ | win32file.FILE_SHARE_WRITE |
                                  win32file.FILE_SHARE_DELETE, None, win32file.OPEN_EXISTING, 0, None)) as f:
            offset = 44 + 4 * (end - n)
            until = time.monotonic() + .12
            while win32file.GetFileSize(f) < offset + 4*n and time.monotonic() < until:
                self.check()
                time.sleep(.005)
            win32file.SetFilePointer(f, offset, 0)
            _, audio = win32file.ReadFile(f, 4*n)
        _require(len(audio) == 4 * n, "missing_pcm")
        self.check()
        return tick // 1000, game, [
            dict(type=kind, mimeType=mime, data=base64.b64encode(data).decode("ascii"))
            for kind, mime, data in (("image", "image/png", buf.getvalue()), ("audio", "audio/wav", _wav(audio)))
        ]

    def seal(self) -> Doc:
        self.check()
        target = self.source.target
        raw = self.root / "raw.wav"
        _require(raw.is_file() and self.pts, "missing_pcm")
        pcm = _pcm(raw.read_bytes())
        first = round((self.first_us - self.sample_us) * .048)
        _require(0 <= first < _RATE * 5, "pcm_start")
        pcm = pcm[first:first + self.pts[-1]["sampleIndex"] + 1]
        tone, rate = sf.read(self.source.exe.parent / "content/sounds/volume_slider.ogg")
        _require(rate == _RATE and tone.ndim == 1, "chirp_format")
        drift = _quality(self.pts, self.clocks, pcm, tone)
        with av.open(str(self.root / "video.mp4")) as mux:
            ticks = [round(f.pts * f.time_base * 1_000_000) for f in mux.decode(video=0)]
            _require(ticks == [p["ptsUs"] for p in self.pts], "video_pts")
        (self.root / "mix.wav").write_bytes(_wav(pcm.tobytes()))
        raw.unlink()
        for name, rows in (("trace", self.trace), ("pts", self.pts)):
            with (self.root / (name + ".jsonl")).open("xb") as out:
                for row in rows:
                    out.write(canonical(row) + b"\n")

        def file(name: str, mime: str) -> Doc:
            path = safe(self.root, name)
            data = path.read_bytes()
            return dict(path=f"evidence/{target.trial}/{target.client}/{name}",
                        sha=self.ctx.blob(data), media=mime, bytes=len(data))

        seconds, fraction = divmod(target.start, 10_000_000)
        stamp = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)
        return validate("Capture", dict(
            trial=target.trial, build=self.trial["build"], profile=self.trial["profile"],
            derivative=self.source.derivative, delta=self.source.delta, client=target.client,
            environment=self.source.environment, method="Studio client DC + WASAPI PID tree",
            video=file("video.mp4", "video/mp4"), audio=file("mix.wav", "audio/wav"),
            pts=file("pts.jsonl", "application/x-ndjson"), trace=file("trace.jsonl", "application/x-ndjson"),
            driftMs=drift, drops=0, verified=True, pid=target.pid,
            start=stamp.strftime("%Y-%m-%dT%H:%M:%S") + f".{fraction:07d}Z"))


_recordings: dict[str, _Recording] = {}


def start(ctx: Ctx, trial: Doc, client: str, pid: int, hwnd: int) -> str:
    validate("Trial", trial)
    source = _sources.pop((id(ctx), trial["id"], client), None)
    _require(source and source.target.pid == pid and source.target.hwnd == hwnd
             and trial["mode"] not in ("perf", "clean"), "capture_binding")
    assert source
    t = source.target
    _require(_LISTENER.is_file(), "listener_missing")
    root = safe(ctx.game, f"loop/evidence/{t.trial}/{client}", write=True)
    _require(not root.exists(), "capture_reuse")
    root.mkdir(parents=True)
    rec = _Recording(ctx, trial.copy(), source, root)
    rid = secrets.token_hex(16)
    _recordings[rid] = rec
    try:
        guarded = guard.guarded
        guarded(ctx, lambda: guard._window(t, source.exe))

        def launch() -> None:
            rec.audio = subprocess.Popen([
                str(_LISTENER), "--pid", str(pid), "--start", str(t.start),
                "--out", str(root / "raw.wav"), "--max-ms", str(min(1800000, trial["durationMs"] + 90000))],
                cwd=root, env=guard._environment(root), creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.PIPE, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

        guarded(ctx, launch)
        rec.monitor = threading.Thread(target=rec.watch, daemon=True)
        rec.monitor.start()
        rec.thread = threading.Thread(target=rec.run, daemon=True)
        rec.thread.start()
        _require(rec.ready.wait(6), "capture_timeout")
        rec.check()
        return rid
    except BaseException:
        finish(ctx, rid, abort=True)
        raise


def finish(ctx: Ctx, recording: str, *, abort: bool = False) -> Doc | None:
    rec = _recordings.get(recording)
    _require(rec is not None and rec.ctx is ctx, "recording_id")
    assert rec
    del _recordings[recording]
    rec.stop.set()
    if abort:
        rec._pipe(True)
    if rec.thread:
        rec.thread.join(4)
    if rec.monitor:
        rec.monitor.join(2.5)
    proc = rec.audio
    if proc:
        try:
            proc.wait(3)
        except subprocess.TimeoutExpired:
            # An owned recorder subprocess only. No Studio/native cleanup actions.
            proc.kill()
            proc.wait(2)
            rec.failed = Fault("recorder_timeout", "Recorder did not close its pipe")
        if proc.stdout:
            proc.stdout.close()
    if abort:
        return None
    rec.check()
    _require(proc and proc.returncode == 0 and rec.thread and not rec.thread.is_alive()
             and not (rec.monitor and rec.monitor.is_alive()),
             "recorder_exit")
    ctx.pulse()
    return rec.seal()
