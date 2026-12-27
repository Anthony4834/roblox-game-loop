"""Local MCP for verified CC0 instruments and game effects. No account or API secret."""

import base64
from collections import Counter
import gzip
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from typing import Annotated, Literal
from urllib.parse import quote
import winsound

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import AudioContent, TextContent, ToolAnnotations
import numpy as np
from pydantic import Field
import soundfile as sf

from build_catalog import ROOT, SOURCES

mcp = FastMCP(
    "Sound Library",
    log_level="WARNING",
    instructions=(
        "Original CC0 recordings from Versilian instruments and orchestra, and Kenney game sounds. "
        "Browse groups or search, then use a returned sound_id. Use inline to audition privately."
    ),
)
logging.getLogger("httpx").setLevel(logging.WARNING)
READ = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
LOCAL = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
ACTION = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)
Source = Literal["all", "versilian", "orchestra", "kenney"]
SoundID = Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]
License = "https://creativecommons.org/publicdomain/zero/1.0/"
CACHE = Path(os.environ["LOCALAPPDATA"]) / "SoundLibraryMCP" / "cache"
DEST = Path(os.environ.get("SOUND_LIBRARY_DIR") or Path.home() / "Downloads" / "Sound Library")
ALIASES = {
    "strings": "string",
    "bells": "bell",
    "effects": "effect",
    "chimes": "chime",
    "glock": "glockenspiel",
    "drums": "drum",
    "pizz": "pizzicato",
    "clicks": "click",
    "harps": "harp",
    "keys": "key",
    "steps": "step",
    "plucks": "pluck",
    "violins": "violin",
    "sustains": "sustain",
    "samples": "sample",
    "chords": "chord",
    "footsteps": "footstep",
}


def words(s):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s).lower()
    return [ALIASES.get(x, x) for x in re.findall(r"[a-z0-9]+#?\d*", s)]


def catalog():
    raw = json.loads(gzip.decompress((ROOT / "catalog.json.gz").read_bytes()))
    for sha, (source, group, path, size) in raw.items():
        filename = path.rsplit("/", 1)[1]
        note = re.search(r"(?:^|[_ \-])([A-G][#b]?-?[0-8])(?=[_ .\-]|$)", filename)
        record = dict(
            sound_id=sha[:12], library=source, instrument=group, name=filename, bytes=size
        )
        if note:
            record["note"] = note[1]
        notes = " ".join(words(group + " " + path.replace("pizzT", "pizzicato") + " " + source))
        yield sha[:12], (record, path, sha, notes)


INDEX = dict(catalog())


def entry(sound_id):
    if sound_id not in INDEX:
        raise ToolError("Unknown sound ID. Choose an ID from search_sounds.")
    return INDEX[sound_id]


def details(sound_id):
    row, path, sha, _ = entry(sound_id)
    repo, rev = SOURCES[row["library"]]
    source = f"https://github.com/{repo}/blob/{rev}/{quote(path)}"
    url = f"https://raw.githubusercontent.com/{repo}/{rev}/{quote(path)}"
    kenney = row["library"] == "kenney"
    return dict(
        **row,
        creator="Kenney" if kenney else "Versilian Studios and contributors",
        license="CC0 1.0",
        license_url=License,
        blob_sha1=sha,
        source=source,
        collection=("https://kenney.nl/assets/" + row["instrument"])
        if kenney
        else "https://github.com/" + repo,
        original=url,
    )


