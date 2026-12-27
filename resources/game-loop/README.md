# Roblox game loop

Give the loop one pitch. It creates a new game folder. Opus 5.6 plans the game, sets acceptance criteria and builds in segments. Astra 6.3 researches, makes the art and sound, plays the finished game and reviews the evidence, including all native video and audio. With only one of them signed in, that one does both parts. The supervisor runs checks and controls release. The process stays in the foreground. One live run can own this PC at a time.

**No real pitch has run yet.** A first pitch needs one live commissioning run for its Studio control. After that the live check is a diagnostic. It never holds or stops a build. Pitch and resume normally finish at **AWAITING_APPROVAL** with a verified private release candidate and a complete owner draft. This installation lacks the qualified live Codex Hub interposer. Only simulated public release and sales have been exercised.

## Run on this PC

Run [Setup.ps1](../../Setup.ps1) from the workspace once. Then use PowerShell in this folder and the installed Python 3.13 environment. What differs from one PC to the next, such as program hashes, the owner and which client to use, is in [host.py](host.py) and `%LOCALAPPDATA%\RobloxGameLoop\host.json`.

```powershell
$py = "$env:LOCALAPPDATA\RobloxGameLoop\venv\Scripts\python.exe"
& $py -B loop.py commission
```

This runs the full offline suite. It uses real Blender, Rojo, Luau and Lune. Models, Studio, catalog downloads and cloud services are simulated. Read [the offline capability matrix](.runs/commission.json). The two pitch traces use temporary roots. Both stop for review. The second receives a simulated owner approval, answers and submits a simulated questionnaire, switches audience and enables a pass. CLI tests also exercise stale approvals and a playtest revision. Their IDs and version numbers are fictional.

Run live commissioning separately on the prepared host. It uses real model calls, sound previews, Studio and read-only publisher probes. It needs an unlocked session and desktop permission. It never changes the switch, opens Player, creates a universe, publishes or enables sales.

```powershell
& $py -B loop.py commission --live
Get-Content "$env:LOCALAPPDATA\RobloxGameLoop\commission-live.json"
```

Check `live` and the individual steps. Both model rows must pass. With one client, both rows prove that one. Commissioning cannot grant Hub permission. Before per-game approval, the Hub row reports unknown and no signed-in tab is touched. A missing private capability blocks a pitch. Recommission after an installation change.

A full live pass first copies the installed Claude and Codex clients to `%LOCALAPPDATA%\RobloxGameLoop\cli`. Builds use those copies, so an automatic client update cannot stop a run. The next full pass picks up newer clients.

If steps failed and no file or installed tool has changed since, rerun only those steps and the ones that use their evidence:

```powershell
& $py -B loop.py commission --live --resume
```

A full live pass also reuses its own earlier work. The offline tests are skipped if no loop file changed since they passed. A live step is skipped if it passed within 24 hours and neither the files it uses nor the installed programs it drives have changed. An interrupted pass continues the same way. The installation, publisher and eligibility steps always run. `_UNUSED` in [commission.py](commission.py) lists what each group ignores. Any file it does not name counts for every step.

Earlier results stay in the matrix under `earlier`. A changed file gives `commission_drift` and needs a full pass. A step that has failed three times gives `resume_limit`: find the cause first.

### Publisher access

Live step 7 uses the isolated [publisher](release/broker.py). It checks Password Thing for the exact owner record first. Only a successful lookup with no match, or a PC with no vault at all, selects the installed `%LOCALAPPDATA%\RobloxPersonalPublishing\full-access.dpapi` file. An ambiguous record, vault error or invalid key blocks access. Workers cannot select a file or supply a key.

