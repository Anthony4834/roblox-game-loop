# Roblox workspace

- Identify the game from [GAMES.md](GAMES.md). Read its AGENTS.md and README.md before editing. When starting inside a game, use these shared rules alongside the game instructions.
- Store reusable scripts, references and checklists in `resources/`. Keep the experience ID, root place, data stores, assets, saves, release history and diagnostics specific to each game.
- For code discovery, prefer codebase-memory-mcp. Index the directory containing the active Rojo project if needed. Search the graph before using text search. Use text search for literals, configuration or gaps in the index.
- Resolve files relative to the workspace or script. Use the tools in `resources/tools` and the game's documented local build procedure. Keep test builds separate from releases.
- For a new game, or a change to how one plays, follow the standards in [resources/game-loop/genre](resources/game-loop/genre/incremental.md). When the owner corrects a design, write the reason there if it holds for other games too, next to the ruling in the game's `owner-notes.md`.
- For modeling work, follow the installed 3d-modeling skill and the game's art direction. Inspect assets in the game camera and lighting. Check multiplayer tools from both player and observer views.
- For gameplay, rendering or performance changes, use the appropriate [Studio checks](resources/playtest.md). Distinguish automated checks from live playtest evidence.
- The user has given standing authorization to publish every completed Roblox game change privately. Run the game's checks and private publishing workflow before handoff. Verify the owner, experience, root place and private visibility before publishing, then confirm the deployed version and private visibility. Preserve audience permissions and saves.
- End every final reply about a Roblox game with a clickable link to the latest deployed game on Roblox. Use the verified root place URL at `https://www.roblox.com/games/<root-place-id>` and include the version in the link label when verified. A local build, archive or Creator Dashboard link cannot substitute for the playable Roblox page. If publication fails, say so and link the last verified deployment when available.
- Keep keys and session material outside the workspace. Use the user's cloudfs workflow for requested file sharing. Keep private material private.
