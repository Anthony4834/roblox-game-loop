"""Offline acceptance for V1_PLAN §M. No desktop, network, provider or live receipt."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import av
import numpy as np
import soundfile as sf
from PIL import Image, PngImagePlugin

from contracts import Ctx, Doc, Fault, canonical, validate

_ROOT = Path(__file__).resolve().parents[1]
_NOW = datetime(2026, 12, 21, 2, tzinfo=timezone.utc)
_AT = "2026-12-21T02:00:00Z"
_SR = 48000


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location("loop_" + name, _ROOT / "mcp" / (name + ".py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


media = _load("media_review")
gate = _load("audio_gate")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _wav(pcm: np.ndarray, rate: int = _SR, subtype: str = "PCM_16") -> bytes:
    buf = io.BytesIO()
    sf.write(buf, pcm, rate, format="WAV", subtype=subtype)
    return buf.getvalue()


def _tone(ms: int = 800, hz: int = 600) -> np.ndarray:
    mono = .2 * np.sin(2 * np.pi * hz * np.arange(ms * 48) / _SR)
    return np.stack([mono, mono], axis=1)


class Case(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.objects: dict[str, bytes] = {}
        self.reads = 0
        self.pulses = 0
        self.ctx = Ctx(game=self.work, work=self.work, run="test", now=lambda: _NOW,
                       read=lambda k, h: validate(k, json.loads(self.raw(h))),
                       raw=self.raw, blob=self.blob, put=self.put, pulse=self.pulse,
                       emit=lambda *_: self.fail("unexpected supervisor event"))

    def pulse(self) -> None:
        self.pulses += 1

    def raw(self, digest: str) -> bytes:
        self.reads += 1
        if digest not in self.objects:
            raise Fault("missing", "Unknown object")
        return self.objects[digest]

    def blob(self, data: bytes) -> str:
        self.objects[_sha(data)] = data
        return _sha(data)

    def put(self, kind: str, data: Doc) -> str:
        return self.blob(canonical(validate(kind, data)))

    def file(self, path: str, data: bytes, mime: str = "application/json") -> Doc:
        return dict(path=path, sha=self.blob(data), bytes=len(data), media=mime)

    def profile(self, rate: int = _SR, mode: str = "cold", preview: bytes | None = None) -> str:
        files = [self.file("media/receiver.json", canonical(dict(rate=rate, mode=mode)))]
        if preview is not None:
            files.append(self.file("media/preview.wav", preview, "audio/wav"))
        return self.put("Manifest", dict(kind="rules", files=files))

    def rejects(self, code: str, fn, *args, **kw) -> None:
        with self.assertRaises(Fault) as caught:
            fn(*args, **kw)
        self.assertEqual(caught.exception.code, code)


class Transport(Case):
    def entry(self, data: bytes, duration: int = 800) -> Doc:
        return dict(handle="3" * 32, kind="audio", file=self.blob(data), startMs=0, lengthMs=duration)

    def test_allowlist_and_exact_arguments(self) -> None:
        item = self.entry(_wav(_tone()))
        call = media.serve(self.ctx, (item,), blind=True)
        handle = item["handle"]
        item["handle"] = "a" * 32
        cases = [("media.frame", {"handle": handle}, "media_handle"),
                 ("media.listen", {"handle": handle, "start": 0}, "media_arguments"),
                 ("media.listen", {"path": "hidden.wav"}, "media_arguments"),
                 ("sound_library.get_sound", {"sound_id": "a" * 12}, "media_verb"),
                 ("listen", {"handle": handle}, "media_verb")]
        for bad in ("../secret", "C:/file", "file:stream", "//share", item["file"], item["handle"], None, []):
            cases.append(("media.listen", {"handle": bad}, "media_handle"))
        for name, args, code in cases:
            self.rejects(code, call, name, args)
        self.assertEqual(self.reads, 0)
        blocks = call("media.listen", {"handle": handle})
        self.assertEqual(self.reads, 1)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(set(blocks[0]), {"type", "mimeType", "data"})
        self.assertEqual(base64.b64decode(blocks[0]["data"]), self.objects[item["file"]])
        self.rejects("media_handle", media.serve, self.ctx, (item, item), blind=True)
        self.rejects("media_handle", media.serve, self.ctx, ({**item, "handle": "high-low"},), blind=True)
        self.objects[item["file"]] = b"substitution"
        self.rejects("media_digest", call, "media.listen", {"handle": handle})

    def test_decoder_rejects_unsafe_inputs(self) -> None:
        bad = _tone()
        bad[50] = np.nan
        cases = [("audio_channels", _wav(np.zeros((512, 3)))),
                 ("audio_nonfinite", _wav(bad, subtype="FLOAT")),
                 ("audio_duration", _wav(_tone(30001))),
                 ("audio_format", b"#EXTM3U\nhttps://example.invalid/playlist"),
                 ("audio_format", b"file:///C:/Windows/file"),
                 ("wav_length", _wav(_tone())[:-20]),
                 ("media_duration", _wav(_tone(200)))]
        for code, raw in cases:
            with self.subTest(code=code):
                row = self.entry(raw)
                call = media.serve(self.ctx, (row,), blind=True)
                self.rejects(code, call, "media.listen", {"handle": row["handle"]})
        self.assertEqual(self.reads, len(cases))

    def test_image_metadata_and_bombs(self) -> None:
        buf = io.BytesIO()
        meta = PngImagePlugin.PngInfo()
        meta.add_text("comment", "answer-is-red")
        Image.new("RGB", (13, 17), "red").save(buf, "PNG", pnginfo=meta)
        png = buf.getvalue()
        entry = dict(handle="a" * 32, kind="image", file=self.blob(png), startMs=0, lengthMs=0)
        call = media.serve(self.ctx, (entry,), blind=True)
        clean = base64.b64decode(call("media.frame", {"handle": entry["handle"]})[0]["data"])
        self.assertNotIn(b"answer-is-red", clean)
        self.assertEqual(Image.open(io.BytesIO(clean)).size, (13, 17))
        bomb = png[:16] + b"\xff" * 8 + png[24:]
        self.rejects("image_pixels", media._clean_image, bomb)

    def test_a_studio_screenshot_opens_as_a_clean_png(self) -> None:
        buf = io.BytesIO()
        Image.new("RGB", (13, 17), "red").save(buf, "JPEG", comment=b"answer-is-red")
        jpeg = buf.getvalue()
        entry = dict(handle="a" * 32, kind="image", file=self.blob(jpeg), startMs=0, lengthMs=0)
        block = media.serve(self.ctx, (entry,), blind=True)("media.frame", {"handle": entry["handle"]})[0]
        clean = base64.b64decode(block["data"])
        self.assertEqual((block["mimeType"], Image.open(io.BytesIO(clean)).format), ("image/png", "PNG"))
        self.assertNotIn(b"answer-is-red", clean)
        self.rejects("image_decode", media._clean_image, jpeg[:40])
        self.rejects("image_format", media._clean_image, b"GIF89a" + bytes(40))

    def test_float_wav_has_no_position_metadata(self) -> None:
        data = _wav(_tone(), subtype="FLOAT")
        raw = self.entry(data)
        tool = media.serve(self.ctx, (raw,), blind=True)
        got = tool("media.listen", {"handle": raw["handle"]})
        cleaned = base64.b64decode(got[0]["data"])
        self.assertNotIn(b"PEAK", cleaned)
        np.testing.assert_array_equal(sf.read(io.BytesIO(data))[0], sf.read(io.BytesIO(cleaned))[0])
        self.assertEqual(self.reads, 1)

    def test_staging_rejects_hardlinks_and_paths(self) -> None:
        data = _wav(_tone())
        handle = "a" * 32
        target = self.work / handle
        target.write_bytes(data)
        packet = self.work / "packet.json"
        file = self.file(handle, data, "audio/wav")
        packet.write_bytes(canonical(dict(kind="packet", files=[file])))
        self.assertEqual(set(media._staged(self.work)), {handle})
        os.link(target, self.work / "alias")
        self.rejects("alias", media._staged, self.work)
        for path in ("../escape", "low-high", "folder/" + handle):
            file["path"] = path
            packet.write_bytes(canonical(dict(kind="packet", files=[file])))
            self.rejects("schema" if path.startswith(".") else "media_handle", media._staged, self.work)

    def test_actual_stdio_inline_audio(self) -> None:
        handle = "2" * 32
        wav = _wav(_tone())
        (self.work / handle).write_bytes(wav)
        file = self.file(handle, wav, "audio/wav")
        (self.work / "packet.json").write_bytes(canonical(dict(kind="packet", files=[file])))
        env = {"SYSTEMROOT": os.environ["SYSTEMROOT"], "MEDIA_REVIEW_ROOT": str(self.work)}

        async def exchange() -> None:
            server = await asyncio.create_subprocess_exec(
                sys.executable, "-I", "-B", str(_ROOT / "mcp/media_review.py"), env=env,
                cwd=self.work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                limit=1 << 20)
            async def send(method: str, params: Doc, i: int | None = None) -> Doc:
                request = dict(jsonrpc="2.0", method=method, params=params)
                if i is not None:
                    request["id"] = i
                server.stdin.write(canonical(request) + b"\n")
                await server.stdin.drain()
                if i is None:
                    return {}
                response = json.loads(await server.stdout.readline())
                self.assertEqual(response["id"], i)
                return response["result"]

            try:
                await send("initialize", dict(protocolVersion="2025-06-18",
                           capabilities={}, clientInfo=dict(name="offline", version="1")), 1)
                await send("notifications/initialized", {})
                self.assertEqual([t["name"] for t in (await send("tools/list", {}, 2))["tools"]], ["listen"])
                out = await send("tools/call", dict(name="listen", arguments={"handle": handle}), 3)
                self.assertFalse(out["isError"])
                self.assertEqual(out["content"], [dict(type="audio", mimeType="audio/wav",
                                 data=base64.b64encode(wav).decode())])
                denied = await send("tools/call", dict(name="listen", arguments={"path": "a.wav"}), 4)
                self.assertTrue(denied["isError"])
            finally:
                server.stdin.close()
                if server.returncode is None:
                    try:
                        await asyncio.wait_for(server.wait(), 5)
                    except TimeoutError:
                        server.kill()
                        await server.wait()
            self.assertEqual(server.returncode, 0)

        asyncio.run(asyncio.wait_for(exchange(), 25))

    def test_installed_catalog_search_is_offline_and_ids_are_scoped(self) -> None:
        call = media.serve(self.ctx, (), blind=False)
        result = call("sound_library.search_sounds", {"query": "harp", "page_size": 1})
        found = json.loads(result[0]["text"])["sounds"][0]["sound_id"]
        other = media.serve(self.ctx, (), blind=False)
        with patch.object(media, "_invoke", return_value=[{"type": "text", "text": "ignored"},
                          media._inline("audio", _wav(_tone()))]) as invoke:
            self.rejects("library_id", other, "sound_library.play_sound", {"sound_id": found})
            self.rejects("library_output", call, "sound_library.play_sound",
                         {"sound_id": found, "output": "windows"})
            self.rejects("library_unverified", call, "sound_library.play_sound", {"sound_id": found})
            invoke.assert_not_called()
            with patch.object(media, "_invoke", return_value=[{"type": "text", "text": json.dumps(
                    dict(sound_id=found, channels=2, rate=48000, license="CC0 1.0"))}]) as detail:
                call("sound_library.get_sound", {"sound_id": found})
                detail.assert_called_once()
            out = call("sound_library.play_sound", {"sound_id": found})
            invoke.assert_called_once()
            self.assertEqual(invoke.call_args.args[2]["output"], "inline")
            self.assertEqual(invoke.call_args.args[3].parent, self.work)
            self.assertEqual(out, [media._inline("audio", _wav(_tone()))])

    def test_resampling_suppresses_aliases(self) -> None:
        result = media._convert(np.stack([_tone(hz=18000)[:, 0], _tone()[:, 0]], axis=1), _SR, 24000)
        self.assertEqual(result.shape, (19200, 2))
        self.assertLess(np.max(np.abs(result[200:-200, 0])), .001)
        self.assertGreater(np.max(np.abs(result[200:-200, 1])), .19)

    def test_download_keeps_original_credit_and_never_overwrites(self) -> None:
        sid = "deadbeef0001"
        audio = _wav(_tone())
        metadata = dict(sound_id=sid, license="CC0 1.0", bytes=len(audio), sha256=_sha(audio),
                        channels=2, rate=_SR, source="https://example.invalid/fixture")
        credit = json.dumps(metadata, indent=2).encode()

        def fake(ctx: Ctx, verb: str, args: Doc, root: Path) -> list[Doc]:
            self.assertEqual(root.parent, ctx.work)
            data = metadata.copy()
            if verb == "search_sounds":
                data = dict(sounds=[dict(sound_id=sid)])
            if verb == "download_sound":
                path = root / (sid + "-C#4.wav")
                path.write_bytes(audio)
                sidecar = root / (path.name + ".json")
                sidecar.write_bytes(credit)
                data.update(path=str(path), metadata=str(sidecar))
            return [dict(type="text", text=json.dumps(data))]

        call = media.serve(self.ctx, (), blind=False)
        with patch.object(media, "_invoke", side_effect=fake) as invoke:
            call("sound_library.search_sounds", {})
            call("sound_library.get_sound", {"sound_id": sid})
            result = call("sound_library.download_sound", {"sound_id": sid})
            paths = json.loads(result[0]["text"])
            target = self.work / paths["path"]
            self.assertEqual(target, self.work / "sound" / (sid + ".wav"))
            self.assertEqual(target.read_bytes(), audio)
            self.assertEqual((self.work / paths["metadata"]).read_bytes(), credit)
            target.write_bytes(b"edited")
            self.rejects("library_conflict", call, "sound_library.download_sound", {"sound_id": sid})
            self.assertEqual(target.read_bytes(), b"edited")
            self.assertEqual(invoke.call_count, 4)


class Viewing(unittest.TestCase):
    media = [dict(handle=h, kind="audio") for h in "abc"]

    def rows(self, order: str) -> list[Doc]:
        return [dict(handle=h, at=i) for i, h in enumerate(order)]

    def test_media_may_be_opened_again_or_late(self):
        import sensory
        for order, at in (("abc", [0, 1, 2]), ("abcabc", [3, 4, 5]), ("acb", [0, 2, 1])):
            self.assertEqual([r["at"] for r in sensory.viewing(self.media, self.rows(order))], at)
        with self.assertRaisesRegex(Fault, "missing_media.*: b"):
            sensory.viewing(self.media, self.rows("ac"))

    def test_a_reviewer_hears_what_its_form_lacks(self):
        import sensory
        job = dict(task=dict(role="listen"))
        says = lambda **kw: dict(findings=[dict(criterion=h, observed=o) for h, o in kw.items()])
        sensory.form(job, says(a="Sound. A bright clink", b="high-low", c="Left only"), self.media, self.rows("abc"))
        with self.assertRaisesRegex(Fault, "missing_observation.*: c"):
            sensory.form(job, says(a="sound", b="sound"), self.media, self.rows("abc"))
        with self.assertRaisesRegex(Fault, "label.*: b"):
            sensory.form(job, says(a="sound", b="Original high-low", c="left"), self.media, self.rows("abc"))
        self.assertEqual([sensory.label(x) for x in ("High-low at 0 ms", " red", "leftover")], ["high-low", "red", "leftover"])


class Challenges(Case):
    def hearing(self, block: Doc, rate: int, preview: bool) -> str:
        """Test receiver only. Infer the answer independently from the delivered signal."""
        self.assertEqual(set(block), {"type", "data", "mimeType"})
        data = base64.b64decode(block["data"], validate=True)
        if block["type"] == "image":
            self.assertEqual(block["mimeType"], "image/png")
            pixel = Image.open(io.BytesIO(data)).getpixel((100, 100))
            return {(255, 0, 0): "red", (0, 0, 255): "blue"}[pixel]
        self.assertEqual(block["mimeType"], "audio/wav")
        self.assertNotIn(b"LIST", data)
        pcm, sr = sf.read(io.BytesIO(data), always_2d=True)
        self.assertEqual(sr, rate)
        if not preview:
            n, gap = rate * 8 // 10, rate // 4
            self.assertEqual(pcm.shape, (3*n + 2*gap, 2))
            for channel in range(2):
                start = (channel+1)*(n+gap)
                self.assertFalse(pcm[start-gap:start].any())
                np.testing.assert_array_equal(pcm[start:start+n],
                                              np.repeat(pcm[:n, channel:channel+1], 2, axis=1))
            pcm = pcm[:n]
        if not np.any(pcm):
            return "silence"
        if preview:
            return "sound"
        self.assertEqual(pcm.shape, (rate * 8 // 10, 2))
        if not np.any(pcm[:, 0]):
            return "right"
        if not np.any(pcm[:, 1]):
            return "left"
        self.assertTrue(np.array_equal(pcm[:, 0], pcm[:, 1]))
        n = int(.35 * rate)
        self.assertLess(np.max(np.abs(pcm[n + 100:-n - 100])), .0001)
        freqs = [round(np.argmax(np.abs(np.fft.rfft(part))) * rate / n, -1)
                 for part in [pcm[:n, 0], pcm[-n:, 0]]]
        return {(330, 990): "low-high", (990, 330): "high-low"}[tuple(freqs)]

    def receive(self, route: str = "listen", rate: int = _SR, mode: str = "cold") -> tuple:
        preview = _wav(_tone(700), _SR) if mode == "preview" else None
        challenge, packet, key = gate.issue(self.ctx, self.profile(rate, mode, preview), route)
        tool = media.serve(self.ctx, packet, blind=True)
        answers = []
        receipts = []
        sizes = set()
        for item in packet:
            handle = item["handle"]
            if route == "library":
                response = tool("sound_library.play_sound", {"sound_id": handle, "output": "inline"})
            else:
                response = tool("media.frame" if route == "visual" else "media.listen", {"handle": handle})
            self.assertEqual(len(response), 1)
            block = response[0]
            blob = base64.b64decode(block["data"])
            answers.append(self.hearing(block, rate, mode == "preview"))
            receipts.append(dict(handle=handle, sha=_sha(blob), bytes=len(blob),
                                 mime=block["mimeType"], job="job1", at=_AT))
            sizes.add(len(blob))
        if route == "visual":
            self.assertCountEqual(answers, ["red", "blue"])
        elif mode == "preview":
            self.assertCountEqual(answers, ["sound", "silence"])
        else:
            self.assertEqual(len(sizes), 1)
            self.assertEqual(len(answers), 15)
            for label in ("silence", "left", "right"):
                self.assertEqual(answers.count(label), 1)
        self.assertEqual(len({r["handle"] for r in receipts}), len(packet))
        self.assertNotIn(key, self.objects.values())
        probe = dict(trial=challenge["trial"], answers=answers, unavailable=False)
        return challenge, key, probe, tuple(receipts)

    def test_native_converted_and_visual(self) -> None:
        for route in ("listen", "library", "visual"):
            for rate in (24000, 48000):
                with self.subTest(route=route, rate=rate):
                    result = gate.score(self.ctx, *self.receive(route, rate))
                    self.assertEqual(result["result"], "pass")
                    self.assertEqual(result["gate"], route)
                    self.assertEqual(len(result["evidence"]), 5)

    def test_preview_is_separate_and_rejects_silent_source(self) -> None:
        result = gate.score(self.ctx, *self.receive("library", 24000, "preview"))
        self.assertEqual((result["id"], result["result"]), ("media.library.preview", "pass"))
        silent = self.profile(24000, "preview", _wav(np.zeros((12000, 2))))
        self.rejects("preview_silent", gate.issue, self.ctx, silent, "library")
        self.rejects("preview_silent", gate.issue, self.ctx, silent, "listen")
        self.rejects("preview_route", gate.issue, self.ctx, silent, "visual")
        self.assertEqual(gate.score(self.ctx,*self.receive("listen",_SR,"preview"))["result"],"pass")

    def test_library_native_rate_and_no_channel_switch(self) -> None:
        raw = _wav(_tone(200), 44100)
        profile = self.profile(_SR, "preview", raw)
        _, packet, _ = gate.issue(self.ctx, profile, "library")
        call = media.serve(self.ctx, packet, blind=True)
        assigned = next(item["handle"] for item in packet if item["file"] == _sha(raw))
        reads = self.reads
        self.rejects("media_handle", call, "media.listen", {"handle": assigned})
        self.rejects("media_arguments", call, "sound_library.play_sound",
                     {"sound_id": assigned, "output": "inline", "seconds": 1})
        self.assertEqual(reads, self.reads)
        block = call("sound_library.play_sound", {"sound_id": assigned, "output": "inline"})[0]
        self.assertEqual(base64.b64decode(block["data"]), raw)
        self.assertEqual(reads + 1, self.reads)

    def test_cold_and_production_are_fresh(self) -> None:
        first = self.receive()
        second = self.receive(mode="production")
        self.assertNotEqual(first[0]["commitment"], second[0]["commitment"])
        self.assertFalse({r["handle"] for r in first[-1]} & {r["handle"] for r in second[-1]})
        self.rejects("challenge_commitment", gate.score, self.ctx, first[0], second[1], *first[2:])
        self.rejects("challenge_binding", gate.score, self.ctx, {**first[0], "route": "library"}, *first[1:])
        with patch.object(gate, "_installation", return_value=b"changed"):
            self.rejects("media_drift", gate.score, self.ctx, *first)
        wrong = gate.score(self.ctx, *second[:2], *first[2:])
        self.assertEqual((wrong["result"], wrong["note"]), ("fail", "probe_trial"))
        verified = gate.score(self.ctx, *second)
        self.assertEqual((verified["id"], verified["result"]), ("media.listen.production", "pass"))

    def test_text_leaks_wrong_digests_and_order_fail(self) -> None:
        challenge, key, probe, deliveries = self.receive()
        cases = [
            ("delivery_fields", dict(text="high-low")),
            ("delivery_mime", dict(mime="text/plain")),
            ("delivery_digest", dict(sha="0" * 64)),
            ("delivery_digest", dict(bytes=1)),
            ("delivery_origin", dict(job="job2")),
            ("delivery_origin", dict(at="2026-12-21T01:59:59Z")),
        ]
        for code, changes in cases:
            bad = (*deliveries[:-1], {**deliveries[-1], **changes})
            result = gate.score(self.ctx, challenge, key, probe, bad)
            self.assertEqual((result["result"], result["note"]), ("fail", code))
        for code, bad in [("delivery_order", deliveries[::-1]), ("delivery_count", deliveries[:-1])]:
            result = gate.score(self.ctx, challenge, key, probe, bad)
            self.assertEqual((result["result"], result["note"]), ("fail", code))

    def test_all_orders_silence_and_stereo_are_required(self) -> None:
        challenge, key, probe, deliveries = self.receive()
        for i, heard in enumerate(probe["answers"]):
            answers = probe["answers"].copy()
            answers[i] = {"low-high": "high-low", "high-low": "low-high", "left": "right",
                          "right": "left", "silence": "sound"}[heard]
            report = gate.score(self.ctx, challenge, key, {**probe, "answers": answers}, deliveries)
            self.assertEqual((report["result"], report["note"]), ("fail", "probe_answers"))
        slip = {**probe, "answers": [("left" if probe["answers"][0] != "left" else "right"), *probe["answers"][1:]]}
        self.assertEqual(gate.score(self.ctx, challenge, key, slip, deliveries)["result"], "fail")
        self.assertEqual(gate.score(self.ctx, challenge, key, slip, deliveries, slips=1)["note"], "14_of_15_controls_correct")
        unavailable = {**probe, "unavailable": True, "answers": []}
        result = gate.score(self.ctx, challenge, key, unavailable, ())
        self.assertEqual((result["result"], result["note"]), ("unknown", "transport_unavailable"))
        challenge, key, probe, deliveries = self.receive("visual")
        probe["answers"].reverse()
        self.assertEqual(gate.score(self.ctx, challenge, key, probe, deliveries)["result"], "fail")


class Sampling(Case):
    def capture(self, length: int = 11000) -> tuple[Doc, list[Doc]]:
        buf = io.BytesIO()
        pts = []
        with av.open(buf, "w", format="mp4", options={"video_track_timescale": "1000000"}) as mux:
            stream = mux.add_stream("libx264", rate=25, options={"tune": "zerolatency", "crf": "0"})
            stream.codec_context.width, stream.codec_context.height, stream.codec_context.pix_fmt = 96, 54, "yuv444p"
            stream.codec_context.time_base = stream.time_base = Fraction(1, 1000000)
            tick = 0
            while tick <= length * 1000:
                i = len(pts)
                image = Image.new("RGB", (96, 54), (i % 220 + 10, 80, 100))
                frame = av.VideoFrame.from_image(image)
                frame.pts, frame.time_base = tick, stream.time_base
                mux.mux(stream.encode(frame))
                pts.append(dict(frame=i, ptsUs=tick, wallUs=tick + 513000, sampleIndex=round(tick * .048)))
                tick += (22421, 52579, 45000)[i % 3]
            mux.mux(stream.encode())
        trace = dict(kind="Sample", data=dict(wallMs=2, gameMs=2, phase="idle", name="fps", value=30, unit="Hz"))
        cap = dict(trial="play1", build="a" * 64, derivative=None, delta=None, client="c1", profile="pc",
                   environment="e" * 64, method="fixture", driftMs=1, drops=0, verified=True, pid=101, start=_AT,
                   video=self.file("video.mp4", buf.getvalue(), "video/mp4"),
                   audio=self.file("mix.wav", _wav(_tone(length + 1)), "audio/wav"),
                   pts=self.file("pts.jsonl", b"".join(canonical(r) + b"\n" for r in pts)),
                   trace=self.file("trace.jsonl", canonical(trace) + b"\n"))
        return cap, pts

    def test_vfr_native_dense_and_disputed(self) -> None:
        cap, pts = self.capture()
        packet = media.sample(self.ctx, self.put("Capture", cap), (4200,), ((8120, 8580), (8200, 8450)))
        frames = [r for r in packet if r["kind"] == "image"]
        ticks = [r["ptsUs"] for r in pts]
        expected = {0, len(pts) - 1}
        for t in [5000000, 10000000] + [4200000 + i * 1000000 // 12 for i in range(-24, 25)]:
            expected.add(max(i for i, tick in enumerate(ticks) if tick <= t))
        expected.update(i for i, tick in enumerate(ticks) if tick <= 8580999 and ticks[i + 1] > 8120000)
        self.assertEqual([f["startMs"] for f in frames], [ticks[i] // 1000 for i in sorted(expected)])
        self.assertEqual(len(packet), len(frames) + 1)
        for i, frame in zip(sorted(expected), frames, strict=True):
            with Image.open(io.BytesIO(self.objects[frame["file"]])) as image:
                self.assertEqual(image.size, (96, 54))
                self.assertAlmostEqual(image.getpixel((8, 8))[0], i % 220 + 10, delta=2)

    def test_a_reviewer_gets_only_what_it_can_use(self) -> None:
        cap, pts = self.capture()
        h = self.put("Capture", cap)
        full = [r["startMs"] for r in media.sample(self.ctx, h, (4200,), ()) if r["kind"] == "image"]
        few = media.sample(self.ctx, h, (4200,), (), 5, False)
        self.assertEqual([r["kind"] for r in few], ["image"] * 5)
        self.assertEqual((few[0]["startMs"], few[-1]["startMs"]), (full[0], full[-1]))
        with patch.object(media, "_frames", side_effect=AssertionError("decoded")):
            self.assertEqual({r["kind"] for r in media.sample(self.ctx, h, (), (), 0)}, {"audio"})

    def test_unnormalized_fatigue_windows(self) -> None:
        cap, _ = self.capture(31000)
        packet = media.sample(self.ctx, self.put("Capture", cap), (), ())
        sounds = [r for r in packet if r["kind"] == "audio"]
        self.assertEqual([(r["startMs"], r["lengthMs"]) for r in sounds], [(0, 30000), (28000, 3001)])
        for r in sounds:
            actual, sr = sf.read(io.BytesIO(self.objects[r["file"]]))
            self.assertEqual(sr, 48000)
            self.assertLess(np.max(np.abs(actual - _tone(r["lengthMs"]))), 1 / 32768 + 1e-7)

    def test_clocks_and_stream_integrity(self) -> None:
        cap, pts = self.capture(500)
        for code, change in [
            ("capture_unverified", dict(verified=False)), ("capture_unverified", dict(drops=1)),
            ("clock_drift", dict(driftMs=60)),
            ("capture_silent", dict(audio=self.file("mix.wav", _wav(np.zeros((24100, 2)))))),
            ("audio_channels", dict(audio=self.file("mix.wav", _wav(_tone(501)[:, 0])))),
            ("media_size", dict(video=self.file("video.mp4", b""))),
            ("video_format", dict(video=self.file("video.mp4", b"#EXTM3U\nhttps://example.invalid"))),
        ]:
            self.rejects(code, media.sample, self.ctx, self.put("Capture", {**cap, **change}), (), ())
        for code, change in [("pts_order", dict(ptsUs=0)), ("frame_pts", dict(ptsUs=23000)),
                             ("clock_drift", dict(wallUs=586000))]:
            rows = [pts[0], {**pts[1], **change}, *pts[2:]]
            data = b"\n".join(map(canonical, rows))
            cap["pts"] = self.file("pts.jsonl", data)
            self.rejects(code, media.sample, self.ctx, self.put("Capture", cap), (), ())


class Mix(Case):
    def render(self, *, offset: int = 0, fault: str = "", joins: int = 3) -> dict[str, Doc]:
        trial = dict(id="trial", build="b" * 64, profile="desktop", seed=51, repeat=1, mode="scripted",
                     durationMs=2600, fixture="d" * 64, spec="f" * 64, persona=None, goal="Audio controls",
                     expected=["audio.pcm", "audio.peak", "audio.sync", "audio.overlap", "audio.starts", "audio.seams"])
        rows = []
        files = [self.file("trial.json", canonical(trial))]
        rng = np.random.default_rng(4)

        def event(name: str, phase: str, ms: int, value: int, unit: str) -> None:
            row = dict(name=name, phase=phase, wallMs=ms, gameMs=ms, value=value, unit=unit)
            rows.append(dict(kind="Sample", data=row))

        pcm = .07 * _tone(2600, 330)
        for name, ms, side in [("contact", 150, 0), ("warning", 170, 1)]:
            cue = np.zeros((5760, 2))
            cue[:, side] = .07 * rng.normal(size=len(cue)) * np.hanning(len(cue))
            files.append(self.file("cues/" + name + ".wav", _wav(cue), "audio/wav"))
            event(name, name, ms, -45, "dBFS")
            if fault != name:
                start = (ms + (offset if name == "contact" else 0)) * 48
                pcm[start:start + len(cue)] += cue
        if fault == "cut":
            pcm[245 * 48:270 * 48, 0] = 0
        event("overlap", "dense", 257 if fault == "cut" else 210, 3 if fault == "voices" else 2, "voices")
        for i in range(joins):
            event("seam", "score", 1200 + i * 500, 24000, "samples")
        if fault == "swap":
            pcm = pcm[:, ::-1]
        if fault == "seam":
            pcm[1200 * 48] += .1
        if fault == "phase":
            pcm[1200 * 48:1300 * 48] *= -1
        if fault == "clip":
            pcm[48000] = 1
        if fault == "intersample":
            # Below -1 dBFS at every stored sample, above it between samples.
            pcm[24000:33600] = (.98 * np.sin(np.arange(9600) * np.pi / 2 + np.pi / 4))[:, None]
        if fault == "silent":
            pcm[:] = 0
        if fault == "template":
            files.pop()
        files.append(self.file("events.jsonl", b"\n".join(map(canonical, rows))))
        source = self.file("source.wav", _wav(pcm), "audio/wav")
        files.append(source)
        evidence = self.put("Manifest", dict(kind="evidence", files=files))
        results = media.audio_checks(self.ctx, source["sha"], evidence)
        self.assertEqual(len(results), 6)
        for row in results:
            self.assertEqual((row["build"], row["runId"], row["seed"]), (trial["build"], "trial", 51))
            self.assertTrue(all(a["file"] in self.objects for a in row["anchors"]))
        return {row["id"]: row for row in results}

    def test_all_objective_gates_within_calibration(self) -> None:
        for offset in (-50, 0, 50):
            result = self.render(offset=offset)
            for check in result.values():
                self.assertEqual(check["result"], "pass", check)
                self.assertEqual(check["expected"], check["observed"])
            self.assertEqual(result["audio.sync"]["metrics"][0]["value"], abs(offset))
            self.assertIn("integrated", [m["name"] for m in result["audio.pcm"]["metrics"]])

    def test_defects_are_not_masked_by_a_good_mix_level(self) -> None:
        for fault, gate_id, reason in [
            ("swap", "starts", "missed_warning"), ("warning", "starts", "missed_warning"),
            ("contact", "starts", "missing_or_ambiguous_start"), ("clip", "peak", "true_peak"),
            ("intersample", "peak", "true_peak"), ("seam", "seams", "loop_seam"),
            ("phase", "seams", "loop_seam"), ("voices", "overlap", "voice_shortfall"),
            ("silent", "pcm", "silent_stream"), ("cut", "overlap", "voice_shortfall"),
        ]:
            with self.subTest(fault=fault):
                result = self.render(fault=fault)
                row = result["audio." + gate_id]
                self.assertEqual((row["result"], row["reason"]), ("fail", reason))
                if fault == "cut":
                    self.assertEqual(result["audio.starts"]["result"], "pass")
                if fault == "warning":
                    self.assertEqual(result["audio.overlap"]["result"], "fail")
                    self.assertEqual(result["audio.sync"]["result"], "unknown")
                    self.assertEqual(row["anchors"][0]["atMs"], 170)
        self.rejects("cue_missing", self.render, fault="template")

    def test_late_and_early_fail_and_two_seams_do_not_pass(self) -> None:
        for ms in (51, -51):
            row = self.render(offset=ms)["audio.sync"]
            self.assertEqual((row["result"], row["reason"]), ("fail", "timing_offset"))
        row = self.render(joins=2)["audio.seams"]
        self.assertEqual((row["result"], row["reason"]), ("unknown", "insufficient_seams"))


if __name__ == "__main__":
    unittest.main()