Check `steps.publisher` and the top-level `publisher` report in the live matrix, including after a failed scope check. The [read-only key check](https://create.roblox.com/docs/cloud/auth/api-keys#introspect-api-keys) reports the authorized user, expiry, granted scopes, experience restrictions and coverage for new universes.

- `publisher.missingRequired` lists missing or inapplicable grants for the private workflow.
- `publisher.operations` lists scope coverage for all eleven actions. A scope pass alone cannot authorize a write. Declaration and audience require separate Hub checks.
- `publisher.operations.create.fix` and `publisher.operations.publish.fix` identify any required [Creator Hub scope](https://create.roblox.com/docs/cloud/reference/scopes) changes. Creation requires `universe:write` and publication requires `universe-places:write`, both for all experiences.

## Start or inspect a game

A real pitch can create resources and publish under the [owner grant](policy/grants.json). The first real private publish is the first write test.

```powershell
& $py -B loop.py pitch "Ferry lost constellations home by steering with the wind"
& $py -B loop.py status ferry-lost-constellations
& $py -B loop.py status ferry-lost-constellations --json
& $py -B loop.py resume ferry-lost-constellations
& $py -B loop.py review ferry-lost-constellations
& $py -B loop.py cancel ferry-lost-constellations
```

Write in the pitch who decided each thing: `OWNER` for what the owner said, `REFERENCE` for what was seen in another game, `GUESS` for the rest. The loop keeps only OWNER parts fixed. Detail without a mark counts as a guess, however firmly it is worded. Never write an own idea as if the owner had settled it.

If the game follows other games, watch their footage first and write down what was seen, one fact with its numbers for each line: main action, stations, prices and steps, rebirth, the run, shops, pets, screen, first ten minutes. The agents cannot do this themselves. Give the file with the pitch. It becomes `reference.md` in the game's folder and can be changed later.

```powershell
& $py -B loop.py pitch "OWNER ... REFERENCE ... GUESS ..." --reference C:\path\seen.md
```

Use the slug printed at startup. A collision can add a suffix. Repeating the same pitch returns its status. Use `resume` after an interruption, an error or a cancellation. It replays the journal, checks pending operations, then goes on from the step that failed. Finished work is kept, and time spent stopped does not count. Only the owner commands below reopen the review stop. Cancellation is a signal. Check status for the final outcome.

The exit code is 0 for a successful query, acknowledged signal, requested qualification or a verified private draft or public release. Read the actual outcome. Codes 2, 3, 4 and 5 mean blocked, budget exhausted, cancelled and invalid input or bootstrap failure.

## Review and release

At **AWAITING_APPROVAL** (exit 0), run the status command above or open `roblox\<slug>\loop\RELEASE_DRAFT.md`. The human status, STATUS.md and Pacific daily digest include the draft. The JSON view exposes the journal's draft, revision and approval references. The draft links to the verified private Roblox page, version, icon, thumbnails and evidence. Sign in as the owner, play the game and review the changes, listing, controls, free route, every off-sale price and benefit, proposed audience, maturity, questionnaire answers, test results, limitations and action list. The proposed maturity is provisional. See [Roblox content ratings](https://create.roblox.com/docs/production/promotion/content-ratings).

Only the owner runs one of these commands, using the actual slug. Choose revision for feedback. Review the resulting new private version before deciding on approval.

```powershell
& $py -B loop.py revise ferry-lost-constellations "Slow the first turn and make the dock visible on touch screens"
& $py -B loop.py approve ferry-lost-constellations
```

- `revise` reopens the last integrated segment. The owner notes outrank Director preferences. Design and the Director receive the feedback and previous dossier. The loop rebuilds, runs the panel and regression checks, publishes privately and prepares a new draft. Owner review time is excluded from the clock. Costs, repair limits and prior requirements remain cumulative.
- `approve` records authorization for this game, draft SHA-256, RC build SHA-256 and verified private version only. The draft hashes the UTF-8 body preceding its final digest footer. The command compares the entire file including that footer, linked listing images, archived build and source, private verification and working tree. On drift, re-review. Never copy an old draft onto a revised run.
- After approval the publisher must verify the remote private RC again. It checks eligibility, the exact questionnaire and the signed-in owner and target. The Director must approve the actual steps. The publisher checks each saved answer and skips a redundant switch if submission already released the game. After a five-minute public health check it enables the reviewed offers with separate Director authorization, checks prices and verifies the public deployment again. Only confirmed completion yields `RELEASED_PUBLIC`. Consult [Roblox publishing](https://create.roblox.com/docs/production/publishing/publish-games-and-places) and [developer products](https://create.roblox.com/docs/production/monetization/developer-products).
- Plain `resume` never approves a private draft. It can continue an interrupted, already authorized public stage. A lost acknowledgement or conflicting observation is an incident. Stop and reconcile before taking any other action. Do not assume the game stayed private or an item stayed off sale.

### Live Hub dependency

[The Hub client](release/hub.py) accepts only a fingerprinted, owner-controlled Codex computer-use interposer at `release/codex-hub.exe`. It is **not installed or qualified here**. The interactive ChatGPT plugin alone does not provide this process interface. The live command blocks with `hub_step_unmediated` when the interposer is absent. Installations must qualify the channel before admitting a real run that needs public release. The installed files are part of the immutable run fingerprint. [The integration record](design/V1_CHANGES.md) describes the interface and the untested boundary.

## How a game is designed

[genre/incremental.md](genre/incremental.md) holds the standards for games in which one number rises or falls by itself: eight design rules, how the reference games do each thing, words, look and the checks before a part counts as designed. Every role gets it except the blind testers. It outranks a pitch's guesses, the Plan and the Spec. The owner's rulings outrank it. A game of another kind needs its own file. Until it has one, the roles use only the rules that fit.

1. The first part is only the main loop, with finished menus and one finished small set of models. Unless the owner fixed the main loop, it has two or three versions that a tester plays one by one (a profile named `variants`, with `ReplicatedStorage.LoopVariant` as the number). The owner switches between them under CHEATS.
2. Each version goes to the private place as soon as it builds. After its checks, one tester plays it for about five minutes and the judge looks at the new models in the running game next to [the approved example](genre/examples/approved.png). They never hold anything. What they say is in STATUS.md.
3. Then comes a design turn. The designer reads what they said, the rulings and the standards, and returns the Plan again. It may take out or replace anything the owner did not decide, also when it is already built, pick the version of the main loop, and put up to three parts in front of or behind the planned ones. Finished parts stay in the Plan. A turn that fails is left out.

A game that the owner's sessions now work on by hand gets the tester and the judge, but no design turn.

### When the owner corrects something

Write the ruling in the game's `owner-notes.md`. Then ask why the owner said it. If the reason holds for the next game too, write that reason as a rule in `genre/incremental.md`, not only the single fix. Otherwise the next game repeats the mistake in another place.

For a version made by hand, put the owner's exact words in `owner-asks.md` in the game's folder before handing it over. Replace the old text. The judge compares each sentence with the running game once, right after the publish.

## Menus and icons

Every game's menus come from [the menu kit](../ui-kit/README.md). A new game starts with its two source files and its icon sheet, and the design, builder, art, copy and judge prompts refer to them. The artist draws new icons with `art.draw`, which uses the kit's recipe. To change how all games look, change the kit. A game gets the new kit files when they are copied into a version made by hand.

## A version made by hand

Write rulings the owner makes along the way in `owner-notes.md` in the game's folder. Every role except the blind players gets them, reviewers included, and they outrank the Plan and the Spec. A reviewer does not report a rule that a ruling removed.

The loop's researcher cannot browse the web. Prices seen in other games go in `market.json` in the game's folder, a Research record, with the pictures it cites as jpg files in `market`. The designer and the Director get it and cite it when they set prices.

Put a whole game folder at `loop\adopt` in the game's folder. Rename it into place, so the loop never sees half of it. Between jobs the loop makes it the source, builds it with the last finished part's Spec, publishes it privately, checks it in Studio and then returns to the part it was making. Finished art and sound for that part are kept. When the owner changes a number that a locked test holds, such as a price, put the changed copy of that test in the folder's `tests` under the same name. It then counts instead of the Spec's. Its units keep their names, and no builder can do this. The folder is taken at once, also during the checks after a publish and during the review of the whole game, which then start again on the new version. Only a write to Roblox or a new part's own work is finished first. A folder that does not load as a game stops the attempt with a reason, and the loop retries.

## Evidence

Open `roblox\<slug>\loop\STATUS.md`. The same directory contains `GDD.md`, daily notes under `digest` and the verified archives under `releases\<version>`. The source tree is `work\Game`. Look under `art` and `sound` there for masters, previews, original takes and credits.

`loop\events.jsonl` and `loop\objects\<prefix>\<sha256>` hold the authoritative history and evidence. Job packets, captures, measurements, decisions and receipts are linked by digest. Keep this material private. Every job and every Roblox call checks the whole history first. A long history that was already checked by the same rules is remembered in `%LOCALAPPDATA%\RobloxGameLoop\history`, so only new entries are checked again. Deleting that folder is safe: the next check is a full one. Live commissioning uses a separate `.runs\commission-<id>` directory. Never edit a journal, approval, matrix or grant to clear a gate.

## Roles

Opus 5.6 and Astra 6.3 are peers at `xhigh`. `Setup.ps1 -Effort high` is the lowest allowed.

| Client | Roles when both are signed in |
| - | - |
| `claude -p --model claude-opus-5-6` | Director, designer, builder, mechanical |
| `codex exec -m gpt-6.3-astra` | Researcher, artist, sound designer, playtesters, copy reviewer, QA, listener, judge, probe |

With both, native video, audio and live play are always on Astra, and QA is on Astra so a different model checks the plan and the code. With one, it takes every role. Each job is a fresh session with only its own packet, so a reviewer never sees the author's session. [roles.py](roles.py) holds the assignment. The choice is made when the loop starts.

**Claude has no native audio.** When Claude does an Astra role, [sight.py](sight.py) turns each clip into measurements: when each sound starts and ends, its level, pitch and side. The reports then say measured, not heard. Listen to the game yourself before release.

The Director owns priorities and the Definition of Done. Research records sources, access gaps, offers and permitted Studio play. Design proposes the plan and tests. Builder, artist and sound designer work in separate trees. Sound uses the [local library](../sound-library-mcp/README.md). Newcomer, grinder and mobile testers play independently. Copy, QA, listener and judge review the current build. Probe checks that media arrives.

The scheduler gives mechanical tasks to the builder. Only the publisher process can access Roblox authorization.

## Retries

A tool call with bad arguments goes back to the agent with the reason. That includes play inputs Studio would ignore, such as touch without a touch screen or look with a free pointer. A finished answer that breaks a rule also goes back to the same agent with that rule, up to twice, before anything is recorded. Playtesters are not shown the thresholds. The refused answers stay in the job's attestation. A failed tool call tells the agent why, and the job goes on. The refusal stands. Files are checked while their author can still correct them. The builder can read the source, the Spec's tests and what art and sound made. One job may take 4 hours and 500 tool calls. Frame times are measured in three runs of 100 s on the profile that asks for them. The release candidate adds one 15-minute soak. A criterion nobody could measure is listed for the owner and is no reason for a repair. Unchanged art and sound are kept through a repair. Uploads of one kind are approved in one Decision that lists each one. New files go to Roblox in rounds of up to 12 at once, and each file keeps its own saved intent and its own answer. A merge or build that fails twice goes to the Director. A leak still ends the job. Agents see how many calls they have left, and are told to return their result when none remain. A failed step is tried again after 0 s, 5 s, 15 s and 1 min. A failed provider gets six tries, after 5 s, 15 s, 30 s and then every minute. After that the build reopens and tries again, so it also outlasts a usage limit. Building and merging get two. Each new job counts toward the run's totals. If the desktop switch is off or the screen is locked, the run waits and leaves the desktop alone.

A build ends only at your review, at the approved release or when you cancel it. Any other stop reopens by itself after 0 s, 5 s, 15 s and then every minute. That covers changed loop files, a crash, a refused write and a withdrawn grant, which waits until the grant returns. Runs have no cap on time, jobs, repairs or replans. Under 5 GB of free disk the build waits.

A write to Roblox is never repeated. It is reconciled. If Roblox refuses one, the Director plans a repair. An answer that tries to release or sell early is refused and asked again. A leaked secret is never stored, and a new job starts.

A Studio trial that failed before it produced evidence runs again, and the failed recording stays under `loop\quarantine`. One that produced evidence keeps it, and a new trial takes its place. A failed measurement still counts, and so does a tester who quit.

A Spec the Director returns goes back to its author with the Decision, the Review and the earlier tests. It is reviewed once and then frozen. Each segment is published privately as soon as it builds, so the owner can play it (owner's order, 25 December 2026). The build itself holds the static checks and the unit tests, which take seconds. The full checks run right after the publish: one play on a phone, one with two players if server code changed, one of the clean file, the review of the save and purchase code, and last the short play and the look described above. What the checks find is repaired and goes out as the next private version. The whole game is still checked before its release candidate is published. Frame times are measured on the release candidate only. They need Studio in front, so while someone uses the PC the review goes on without them and the release draft says so. AI testers and reviewers judge the whole game once, at the release candidate, and only when the owner asks for it with `loop.py review <slug>`. It is meant for a public release. Until then the loop waits for the next version made by hand, which also withdraws the request. That build can go back twice, and a release dossier twice. After that the work moves on. Open Spec issues go to the builder. Open issues about the code, build and dossier go under Known issues in the release draft. Failed tests, measurements and frame times always need a repair. 

## Common stops

- `commission_live_required` means Studio's control build was never made on this machine. Run `commission --live` once.
- `effective_model_unproven` means the CLI did not prove the requested model. `explicit_flag` means the model was proved and the client omitted effort metadata.
- `desktop_off`, missing input, pair, touch, recorder or audio evidence blocks that trial. Check the first failed live step. An image or text description cannot replace audio.
- `hub_ai_permission_unproven` is expected before approval. Only the matching owner record satisfies that gate as `owner_authorized`. It does not waive identity, eligibility, desktop permission, channel, moderation, no-spend or read-back checks.
- `draft_changed`, `owner_approval_scope` or a changed private head requires re-review. Check the journal and the latest verified target. Never edit the evidence to match.
- A pending or uncertain write requires reconciliation. Never repeat it manually. The loop itself sends a lost upload, setting or test again. It never does that for a publish, a sale or a public step. Read `state.json`, the latest receipt and the last verified version before recovery.

See [the integration record](design/V1_CHANGES.md) for exact bindings, remaining live checks and limitations. The [plan](design/V1_PLAN.md) and [wire schema](schemas/loop.schema.json) describe the protocols.
