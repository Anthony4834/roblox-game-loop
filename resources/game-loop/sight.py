"""What a Claude job gets where an Astra job gets sound. Claude takes pictures and text, but no audio."""
from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image

_FRAME = .05
_SIDE = 1568  # The largest side Claude reads at full detail
_NOTE = "No native audio in this client. Measured, not heard."


def _db(x):
    return 20*np.log10(np.maximum(x, 1e-6))


def _spans(loud, floor):
    """Runs of frames above the floor, split where the level jumps because something new started."""
    spans, start = [], None
    for i, level in enumerate([*loud, -120.]):
        if start is not None and (level < floor or level > loud[i-1]+9):
            spans.append((start, i))
            start = None
        if start is None and level >= floor:
            start = i
    return spans


def _pitch(mono, rate):
    if len(mono) < 512:
        return None
    power = np.abs(np.fft.rfft(mono*np.hanning(len(mono)), max(len(mono), 8192)))**2
    freqs = np.fft.rfftfreq(max(len(mono), 8192), 1/rate)
    power[freqs < 40] = 0
    if not power.sum():
        return None
    top = freqs[power.argmax()]
    near = abs(freqs-top) < 40
    return dict(hz=round(float(top)), centre=round(float((power*freqs).sum()/power.sum())),
                kind="tone" if power[near].sum() > .6*power.sum() else "mixed")


def measure(pcm, rate):
    step = max(1, int(rate*_FRAME))
    count = -(-len(pcm)//step)
    padded = np.pad(pcm, ((0, count*step-len(pcm)), (0, 0)))
    sides = _db(np.sqrt((padded.reshape(count, step, pcm.shape[1])**2).mean(1)))
    loud = sides.max(1)
    peak = float(_db(np.abs(pcm).max()))
    report = dict(seconds=round(len(pcm)/rate, 2), peakDb=round(peak, 1),
                  averageDb=round(float(_db(np.sqrt((pcm**2).mean()))), 1), clipped=int((np.abs(pcm) >= .999).sum()))
    if loud.max() < -70:
        return dict(report, sound="silence")
    def side(rows):
        if pcm.shape[1] == 1:
            return "both"
        left, right = rows[:, 0].max(), rows[:, 1].max()
        return "left" if left-right > 25 else "right" if right-left > 25 else "both"
    events = []
    for a, b in _spans(loud, max(-65., loud.max()-40)):
        events.append(dict(startMs=round(a*_FRAME*1000), endMs=round(min(b*_FRAME, len(pcm)/rate)*1000),
                           db=round(float(loud[a:b].max()), 1), side=side(sides[a:b]),
                           **(_pitch(pcm[a*step:b*step].mean(1), rate) or {})))
    kept = sorted(sorted(events, key=lambda e: -e["db"])[:60], key=lambda e: e["startMs"])
    return dict(report, side=side(sides), sounds=kept, **(dict(quieterSoundsLeftOut=len(events)-60) if len(events) > 60 else {}))


def _image(img, small):
    buffer = io.BytesIO()
    if max(img.size) > _SIDE:
        img.thumbnail((_SIDE, _SIDE), Image.Resampling.LANCZOS)
    img.save(buffer, "PNG")
    mime = "image/png"
    if small or buffer.tell() > 3 << 20:
        buffer = io.BytesIO()
        img.convert("RGB").save(buffer, "JPEG", quality=88)
        mime = "image/jpeg"
    return dict(type="image", mimeType=mime, data=base64.b64encode(buffer.getvalue()).decode())


def shown(name, blocks):
    """The same answer for a client without sound. Play sends many frames, so those stay small."""
    from contracts import canonical
    import soundfile
    playing, out = name.startswith("play."), []
    for block in blocks:
        if block["type"] == "image":
            out.append(_image(Image.open(io.BytesIO(base64.b64decode(block["data"]))), playing))
        elif block["type"] == "audio":
            pcm, rate = soundfile.read(io.BytesIO(base64.b64decode(block["data"])), dtype="float32", always_2d=True)
            out.append(dict(type="text", text=_NOTE+" "+canonical(measure(pcm, rate)).decode()))
        else:
            out.append(block)
    return out
