"""Check the installed Codex server over stdio. Requires network, no speaker output."""

import asyncio
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import soundfile as sf


async def check(root):
    config = json.loads(
        subprocess.check_output(["codex.cmd", "mcp", "get", "sound_library", "--json"])
    )
    transport = config["transport"]
    assert config["enabled"] and transport["type"] == "stdio"
    assert Path(transport["args"][-1]).samefile(Path(__file__).with_name("server.py"))
    params = StdioServerParameters(
        command=transport["command"],
        args=transport["args"],
        env={"SOUND_LIBRARY_DIR": str(root / "audio"), "LOCALAPPDATA": str(root / "local")},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {tool.name for tool in (await client.list_tools()).tools}
        assert tools == {
            "browse_sounds",
            "search_sounds",
            "get_sound",
            "play_sound",
            "download_sound",
        }

        async def call(tool, **args):
            result = await client.call_tool(tool, args)
            assert not result.isError, result.content[0].text
            return result.content if tool == "play_sound" else result.structuredContent

        catalog = await call("browse_sounds")
        assert catalog["total"] == 7536 == sum(group["count"] for group in catalog["groups"])
        for library, query, note in [
            ("versilian", "concert harp", "G3"),
            ("orchestra", "cello pizzicato", ""),
            ("kenney", "switch", ""),
        ]:
            search = await call(
                "search_sounds", library=library, query=query, note=note, page_size=1
            )
            row = search["sounds"][0]
            assert row["library"] == library and (not note or row["note"] == note)
            sound_id = row["sound_id"]
            info = await call("get_sound", sound_id=sound_id)
            assert info["license"] == "CC0 1.0" and info["duration"] > 0
            clip = (await call("play_sound", sound_id=sound_id, seconds=1))[1]
            assert clip.type == "audio" and clip.mimeType == "audio/wav"
            pcm, rate = sf.read(io.BytesIO(base64.b64decode(clip.data)))
            assert rate == info["rate"] and 0 < len(pcm) <= rate and abs(pcm).max() > 0
            download = await call("download_sound", sound_id=sound_id)
            path = Path(download["path"])
            assert path.parent == root / "audio"
            assert hashlib.sha256(path.read_bytes()).hexdigest() == info["sha256"]
            assert json.loads(Path(download["metadata"]).read_bytes()) == info
            assert await call("download_sound", sound_id=sound_id) == download
            path.write_bytes(b"edited")
            assert (await client.call_tool("download_sound", {"sound_id": sound_id})).isError
            assert path.read_bytes() == b"edited"
            print(library, row["name"], info["format"], rate, "Hz OK")
        assert (await client.call_tool("get_sound", {"sound_id": "000000000000"})).isError
        assert (
            await client.call_tool("play_sound", {"sound_id": sound_id, "start_seconds": 3600})
        ).isError
        print(catalog["total"], "sounds, five tools, repeat downloads and error checks passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(check(Path(temp)))
