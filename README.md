# Roblox

One idea in, a private Roblox game out. The [game loop](resources/game-loop/README.md) plans, builds, tests and publishes privately. You play it and decide what goes public.

## Set up a PC

Windows 10 or 11, a Roblox account, and ChatGPT or Claude. Clone this anywhere, then in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\Setup.ps1
```

It installs what is missing, records what differs on this PC and runs the offline checks. Run it again whenever it lists something to fix. `-Check` only shows the list.

Four things only you can do:

1. Sign in to ChatGPT (`codex login`), Claude (`claude`), or both. See [which does what](#chatgpt-claude-or-both).
2. Sign in to Roblox Studio and turn on its MCP server in the Assistant settings.
3. Say whose games these are, with the number in your Roblox profile address: `.\Setup.ps1 -Owner 123456`. It shows what the loop may do and waits for your yes. Skip this if you are Shaw4834.
4. Store a Roblox key: `.\Setup.ps1 -PublisherKey`. It lists the permissions to give it.

Then turn on desktop control, run the live check once and pitch a game. Setup prints the three commands.

## ChatGPT, Claude or both

| Signed in | Who does what |
| --- | --- |
| Both | Claude Opus 5.6 directs, designs and builds. GPT-6.3 Astra researches, makes art and sound, plays, listens and reviews. |
| ChatGPT only | Astra does everything. Every job is its own session, so the reviewer never sees the builder's chat. |
| Claude only | Opus does everything, the same way. **It has no native audio.** Sound is measured, not heard, so listen to the game yourself. |

Both run at extra high effort. `-Effort high` is the lowest allowed. `-Use chatgpt` or `-Use claude` forces one.

## What is here

- [Agent rules](AGENTS.md) for every game.
- [Resources](resources/README.md): the loop, menu kit, sound library, Studio tools, modeling guide and [playtest checklist](resources/playtest.md).
- Each game gets its own folder next to `resources` and a line in `GAMES.md`. Neither is part of this repository, and neither are keys, sign-ins, saves or run records.

## MCP servers

| Server | Where it comes from |
| --- | --- |
| [Sound library](resources/sound-library-mcp/README.md) | Ours, in this repository |
| [Media review](resources/game-loop/mcp/media_review.py) and the [job bridge](resources/game-loop/bridge.py) | Ours, in this repository. The loop starts them itself |
| Code graph, codebase-memory-mcp 0.8.1 | Installed by Setup |
| Blender MCP 1.17.0 | Installed by Setup |
| Studio | Part of Roblox Studio |
