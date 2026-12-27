# Shared Roblox resources

## Windows tools

The workspace has local copies of Rojo 7.7.1, Lune 0.11.2, Luau, luau-compile and luau-analyze in `tools/`. They were copied from the local `vacuum-up-animals/.tools` directory and verified by SHA-256 on 2026-12-15. No other game needs to be installed to use them.

From the Roblox root, run the following in PowerShell for interactive use. This sets the current process's PATH only.

```powershell
.\resources\Use-RobloxTools.ps1
rojo --version
lune --version
```

Game test scripts can invoke the programs directly by path.

## Guides

- [Sound Library MCP](sound-library-mcp/README.md) searches Versilian instruments and Kenney game effects, plays previews and downloads the original recordings with source and license details.
- [Menu kit](ui-kit/README.md) holds the buttons, windows, cards, movement, icons, copy rules and art recipes that every game uses.
- [Studio playtest checklist](playtest.md) covers input, multiplayer, visual checks and performance.
- [3D modeling guide](skills/3d-modeling/SKILL.md) is the copy the loop gives its artist. Setup also installs it for your own chats. Keep project-specific art direction and historical design reviews inside the relevant game.
- [Desktop switch](computer-use/cu.py) decides whether agents may use the desktop: `on`, `off` or `status`. Setup installs it to `%USERPROFILE%\.agents\computer-use`.
- [Game loop](game-loop/README.md) makes a game from one idea.
- The shared rules live in [AGENTS.md](../AGENTS.md). Document a shared resource here when another game can use it.
