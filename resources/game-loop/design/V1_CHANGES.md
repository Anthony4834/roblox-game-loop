# Task O · Opus 5.6 as a peer

21 December 2026, Pacific time. The owner ruled that Opus 5.6 is on par with Astra 6.3, and that Astra 6.3 stays the model for native video and audio. This replaces every rule below and in [V1_PLAN](V1_PLAN.md) that limits Opus to mechanical work, makes its route optional or gives every decision to Astra.

- **Roles.** Director, design, builder and mechanical run on `claude-opus-5-6`. Research, art, sound, copy, play, QA, listen, judge and probe run on `gpt-6.3-astra`. QA stays on Astra so a different model checks the plan and the code.
- **Enforcement.** [contracts.py](../contracts.py) is the only source of model names. The Job rule in the schema binds each role to its model. [runtime.py](../runtime.py) refuses to start an Opus job that is issued media, play, library, render or art tools.
- **Opus tools.** Opus now reads evidence, the code graph, scoped text and builds through the same per-job bridge as Astra. Built-in tools stay off. The CLI must report exactly the issued tools and connected servers before the first call. An undeclared tool, unfinished call, denied permission, fallback or second model fails the job.
- **Budgets.** `astra=220, opus=220, reserveAstra=25, reserveOpus=20`. The total of 440 starts is unchanged. The simulated private run uses 20 Astra and 19 Opus starts, and the sales run 20 and 21.
- **Commissioning.** The `opus` step is mandatory. Its canary reads a random secret through an issued tool.
- **Live checks before commissioning.** Opus returned valid Decision, Plan, Spec, Catalog, Dossier and Patch objects against the real schemas. One counting problem used 1,336 thinking tokens at low effort and 6,860 at xhigh, so the effort flag takes effect. The route proof still records `explicit_flag`, because the CLI does not report effort.
- **Schema.** SHA-256 `87e13efc0775d51a3334b84eaf0ecbea2681d2b75f5f46771b2d060e3005cf71`. The owner allows pay to win since 2026-12-22, so `payToWin` is now true. The owner also removed the loop's own rules against paid random items, subscriptions, rewarded ads, delays and offers after a failure, the rule on pressure and the required free path. Roblox's rules still apply.
- **Desktop switch checks on a busy PC.** A cold status command took 4.4 to 7.3 s with the CPU saturated, over the 2 s limit, so the MCP handshake failed with `desktop_off` while the switch was on. The handshake and the commission check now use the warm reader in [guard.py](../studio/guard.py). It waits up to 20 s for the reader to start. Starting grants nothing. Each check still reads the switch from disk and needs ON within 2 s.
- **First fault.** A fenced job now reports the fault that closed the fence. Before, an audio failure in one recorder surfaced as `desktop_revoked` and stopped the remaining Studio steps. The fence is still one-way.
- **Recorder.** [listen.cpp](../studio/listen.cpp) registers its capture thread with the Windows multimedia scheduler (`Pro Audio`). A discontinuity or timestamp error exits 3 and reports `audio_gap`. The limits for a valid recording are unchanged.
- **Lighting dialog.** New Studio builds open a modal for places without a lighting technology, which blocked Play mode. The template and the fixture now set `Technology: "Voxel"`.
- **Arming and window order.** The broker retries arming while Studio is still opening the place. Windows can open the new editor behind the active window, so the broker lifts it once without taking focus.
- **Fault detail.** A failed step stores the fault's detail with its code. A client that played nothing at all now says so under `missing_chirp`.
- **Faster offline suite.** Up to six below-normal workers run the 275 tests. 11 min became about 4 min. A crashed, hung or short worker fails every test it was given.
- **Resume.** `commission --live --resume` reruns the steps that did not pass and whatever depends on them. It refuses if any source or the installation changed, and stops after three failures of one step.
- **Loading camera.** Studio starts each client on a temporary `Fixed` camera. A solo run could bind to it and then fail with `altered_camera` when Roblox switched to the player camera. The driver now waits for the switch, up to 3 s for a game that keeps a fixed camera. Holding the loading camera for 2 s made the old driver fail solo and timing (37 s in, the original failure was 36 s in). The new driver passed both.
- **Priority.** The launch job runs Studio at above-normal priority, and the broker matches it while Studio is open. Before this, with eight other workers running, one timing repeat in four failed `frame.p95` and one recording had gaps up to 456 ms. No limit changed.
- **Open.** One pair run recorded a silent first client. It passed the next four repeats before any change, and the cause is unknown.
- **Final live pass.** `.runs/commission-98accde91655632cc32dbe58`, all 20 steps, 13 min 15 s with another session's eight workers running. The same check took 19 to 20 min before.

# Task N · Multiplayer, frame timing and phone commissioning

21 December 2026, Pacific time. All evidence is from disposable local beacons in `resources/game-loop/.runs`. No game project, Studio preference, publication, Roblox asset or audience change is part of this qualification.

### What now binds a multiplayer test

