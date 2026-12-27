# {{slug}}

The Rojo project is `{{project}}`. This directory belongs to one pitch. The server namespace is `{{store}}`. The starter has no Roblox IDs, live saves or purchases.

## Game map

* [Project](work/Game/default.project.json) maps [client](work/Game/src/client), [server](work/Game/src/server) and [shared](work/Game/src/shared). [Protected tests](work/Game/tests), editable art, sound masters and listing files stay outside the place.
* In the starter, stand near the beacon. Press E on keyboard, X on a controller, or click or tap **Light beacon**. Watch the beacon change colour and your personal count increase. Move away to test range rejection, return and retry. Check the other player's count separately. These controls are commissioning targets. Record final device support and changes in the [design](loop/GDD.md).
* [Status](loop/STATUS.md) and [daily summaries](loop/digest) report the current run. The supervisor maintains [evidence](loop/evidence), [events](loop/events.jsonl), immutable [objects](loop/objects), [verified target](loop/target.json) and [release archives](loop/releases). Links appear as the run progresses. Never infer a deployment from local files.

## Local checks

From this game folder on the commissioned Windows host, run

```powershell
powershell.exe -NoProfile -NonInteractive -File .\Test-Game.ps1
```

The trusted [broker](../resources/game-loop/build.py) stages a clean copy, compiles and analyzes Luau, checks named units, runs Lune on data, builds with Rojo and inspects the serialized place. Each local output goes to a fresh path under `work/local-build`. It cannot authorize release. See [Studio checks](../resources/playtest.md) and [the v1 plan](../resources/game-loop/design/V1_PLAN.md). From the workspace, use the pinned Python environment and the supervisor's status command

```powershell
& "$env:LOCALAPPDATA\RobloxGameLoop\venv\Scripts\python.exe" -B resources\game-loop\loop.py status {{slug}}
```

For a release use only the journaled Build, its checked binary and its compatible recovery archive. Confirm the exact version with [read-only Luau tasks](https://create.roblox.com/docs/cloud/reference/features/luau-execution).