def atomic_write(path, data, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
        except OSError:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if replace:
            tmp.replace(path)
        else:
            tmp.rename(path)  # Atomic no-overwrite on Windows.
    finally:
        tmp.unlink(missing_ok=True)


def valid(data, info):
    return (
        len(data) == info["bytes"]
        and hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == info["blob_sha1"]
    )


def recording(sound_id):
    info = details(sound_id)
    path = CACHE / sound_id
    data = path.read_bytes() if path.is_file() else b""
    if not valid(data, info):
        try:
            with httpx.stream("GET", info["original"], timeout=25, follow_redirects=False) as r:
                if r.status_code != 200:
                    raise ToolError(f"Audio host returned HTTP {r.status_code}. No file saved.")
                buf = bytearray()
                for block in r.iter_bytes(65536):
                    buf.extend(block)
                    if len(buf) > info["bytes"]:
                        raise ToolError("Audio exceeded the indexed size.")
                data = bytes(buf)
        except httpx.HTTPError:
            raise ToolError("Audio host unavailable. Try again later.") from None
        if not valid(data, info):
            raise ToolError("Audio did not match the pinned recording.")
        atomic_write(path, data, replace=True)
    sound = sf.info(io.BytesIO(data))
    info.update(
        duration=round(sound.duration, 5),
        rate=sound.samplerate,
        channels=sound.channels,
        format=sound.format,
        encoding=sound.subtype,
        sha256=hashlib.sha256(data).hexdigest(),
    )
    return info, data


@mcp.tool(annotations=LOCAL)
def browse_sounds(library: Source = "all", contains: str = "") -> dict[str, object]:
    """Browse instruments or game-effect packs and their recording counts, optionally filtering names."""
    groups = Counter(
        (r["library"], r["instrument"])
        for r, _, _, _ in INDEX.values()
        if library in ("all", r["library"]) and contains.lower() in r["instrument"].lower()
    )
    return {
        "total": sum(groups.values()),
        "groups": [
            {"library": s, "instrument": g, "count": n} for (s, g), n in sorted(groups.items())
        ],
    }


@mcp.tool(annotations=LOCAL)
def search_sounds(
    query: Annotated[str, Field(max_length=180)] = "",
    library: Source = "all",
    instrument: str = "",
    note: str = "",
    page: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=100)] = 15,
) -> dict[str, object]:
    """Search CC0 instruments, dynamics and effects by words or filename. All words must match.
    Try concert harp, glock soft, switch, impact, or cello pizzicato. Optional note like G3 or C#4
    matches the pitch label in the filename. Use instrument for a specific browse_sounds group.
    """
    terms = words(query)
    hits = []
    for row, path, _, index in INDEX.values():
        if library not in ("all", row["library"]) or (
            note and row.get("note", "").lower() != note.lower()
        ):
            continue
        if instrument and row["instrument"].casefold() != instrument.casefold():
            continue
        if all(t in index for t in terms) or (query and query.lower() in path.lower()):
            group = words(row["instrument"])
            score = sum(4 * (t in group) + (t in index.split()) for t in terms)
            hits.append((-score, path, row))
    offset = (page - 1) * page_size
    return {
        "count": len(hits),
        "page": page,
        "next_page": page + 1 if len(hits) > offset + page_size else None,
        "sounds": [r for _, _, r in sorted(hits)[offset : offset + page_size]],
    }


@mcp.tool(annotations=READ)
def get_sound(sound_id: SoundID) -> dict[str, object]:
    """Verify a recording and return duration, audio format, pitch label, license and source."""
    return recording(sound_id)[0]


@mcp.tool(annotations=ACTION, structured_output=False)
def play_sound(
    sound_id: SoundID,
    start_seconds: Annotated[float, Field(ge=0, le=3600)] = 0,
    seconds: Annotated[float, Field(ge=0.1, le=20)] = 6,
    output: Literal["inline", "windows"] = "inline",
):
    """Audition the original. Inline returns a WAV audio block. Use windows for requested speaker playback."""
    info, data = recording(sound_id)
    with sf.SoundFile(io.BytesIO(data)) as sound:
        start = round(start_seconds * sound.samplerate)
        if start >= len(sound):
            raise ToolError("Start time is beyond the recording.")
        sound.seek(start)
        pcm = sound.read(round(seconds * sound.samplerate), dtype="float32", always_2d=True)[:, :2]
    if not np.isfinite(pcm).all():
        raise ToolError("Invalid audio samples.")
    wav = io.BytesIO()
    sf.write(wav, pcm, info["rate"], format="WAV", subtype="PCM_16")
    if output == "windows":
        winsound.PlaySound(wav.getvalue(), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    content = [
        TextContent(
            type="text",
            text=json.dumps(
                {
                    "sound_id": sound_id,
                    "name": info["name"],
                    "duration": info["duration"],
                    "preview_seconds": len(pcm) / info["rate"],
                    "output": output,
                }
            ),
        )
    ]
    if output == "inline":
        content.append(
            AudioContent(
                type="audio", mimeType="audio/wav", data=base64.b64encode(wav.getvalue()).decode()
            )
        )
    return content


@mcp.tool(annotations=ACTION)
def download_sound(sound_id: SoundID) -> dict[str, object]:
    """Save the unchanged WAV or Ogg and a JSON source/credit record. Safe to repeat. No custom filenames."""
    if not DEST.is_absolute():
        raise ToolError("SOUND_LIBRARY_DIR must be absolute.")
    info, data = recording(sound_id)
    filename = re.sub(r"[^a-zA-Z0-9._#-]+", "-", info["name"])
    path = DEST / (sound_id + "-" + filename)
    sidecar = path.with_suffix(path.suffix + ".json")
    credit = (json.dumps(info, indent=2, ensure_ascii=False) + "\n").encode()
    for dest, payload in [(path, data), (sidecar, credit)]:
        if os.path.lexists(dest) and (
            dest.is_symlink() or not dest.is_file() or dest.read_bytes() != payload
        ):
            raise ToolError("File already exists with different contents. No changes made.")
    for dest, payload in [(sidecar, credit), (path, data)]:
        if not dest.exists():
            atomic_write(dest, payload)
    return {"path": str(path), "metadata": str(sidecar), **info}


if __name__ == "__main__":
    mcp.run(transport="stdio")
