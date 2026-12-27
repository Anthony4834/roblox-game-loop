# Sound Library MCP

Search and audition 7,536 unique sounds from Codex on Windows. Browsing and text search work offline. A preview or download fetches the original recording on first use. No login, tokens, browser session or audio service subscription is needed.

## Try it

Run `.\Install.ps1` once with Python and the Codex CLI on PATH. It installs a separate environment in `%LOCALAPPDATA%\SoundLibraryMCP\venv` and registers the stdio server as `sound_library`. Start a new Codex thread to pick up the tools. Try asking for “three concert harp G3 takes from Sound Library, preview each inline and download the softest one.”

| Tool | Example arguments | Result |
|---|---|---|
| `browse_sounds` | `{"contains":"harp"}` | Matching instrument or effect groups with counts |
| `search_sounds` | `{"query":"concert harp","note":"G3","page_size":4}` | IDs, filenames, source collection and sizes |
| `get_sound` | `{"sound_id":"265383d75cb2"}` | Original link, pitch label, license, duration, encoding and checksums |
| `play_sound` | `{"sound_id":"265383d75cb2","seconds":2}` | Inline WAV preview, up to 20 seconds |
| `download_sound` | `{"sound_id":"265383d75cb2"}` | Original file and matching JSON record |

Use `library` to narrow a search, `instrument` for an exact group, and `page` to continue. Search terms match file and folder names. Try `glock soft`, `cello pizzicato`, `ratchet` or `switch`. Notes follow the publisher's filename. Octave conventions vary between collections. Use `start_seconds` to hear another section or `output="windows"` to listen through the current Windows playback device.

Downloads go in `%USERPROFILE%\Downloads\Sound Library`. Set `SOUND_LIBRARY_DIR` to an absolute directory in the server environment to change this. Changed files are preserved. Keep the adjacent JSON for creator, CC0 license, source, exact revision and SHA-256. Recordings are cached in `%LOCALAPPDATA%\SoundLibraryMCP\cache`. Each cached or downloaded file must match its indexed Git blob ID and byte count.

## Collections

| Library | Additional unique clips | Source |
|---|---:|---|
| versilian | 4,248 | [Versilian Community Sample Library](https://github.com/sgossner/VCSL) |
| orchestra | 2,546 | [Versilian Studios Chamber Orchestra 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) |
| kenney | 742 | Ten [Kenney audio packs](https://kenney.nl/assets/interface-sounds) via [open-game-sfx-index](https://github.com/Mcamento8/open-game-sfx-index) |

The catalog includes WAV and Ogg recordings released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/). Files are deduplicated across collections. The tool accepts catalog IDs only. It never fetches a URL supplied by the caller.

## Maintenance

```powershell
$python = "$env:LOCALAPPDATA\SoundLibraryMCP\venv\Scripts\python.exe"
& $python test_server.py
& $python build_catalog.py
```

The test launches the configured server through MCP in a temporary directory. It exercises all five tools with a fresh audio cache, checks three live downloads, decodes inline previews and verifies overwrite protection. The second command rebuilds the bundled index from pinned GitHub trees without fetching the audio. Review source licenses and counts before changing revisions or adding packs. To unregister the server, run `codex mcp remove sound_library`. This preserves downloads.
