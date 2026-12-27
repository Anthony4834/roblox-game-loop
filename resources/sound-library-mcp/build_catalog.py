"""Rebuild a versioned catalog of CC0 source recordings, without downloading audio."""

import gzip
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
SOURCES = {
    "versilian": ("sgossner/VCSL", "c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e"),
    "orchestra": ("sgossner/VSCO-2-CE", "440300901dfe9275fd84e0b7763af1f8443ae62e"),
    "kenney": ("Mcamento8/open-game-sfx-index", "34bbe8b525b5ceff3804915ea745532af11f6055"),
}
PACKS = {
    "casino-audio",
    "digital-audio",
    "impact-sounds",
    "interface-sounds",
    "music-jingles",
    "rpg-audio",
    "sci-fi-sounds",
    "ui-audio",
    "voiceover-pack",
    "voiceover-pack-fighter",
}


def build():
    found = {}
    for source, (repo, rev) in SOURCES.items():
        response = httpx.get(
            f"https://api.github.com/repos/{repo}/git/trees/{rev}?recursive=1", timeout=45
        )
        data = response.raise_for_status().json()
        if data["truncated"] or data["sha"] != rev:
            raise ValueError("Incomplete or unpinned tree")
        count = 0
        for item in data["tree"]:
            path = item["path"]
            if item["type"] != "blob" or not path.lower().endswith((".wav", ".ogg")):
                continue
            folders = path.split("/")
            if source == "kenney" and folders[1] not in PACKS:
                continue
            group = (
                folders[2]
                if source == "versilian"
                else folders[1]
                if len(folders) > 2
                else folders[0]
            )
            sha = item["sha"]
            if sha in found:
                continue
            if not (0 < item["size"] < 32 * 1024**2):
                raise ValueError("Review changed file size bound")
            found[sha] = [source, group, path, item["size"]]
            count += 1
        print(source, count)
    if len({k[:12] for k in found}) != len(found):
        raise ValueError("Short ID collision")
    (ROOT / "catalog.json.gz").write_bytes(
        gzip.compress(json.dumps(found, separators=(",", ":")).encode(), mtime=0)
    )
    print(len(found), "unique sounds")


if __name__ == "__main__":
    build()