[studio/start.luau](../studio/start.luau) arms the uniquely named local Edit process through the existing Studio MCP gate. [ExecuteMultiplayerTestAsync](https://create.roblox.com/docs/reference/engine/classes/StudioTestService) leaves that editor in Edit. The three children advertised anonymous MCP entries. [studio/play.py](../studio/play.py) never addresses those entries. It checks membership in the launch's private [Windows job](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects), Studio executable, process creation FILETIME, and the process holding each fresh [Studio log](https://create.roblox.com/docs/studio/debugging) via [FileProcessIdsUsingFileInformation](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/wdm/ne-wdm-_file_information_class). Ambiguous file owners cannot supply evidence. Only the diagnostic role markers are retained.

[studio/driver.luau](../studio/driver.luau) compares the multiplayer test arguments to the injected diagnostic. The server generates a fresh UUID. The server and two distinct clients must identify the same UUID, 128-bit launch nonce, fixture and build digests under three separate PIDs. The build pins the clean beacon bytes. Each client gets its role through its actual server connection. After binding, the broker tiles only those two child windows. The scripted route starts once both clients report the launch-specific render size. Every captured frame must also pass its optical tag, role and clock checks. Each recording has its own PID-bound audio, drift test and capture digest.

The server dispatches E, W and Space via [VirtualInput](https://create.roblox.com/docs/reference/engine/classes/VirtualInput) for each actor in turn. The broker checks down/up receipts, duration, release, unchanged observer credit, exact actor credit, consistent views and the original editor's EndTest result. The proof links editor and peer identities to the trial and derivative. A title, ordering of anonymous studios, or two visible windows cannot qualify a session.

### Timing and budget decision

[studio/guard.py](../studio/guard.py) still checks the installed desktop switch for each operation. Before arming a timing trial the broker can request [foreground activation](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setforegroundwindow) only for its verified editor. Native checks and the client's latched WindowFocusReleased flag cover the measurement. A miss discards the entire launch, including join. At most two fresh launches may retry the same seed, fixture and route. The [commission report](../commission.py) records attempts, discard reasons and elapsed milliseconds under `timing`. No stitching, percentile retries or recovery from switch revocation, identity loss or a changed viewport.

The prior 48-frame join measured 21.28/53.47 ms p95/p99. A short foreground diagnostic in `.runs/commission-3c6f33281cd843d089ad31a6` measured 29.49/243.86 ms over 32 join frames. Frame two took 243.86 ms and the next took 29.49 ms. Active p95/p99 were 17.90/19.31 ms. A second short diagnostic in `.runs/commission-d4b056a954127cf703cff046` measured 21.45/31.83 ms over 45 join frames and 17.67/18.22 ms during active play. With fewer than 100 frames nearest-rank p99 is the maximum. A single initialization delay would decide the entire steady-play test.

[machine.py](../machine.py) and the Studio checker now share one rule. During initial join only, allow one 30 Hz interval at p95 (33⅓ ms), cap p99 and maximum at 500 ms, reject a second frame at or above 100 ms and cap elapsed join at 10 s from the client probe epoch. Half a second caps the single initialization hitch at 5% of the [cold-join allowance](LOOP_DESIGN.md#performance-budget). All first frames and exceedance counts remain in evidence. Idle, active play, transitions and soak retain p95 ≤18.5 ms, p99 ≤25 ms and no frame ≥100 ms. Matched-run regression checks still apply.

The installed client did not expose a per-frame Scripts time under Stats. After ending unprofiled PreRender collection, the broker measures 60 distinct one-frame intervals with [ScriptProfilerService](https://create.roblox.com/docs/reference/engine/classes/ScriptProfilerService) at 10 kHz. Sum only category root [CPU microseconds](https://create.roblox.com/docs/studio/optimization/scriptprofiler), then convert to milliseconds. Empty sample sets count as zero hits only with an actual timed report and no nodes. Missing, overlapping, truncated or entirely empty profiles fail. The separate `profiled` phase measures sampled client script cost after the route. It cannot attribute a cost to individual earlier join or gameplay frames.

### Phone input

The armed Edit script requires an inactive simulator and selects the built-in Samsung Galaxy A06 at actual resolution through [StudioDeviceSimulatorService](https://create.roblox.com/docs/reference/engine/classes/StudioDeviceSimulatorService). It stops simulation and verifies the original default selection before accepting the result. [studio/capture.py](../studio/capture.py) reads the 180 × 3 marker 64 pixels in from the rounded corner. The viewport comes from a full-screen no-inset GUI, independent of the camera safe area. TouchEnabled, 800 × 360 pixels, actual Touch events, observed interaction and release are required. This qualifies emulation only. No physical phone performance or ergonomics claim follows.

[tests/test_studio.py](../tests/test_studio.py) uses synthetic role markers, control receipts, clocks, profiler intervals and image pixels. It checks replay, role/PID collision, wrong build, fixture or server, observer credit, swapped actors, foreground loss, exhausted retries, revocation, steady versus join caps, missing profiling data and the inset optical marker.

### Targeted evidence

The targeted CLI run `.runs/commission-35e44bb9323f6611f30a0118` passed timing and touch. Pair failed with `studio_window`. Replaying the same 702 × 590 size succeeded. The final binding waits for a stable reported viewport, checks the original native render leaf before tiling and requires two consecutive matching native observations after resizing. A missing or ambiguous surface still fails.

The selected [live runner](../commission.py) then passed all three trials together in `.runs/commission-6a4462c250a7ed8d44df3d7a`. Verified both client PID and creation stamps against the saved captures, rehashed the media and trace objects and checked the trial and build digests. Both clients rendered at 728 × 599. Each had six key edges, one light, zero held keys and verified stereo/video synchronization (29.58 and 43.31 ms drift). The phone recorded six Touch edges, three lights, 7.15 ms drift and confirmed restoration. The 90 s timing run needed one attempt. Join p95/p99 measured 21.60/248.12 ms across 52 frames. Again the slowest was frame two. Idle measured 17.63/18.16 ms over 1,383 frames and active measured 17.61/18.16 ms over 4,057 frames. Script p95 measured 0.368 ms over the separate 60 intervals. Retry and exhaustion paths were tested with synthetic focus loss.

### Recorder startup

The first full run `.runs/commission-41d549864e194447bc880c58` passed 19 of 20. Both pair videos had a startup gap. The recorded presentation timestamps showed 210.91 ms after 235 ms on c1 and 192.89 ms after 163 ms on c2, against median intervals of 77.87 and 77.59 ms. No later gap exceeded 89 ms. This identified when recording stalled. It did not establish the cause.

The broker now collects retired objects before tiling and allows an extra 1.2 s for both renderers to settle before recording. The server waits five seconds after the two matching viewports appear before the first calibration. The [recorder](../studio/capture.py) rejects a gap exceeding two median intervals anywhere. If every such gap ends before both the first second and the first flash, the remaining quality checks must still pass before the recorder can classify the rejection as `capture_startup_gap`. Both sides are checked. Only [commissioning](../commission.py) can repeat a pair once for that reason, with a fresh trial ID, nonce, private job, bindings and recordings. The old trial ID and cause appear in `pairRetry` if exercised. No recording is trimmed, interpolated or reused. In-play loss, sync drift and identity faults cannot take this path.

The next targeted run (`.runs/commission-b86e6f70ea94f86b1bc4e413`) detected an audio/flash offset change of 105.8 ms on one client with a 77.2 ms median capture interval. A second issue was a not-yet-usable viewport. A later trial (`.runs/commission-61a29a464c7dffe101e062d3`) rejected a camera change. The driver waits for actual render dimensions before signaling readiness and requires a player camera attached to the character on both peers. It continues sampling join during startup and still rejects camera changes after readiness.

For two independently rendered clients the recorder polls near each expected flash and records the first newly observed marked frame at its actual timestamp. Duplicate scanouts between video frames cannot be encoded. Reversals and a stalled scanout at 100 ms fail. The original one-frame drift limit, maximum gap, sequence, non-silent audio and continuous optical clock checks still apply. The [offline regressions](../tests/test_studio.py) distinguish early polling from stale clocks and startup-only gaps from in-play drops. They also verify the single fresh-trial retry bound.

### Final verification

The last selected run `.runs/commission-ecb63379d3c2780cc53adf86` passed pair, perf and touch together. The subsequent full command below exited 0 in `.runs/commission-d391d2e8a90aecc27d71bd85`. [Offline](../.runs/commission.json) ran 263 tests, with 259 passes, four opt-in skips, zero failures and zero errors. The [live matrix](file:///C:/Users/antho/AppData/Local/RobloxGameLoop/commission-live.json) passed all 20 steps plus the final installation fingerprint. Recomputing that fingerprint after the command matched. No pair or focus retry was needed in the final run.

```powershell
Set-Location C:/Users/antho/Documents/code/roblox/resources/game-loop
& C:/Users/antho/AppData/Local/RobloxGameLoop/venv/Scripts/python.exe -B loop.py commission --live
```

| Steps | Result | Final evidence |
| --- | --- | --- |
| installation, astra, opus, visual, listen, library, preview, recorder | 8/8 | Route and sensory probes passed |
| studio.fixture, studio.mcp, studio.solo, studio.negative, studio.clean, studio.explore, studio.mix | 7/7 | Local beacon, broken twin, bound Edit, input, capture and blind mix checks passed |
| studio.pair | Pass | Distinct editor, server, c1 and c2. Both 712 × 553 clients recorded six edges, one light and zero held keys. Drift 37.52 and 39.42 ms |
| studio.perf | Pass | Join 48 frames in 1,978 ms, p95/p99 22.18/41.24 ms. Idle 1,386 frames, 17.56/17.99 ms. Active 4,064 frames, 17.60/18.05 ms, max 34.52 ms. Profiled script p95 0.401 ms |
| studio.touch | Pass | Six Touch edges, three lights, zero held contacts, 800 × 360, drift 48.35 ms. Default simulator state restored |
| publisher, eligibility | 2/2 | Read-only preflight had no missing required scopes. Eligibility correctly deferred to per-game owner approval |

Read the three Check objects referenced in the matrix and follow their EndTest anchors. Post-run verification checked the clean build and fixture digest bindings, common server and nonce, PID and FILETIME correspondence, both paired recordings and the phone capture, including the media, timestamps and traces. No game was published.

# Task M · Live Studio commissioning

21 December 2026, Pacific time. Scope is the local beacon, its deliberately broken twin and read-only commissioning. No game files, Roblox settings, account permissions or published resources changed.

### Fixture ownership

[studio/play.py](../studio/play.py) removes the clean-smoke window close path. It used to enumerate top-level windows and post `WM_CLOSE` after a title and PID check. The earlier handshake failure precedes clean smoke. There is no evidence attributing the earlier save prompt to that code. Window-based shutdown is gone, including on error paths. A launch retains the original process handle, PID, exact Windows creation FILETIME, installed executable, local path and 128-bit nonce. Only that handle can receive explicit termination after a fresh guard and identity check. A private unnamed [Windows job](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) bounds the lifetime of that launch and its test descendants. No rediscovery by title, foreground, parent PID or process name authorizes cleanup.

[Studio MCP](https://create.roblox.com/docs/studio/mcp) discovery returned 45 tools on the installed version. Sanitized observations from the fixture are below. Other entries are ignored. No raw discovery record is saved.

```text
list_roblox_studios    file = name = Trial<32 hex>.rbxl, id = <UUID>, persistedToCloud = false, mode = Edit
get_studio_state       argument studio_id = <same UUID>
- Current Studio Mode: Play
- Available DataModels: Client, Server
- Focused DataModel in the viewport: Client
```

The broker requires unique local name and file, explicit local persistence, a unique UUID and matching launch identity. It verifies a nonce title only among windows owned by that PID. Discovery can transiently omit the name during startup. Only untargeted discovery is retried until the complete record returns. The proxy checks fresh discovery before each targeted tool and checks the launch again inside the guarded exchange. [start.luau](../studio/start.luau) waits for the bound Edit broker before invoking [StudioTestService](https://create.roblox.com/docs/reference/engine/classes/StudioTestService). Starting immediately during load returned nil on some launches. The diagnostic script returns the nonce before it enters Play. The [driver](../studio/driver.luau) and final receipt must still prove the trial, server, nonce, client identities and EndTest. Only line-leading receipt markers count because Studio also echoes the source.

### Input and evidence

- The live input schemas require `datamodel_type`, `key_code` and the installed mouse verbs. Clean screenshots require `capture_id`. Studio exposed four same-size Qt windows nested at one origin. The broker selects the unique leaf and still rejects competing leaves.
- [studio/guard.py](../studio/guard.py) runs the fixed `cu.py status` in an isolated Python reader for live trials. The interpreter stays warm. Every check runs the script from disk and reloads the guard, including during recording and on the watchdog. No permission result is cached. A local timing sample fell from about 172 ms to 2.7 ms per check. Unknown, off or unresponsive status fences the job.
- [studio/capture.py](../studio/capture.py) allows the recorder's existing delete share while reading live PCM. The flash is scheduled 65 ms after queuing the chirp to account for measured mixer latency. No audio samples or frame timestamps are shifted. Both calibration offsets and their difference must still fit a single frame. The existing dropped-frame, stale-frame and silence checks apply.
- [commission.py](../commission.py) continues independent trials after a capability failure. Switch and identity faults stop desktop work. A failed solo capture blocks mix. The mix reader validates the exact typed capture against the diagnostic fixture and client without resolving a release Build. Only the blind Astra route reviews actual recorded audio. Performance evidence retains the Check digest, phase percentiles, maxima and sample counts even when a threshold fails.
- [Studio regressions](../tests/test_studio.py) exercise nonce, PID and creation-time mismatches, stale and ambiguous discovery, plain-text state, source echoes, input schema, permission revocation and cleanup. [Commissioning regressions](../tests/test_runtime.py) cover independent trials and foreign capture rejection.

### Targeted observations

Solo, negative control, clean, exploration and actual mix passed in targeted runs. The negative control failed exactly the interaction assertion. The mixed-audio probe ran under `.runs/commission-aaff453e08e00c0cf980436f`. A foreground performance run observed active and idle p95 near 17.6 ms. Its 48 join frames measured 21.28 ms p95 and 53.47 ms p99. No per-frame script cost was available. No phase or threshold was excluded.

The two-client test launched separate server and client processes in the private job. The nonce-bound editor advertised only Edit. Neither a generic server title nor the presence of two other windows proves an addressable Studio server. No call went to an unproven child. The touch probe observed a native 1452 × 812 viewport with `TouchEnabled = false`. [Device simulation](https://create.roblox.com/docs/studio/testing-modes#device-simulation) would require a separate authorized setup. Mouse input does not qualify as touch.

### Final full run

`C:/Users/antho/AppData/Local/RobloxGameLoop/venv/Scripts/python.exe -B loop.py commission --live` ran all 20 steps in `.runs/commission-fe3505fd5b3893ad6e69e4b0`. The [offline report](../.runs/commission.json) recorded 252 tests, 248 passed, four opt-in live skips and zero failures or errors. The [live report](file:///C:/Users/antho/AppData/Local/RobloxGameLoop/commission-live.json) matched the final harness fingerprint. The real pitch gate remains closed.

| Capability | Result | Evidence |
| --- | --- | --- |
| installation, astra, opus, visual, listen, library, preview, recorder | Pass | Eight installation, route and media checks |
| studio.fixture, studio.mcp | Pass | Local beacon and broken twin built. PID-bound Edit, 45 tools and fixture closure confirmed |
| studio.solo, studio.negative | Pass | Verified recordings with 40.33 ms and 21.96 ms drift. Only interaction was missing on the broken twin |
| studio.pair | Fail | `studio_pair_unbound` after 82.53 s. No proven server target |
| studio.clean | Pass | Real key down, movement, release and different captures on the clean place |
| studio.perf | Fail | `studio_focus` before a valid measurement. The separate targeted measurements above do not substitute for this run |
| studio.touch | Fail | `touch_profile`. No qualifying narrow touch device |
| studio.explore, studio.mix | Pass | Exploration verified 11.54 s with 65.71 ms drift. The actual solo mix passed the blind Astra check |
| publisher, eligibility | Pass | Read-only preflight reported no missing required scopes. Eligibility returned the expected `owner_approval_per_game` deferral. Public authorization remains unproven |

All 17 passing rows and all three failures are included. After the command exited, a guarded process count excluding the owner's protected PID returned zero other Studio processes. No publisher write or Studio setting change was made.

# Task L · Studio commissioning

21 December 2026, Pacific time. All commands use the installed Python from `resources\game-loop`. Check `python C:/Users/antho/.agents/computer-use/cu.py status` before desktop work. The [desktop guard](../studio/guard.py) repeats the check around each native operation. Leave the global setting unchanged.

### Discovery

The first `-B loop.py commission --live --only studio.mcp` passed installation, recorder and both fixture builds. The Studio proxy initialized and returned three empty `tools/list` results. A separate test reversed the launch order. It started the local [build.py](../build.py) beacon and checked the Studio executable and creation time for 15 seconds before launching the proxy. All three lists were still empty after 10.51, 10.56 and 10.54 seconds. The same Studio process was alive after the last response and the owned handle was closed. This rules out an early exit for that attempt. An empty list alone cannot determine the position of the Assistant switch.

The [Studio broker](../studio/play.py) now checks its original process handle after empty discovery and before accepting a matching Studio ID. An exited fixture gives `studio_fixture_exited`. [Commissioning](../commission.py) retains a sanitized `studioDiscovery` record with tool counts, process liveness and confirmed shutdown. A failed handshake leaves selected dependent trials at `not_run` with `blockedBy: studio.mcp`. Unselected steps remain `skipped`. No window titles, IDs, response text or new tool privileges enter the report.

[Studio tests](../tests/test_studio.py) cover empty lists with a live or exited fixture, sanitized diagnostics and owned cleanup. [Commissioning tests](../tests/test_runtime.py) verify a failed discovery blocks the selected trial and cannot invoke the publisher or promote a partial run.

### Live checks

The global switch reported ON. Both Computer Use interfaces returned Windows error 2 opening the native pipe, including after reset. The UI state was unobserved. [Roblox documents the Assistant setting and connection indicator](https://create.roblox.com/docs/studio/mcp#enable-the-mcp-server-in-studio). No client registration or quick-connect changes are necessary for the existing local proxy.

The [recorder](../studio/capture.py) requires a median frame interval of at most 100 ms. Ten independent [switch checks](../studio/guard.py) averaged 181 ms each during the offline suite. This is a timing risk for live recording. No frame-rate, watchdog, input, or permission requirement was relaxed.

# Task K · Publisher commissioning

21 December 2026, Pacific time. From `resources\game-loop` run the existing [selective commissioning command](../commission.py) with the installed Python.

```powershell
$py = "$env:LOCALAPPDATA\RobloxGameLoop\venv\Scripts\python.exe"
& $py -B loop.py commission --live --only publisher
```

### Cause and fix

The isolated [broker](../release/broker.py) received HTTP 200 from [Roblox key introspection](https://create.roblox.com/docs/cloud/auth/api-keys#introspect-api-keys). The JSON request was correct. The response contained `name` (string), `authorizedUserId` (integer), `enabled` and `expired` (booleans), and `scopes` (array of objects). It omitted `expirationTimeUtc`. Direct indexing in `_ScopeProbe.identity` raised `KeyError` before scope parsing. The preflight fallback reported `identity_unavailable`. The [cloud adapter](../release/cloud.py) independently required that field and would have rejected the same key as expired.

Both paths now use `_key_expiry`. An omitted or null field means no scheduled expiry was reported. The owner must still match the [pinned policy](../policy/grants.json), `enabled` must be true and `expired` must be false. A supplied expiry must have a time zone and be in the future. Malformed dates fail with `expiry_invalid`. The broker now reports `ownerMatch` in place of the numeric user ID and validates the scope row types before projecting names. No key label, response body or target IDs enter the report.

[Release tests](../tests/test_release.py) reproduce the original failure with a reduced synthetic fixture matching the observed types, omitted timestamp, wildcard targets, untargeted scopes, and a data store row. They cover both the commissioned and direct identity checks, including wrong owner, missing status flags, disabled, expired and invalid timestamps. The separate mock child round trip checks DPAPI isolation, request encoding, dated expiry and redaction.

### Verified publisher result

The command exited 0 on 21 December 2026. The [offline matrix](../.runs/commission.json) recorded 244 tests, 240 passes, four opt-in Studio skips and both simulated traces passing. The fresh `%LOCALAPPDATA%\RobloxGameLoop\commission-live.json` matched the offline run, harness, schema and policy. Only installation and publisher ran live. Both passed. The overall result is `partial`, so this run alone cannot admit a pitch.

- **Identity and expiry** — The key matched the user in [grants.json](../policy/grants.json), was enabled and unexpired, and reported no scheduled expiry. The report normalizes the omitted timestamp to null. [Roblox can still auto-expire inactive keys after 60 days](https://create.roblox.com/docs/cloud/auth/api-keys#api-key-status).
- **New universes** — Covered. Required experience grants included the all-experiences wildcard. The creator and catalog-read gates passed. Both `missingRequired` and `restrictedScopes` were empty. No Creator Hub scope addition is needed for these checks.
- **Coverage** — Nine operations passed, two were unknown and none failed. The optional quota, usage verification, effective price and public reach checks remain unconfirmed. No live Hub eligibility test ran.

| Policy operation | Scope check | Grants or remaining check |
| --- | --- | --- |
| `create` | Pass | `universe:write` |
| `configure` | Pass | `universe:write`, `universe.place:write` |
| `asset` | Pass | `asset:read`, `asset:write` |
| `grant_use` | Pass | `asset-permissions:write` |
| `listing` | Pass | `asset:read`, `asset:write` |
| `catalog_off` | Pass | `game-pass:read`, `game-pass:write`, `developer-product:read`, `developer-product:write` |
| `publish` | Pass | `universe-places:write` |
| `test` | Pass | `universe.place.luau-execution-session:read`, `universe.place.luau-execution-session:write` |
| `declaration` | Unknown | Requires separate per-game Creator Hub checks |
| `audience` | Unknown | Requires separate per-game Creator Hub checks |
| `sale` | Pass | Read and write for both catalog kinds, as for `catalog_off` |

The shared creator gate also requires `legacy-universe:manage`. Both catalog reads are mandatory. These rows describe scope coverage only. The release workflow still enforces its own approval, target and read-back checks. No game was edited and no Roblox write, upload, universe creation, publication, audience change or sale was attempted.

### Granted scopes

The [publisher projection](../release/broker.py) recorded 74 distinct [scope names](https://create.roblox.com/docs/cloud/reference/scopes) and 127 scope/operation pairs. This list includes unrelated grants on the key. The [policy](../policy/grants.json) limits what the loop can do.

<details>
<summary>All 127 grants, grouped by prefix</summary>

- `ad.billing:read`, `ad.campaign:read`, `ad.campaign:write`
- `asset-permissions:write`, `asset.audio:read`, `asset:read`, `asset:write`
- `badge:delete`, `badge:read`, `badge:write`
- `creator-hub:read`, `creator-store-product:read`, `creator-store-product:write`, `creator-store-save:read`, `creator-store-save:write`
- `developer-product:read`, `developer-product:write`
- `devex:read`
- `extended-services:read`, `extended-services:write`
- `game-pass:read`, `game-pass:write`
- `group-forum:read`, `group-forum:write`, `group.permission:read`, `group:read`, `group:write`
- `legacy-asset:manage`, `legacy-badge:manage`, `legacy-developer-product:manage`, `legacy-game-pass:manage`, `legacy-group:manage`, `legacy-team-collaboration:manage`, `legacy-universe.badge:manage-and-spend-robux`, `legacy-universe.badge:write`, `legacy-universe.following:read`, `legacy-universe.following:write`, `legacy-universe:manage`, `legacy-user:manage`
- `marketplace.favorite:read`, `marketplace.favorite:write`, `marketplace.item-appeal:read`, `marketplace.item-appeal:write`, `marketplace.item-upload-fee:read`, `marketplace.item:publish`, `marketplace.item:read`, `marketplace.item:write`, `marketplace.look:read`, `marketplace.look:write`
- `memory-store.hash-map:read`, `memory-store.hash-map:write`, `memory-store.queue:add`, `memory-store.queue:dequeue`, `memory-store.queue:discard`, `memory-store.sorted-map:read`, `memory-store.sorted-map:write`, `memory-store:flush`, `memory-store:get`
- `notification-report:write`
- `research.role:read`, `research:query`
- `scope:read`
- `studio-evaluations:create`, `studio.plugin:read`
- `thumbnail:read`
- `universe-datastores.control:create`, `universe-datastores.control:delete`, `universe-datastores.control:list`, `universe-datastores.control:snapshot`, `universe-datastores.objects:create`, `universe-datastores.objects:delete`, `universe-datastores.objects:list`, `universe-datastores.objects:read`, `universe-datastores.objects:update`, `universe-datastores.versions:list`, `universe-datastores.versions:read`, `universe-messaging-service:publish`, `universe-places:write`, `universe.analytics.alert:read`, `universe.analytics.alert:write`, `universe.analytics.dashboard:read`, `universe.analytics.dashboard:write`, `universe.analytics:read`, `universe.analytics:write`, `universe.commerce-product:read`, `universe.commerce-product:write`, `universe.content-quality:read`, `universe.event:read`, `universe.event:write`, `universe.fee-deposit:read`, `universe.fee-deposit:write`, `universe.following:write`, `universe.localization:read`, `universe.localization:write`, `universe.matchmaking-configuration:read`, `universe.matchmaking-configuration:write`, `universe.notification-string:read`, `universe.notification-string:write`, `universe.ordered-data-store.scope.entry:read`, `universe.ordered-data-store.scope.entry:write`, `universe.place.instance:read`, `universe.place.instance:write`, `universe.place.luau-execution-session:read`, `universe.place.luau-execution-session:write`, `universe.place:read`, `universe.place:write`, `universe.secret:read`, `universe.secret:write`, `universe.subscription-product.subscription:read`, `universe.thumbnail:read`, `universe.thumbnail:write`, `universe.user-restriction:read`, `universe.user-restriction:write`, `universe:publish`, `universe:read`, `universe:write`
- `user.advanced:read`, `user.creator-notification:read`, `user.creator-notification:write`, `user.inventory-item:delete`, `user.inventory-item:read`, `user.profile:read`, `user.profile:write`, `user.showcase:write`, `user.social:read`, `user.user-notification:read`, `user.user-notification:write`

</details>

# Task J · Live commissioning

20 December 2026, Pacific time. This update supersedes the older commissioning order below. The operator entry points from `resources\game-loop` are in [loop.py](../loop.py) and [commission.py](../commission.py).

```powershell
$py = "$env:LOCALAPPDATA\RobloxGameLoop\venv\Scripts\python.exe"
& $py -B loop.py commission --live --skip publisher
& $py -B loop.py commission --live --only studio.mcp
```

The separate publisher diagnostic is `commission --live --only publisher`. It requires authorization to use the publisher. Task J did not run it. Repeat either selector for multiple steps or use the groups `media` and `studio`. Every run checks the offline suite and installation. Selection adds required dependencies. Skipping a dependency skips the dependent checks. A failure leaves dependent rows `not_run`. Each invocation checkpoints a fresh matrix at `%LOCALAPPDATA%\RobloxGameLoop\commission-live.json`. Exit 0 on a successful subset with mandatory omissions means `partial`. Never merge partial reports. Only a complete pass with matching installation proof admits a pitch.

- [Runtime](../runtime.py) on Codex CLI 0.178.0-alpha.5 emitted an `item.completed` of type `error` before `turn.started` for the experimental `skip_host_skill_discovery` warning. The probe now suppresses this warning per invocation. It still rejects error items, commands, fallback and unknown tools. The canary has no tools. Tool jobs may emit paired Code Mode `tool_call` wrappers around discovery and nested `mcp_tool_call` events. Wrapped jobs require a successful authorized MCP call. The [bridge](../bridge.py) sets [per-tool approval](https://developers.openai.com/codex/mcp/) only on the current job's explicitly enabled local pipe verbs. Without that override the CLI refused those calls under its noninteractive policy. User configuration stays untouched.
- [Listening controls](../mcp/audio_gate.py) retain the 800 ms stereo original and append identical-duration left and right auditions separated by 250 ms gaps. [Astra](../roles.py) hears each handle separately, including both channel auditions even for silence. This tests channel identity through sequential playback. It does not establish separate left and right output at the receiver. Recording previews and their silent twins remain unmodified. All 15 blinded control answers, call order and delivery digests still have to match.
- The original Kenney switch preview lasted 618 ms. One live answer labeled its silent twin as sound. [Commissioning](../commission.py) now takes three seconds of a sustained Versilian concert harp recording through the [local library](../../sound-library-mcp/README.md). The preview challenge still shuffles the actual inline recording with a duration-matched silent twin. Incorrect answers fail the step.
- [Commissioning](../commission.py) builds the fixture first. [Studio](../studio/play.py) initializes the proxy from [Roblox's prescribed directory](https://github.com/Roblox/roblox-studio-agent-plugin/blob/main/skills/roblox-get-started/references/connect.md), launches a disposable local place and retries discovery while Studio starts. The official programs share the installed Windows profile paths. The [desktop guard](../studio/guard.py) invokes the base Python interpreter directly for each status check. Only the launched process handle is used for disposal. A connected catalog must contain the required scoped tools and the nonce-named place must appear in the instance list. Repeated `{"tools":[]}` reports `studio_mcp_no_tools`, distinct from an incompatible nonempty catalog. No Studio tools are passed to models.
- The no-target [eligibility probe](../release/launch.py) reports `owner_approval_per_game` for the expected unknown Hub permission before approval. This verifies the expected stop only. It grants no release authority and leaves the per-game `approve` checks intact.
- Regression coverage includes [CLI events, dispatch and selection](../tests/test_runtime.py), [discovery and disposal](../tests/test_studio.py), [sample-level channel parity](../tests/test_media.py) and [simulated end-to-end reviews](../tests/test_integration.py).

### Verified 21 December 2026, Pacific time

The [offline matrix](../.runs/commission.json) records 243 tests, 239 passes, four opt-in Studio skips and no errors or failures. Both simulated pitch traces passed. One prior attempt failed on Windows replacing a test journal checkpoint. The isolated test and subsequent full run passed without a journal change.

The CLI run with `--skip publisher` rejected a preview with `route_failed`. A fresh call to `commission.live` under the machine lock reran the entire non-publisher selection using the successful offline report after checking the harness, grant and schema digests. The live report keeps the offline start timestamp. [Run journal](../.runs/commission-c77ecaa1a868ba656ccee86b/loop/events.jsonl) replay verified 59 events and the four Astra xhigh routes. No partial results were merged.

| Capability | Live result |
| --- | --- |
| Installation, Astra, optional Opus, recorder, beacon and broken twin build | Pass |
| Visual, listen, library, preview | Pass with 2, 15, 15 and 2 verified calls respectively |
| Eligibility | Pass, `owner_approval_per_game` |
| Studio MCP | Failed, `studio_mcp_no_tools` after 36.9 seconds |
| Solo, negative, pair, clean, perf, touch, explore, mix | Not run |
| Publisher | Skipped, no live publisher probe or credential lookup |

Studio `version-1c723b482cbb4ba4` initialized through `%LOCALAPPDATA%\Roblox\mcp.bat`. The proxy timed out waiting for tools even with a disposable beacon open. No connected schemas or play evidence were available. The native inspection pipe was unavailable, so the exact toggle position remains unverified. The owner must check **Assistant → … → Settings → MCP Servers** or **Manage MCP Servers** with a place open, enable **Enable Studio as MCP server** if off, then confirm the green connection indicator during a retry. See [Roblox setup and verification](https://create.roblox.com/docs/studio/mcp). No settings were changed. No disposable Studio processes remained. The matrix is still failed and cannot admit a pitch.

# V1.2 owner review and release

20 December 2026, Pacific time. Task I supersedes the terminal states, standing public grant, Hub permission gate and relevant pins in [V1_PLAN.md](V1_PLAN.md) and the historical record below. No existing journal is migrated. No game, account, audience, save or live deployment was changed during this work.

## Authority and data

- [policy/grants.json](../policy/grants.json) version 2 records the owner's new instruction. The standing grant ends at verified private publication plus a reviewed draft. Declaration, public audience and sale each require recorded per-game owner approval, in addition to the applicable Astra decision. The owner's approval satisfies the local Hub AI permission gate for that game only. The new-universe restriction, single root, off-sale staging, per-item tests, price controls and every spending, personal, identity, account, security and Player prohibition remain in force. The grant SHA-256 is `bf70cbc944a6fa1dc60e99f09e07cb971d84f6b285d6fcc6d7652fb02e9061a9`.
- [schemas/loop.schema.json](../schemas/loop.schema.json) is `urn:roblox:game-loop:pitch-v1.2`, SHA-256 `94ca9af9a7a21292c62b8b7c7b4f005287bf31fa0f4f58f14180dffd828156eb` at the time, replaced in Task O. [contracts.py](../contracts.py) pins both files. [release/broker.py](../release/broker.py) separately pins the grant. Event v3 has 29 names. [journal.py](../journal.py) binds Drafted to ReleaseDraft, OwnerApproved to OwnerApproval and OwnerRevised to OwnerRevision. State adds draft, approval, revision and pausedUs. Dossier includes proposed maturity, changes and untested scope. Its nullable form becomes the stored SHA-256 of the ordered question list before review. Item adds priceRationale alongside the existing priceBasis anchors. The send protocol remains v2.
- [loop.py](../loop.py) admits the owner commands only under the machine and journal locks for an existing reservation at AWAITING_APPROVAL. [runtime.py](../runtime.py) marks worker environments for denial. Neither a worker role nor the broker RPC exposes an owner verb. The reducer requires a supervisor event outside any job, immediately following the review stop. This trusts the owning Windows user and the protected local installation. It does not authenticate against other programs acting as that same user.

## State transitions and artifacts

- [machine.py](../machine.py) and [loop.py](../loop.py) separate the privately verified RC and independent dossier review from the public stage. Missing Hub permission at pitch time is expected. Neither a successful eligibility probe nor a Director decision can skip the owner stop. AWAITING_APPROVAL is exit 0. Repeated pitch, status and ordinary resume cannot continue past it. Previous irreversible stops stay closed. An approved interrupted run can resume through the normal journal and receipt rules.
- [draft.py](../draft.py) derives a reproducible Markdown body from the verified target, final build, source listing, reviewed questions, catalog, measured receipt tests, play panel and listening review. It binds the previous draft, exact dossier, run, target, verification, build and version. The displayed digest hashes the body including its terminating LF. Approval compares the complete file with the reconstructed bytes including the digest footer, plus the extracted images, archived place, source archive, private verification and working tree. Content-addressed objects and journal references are validated during replay. The supervisor checks the local material again before saving public or sales intents.
- [report.py](../report.py) writes `loop/RELEASE_DRAFT.md` and versioned listing PNGs before the success stop. Status and daily digests include the complete owner view, rebasing links for the digest. The draft includes the private page with version, instructions, feedback and changes, listing, rating rationale, evidence per answer, free route and off-sale prices, test verdicts, remaining gaps and ordered steps. The original draft remains a historical proposal after approval. The current status reports the actual remote state.
- Revision reopens the last integrated segment at SPEC, ties owner feedback to the superseded draft and requires repeat implementation, assembly, tests, play, listening, private verification and fresh review. The next draft includes changed source paths. Waiting for the owner shifts the run clock and the publisher deadline by the same interval, keeping metered usage and all quotas. A later owner command cannot reuse approval for an older draft.
- [roles.py](../roles.py), [prompts/production.md](../prompts/production.md) and [prompts/evaluation.md](../prompts/evaluation.md) prioritize owner feedback for design and the Director, add the previous dossier, require listing art, disclose prices and limitations, supply the release judge with the frozen source, listing and catalog and keep prior verdicts out of that review. The Director receives the approval and proposed Hub effects. [Roblox content ratings](https://create.roblox.com/docs/production/promotion/content-ratings) informs the questionnaire guidance. The live form must match the ordered proposal. No proposed label is presented as a platform assignment.

## Publisher boundary

- [release/broker.py](../release/broker.py) rechecks approval on both sides of intent persistence and before sending. The broker checks origin, game, owner, draft, content digest, build, approved dossier or catalog, private version, universe, root, settings and permissions. Only proposal responses may transfer screen projections and planned Effects. The supervisor verifies the private target again after recording owner intent and before any Hub work. A stale head stops the release and requires re-review. An approval record alone cannot authorize a send.
- [release/launch.py](../release/launch.py) keeps pre-approval eligibility distinct from fresh owner-authorized capabilities. Independent eligibility and observed form checks still apply. Approved interactions are individually journaled and reconciled. Unexpected exposure or lost acknowledgement follows the existing incident path. After exposure, the five-minute health verification precedes each authorized sale sequence. The loop verifies public state again after each item. Denied or uncertain items stop further activation. Only complete confirmation yields RELEASED_PUBLIC. See [publication](https://create.roblox.com/docs/production/publishing/publish-games-and-places), [passes](https://create.roblox.com/docs/production/monetization/passes) and [developer products](https://create.roblox.com/docs/production/monetization/developer-products).
- [release/hub.py](../release/hub.py) is the guarded client for one-step Codex computer use. Its fixed host contract is `release/codex-hub.exe --one-step`. The owner-controlled host must be present in the admission fingerprint. Stdin receives one canonical JSON line with channel, version, random nonce, target identity, draft digest, method and parameters. Allowed methods are eligibility, plan, observe, compare_and_act, reach and effective. The reply must bind the exact request SHA-256 including LF, channel, target and result. Only compare_and_act may mutate, atomically comparing the expected screen and forwarding one exact approved control. Every call uses [studio/guard.py](../studio/guard.py), including the fixed desktop status reader. No key is sent to the browser process.
- **Live boundary remains unqualified.** This installation has no such host. The installed interactive plugin documents its Node REPL surface in `C:/Users/antho/.codex/plugins/cache/openai-bundled/computer-use/26.1212.42035/docs/api.md` and `docs/guidance.md`. It does not supply the trusted one-step transport. There is no direct browser-worker fallback. The command blocks with `hub_step_unmediated` if this capability is absent. The owner grant supplies authorization and cannot supply a missing browser interface, truthful live observations or effective price evidence.

## Offline checks and operator guide

[README.md](../README.md) covers both commands, review material, exit states and incident handling. [commission.py](../commission.py) now requires both the waiting trace and an owner-authorized public trace with questionnaire, audience and sale sends. The generated [offline matrix](../.runs/commission.json) reports simulated traces, hashes, test counts and unrun live steps.

- [tests/test_core.py](../tests/test_core.py) covers the owner CLI end to end, ten days of review time, feedback precedence, replacement version, stale draft and local files, remote drift, unauthorized origin, wrong bindings, replay and duplicate commands.
- [tests/test_integration.py](../tests/test_integration.py) runs both private stops with actual local builds, art and linked listing images. Its approved simulation answers and submits the form, switches audience, verifies public health and enables the reviewed pass. It freezes the test installation fingerprint for a simulated run.
- [tests/test_release.py](../tests/test_release.py) covers scoped approval, missing mediation, changed answers, cross-game and missing sale authority, fake desktop guard checks per method and multiple uploaded assets. [tests/test_build.py](../tests/test_build.py) and [tests/test_roles.py](../tests/test_roles.py) exercise the revised price and dossier fields.

The offline command exited 0 with 238 tests discovered, 234 passed, four live Studio tests skipped and no errors or failures. The [matrix](../.runs/commission.json) matches the installed schema, grant and harness. The waiting trace has no Hub proposal or public or sale send. The approved trace records two declaration steps, one audience step and one activation. All post-RC verifications use the same simulated version. The live rows remain unrun and the Hub remains unqualified.

# Historical V1.1 integration record

20 December 2026, Pacific time. These amendments replace the corresponding parts of the [package freeze](V1_PLAN.md). The original reports remain as the issue log. The code, private capability matrix and journal show what actually ran. The checklist in the plan is **not** a list of passed live tests.

## Wire format and pins

- [schemas/loop.schema.json](../schemas/loop.schema.json) now identifies `urn:roblox:game-loop:pitch-v1.1`. Event version 2 has 26 names. `ChoiceSealed → Choice` binds the trial hash, continue or quit and both clocks. `TrialCompleted → Completion` binds the actual Check and Capture hashes. They prevent a crash or later coached action from becoming a completed blind trial.
- `Assignment` carries output, review subtype, subject, cursor, source base, Spec, Build, Plan, Target, suite and approved evidence. `Fixture` carries build, profile, random seed, repetition, mode, route, save, assertions, phase names and comparison build. These are protected packet or suite objects. Fields are projected per role. A hash alone grants no tool access.
- The new schema SHA-256 is `1b51fcb525f1e45f8a05e9433e9288818afc29fb3427084cf430b6b23891c5fd`. [contracts.py](../contracts.py) and [V1_PLAN.md](V1_PLAN.md) pin the same bytes. Old journals cannot silently cross this boundary. No existing game is migrated. The user-owned [policy/grants.json](../policy/grants.json) stays at version 1 and SHA-256 `08d5d0d4cf4266bde9f511e5861e4f079cc2c4a6dedf3d975e3d26698b358014`. Release protocol revision 2 applies to sends. Read-only messages keep their original format.

## Supervisor and acceptance

[Issue C](interface-issues/C-core-seams.md) and [issue P](interface-issues/P-packet-proof.md) are joined in [loop.py](../loop.py), [machine.py](../machine.py), [journal.py](../journal.py), [contracts.py](../contracts.py), [roles.py](../roles.py) and [prompts/production.md](../prompts/production.md).

- Replay resolves `Event` by its canonical line hash. The in-memory prefix index and typed object cache last one sweep. Object reads recheck ordinary files, path spelling and content hashes. The parent uses a single writer and durable admission before each tool. An invalid provider result cannot become Reported. A pending remote effect takes precedence over new work. Resume reconciles an intent after loss of the one-use permit.
- Dispatch uses the actual journal sequence after challenge creation. The provider attestation binds the job, generation, issued packet, ordered tool calls, deliveries and result digest. Runtime checks cover facts that the detached `roles.verify` call alone cannot reconstruct. Trusted jobs cannot act as reviewers. Failure or missing evidence sends the candidate to repair or a specific blocked outcome. A previous panel cannot qualify a new build.
- Each segment starts from the current accepted snapshot. Later suites inherit protected units and cases. The integrated release candidate uses the last cumulative source and verifies the chain of closed snapshots, the union of profiles, invariants and criteria, and retained tests. QA challenges the closure manifest. The Director seals its hash. A mismatch blocks assembly. The single-segment case uses the same byte identity rule. Fresh builds, controls, plays, reviews, restoration and private version tests run again at RC. The same verified binary avoids a duplicate upload.
- Runner criteria use the exact Trial ID as Check.runId. Coverage counts each assessor only for its own category. An unscoped Review cannot fill multiple profile, seed or client cells. Mobile trials need touch. All eight anchored scores, voluntary continuation, timing and at least 30 actual feedback samples are checked on passing Plays. The first choice remains binding even after a successful probe.
- [services.py](../services.py) provides issued source IDs for the two local research notes and bounded public [MediaWiki queries](https://www.mediawiki.org/wiki/API:Search). The researcher must record unavailable access. A commissioned original beacon can be played in a separate P trial. Its RBXL must match the private preflight manifest. The researcher gets observation, input and finish only. Its results cannot count toward product acceptance. There are no cleared third-party projects installed. An open web page, arbitrary model-supplied URL or source archive cannot authorize execution.

## Model and tool boundary

- [runtime.py](../runtime.py), [launcher.py](../launcher.py) and [bridge.py](../bridge.py) replace the unconditional route denial. `codex exec -m gpt-6.3-astra` and optional `claude -p --model claude-opus-5-5` explicitly request xhigh. Every actual job gets its own process. A route-cache key includes version, binary bytes, help, provider model, effort and launcher code. A changed profile needs a new canary. Every job still needs a matching served model, successful exit, structured result and allowed tool observations.
- Codex streams JSON lines. The trusted reader also checks the new thread ID, creation window, exact working directory and corresponding session metadata. The job omits `--ephemeral` to allow this observation. The reader removes only the matching fresh rollout after inspection. A crash can leave provider artifacts in its native home. Claude uses JSON model usage and structured output. Conflicting providers, models, efforts, reroutes, unauthorized tools and missing model proof fail. An omitted effort field produces `effortEvidence=explicit_flag`. The server could ignore that flag without reporting it. This is an accepted residual risk. Text generated by the model cannot attest its own route.
- Native clients resolve their own login. A separate scratch home, disabled tools and project rules, isolated child environment and per-job MCP allowlists keep logins out of model tools. The transport omits unsupported `uniqueItems` from the provider schema. The complete pinned schema still validates each reply. The blind Play envelope contains only a string response. The trusted broker reveals the probe packet only after choice, then the final schema, trace anchors and captures after finish.
- All Codex MCP registrations use per-process `-c mcp_servers.<name>.*` overrides. A random local Windows pipe forwards framed JSON to the metered parent. It never unpickles requests. Active job, deadline, exact keys, role, paths, quotas, handles and tool group are checked before execution. Studio's raw MCP and provider shell tools stay outside the worker. The optional Opus canary is tool-free. The scheduler routes implementation prescriptions to the Astra builder so no decision or media task depends on Opus.
- Consult the [Codex CLI reference](https://developers.openai.com/codex/cli/reference/), [configuration reference](https://developers.openai.com/codex/config-reference/) and [Claude CLI reference](https://code.claude.com/docs/en/cli-reference). Help text cannot demonstrate the live route or the ability to hear inline audio.

## Build, art and sound

[Issue T](interface-issues/T-build-seams.md) is implemented by [build.py](../build.py), [services.py](../services.py), [specialists.py](../specialists.py), [blender_recipe.py](../blender_recipe.py) and [provision.py](../provision.py).

- Changes and write scopes are relative to the Rojo project. The three game-root documents are installed separately. The worker gets an isolated text copy. `build.graph` confines codebase-memory calls to that project. The build broker owns the four command recipes, tool pins, paths, project mapping and protected tests. A Patch must match staged bytes and before hashes. Generated files must match the last rendered input. An empty asset inventory uses one `assets.json` file containing `[]`.
- Design proposes new protected Luau units through `evidence.suite`. The supervisor keeps existing cases, checks the inventory and shows the proposal to QA and the Director. The test harness evaluates sandboxed pure modules. Server modules using stores or MarketplaceService require review of the exact source before materialization. The archive keeps symbolic source and the clean tested place. Restoring it reruns deterministic substitutions and the pinned build.
- Blender is `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`. The pinned matcap is `5.2\datafiles\studiolights\matcap\metal_carpaint.exr` under that installation. The artist writes `art/<id>/parts.json` and `make.py` through scoped text edits. The driver interprets only literal `box`, `sphere`, `cylinder` and indexed `mesh` calls. No user Python bytecode, imports, callback or arbitrary filesystem or network operation is accepted. Blender runs in factory background offline mode with autoexec disabled and a 180-second deadline. The exact output set includes the editable master, GLB, reimport report, three orthographic views and two matched paint views. Listing artwork can use a declared front render. This is a constrained modeling language. It does not implement arbitrary rigging or animation scripts.
- The optional interactive inspector uses `C:\Users\antho\AppData\Local\BlenderMCP\venv-1.17.0\Scripts\blender-mcp.exe`. The local server follows the `BLENDER_MCP_WORKSPACE` pattern in `~/.codex/config.toml` with a disposable art root. Only read-only scene and object queries are exposed. The desktop guard must pass. Discovery requires exactly one clean, unclaimed open copy of the generated master. The instance and file session are rechecked. An unrelated active window is never selected. Headless production and judging do not need a GUI. The [installed modeling skill](C:/Users/antho/.codex/skills/3d-modeling/SKILL.md) is checked and injected into the art brief.
- The sound designer receives `sound_library` and `media_review`. The mediated [library](../../sound-library-mcp/README.md) verifies catalog IDs and rights before play or download. The broker stores original bytes, adjacent metadata, a 48 kHz take, mix recipe, master WAV, Vorbis encode and `provenance.json` in `sound/<id>`. Dynamic take paths are reserved for the library. The independent listener receives blinded native clips, never library search. A mixer result alone cannot pass live listening.

## Studio and sensory joins

[Issue S](interface-issues/S-studio-seams.md) and [issue M](interface-issues/M-media-seams.md) are resolved at the boundaries of [studio/play.py](../studio/play.py), [studio/capture.py](../studio/capture.py), [sensory.py](../sensory.py), [mcp/audio_gate.py](../mcp/audio_gate.py) and [mcp/media_review.py](../mcp/media_review.py).

- Studio gets a `studio.json` fixture manifest for each product trial. Assertions are selected by runner, mode and profile. Clean smoke and unrecorded performance are distinct. Scripted pair play requires independent clients and swapped input. The optional reference mode accepts only the reviewed, commissioned beacon. The broker checks the [desktop guard](../studio/guard.py) before native work. The [Studio MCP](https://create.roblox.com/docs/studio/mcp) is never exposed directly.
- The real session seals its first choice after two cycles. The supervisor journals this before disclosing probes. A new observation is mandatory. At finish, trace Action locators and both clocks are projected into the debrief. The supervisor joins actions, actual feedback, capture identities and the sealed choice to the reported Play. A complete trial has a verified exit plus its exact observed batch. Clean and performance checks have no recording requirement. Three unrecorded repetitions per profile and seed support absolute budgets and a 10% change limit on matched phase medians across builds.
- A challenge commitment precedes dispatch. Keys stay in trusted memory. Controls stay in relative order among ordinary media. Calls must match the exact issued handle sequence and job. A passing substantive finding needs a timed anchor on actual content. A priced copy finding must pair displayed and live Robux by item with the approved catalog price. This validates consistency. It cannot independently establish a regional quote.
- Native sample maps preserve timestamps and original file hashes. UI review selects representative frames across captures within the tool budget. It includes clean stills and reimported red paint views for the art judge. Audio uses overlapping native windows. PCM and peak checks run on captured mixes. The protected packet binds `trial.json`, actual `source.wav`, tagged `events.jsonl` and available cue files. An empty event stream permits PCM measurement. No inferred sync, warning, seam or overlap pass follows from absent samples. Event-specific assertions need independently timed game probes. See the [FFmpeg meter](https://ffmpeg.org/ffmpeg-filters.html#ebur128-1).
- A real library preview and a captured Studio mix have separate blind sound-versus-silence tests. The preview uses the library channel. The mix uses the listening channel. These demonstrate transport discrimination only. Independent production listening and injected controls are still required.

## Release protocol

[Issue R](interface-issues/R-release-bindings.md) is implemented in [provision.py](../provision.py), [release/broker.py](../release/broker.py), [release/cloud.py](../release/cloud.py), [release/launch.py](../release/launch.py) and [checks/children.luau](../checks/children.luau).

- The supervisor issues an exact stage Effect for Director approval. One new private personal experience uses the selected template `95206881` and eight seats. Those are v1 defaults, subject to live acceptance and grant checks. A send request carries run, intent, generation and the canonical Dispatched job digest, which includes the packet. The child replays the active head and compares `refs.json`. A single-use Windows event is named from that complete request. Only the original parent can spend its in-memory permit. A lost creation reply cannot be reconstructed from a similar name, the public inventory or a guessed ID.
- A source token `{{asset:art/boat/export.glb}}` requests the model. `{{asset:art/boat/export.glb:0}}` selects the first verified child in the stored ordered inventory. PNG images and Ogg audio use their own relative paths. Inputs require an actual specialist result and provenance. Configuration and listing writes are separate. The supervisor polls the upload operation, then verifies owner, type, revision and moderation. Pending checks back off from 15 to 300 seconds for up to six hours. The model child inspector reads bounded delivery bytes, rejects unexpected classes and never executes downloaded code. Mesh and image children require their own approval and universe grants. The child inspector SHA-256 is `7b5ecc0df52f576160fa9db943789fcf12c960ecac568e6aeacc1b6901a6756c`.
- The [Roblox OpenAPI description](https://create.roblox.com/docs/cloud/openapi.json) exposes permissions PATCH. Independent permission GET is unqualified. A production PATCH acknowledgment remains conditional on the hosted load test for all bound IDs. An unknown delivery stays uncertain. See the [Assets API guide](https://create.roblox.com/docs/cloud/guides/usage-assets) and [hosted Luau execution](https://create.roblox.com/docs/cloud/reference/features/luau-execution). The [hosted harness](../checks/hosted.luau) retains SHA-256 `fc8d75945a79b0cbad465bfc1ad7be61c325004e2bdebab83e77f9c04b85b5ab`.
- A free, verified baseline precedes a paid segment. `{{sku:key}}` requests an item in a reviewed Catalog. New passes and developer products are created off-sale, reconciled with the creator inventory and bound as decimal IDs. The initial catalog has null receipt tests. The final one adds per-item manifests of trusted measured checks for the same build. Generic receipt, product retry and duplicate, and pass restoration checks are distinct. One approved sale Effect per item can run only after public verification. Each change triggers another verification. No purchases, spend or checkout experiments.
- Private approval names the tested Build. A derived remote test must match its suite, reconciled publication, actual version, fresh nonce and exact check multiset. Public eligibility, the judge's release review and the credential-free `proposal` read are separate. The latter commits only redacted step fingerprints and exact Effects. The Director must approve this sequence. The interposer checks each live view against it and verifies saved fields after the step. Exposure starts the five-minute health delay. Sanitized remote proof bytes use binary property lists.
- The [Hub gate](../release/launch.py) requires platform authorization and a qualified compare-and-act browser channel. Neither is installed here. There is no permissive production substitute. Effective public price and reach read-back are also unqualified. Missing public-only capabilities permit `VERIFIED_PRIVATE` only after positive verification of the final private RC. The default cause is `hub_ai_permission_unproven`. Uncertain exposure cannot be reported as private.

## Commissioning and evidence

[commission.py](../commission.py) implements both commands. [README.md](../README.md) gives the operator commands. [tests/test_core.py](../tests/test_core.py), [tests/test_media.py](../tests/test_media.py) and [tests/test_release.py](../tests/test_release.py) reflect the new events, mix route and fenced sends. [tests/test_runtime.py](../tests/test_runtime.py) tests served-model evidence, negative routes, caching, MCP stdio, Blender, the five receiver packets, the known-broken twin and refusal of commissioning writes. [tests/test_integration.py](../tests/test_integration.py) drives the real scheduler, packets, media checks, template, physical builds, archive restoration, release logic and journal replay. It substitutes external providers and clock in temporary roots. Its private run checks both sanitized paint images at the judge. Its public run verifies two segments and one off-sale pass through simulated activation. These are protocol rehearsals. No real play, human engagement, moderation, checkout or deployment is demonstrated.

`commission` runs unittest discovery with live tests disabled. Only the four opt-in Studio tests may skip. The [offline matrix](../.runs/commission.json) records the suite results, both traces, hashes and unrun live rows. The offline command has no publisher or provider authority. Durations in the fake world use its deterministic clock.

`commission --live` runs the offline suite first, then writes `%LOCALAPPDATA%\RobloxGameLoop\commission-live.json` after each step. A fresh reserved run under `.runs\commission-<24 hex digits>` holds probe objects. Its publisher child admits only preflight and eligibility. Never relabel that run as a game. The order is as follows.

1. Validate installation, grant, modeling skill, Python, tool pins and disk capacity.
2. Qualify the Astra xhigh route. Probe optional Opus xhigh. Inspect exact proof and the effort evidence field. Only a matching installation may reuse a route canary.
3. Run cold visual, listen and library challenges. Fetch a real library preview and test it with a randomized silent twin.
4. Build or check `studio/listen.exe` from [listen.cpp](../studio/listen.cpp) using the x64 Visual Studio tools. Check the [Studio MCP](https://create.roblox.com/docs/studio/mcp) handshake behind the desktop guard. Build the disposable beacon and the broken twin.
5. Run solo, broken-interaction negative, pair with swapped inputs, clean smoke, unrecorded performance, narrow touch and exploratory input. Check actual process-bound capture and playback evidence.
6. Test a recorded mix on the blind listen route. A failed dependency leaves later dependent probes unrun.
7. Introspect publisher access once. Check identity, expiry, future-target scope and both creator catalog read grants. Retain the sanitized scope matrix on failure. Run public eligibility separately without any mutation. Only the qualified private profile can admit a pitch. Seal the final installation fingerprint.

The first authorized real pitch supplies the first new private target and the write canary. Verify live ownership, privacy, settings, permissions, moderation, uploaded IDs, hosted execution, version retest and RC. No throwaway universe, questionnaire or paid experiment belongs to commissioning.

### Publisher credentials and scope evidence

This amendment supersedes the DPAPI exclusion in [V1_PLAN.md](V1_PLAN.md). The isolated [broker child](../release/broker.py) selects the exact Password Thing owner record. Only an authenticated empty match permits the fixed fallback from [the existing private publisher](../../../collect-the-fallen-stars/work/publish.py#L13-L24). The child resolves `RobloxPersonalPublishing/full-access.dpapi` under the installed user's local application data, rejects links and foreign ownership, and decrypts in memory with UI disabled. The path is part of the installation fingerprint. The sibling file, worker settings and request parameters have no role in selection.

The [Open Cloud adapter](../release/cloud.py) sends the key in the JSON body of [POST /api-keys/v1/introspect](https://create.roblox.com/docs/cloud/auth/api-keys#introspect-api-keys). The preflight environment proof contains a projection under `access`. [Commissioning](../commission.py) copies it to `publisher` before enforcing the private gate. Neither the key label nor target IDs are retained. `restrictedScopes` lists grants limited to specific experiences with no matching wildcard. `newUniverses` requires the existing creator gate and both catalog reads. Individual `operations` results describe [scope coverage](https://create.roblox.com/docs/cloud/reference/scopes) for each [policy action](../policy/grants.json). Catalog and sale rows list supported item kinds. Hub actions remain unknown to the key check. The policy, approval, ownership, moderation, read-back and eligibility gates still apply.

[Offline release tests](../tests/test_release.py) use a temporary profile, fake vault, fake DPAPI and intercepted HTTP transport. They exercise the child protocol, failed probes and the commission report without reading a live credential or calling Roblox.

### Remaining constraints

- Live capabilities are unproved until the orchestrator runs the ordered checks. A pass of the offline CLI proves nothing about account access. Extra checks in [the Studio playtest guide](../../playtest.md) remain relevant, including loopback isolation, clock alignment, native touch, switch-loss simulation, diagnostic parity and actual script cost. Studio cannot prove a physical phone, human demand or payment completion.
- The starter interaction probe is tied to Pulse, Lights and Rules.step. A game with another interaction interface, special save fixture, rejoin, equipment or soak requirement needs its own reviewed probe. A route or save label cannot prove execution. The bounded visual selection cannot establish every-frame coverage of a disputed interval. The operation stops if evidence, media capacity or a mandatory assertion is missing.
- A limited presentation language and clean environment constrain the recipe. They do not create an OS firewall or isolate a compromised native binary. The system trusts this host, its installed CLIs, the local per-user store and the pinned tools. An interrupted job may require diagnosis before a safe restart. The loop never broadens a role to survive a failed gate.
- No complete private owner inventory is inferred from a public list. Missing proof after an uncertain write requires reconciliation. A platform-permitted browser interposer with independent access and price readers remains necessary for real public release and sales. The standing owner grant does not establish those capabilities.

## Supplemental offline checks

- An isolated synthetic provider process emitted a fresh thread, session metadata, a turn context with xhigh, a terminal event and a structured reply. The runtime joined them to the job and removed the matching temporary rollout. No provider request was made.
- A local Lune fixture serialized a MeshPart with a mesh ID and texture ID. The pinned child inspector recovered both types. This tests the model data path without making any delivery request.
- In temporary homes the installed Codex and Claude help listed the configured switches. Codex feature discovery recognized the disabled feature names. These are installation checks only.
- [The offline matrix](../.runs/commission.json) contains only sanitized counts, step states, traces, hashes and failure locations. File and line numbers may appear under `locations` on failure. Use the named unittest directly to reproduce a failure without saving raw captured output.
