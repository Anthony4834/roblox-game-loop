# One pitch to a verified Roblox build

**Design for the Windows supervisor · 2026-12-20 · contract v1**

From `C:\Users\antho\Documents\code\roblox\resources\game-loop` the intended interface is

```powershell
python loop.py pitch "Ferry lost constellations home by steering with the wind"
python loop.py status ferry-lost-constellations
python loop.py resume ferry-lost-constellations
python loop.py cancel ferry-lost-constellations
```

The first command owns the run through exit. The example assumes that slug was free. Print the actual slug and status path before launching a worker. No interactive prompts. A fresh machine needs the commissioning tests in J. This is a design specification. It makes no claim that the loop or its live transports have passed those tests.

**Reading map.** The Director uses [the ladder](#b-architecture-and-release-ladder), [segment cycle](#c-one-segment-observed-end-to-end) and [playtest rubric](#d-how-to-play-and-how-to-fail). Implementers can jump to [the wire contracts](#g-storage-and-complete-wire-contracts), [scheduler](#h-supervisor-capability-checks-and-recovery), [release protocol](#i-safety-private-deployment-and-launch-readiness) and [build order](#j-build-order-and-acceptance-tests-for-the-harness).

**Success under today's standing grant is a privately published, remotely verified release candidate (RC).** Public access is a separate, opt-in capability. Preserve the original pitch through every cut. The final product must have a coherent beginning, satisfying repeatable action or complete authored ending, recovery, and evidence of what actually shipped. An interesting demo, an accepted segment and a release have different receipts.

Local sources use `R = C:\Users\antho\Documents\code\roblox`, `L = R\resources\game-loop`, `S = R\collect-the-fallen-stars`. The controlling sources are the user's Task D, [R\AGENTS.md](../../../AGENTS.md), [R\README.md](../../../README.md), [Studio checklist](../../playtest.md), and [C:\Users\antho\.codex\skills\3d-modeling\SKILL.md](../../../../../../.codex/skills/3d-modeling/SKILL.md). The three investigation records are [agent guidance](../research/agent-loop-guidance.md), [project lessons](../research/roblox-lessons.md) and [play and publishing feasibility](../research/play-and-publish-feasibility.md). Numbers for budgets, thresholds and sample sizes below are proposed project defaults to validate in commissioning, distinct from platform limits.

## A. Decisions on the eight proposals

| # | Decision | Reason and consequence |
|---|---|---|
| 1 | **Accept with a launcher correction.** Use one deterministic Python writer, fresh processes and immutable evidence. | A custom TOML describes a subagent. Its presence does not select a top-level `exec` role. Compile the role into the launch instructions and flags, pin the allowed tools separately, and test the effective process. No conversational session is required to resume. [Codex exec](https://learn.chatgpt.com/docs/non-interactive-mode) · [custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents) |
| 2 | **Refine.** One accountable Astra Director, independent Astra judges, no standing Producer model. | Python accounts for time, dependencies and risk exposure. Director owns tradeoffs and scope. At slice and beta, commission a fresh Astra production critique if the forecast misses reserve. A separate judge can falsify a claim without becoming a second manager. [Generator and evaluator experiments](https://www.anthropic.com/research/harness-design-long-running-apps) |
| 3 | **Reject one reconstruction per reference.** Prefer actual permitted play of creator-supplied Studio projects. Use cleared footage, documented observations and selective original experiments where play is unavailable. | A replica tests the team's interpretation, wastes production time and risks copying expression. An original experiment can isolate one uncertain design variable. Record exactly which game was played. No automated Player use, even for our own private game. See E and I. |
| 4 | **Accept two Studio paths conditionally.** Reproducible drivers for coverage and independently chosen inputs for discovery. | Qualify both against the installed build. An Astra-controlled, restricted Studio test input bridge can substitute for MCP controls if it really closes the observe–act loop. No scripted walkthrough can satisfy exploratory play. Lease one desktop, check the switch continuously, separate timing runs from recordings. |
| 5 | **Accept and harden the existing server.** | [L\mcp\media_review.py](../mcp/media_review.py) already defines `listen`. Its path boundary, summary and resampling need review. MCP serialization alone proves nothing about listening. Blind challenge the exact receiving process class and fail closed. |
| 6 | **Accept private provisioning, reject automatic public by default.** | A private version can be published. The workspace grants that scope only. Two eligibility endpoints require legacy cookies, and the audience questionnaire may itself release the game. Neither an idea nor a Director verdict is authority to attest, pay, change audience or activate sales. Use independent capabilities, a truthful dossier and the conditional path in I. |
| 7 | **Refine.** Keep the four outcomes, add `CANCELLED` and an independent remote disposition. | A timeout after a write cannot safely be summarized as “still private.” Preserve the last verified version and identify any newer unknown head. Budget is cumulative across restarts. |
| 8 | **Accept with local delivery.** | Rebuild status and a daily Markdown digest from events. Keep private media local unless authorized for sharing. Use only cloudfs for handoff files. No chat, email or external notification loop by default. |

## B. Architecture and release ladder

```text
pitch / resume / cancel          protected policy + trusted binaries
          |                                     |
          v                                     v
   loop.py -- exclusive Windows run lock -- deterministic reducer
      |        |             |                      |
      |        |             +--> events + hashed objects --> STATUS, digest
      |        +--> job broker <---- receipts, fences, limits, evidence checks
      |                |                         |
      |                | fresh, scoped CLI jobs  +--> isolated build + test runner
      |                +--> Astra Director                | clean RBXL
      |                +--> Astra specialists             +--> diagnostic copy
      |                +--> Opus patch worker             |      |
      |                +--> fresh Astra testers/judges <--+-- Studio broker
      |                      ^                                   |
      |                      +-- frame/audio reader <--- PID-scoped capture
      |
      +--> intent + immutable digest + authority + Director decision
               |
               v
      separate trusted publisher --> permitted Roblox Open Cloud operation
               |                         |
               +<-- read-back, task paths, assertions, audience, version
      separate cloudfs exporter <-- sanitized, authorized handoff only
```

The supervisor determines **which transitions are legal**. Astra determines **which legal product move to take**. A request can be refused by an invariant. Python never invents a substitute mechanic, lowers a threshold or infers approval from prose. The Claude orchestrator may start the supervisor and relay its status verbatim. It receives no judging task. This follows the separation of [workflow and judgment](https://www.anthropic.com/research/building-effective-agents), [observable environments](https://openai.com/index/harness-engineering/) and [claims, retries and reconciliation](https://raw.githubusercontent.com/openai/symphony/main/SPEC.md).

### Role and capability matrix

`A/X` means only `codex exec -m gpt-6.3-astra` with explicit `xhigh`. `A/H` pins the same model at `high`. `O/X` means only `claude -p --model claude-opus-5-5 --effort xhigh`. R is a read-only scoped packet, W adds one disposable write tree, P is a brokered Studio Play session, T is a trusted process without a model. Model runners never inherit publisher capabilities. Every arrow names a contract in G.

| Role ID | Model | Sandbox and tools | Inputs → outputs | May do / forbidden |
|---|---|---|---|---|
| director | A/X | R, evidence reader, production forecast | pitch, current plan, failures, gate bundle → Decision | Own vision, plan, DoD revisions, next work, cut optional scope, accept, approve release. Cannot waive gates, issue credentials or operate publisher. |
| research | A/X | R, permitted browser sources, media reader, P for cleared projects | pitch, rights ledger → Research | Observe, play and propose experiments. No Player automation, purchases, scraping or importing reference assets. |
| design | A/X | W design only, approved simulation runner | pitch, Research, telemetry → Plan, Spec, Catalog or Dossier | Draft GDD, balance, acceptance cases, listing and task proposals. Cannot sign own criteria. |
| builder | A/X | W, scoped graph, Luau/Lune/Rojo broker | approved Spec, base, failures → Patch | Decide technical details within contract. No altering protected tests, gates or policy. |
| mechanical | O/X | W text-only or tool-free patch output, no MCP, no shell | exact typed edit prescription, allowlisted text → Patch | Implement literal edits, report ambiguity. No interpretation, review, media, raw traces, tool selection or decisions. |
| art | A/X | W art, restricted Blender MCP, headless Blender, image reader | GDD, dimensions, skill → Art | Plan, model, rig and inspect exports. No approval of own family or direct uploads. |
| sound | A/X | W sound, `sound_library`, render broker, `media_review` | cue brief, event stream → Sound | Compose, design, audition, mix and revise. Cannot sign listening gate. |
| copy | A/X | R, native-size frames, input trace and listing | trigger ledger and candidate → Review | Audit rendered UI, accessibility and store promise. No direct edits or grading unseen states. |
| play | A/X | P, viewport, normal input, measured timeline, inline audio | uncoached goal or repeat brief → Play | Choose actions, stop, report experience. No walkthrough, data model access, cheats or author claims. Three independent launches. |
| qa | A/X | R, isolated suite and diagnostic broker, scoped graph, profiler | Spec, build, fixture matrix → Review | Challenge testability, reproduce, assess parity and performance. Cannot change expectations to pass. |
| listen | A/X | R, blind inline mix, ordered frames, timings | encoded and Studio A/B evidence → Review | Independently judge music, SFX and live mix. No author rationale or new composition. |
| judge | A/X | R, blinded raw evidence and rubric | criteria, source evidence → Review | Grade per criterion, including art or production risk as assigned. Cannot accept own work, edit or decide release. |
| probe | A/H or A/X matching tested profile | R, only challenge transport | opaque challenge → Probe | Report what is seen or heard. No answer key, filesystem, shell, unrelated tools or fallback. |
| supervisor, runner | T | separate writer, unprivileged job objects, capability proxies | approved jobs → Event, Build, Check, Capture | Enforce and measure. No product judgment, account mutations or worker-supplied commands. |
| publisher, exporter | T | separate principals, exact endpoint and object allowlists | authorized Intent → Receipt, Verification | Reconcile and execute only the named operation. No game code in privileged process. |

A creative director requires a recognizable player fantasy, two or three observable pillars, visual and sonic identity, and a list of things the game refuses to do. A producer requires dependencies, risk owners, a costed critical path and an achievable cut line. A QA lead requires reproducible failures, tested recovery, representative devices and a release matrix with explicit unknowns. An audio director requires a cue hierarchy, rights, headroom and fatigue checks on the shipped mix. Assign these responsibilities respectively to director, director with supervisor, qa, and sound with listen. The judge can perform a fresh schedule challenge without a permanent Producer call.

### State machine

Persist a macro `phase`, `milestone` and `segment` separately. `SEGMENT` expands into the exact C steps. A gate is a frozen set of required criterion IDs plus role, trial and evidence obligations. Initialize obligations unknown. Every listed transition requires a valid event, matching run, plan revision, input identities and current fence. All unlisted transitions are illegal.

| From → to | Required event and evidence |
|---|---|
| empty → PREFLIGHT | `Admitted` with exact pitch, slug, policy digest, cap allocation, owner intent and fresh game path. Existing receipt or directory requires explicit resume. |
| PREFLIGHT → RESEARCH | `Probed` and `Moved`. Verify supervisor isolation, Astra decision route, rules and storage. Record each missing downstream capability with earliest blocked gate. Continue safe independent work. |
| RESEARCH → CONCEPT | `Reported` Research with source/rights/method per claim, direct play where feasible, documented gaps and original falsifier. One bounded retry for weak sources. With no usable reference, record failed search and require Director rationale for an original test from the pitch. |
| CONCEPT → SELECT | Director `adopt` on Plan, minimum complete free loop, risks, milestone map, listing promise, success and kill criteria, initialized backlog. Freeze scope baseline. |
| SELECT → SEGMENT | Director `select` names one unblocked segment and goal, any prerequisites and budget fit. Prioritize release incident, required regression, highest-risk unknown, then required value. No elective polish once release obligations pass. |
| SELECT → MILESTONE | Current milestone's required segments have current accepted coverage, private receipts and no open required issue. Assemble integrated evidence below. Empty milestone still requires its tests. |
| SEGMENT → SELECT | `Verified` and `Closed` after C. Update last good, GDD facts, open work and forecast. Reassess affected earlier gates. |
| MILESTONE → SELECT | Director `advance` after independent pass on prototype, slice, alpha or beta. Advance exactly one rung. |
| MILESTONE → RC | Beta passed, planned RC work closed. Freeze final manifest and clean bytes. |
| RC → PRIVATE_CHECK | Final QA, full game trials and independent release review passed. Director `approve_private` binds exact bundle, target and audience. If verified private head already matches, verify it again without a new version. Otherwise enter the same intent protocol as C. |
| PRIVATE_CHECK → PUBLIC_CHECK | Verified final RC plus Director `consider_public` and pre-existing public grant. Recheck policy, prerequisites, target, devices, declaration and exposure scope. |
| PRIVATE_CHECK → VERIFIED_PRIVATE | Verified final RC with no eligible public path, or Director chooses private within authority. State missing capability or decision. An earlier segment receipt alone is insufficient. |
| PUBLIC_CHECK → PUBLIC_WRITE | Independent public checklist passed, explicit scoped grant and Director `approve_public` on current RC, dossier, listing, audience, risk controls and rollback. Commit intent **before** the first action capable of exposure. |
| PUBLIC_CHECK → VERIFIED_PRIVATE | A public-only gate fails and current head and privacy are positively reconfirmed. |
| PUBLIC_WRITE → RELEASED_PUBLIC | Verified public read-back, correct audience and version, listing and post-release checks passed. Record separate commerce disposition. No default sale activation. |
| PUBLIC_WRITE → VERIFIED_PRIVATE | Only on confirmed no effect or expressly authorized containment followed by complete current private verification. |
| Any review/check → SEGMENT or SELECT | Failed claim → Director `repair` for the same segment. Changed dependencies or approach → `replan` and reselect earliest affected milestone. Revalidate all affected passes. A failed private deployment goes through reconciliation first. Public incidents follow I, never ordinary private retry. |
| Any nonterminal → WAIT → saved phase/step | A known retry time, moderation operation, transient outage or occupied lease with budget remaining. Record exact continuation, deadline and attempt. Recheck claims on wake. No indefinite human wait. |
| Any nonterminal → RECONCILE → saved phase/step | Restart, expired lease or uncertain effect. Inspect committed facts and remote receipts. Known success skips mutation. Proven absence permits a fresh authorized intent. Unresolved effect → BLOCKED with incident. |
| Any nonterminal → BLOCKED / BUDGET_EXHAUSTED / CANCELLED | No legal work remains, Director stops a disproved required concept, safety incident or required uncertainty / exhausted admission budget / explicit cancellation. Revoke jobs, preserve evidence, reconcile pending writes within safety reserve, record actual remote disposition. Never relabel a public incident as private. |

`Moved` records each normal edge. A decision or receipt alone does not move the cursor. Inside SEGMENT, a Moved edge advances to the next C row, with unchanged milestone and segment ID. A playtest claim remains open until every independent result arrives. `Stopped` records terminal entry and the prior continuation. On simultaneous stops prioritize unresolved unsafe effects as BLOCKED, then cancellation, then exhausted capacity. Preserve all causes. Read-only status works after exit. H defines permitted reopenings.

### What the Director must see

Use [Fullerton's playcentric design](https://www.routledge.com/Game-Design-Workshop-A-Playcentric-Approach-to-Creating-Innovative-Games-Fifth-Edition/Fullerton/p/book/9781032607009) to frame a player experience goal, try the cheapest playable expression, observe without coaching, change one variable, then try to disprove the improvement. Following [Ismail on prototypes and the vertical slice](https://ltpf.ramiismail.com/prototypes-and-vertical-slice/) and [production milestones](https://ltpf.ramiismail.com/milestones/), separate design viability from repeatable production. These gate definitions are this project's choices.

| Milestone | Show the Director | Exit decision |
|---|---|---|
| Concept | Verbatim pitch, intended audience and device, core verb, tension, distinct promise, references with caveats, safety exclusions, two possible designs, smallest disproof and cost of failure. | Pick one, specify what would kill it and what survives a pivot. |
| Prototype | A playable greybox path from spawn to input, feedback, consequence, failure/retry, choice to continue. Show raw uncoached actions, two contrasting trials, worst stall, minimum audible feedback and why another turn differs. | Continue only when D passes. One bounded pivot preserving pitch if the verb fails. Discarded experiments stay local. A kept segment follows C including private verification. |
| Vertical slice | One ship-quality beginning through payoff and new choice. Show final-scale art in camera, hosted sound, touch and keyboard, free progression, save adapter, idle/burst costs and observers. Produce a second small content unit from the same pipeline and measure marginal cost. | Approve visual and audio examples, freeze interfaces and recompute remaining production cost including reruns. Cut optional breadth if the forecast fails. |
| Alpha | Feature complete critical path through end or repeat and return. All required systems integrated including interruption, failure, accessibility, server validation, migration, shared play where relevant and analytics events. Show placeholder inventory, balance tails and recovery. | Freeze mechanics. Block unresolved corruption, bypasses, soft locks or missing required systems. Assign remaining content and polish by risk. |
| Beta | Content complete. Zero placeholders or unreviewed triggers, final localized layout stress, difficulty and economy distributions, full route and multiplayer regression, leak soak, moderated asset inventory, rights, listing, policy matrix, rehearsal of containment. | Freeze content, permit scoped fixes only. All supported input routes pass. Mark physical-device and real-service gaps separately. No critical or major defects. |
| RC | Clean reproducible archive, immutable manifest, exact integrated candidate, fresh full newcomer/grinder/mobile play, all protected suites, independent release and listening reviews, privacy and save compatibility audit, recovery package, exact private verification after approval. | Separate release decision for each audience. No blocker or unknown in the requested lane. Record minor defects, unsupported devices, limits of synthetic evidence and real-world risks. End feature selection. |

Each review includes counterevidence and a reason to stop. Reuse same-build, same-scope trials only when registered in advance for both gates. RC requires fresh trials. A designer's explanation cannot repair a missed action.

## C. One segment, observed end to end

A segment delivers one player outcome across code, art, sound, interface and recovery. A collection of scripts is an implementation task. The Director may bundle several tasks into the one segment but cannot skip its playtest.

### Living GDD

`Plan` is the structured, versioned design. Render `GDD.md` from it plus accepted specifications, decisions, receipt links and unresolved risks. Each chapter distinguishes hypothesis, measured fact and decision. Preserve rejected alternatives and why they failed. On each closure the designer reconciles changes, and the Director adopts any changed plan before selection. A purely factual projection needs no second opinion. Never allow a Markdown edit to alter gates.

* **Promise and feel.** Write “I want the player to feel ___ when they ___ because ___.” Define verb, tense decision, sensory language, camera distance, silhouette, visual hierarchy, sound motif, pacing envelope and non-goals. Storyboard anticipation, input acknowledgment, committed action, impact, recovery and cancel. Chart acceleration, deceleration, turning radius, aim tolerance, animation lock, input buffer and camera motion in units and milliseconds. Instrument local acknowledgment separately from server confirmation. Acknowledge immediately, avoid promising an unconfirmed reward. Match sound to the perceived contact. Check muted, reduced motion, delayed response and repeated use.
* **Core and meta.** Diagram the second-to-second skill, minute-scale choice and session-to-session change. Name the cost, failure, free recovery and new option in each. Distinguish more power from a different choice. Give a natural stopping point and an understandable next-session goal without streak loss. A short authored game can offer an optional mastery route. [Roblox core loops](https://create.roblox.com/docs/production/game-design/core-loops)
* **First-time user experience (FTUE).** Draw the first five minutes as spawned → controllable → notices affordance → first action → first consequence → first meaningful reward → next choice → safe exit/return. Teach one verb in the world, reveal help after observed difficulty, permit skip and replay, avoid opening a shop at spawn. Check first frames before warming assets. Register time limits and event semantics before testing. [Onboarding](https://create.roblox.com/docs/production/game-design/onboarding) · [funnel events](https://create.roblox.com/docs/production/analytics/funnel-events)
* **Economy.** For each currency and progression state, record stable ID, starting amount, integer unit or rounding, every server source/sink, unlock price, cap, overflow rule, expected actions and minutes to each choice. Compute `end = start + grants + earnings - spends - explicit losses` from receipts. Simulate at least 300 fixed seeds per policy for novice, imperfect, optimized and interruption-heavy unpaid play. Include travel, failed aim, menus, full inventory, late join and rejoin. Show reach rate by horizon, p10/50/90/99 time, worst unpaid drought, wallet inflation, dominated choices and retained worst seeds. Count unreached goals as failures, alongside conditional timings. Require exact ledger conservation, no orphan state, no forced payment, no duplicate award and concrete tier-specific pacing bands. Test the same action before and after one upgrade. Review balance with actual play. [Economy events](https://create.roblox.com/docs/production/analytics/economy-events) · [Evolve’s tests](../../../../evolve-your-beast/ITERATIONS.md)
* **Delivery.** Maintain controls and accessibility matrix, world map and collision rules, online/offline state, save invariants, asset and cue ledgers, supported devices, content inventory, threat and child-safety review, copy and listing, analytics definitions, production dependencies, exclusions, incident playbook and release target. Trace pitch → pillar → segment → criterion → trial → receipt.

### Step graph inside SEGMENT

Proceed left to right by row. Each step commits its output before advancing. Mark genuinely inapplicable work with a reason approved in the frozen spec. The universal D play and F listening obligations remain. A silent moment still needs an observed silence and a functioning mix. Failures use the table below.

| Step | Required action and exit evidence |
|---|---|
| SPEC | Designer writes Spec from current Plan and base. Director chooses outcome, exclusions, non-negotiable invariants, dependency impact, tasks, profile matrix and numeric thresholds. Every criterion gets an ID, setup, action, expected result, falsifier, evidence type, repetitions and owner. Preserve the previous build as control. |
| CHALLENGE | Independent QA or judge tries to pass a known-bad case through the proposed rubric. Expose blind spots and measuring limits. Director `freeze` binds the exact Spec, protected suite hashes and plan revision. Changes force a new revision with reason, counterfactual impact and rerun list. |
| BASE | Rehydrate last verified snapshot into an isolated copy, assert scoped graph root and run baseline smoke. For a new project initialize a minimal boot, clean shutdown and test fixture. A broken verifier goes to a control fixture. A broken base is a priority regression. |
| MAKE | Issue one Job per approved task. Astra implements logic and resolves judgment calls. Opus receives exact paths, replacements or fully specified transformations and expected diff constraints only. Parallelize disjoint asset masters and pure logic. Integrate in dependency order under one writer, reject stale bases, extra paths and cross-task drift. |
| ART | Approve the measured plan, one family exemplar, matched views and export proofs below before scaling up. Use a disposable scene, preserve editable sources. |
| SOUND | Dedicated Astra produces cue sheet, masters, source receipts, mix and stress renders from F. Lock the event-to-cue interface and budget. |
| STAGE | When hosted IDs are needed, provision the one private target if absent, stage approved zero-cost assets through I, wait for moderation and verify actual mappings. Bind IDs, provenance and any permitted use grants. No staging on the reference project. |
| BUILD | Run clean checks, integrate assets, freeze binary, inspect serialized place and derive diagnostic copies. Execute scripted solo and relevant pair matrix with valid outputs. Archive all deltas. |
| COPY | Capture each changed and overlapping UI trigger in the built sequence. Fresh Astra copy reviewer examines native-size frames and listing, files individual findings, then checks the whole sequence. Repair and rebuild before play if a blocker is known. |
| PLAY | Collect the independent D sessions and unrecorded performance runs on this candidate. Preserve failures, operator delays and unknowns. |
| JUDGE | Independent listener hears the actual mix. QA and fresh judge grade the frozen criteria using raw evidence before viewing author claims or tester conclusions. Reconcile all three testers, findings and counterexamples. |
| DECIDE | Director `accept` identifies candidate, Spec and evidence set when every segment-local gate passes. This is provisional pending integrated regression and deployment. Otherwise choose repair, retest, bounded replan or stop. |
| REGRESS | Run the protected integrated suite and all impacted earlier routes and reviews on the frozen candidate. Always rerun boot, complete free loop, saved-state fixture, death/rejoin, core controls, cleanup, asset loads, performance and relevant two-client checks. A regression voids provisional acceptance. |
| PRIVATE | Director `approve_private` binds clean bytes, regression results, expected target and prior head. Execute I once, reverify matching head on retry. Record exact-version tests and visibility. |
| CLOSE | Commit `Closed` with the accepted Decision, verification and new snapshot. Mark only proven coverage current, open dated follow-ups, update GDD and return to SELECT. Unfinished scratch experiments never replace last good. |

**Example falsifier.** A ferry must visibly catch a crosswind. At a fixed wind and heading a new player must change the sail angle without help, see the sail respond within 100 ms of engine input and observe a changed wake and heading before the first buoy. Release over an open map must end steering. Miss the buoy, recover, bank once and decide between the fast exposed channel and the safe lee. Log sail angle, movement, camera, audio onset and server credit. If a tester can hold straight through both channels for the same outcome, the promised choice fails even if all payouts pass.

### Art, text and build standards

1. **Art.** Load the full installed skill each art job. Inspect read-only, checkpoint, calibrate units including stud conversion, axes, known size, viewing distance, copies, texture memory and triangle bounds. Record `parts.json` before assembly and `joints.json` for rigs. Director reviews layout and a matched still under delegated art approval. Save rerunnable Blender stages. Separate moving pieces, use connected surfaces, support flow and retain editable subdivision where appropriate. The Stars all-quad, no-bevel convention applies when adopted by this game's art direction. Avoid imposing it on every style.
2. **Reflection check.** Before edits and after each shape change use fixed orthographic pose and scale, Blender Workbench `SINGLE` white, `MATCAP`, `metal_carpaint.exr`, specular on, shadows/cavity off, Standard transform. Sweep grazing highlights both ways. Save matched pairs on shoulders, hinges and rims. Fix pinches in the cage. Compare front, side, top on white, ¾, rear, game distance and 64 px silhouettes. Record up to five measured discrepancies blind before rationale and at most three correction rounds. Check topology, contacts in mm, clearance, seated grips, bone and foot drift throughout motion. Reimport export copy, check hosted IDs, normals, UVs, materials and channels, streaming and level-of-detail transitions, real camera with and without bloom, player and observer. [Stars art notes](../../../collect-the-fallen-stars/work/StarfallBay/art/Modeling-notes.md) · [model audit](../../../collect-the-fallen-stars/outputs/Model-audit.md)
3. **UI and copy.** Assign stable trigger IDs. Record source/template, example, cause, nearby cues, expiry, action, layout, before/after evidence and keep/cut/revise/move decision. Try silence. Remove forced friction before explaining it. Distinguish eligibility, purchase, equip and receipt. Reject meaningless celebration, duplicate instructions, misleading action labels and generic filler. Show counts with units, avoid bullet/dot HUD separators. Test long localized strings and prices, clipped safe areas, touch reach, focus outline and back stack, first frame, dismissal and real duration. Review overlapping states and changed callers, including mistakes and empty states. Inspect 1096×680, 844×390 and 568×320 at 1:1 plus actual supported layouts. [Copy review](../../../collect-the-fallen-stars/outputs/Copy-review.md) · [checklist](../../../collect-the-fallen-stars/outputs/Copy-checklist.md)
4. **Accessibility.** Support text size and transparency preferences, reduced motion and camera shake off. Provide redundant shape/text/visual cues, captions for meaningful audio, independent music and effects, stable focus, remappable or alternative holds where appropriate and legible contrast on bright and dark scenes. Test muted, motion reduced, color cues removed, large text, thumb reach and controller-only navigation. Project targets are 4.5:1 body text contrast and approximately 48×48 logical pixels per frequent touch target with separation, measured after scaling. No essential flashing. [Roblox accessibility](https://create.roblox.com/docs/production/publishing/accessibility)
5. **Build.** Use pinned absolute `R\resources\tools` versions and game-relative paths. Compile `luau-compile --null src`, run configured analyzer with Roblox definitions, Luau unit tests, Lune integration and protected suites, `rojo build default.project.json -o <clean.rbxl>` and Lune serialized-place inspection. Fail on nonzero exit, missing named result, unexpected scripts, unapproved remotes/assets, embedded secrets, fixtures, test hooks or unexplained module drift. Check in-memory units, save migrations, world reachability, payout limits and stream/reset. Rebuild in isolation and compare byte identity or audited deterministic content projection for known serializer variance. Never swap the tested bytes. [Test-Game.ps1](../../../collect-the-fallen-stars/Test-Game.ps1) · [place checks](../../../collect-the-fallen-stars/work/StarfallBay/tests/place.luau)

### Failure and disagreement rules

| Signal | Transition |
|---|---|
| Tool timeout, absent frames, suspect audio, throttle or wrong fixture | Check a known control. Repeat only the invalid measurement with same inputs and a fresh lease. No valid gameplay failure may be discarded. Missing critical evidence remains unknown. |
| Reproducible defect, failed metric or tester rejects | Record Issue with severity, time, expected/actual and reproduction. Return to MAKE with the smallest causal fix, protected failing test and subsequent passing replay. Rebuild and rerun all affected steps. |
| Two interpretations of valid evidence | One fresh blind adjudicator seeks the opposing result on a controlled route or reversed A/B. Require a documented measurement error to invalidate a previous trial. Valid conflicting results indicate inconsistency. Repair or block. No majority veto of a counterexample. |
| Same failure twice with unchanged evidence | Fresh Astra diagnosis identifies a different hypothesis and discriminating experiment before any third repair. At cap, one replan with costs. Only optional, independently removable items may be cut. |
| Spec or dependency changes | Obsolete affected approvals immediately. Trace reverse dependencies including shared state, art, sound and economy. Unknown impact means rerun all. Prior raw evidence remains historical. Carry forward unchanged isolated checks only with identical input closure, environment, suite and revision. New candidate requires fresh segment trials. |
| Critical, major or minor | Critical includes safety, unauthorized exposure, corrupted saves or grants. Major includes blocked loop, persistent severe stalls, inaccessible required action or missing sensory proof. Both block. Minor means cosmetic with no violated criterion, recorded owner and disposition. Any unmet required condition blocks regardless of label. |

## D. How to play and how to fail

**Require three of three fresh Astra testers for every accepted segment.** The minimum panel is newcomer, grinder and mobile. Each must independently pass both dimensions on the same frozen build. A fresh RC panel plays the combined game from entry through return. A multiplayer scene adds distinct clients and both perspectives. Synthetic play is a design check. Human enjoyment, day-one return, physical device performance and commercial demand remain separate evidence classes.

### Procedure

1. **Pre-register.** QA records game, clean digest, fixture/delta digest, seed, platform, graphics, focus, resolution, controller, network profile, Studio version, save state, route, client IDs local to trial, repetitions and thresholds. Test a neutral sandbox to calibrate input and capture. Keep an append-only trial census including boot failures and quits. No hints, solution scripts, source, previous reviews or desired answers in persona packets.
2. **Repeatable lane.** With the desktop guard in H, launch a verified local diagnostic copy via `RobloxStudioBeta.exe --task RunScript --localPlaceFile <copy> --runScriptFile <trusted-start> --outputFile <unique-log> --quitAfterExecution`. Use `StudioTestService:ExecutePlayModeAsync` or `ExecuteMultiplayerTestAsync(2,args)`. Server reads `GetTestArgs`, forwards per-client roles, awaits distinct ready/action/finish receipts and calls `EndTest` on success, error and timeout. Check run nonce, expected assertions and every client. Run mode alone has no avatar. Exercise supported `CreateVirtualInput` key, movement, mouse, look and touch events with release checks. Validate displacement, actual action and UI consequence. No CoreGui control. Direct camera, teleport, handler or mock grants are labeled scripted diagnostics. [Studio CLI](https://create.roblox.com/docs/studio/cli) · [StudioTestService](https://create.roblox.com/docs/reference/engine/classes/StudioTestService) · [VirtualInput](https://create.roblox.com/docs/reference/engine/classes/VirtualInput)
3. **Exploratory lane.** Enable built-in [Studio MCP](https://create.roblox.com/docs/studio/mcp) once if authorized, via the Studio setting and an isolated client config invoking the installed `%LOCALAPPDATA%\Roblox\mcp.bat`. Prefer per-run config over editing global settings. The broker checks unique disposable `studio_id`, place marker and Play state before any action. Expose only viewport, timing and bounded normal keyboard/mouse/touch actions. No `execute_luau`, object inspection, auto-navigation, Studio Assistant, subagent or Open Cloud to testers. A fallback bridge may send only real input events chosen by the tester after seeing the current image. Smoke the clean candidate without injected gameplay hooks. If instrumentation is essential, prove parity by clean boot/input and restrict the diff to reviewed telemetry. Missing exploratory control blocks approval.
4. **Observe.** Each tester sees a viewport and hears correctly timed evidence. They choose short inputs, observe outcomes, then act again. Preserve ordered actions linked to observations. For time-critical gameplay, support short user-chosen hold durations and continuous captures. A predetermined action sequence cannot certify responsive skill play. Log operator/tool round trips and engine time separately. Never silently subtract delays. Where model latency invalidates rhythm, steering or a timer, mark the affected claim unknown and design a valid trial or block.
5. **Debrief after choice.** First allow the player to stop without a reward for continuing. Record what they attempted next, what changed, where control broke and why they would stop. Only then run assigned stress, recovery and upgrade probes. Compare measured state with recollection and retain contradictions. A required retry does not count as voluntary repeat.
6. **Multiplayer.** On one test server record two identifiable rendered clients, swap leader and observer, exercise independent rewards versus shared completion, concurrent inputs, early exit, late join, disconnect, respawn, equips and camera/rig continuity. Verify per-peer results and logs. Never infer two views from simulated avatar movement. [Pair harness](../../../collect-the-fallen-stars/work/moonpier/pair/README.md) · [tool motion](../../../collect-the-fallen-stars/outputs/Tool-motion-v65.md)
7. **Media.** Bind the actual Studio client PID, window handle, viewport and scene nonce. Use validated window-only gdigrab or guarded client-area capture. Never fall back to full desktop. Record lossless source audio with a reviewed build of [S\work\whale-lab\listen.cpp](../../../collect-the-fallen-stars/work/whale-lab/listen.cpp) targeting that PID tree only. Preserve volume and mute. No mic, personal audio or unrelated windows. Timestamp frame presentation, engine events and stereo PCM on correlated clocks. Use start/end visual-audible markers outside scored play. Require non-stale frames, no obscured region, no material drops and drift ≤ one capture frame. Retain stream counts and PTS. Pass Astra native frames for critical UI, overview every 5 s, 12 fps around events and all original frames for disputed motion. Require actual audio through F. [gdigrab](https://ffmpeg.org/ffmpeg-devices.html#gdigrab) · [process loopback](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/)

| Persona | Starting packet and required observations |
|---|---|
| newcomer | Blank save for FTUE, otherwise a minimal legitimate prerequisite snapshot. Give only the intended broad goal and timebox. Record first noticed affordance, first unaided action, payoff, misconceptions, idle searches, accidental purchases or prompts, safe stopping point and voluntary next action. |
| grinder | A representative returning save. First offer a free choice, then require five consecutive loops, one upgrade or mastery change, a failure, interruption and return. Measure variance, friction per repetition, best strategy, stale reward, fatigue, motivation to try something different and durable versus transient state. |
| mobile | Narrow touch profile with measured safe areas, no keyboard rescue. Enter from genuine spawn, drag camera while acting, cancel, release across overlays, recover, check reachability and motion reduced/muted legibility. Verify received touch events. A resized mouse window proves layout alone. Label Studio emulation. |
| specialist when needed | Extra controller, cooperative guest, reduced-effects or adversarial economy trial as specified. Required specialist failures block too. No replacement of one base persona with another. |

### Scoring contract

`Play` in G is the complete report. Each score is the sum of four independently evidenced binary items. Record pass, fail or unknown with criterion ID, observation, engine timestamp and artifact anchor. Unknown contributes zero and blocks any mandatory item. **Pass requires 4/4 smooth and 4/4 engaging**, positive explicit verdicts and no conflicting mandatory finding. QA recomputes objective values. A criterion may have a genre-specific equivalent approved at freeze, never a retrospective waiver.

| ID | One point only when observed | Concrete failure |
|---|---|---|
| S1 | Inputs register once and release correctly through focus, menu, device change and respawn. | Stuck hold, phantom sale, lost drag or required control offscreen. |
| S2 | Acknowledgment, contact, camera and audio agree with the measured budget. Default p95 input event → first local feedback ≤100 ms over ≥30 instrumented actions. | Lag, misleading predicted credit or a cue masking the consequence. |
| S3 | Matched unrecorded runs pass every phase budget and no repeatable visual hitch, camera snap or obscured target affects this session. | Spike hidden by mean FPS, unusable camera or missing timing evidence. |
| S4 | Complete, fail, recover and resume without lost/duplicate credit, forced reset, unintended modal or unexplained block. | Rejoin invalid state, wrong balance, hidden recovery or inability to exit. |
| E1 | Player finds the intended action unaided. Default FTUE first meaningful action within 30 s of control and payoff within 90 s. | Walkthrough needed, menu detour or no identifiable cause. |
| E2 | Player accurately predicts or explains the observed consequence and demonstrates a changed tactic or result after learning. | A bigger counter with no perceptible effect, misunderstood cost or invisible failure. |
| E3 | Before probing, player initiates another meaningful choice without an instruction, compulsory timer, spend prompt or forced retry. | Says “fun” but exits, only follows forced route, or identical choice is always optimal. |
| E4 | Player identifies a specific reason to continue or master the action, exercises it and reports no unresolved boredom interval beyond the agreed limit. Default ≤20 s unexplained dead time. | Waiting for a meter dominates, or next goal is opaque. |

Use game-time thresholds for the scripted reachability trace and separately report wall time, unpaused game time and observer overhead for exploratory trials. Apply timing gates only on a clock designated in the Spec and demonstrably valid for that claim. Preserve exits in the denominator. A short finite ending can substitute an unprompted mastery attempt or optional exploration for repetition if specified up front. The player never sees the E3 scoring key.

### Performance budget

These are initial engineering envelopes. Pin the actual reference phone, OS, quality, target frame rate and memory limit in the Spec. Use the cheapest **supported** phone as baseline when authorized evidence exists. Separate real devices, Studio emulation, desktop and headless script timings. Studio cannot establish phone thermals, touch ergonomics or memory. A physical-phone claim requires current authorized real-device evidence. A public mobile target with that obligation unmet stays blocked. A private build may report mobile emulation only. Never silently change the target device after a failure. [Roblox performance design](https://create.roblox.com/docs/performance-optimization/design) · [historical matched route](../../../collect-the-fallen-stars/work/framepass/README.md)

| Profile | Initial threshold per run and phase |
|---|---|
| Lowest supported phone, 30 Hz target | Frame p95 ≤35 ms, p99 ≤50 ms, ≤1% over 50 ms, zero ≥150 ms during ordinary input. Initial working set ceiling 800 MiB total client memory on a named 3 GB class device, lower if pressure occurs. ≤20 MiB retained growth after warm-up and 10 cycles. |
| Desktop Studio client, 60 Hz | p95 ≤18.5 ms, p99 ≤25 ms, zero ≥100 ms during active play. Report counts >16.67 and ≥25 ms. |
| Loading and transition | Default cold join to control ≤10 s on specified network, visible loading acknowledgment ≤1 s. Record every transition including first arrival, zero ≥200 ms frames after control. No transition resets input or progress. |
| Low detail art and simulation | Start at ≤800 visible draw calls and ≤500k visible triangles in the busy view. Measure rendered counts, streaming pop, active instances, script p95 ≤5 ms/client frame, server step, network traffic and asset load failures at intended density. These are project planning caps, subject to evidence before freeze. |

For each candidate and control, three matched foreground runs per profile. Capture ≥60 s idle, 60 s of turning and busiest play, sustained collection or combat, at least ten transitions in both directions and a 15-minute beta soak. Collect client `PreRender` intervals, sample count, p50/p95/p99/max, budget crossings, longest stall, CPU, GPU, memory, draw and script counters per phase. Rerun without capture, profiling or background throttling. Reject any breached hard cap or repeatable p95/p99 degradation >10% against control in two of three runs. Flag shader warm-up separately without hiding it. Investigate with MicroProfiler, rerun clean. A smoother encoded clip cannot overrule measured stalls.

## E. Reference and market research

The dedicated researcher owns a dated `Research` report. Default sample is two close genre peers, one adjacent game with a different reward structure and one counterexample. Seek a range of quality and scale. Record access attempts and gaps. No quota justifies an unauthorized source.

1. **Rights before access.** Prefer a creator-provided, licensed Studio place or sanctioned test project for the actual game, with explicit permission for this use. Inspect external projects as untrusted data, disable plugins, HTTP, purchases and production stores, check all scripts in isolation and decline unsafe execution. Record version parity and edits. A licensed prototype may differ from the live release. A permitted non-Roblox interactive game can supply direct comparative play under its own rules. Do not enter Roblox Player, automate joins, duplicate clients, bypass checks or ingest third-party Roblox pages into AI under assumed permission. [Third-party program rules](https://en.help.roblox.com/hc/en-us/articles/56300668614548-Third-Party-Programs-and-Your-Roblox-Account) · [Terms section 9.2](https://en.help.roblox.com/hc/en-us/articles/115004647846-Roblox-Terms-of-Use)
2. **Play whenever permitted.** Apply D with the researcher personally choosing inputs. Record the first honest confusion, two loops, a chosen failure, recovery and an unpaid alternative. Next best is existing, rights-cleared, uncoached human play with the original inputs and timestamps. Then creator-cleared continuous footage, talks, permitted wikis or authorized listing material. Use browser-only tools for permitted sources. Preserve method and confidence per finding. Public availability alone does not confer permission to extract footage. Skip unavailable sources.
3. **Observe before inferring.** At 0–2 min measure time to control, first act, payoff, modal and help. At 2–5 min map skill, scarce resource, route choice, retry, reward cadence and earned purchase. At 5–15 min compare variation, social interdependence, return goal, grind bottleneck and reasons to leave. Mark cuts, prior progression, platform, editing, version and price context. Quote minimally. Separate store claims, footage, play, calculations and hypotheses.
4. **Offer audit.** For each seen offer record trigger, timing relative to failure, denomination, exact visible price or unknown, benefit, duration, repeatability, cancel path, earnable alternative, estimated minutes using observed rate and assumptions, fairness and child-pressure risks. Distinguish a cosmetic, power, time skip and chance. No purchase experiments. Never infer revenue, conversion, retention, odds or representativeness from visits, rankings or one session.
5. **Turn learning into an experiment.** Name the design tension, an alternative explanation, downside, original mechanic and a result that would reject it. Rank by decision value and cost. Director authorizes at most two short original probes per concept by default. Example — hold rewards constant and vary whether wind direction is visible before a fork. Compare course correction and voluntary route changes in matched trials. Use fresh Astra sessions for each order. Researcher actually plays each selected probe through D. Store as `original_probe`, never as third-party play. Leave assets, maps, names, text, distinctive presentation and code behind.

The Director must see the provenance matrix, a conflicting case, what was impossible to verify, what will be tested and what will deliberately be avoided. Report schema is `Research → Reference → Observation / Offer / Experiment` in G.

## F. Sound and listening

### Prove the path before trusting it

[Sound Library README](../../sound-library-mcp/README.md) and [server.py](../../sound-library-mcp/server.py) implement catalog IDs, validated downloads and inline WAV for the original source. [media_review.py](../mcp/media_review.py) currently accepts paths under `MEDIA_REVIEW_ROOT`, clips up to 30 s, converts to 24 kHz and returns a level summary plus WAV. Give it a read-only per-job staging root. Expose opaque allowlisted handles only, predecode to validated finite PCM, reject links, URLs, arbitrary files, playlists, unexpected channels, decompression bombs and oversize windows. Prohibit network in the decoder. Preserve native-rate 48 kHz stereo evidence and use a quality antialiased conversion if the transport requires it. Validate stereo and bandwidth before making spatial or high-frequency claims. Never assume the receiver preserves either.

1. On commissioning, each cold preflight and any tool/model/profile change, create a hidden random challenge in trusted memory. Use twelve independent fair coin flips for the order of two tones, e.g. 330 and 990 Hz, 350 ms each, same ramps, gap, gain and total length. Random opaque names, constant metadata, no titles, no order-bearing text, waveform, filenames, hashes or answer key visible. Commit challenge digest with a private random salt before dispatch. Add separate silent and left/right controls.
2. Launch fresh pinned `codex exec` jobs using the actual MCP client, model, effort, proxy and output schema used for review. Permit only a `listen` call for each assigned handle, no shell, file access, base64 inspection, FFT or alternate modality. Strip the text summary. Require an inline `AudioContent(audio/wav)` delivery receipt and a `Probe` order sequence before revealing ground truth. Test both the mix and catalog preview routes using the same inline adapter with a trusted synthetic fixture, then a real catalog preview. Test a randomized ordered visual pair separately.
3. Require 12/12 orders, identified silence and correct image sequence. Independent random guessing for the orders has probability 1/4096 in one pre-registered run. Require channel control success for stereo judgments. Missing audio, textual placeholders, undecodable bytes or failed controls invalidate the affected route. Diagnose the transport, allow one clean rerun after a concrete fix with new randomness. Do not keep guessing. Store results, suite digest and environment, never private reasoning. Embed an unlabelled known control in production review batches to catch silent regressions.
4. On failure allow unrelated design and automated work. No audio, mix, engagement dependent on audio or segment sign-off until a qualified **Astra** path works. No text description, waveform, operating-system playback, transcription or Claude surrogate.

### Design for the event, then hear it in game

* Sound Astra assigns each cue a job, listener, trigger, priority, initial delay, cooldown, envelope, gain, pitch variation, spatial falloff, voice cap, duck and release, loop sample points and interruption policy. Compose an original motif, harmonic and rhythmic variations for idle/action/payoff, a transition plan, rests and silence. Separate gameplay RNG. Give warnings and meaningful contacts priority over music and ambience.
* Use `browse_sounds` → `search_sounds` → `get_sound` → `play_sound(output="inline")` on several returned IDs and attacks/tails → `download_sound`. The preview accepts 0.1–20 s. Verify perceived pitch and timbre. Set `SOUND_LIBRARY_DIR` to an absolute job path. Keep original bytes with adjacent JSON including creator, license, source URL with revision, Git blob ID, rate, channels and SHA-256. Preserve protected originals and rerunnable score, processing and export scripts. Do not reuse the Stars masters or asset IDs. Check rights for every additional layer.
* Keep lossless masters, final encoded files and hosted identities. Render matched event logs at idle, bursts, maximum overlap, reward over action, timeout, scene transition, respawn and late join. Check finite samples, missing starts, pool exhaustion, timing, boundary jumps versus internal p99, loop phase, integrated loudness, balance and true peaks. Starting targets are ≤−1 dBTP encoded, no audible clip or stuck voice, contact within ±50 ms of intended visual after measured calibration, zero missed critical warnings. Reject ambiguous timing if transport precision is insufficient. Check controls muted mid-queue, restore without backlog and independently audible effects.
* An independent listening Astra receives randomized, gain-controlled A/B clips in counterbalanced order plus unnormalized actual gameplay at fixed playback gain. Hear at least three seams, dense and sparse action, transitions, quiet dialogue or warning where present and a sustained fatigue pass in contiguous overlapping windows. Compare score, offline mix, encoded and live Studio recordings. Record timestamps for masking, harshness, clarity, spatial direction, synchronization, comfort and gameplay relevance. Verify hosted asset use, loading and real audibility separately. Missing live audio blocks. After mix changes repeat D and F on the new build. [Historical 90-event comparison and omissions](../../../collect-the-fallen-stars/work/chamber/README.md) · [Roblox audio assets](https://create.roblox.com/docs/audio/assets)

## G. Storage and complete wire contracts

### File ownership

Paths below enumerate v1 persistent files and permitted families. Braces name an expansion, angle brackets a validated ID. Anything outside this list is disposable job data or a foreign format under a manifest. No code is read from a receipt. Write under the game root only after exclusive admission. Use the existing [workspace inventory](../../README.md). L's exact implementation file inventory and build order are in J. Keep existing research files and any concurrent commissioning scratch untouched.

```text
R/
  README.md                                  game registry, append one new validated link on admission
  AGENTS.md                                  inherited rules, read only
  resources/
    tools/  playtest.md  sound-library-mcp/  shared installations and guidance
    game-loop/
      design/LOOP_DESIGN.md                  this file
      research/{agent-loop-guidance,roblox-lessons,play-and-publish-feasibility}.md
      <J inventory>                          versioned trusted harness, no game state
  <game>/
    AGENTS.md  README.md                     game rules, paths, supported devices and checks
    Test-Game.ps1                            unprivileged game check wrapper
    work/Game/default.project.json           native Rojo map
    work/Game/src/{client,server,shared}/<module>.luau
    work/Game/tests/<case>.luau              game tests in addition to protected harness
    work/Game/art/<asset>/{parts.json,joints.json,make.py,master.blend,export.glb}
    work/Game/art/<asset>/<map>.png          materials, source views or textures
    work/Game/sound/<id>/{score.py,mix.py,master.wav,encode.ogg}
    work/Game/sound/<id>/takes/<original>.{wav,ogg} and adjacent .json
    work/Game/listing/{icon,thumb-<id>}.png  public artwork candidates
    work/local-build/<build>.rbxl            disposable clean build
    work/test/<job>/{probe.rbxl,studio.log}  derivative and redacted output only
    loop/
      events.jsonl                           Event per line, sole durable sequence
      objects/<first-two-hex>/<sha256>        immutable JSON or bytes, including releases and trials
      state.json                             State projection
      STATUS.md  GDD.md                      current human projections
      digest/<YYYY-MM-DD>.md                 daily local summary
      target.json                            Target projection of last confirmed inspection
      releases/<version>/verification.json   Verification projection, only after exact checks
      releases/<version>/{game.rbxl,source.zip,RECOVERY.md}
      evidence/<trial>/{video.mp4,mix.wav,frames.csv,events.csv,report.json}
      evidence/<trial>/frames/<index>.png    derived review set, report is Play, Review or Check
      jobs/<job>/{packet.md,output.schema.json,result.json}
      jobs/<job>/work/                       isolated disposable tree, no link to trusted files
      quarantine/<job>/<object>              sealed failed material, never executable
```

Use per-machine protected installation settings and a signed or ACL-protected `policy.json` (Policy) outside R. This references an existing authority record by digest and contains no credential. No generated file can change it. The active workspace projection reflects the last good tree. Preserve user changes as a conflict requiring reconciliation. The publisher reads verified objects, never the mutable tree. Keep evidence local with restricted ACLs. Store reports and check data as objects first, then regenerate readable projections. No `current.json` copy is authoritative.

### Schema convention

The following is **one complete JSON Schema Draft 2020-12 bundle**. Its root validates a line of `events.jsonl`. For any other named document, use the same bundle with the root `$ref` changed to `#/$defs/Name`. All record fields are required. Nullable fields carry JSON null for genuine absence. An empty array records a deliberate empty set. IDs for Roblox are decimal strings throughout. Times ending in Z are UTC. Milliseconds are relative to trial start unless a named clock says otherwise. Enforce formats, unique record IDs, bounded depth and finite numbers. Paths are normalized local relatives, subject to H. References to hashes mean SHA-256 of exact stored bytes. Derived indexes can always be discarded. This avoids a separate schema language or unspecified payload map. [JSON Schema 2020-12](https://json-schema.org/draft/2020-12)

Model payloads are `Decision`, `Research`, `Plan`, `Spec`, `Catalog`, `Dossier`, `Patch`, `Art`, `Sound`, `Play`, `Review` or `Probe` as assigned in B. Pass one projected object schema per call with reachable definitions only, inlining the top-level object. If a CLI lacks a constraint keyword, use a tested, weaker wire projection and validate the full contract on receipt. Never coerce invalid values into approval. Job identity, generation, model, elapsed time, evidence publication and receipt fields are supplied or verified by trusted code. Give models real, opaque IDs or existing hashes from the packet. The broker can supply new evidence handles while playing. Resolve only issued references. No guessed hashes. `Edit.content` null means delete or consume a separately manifested staged file. The text-only worker uses explicit text for all writes.

The designer proposes Catalog and Dossier records. A draft answer may lack a reviewer. After a fresh release Review against the immutable draft, a new final Dossier must bind each answer to that Review. Reject changed answers, missing reviewers and unresolved responses before submission. In Play, an empty action or capture set is allowed only for a failed or unknown trial with an anchored reason. A passing session requires at least two distinct observe–act cycles, a valid capture, evidence for all eight scores and all additional required findings. If no session starts, register the failed start through Check with the issued trial ID.

Rojo project files, external tool logs, Blender, archive and media formats follow their own native schemas and are opaque hashed files to the reducer. `Parts` and `Joints` apply to the named art files. `Credit` is the exact normalized Sound Library metadata record with optional missing `note` mapped to null for validation only. Preserve the original sidecar byte-for-byte. A `Manifest` binds every named file to size, type and digest. `Build.clean.sha` is the binary digest. References named `build` point to the **Build object** which also pins the source, approved suite and relevant derivative. Additional diagnostic copies require their own delta proof. Never confuse a manifest digest with the RBXL digest.

```json
{
  "$schema":"https://json-schema.org/draft/2020-12/schema",
  "$id":"urn:roblox:game-loop:v1",
  "$ref":"#/$defs/Event",
  "$defs":{
    "Id": {"type":"string","pattern":"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}$"},
    "Hash": {"type":"string","pattern":"^[0-9a-f]{64}$"},
    "RemoteId": {"type":"string","pattern":"^[1-9][0-9]{0,19}$"},
    "Time": {"type":"string","format":"date-time","pattern":"Z$"},
    "Text": {"type":"string","minLength":1,"maxLength":16384},
    "Path": {"type":"string","minLength":1,"maxLength":480,"pattern":"^[A-Za-z0-9_][A-Za-z0-9_. /-]*$"},
    "Url": {"type":"string","format":"uri","pattern":"^https://"},
    "Nat": {"type":"integer","minimum":0},
    "Pos": {"type":"integer","minimum":1},
    "Num": {"type":"number"},
    "Flag": {"type":"boolean"},
    "Score": {"type":"integer","minimum":0,"maximum":4},
    "V3": {"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
    "Verdict": {"type":"string","enum":["pass","fail","unknown"]},
    "Role": {"type":"string","enum":["director","research","design","builder","mechanical","art","sound","copy","play","qa","listen","judge","probe","supervisor","runner","publisher","exporter"]},
    "Phase": {"type":"string","enum":["PREFLIGHT","RESEARCH","CONCEPT","SELECT","SEGMENT","MILESTONE","RC","PRIVATE_CHECK","PUBLIC_CHECK","PUBLIC_WRITE","WAIT","RECONCILE","VERIFIED_PRIVATE","RELEASED_PUBLIC","BLOCKED","BUDGET_EXHAUSTED","CANCELLED"]},
    "Step": {"type":"string","enum":["SPEC","CHALLENGE","BASE","MAKE","ART","SOUND","STAGE","BUILD","COPY","PLAY","JUDGE","DECIDE","REGRESS","PRIVATE","CLOSE"]},
    "Milestone": {"type":"string","enum":["concept","prototype","slice","alpha","beta","rc"]},
    "Disposition": {"type":"string","enum":["none","pending","unknown","deployed_unverified","failed","verified_private","verified_public"]},
    "Cursor": {"type":"object","additionalProperties":false,"required":["phase","milestone","segment","step"],
      "properties":{
        "phase": {"$ref":"#/$defs/Phase"},
        "milestone": {"$ref":"#/$defs/Milestone"},
        "segment": {"anyOf":[{"$ref":"#/$defs/Id"},{"type":"null"}]},
        "step": {"anyOf":[{"$ref":"#/$defs/Step"},{"type":"null"}]}
      }},
    "Limits": {"type":"object","additionalProperties":false,"required":["wallSec","astra","opus","concurrentJobs","toolsPerJob","jobSec","repairs","replans","readRetries","storageMiB","reserveSec","reserveAstra"],
      "properties":{
        "wallSec": {"$ref":"#/$defs/Pos"},
        "astra": {"$ref":"#/$defs/Pos"},
        "opus": {"$ref":"#/$defs/Nat"},
        "concurrentJobs": {"$ref":"#/$defs/Pos"},
        "toolsPerJob": {"$ref":"#/$defs/Pos"},
        "jobSec": {"$ref":"#/$defs/Pos"},
        "repairs": {"$ref":"#/$defs/Nat"},
        "replans": {"$ref":"#/$defs/Nat"},
        "readRetries": {"$ref":"#/$defs/Nat"},
        "storageMiB": {"$ref":"#/$defs/Pos"},
        "reserveSec": {"$ref":"#/$defs/Nat"},
        "reserveAstra": {"$ref":"#/$defs/Nat"}
      }},
    "Spend": {"type":"object","additionalProperties":false,"required":["elapsedSec","astra","opus","tools","storageMiB"],
      "properties":{
        "elapsedSec": {"$ref":"#/$defs/Nat"},
        "astra": {"$ref":"#/$defs/Nat"},
        "opus": {"$ref":"#/$defs/Nat"},
        "tools": {"$ref":"#/$defs/Nat"},
        "storageMiB": {"$ref":"#/$defs/Nat"}
      }},
    "Policy": {"type":"object","additionalProperties":false,"required":["ownerType","owner","actions","audiences","devices","validUntil","source","catalog","limits"],
      "properties":{
        "ownerType": {"type":"string","enum":["user","group"]},
        "owner": {"$ref":"#/$defs/RemoteId"},
        "actions": {"type":"array","items":{"$ref":"#/$defs/Op"}},
        "audiences": {"type":"array","items":{"$ref":"#/$defs/Id"}},
        "devices": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Id"}},
        "validUntil": {"$ref":"#/$defs/Time"},
        "source": {"$ref":"#/$defs/Hash"},
        "catalog": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "limits": {"$ref":"#/$defs/Limits"}
      }},
    "Run": {"type":"object","additionalProperties":false,"required":["game","pitch","start","deadline","policy","harness","rules","limits"],
      "properties":{
        "game": {"$ref":"#/$defs/Id"},
        "pitch": {"$ref":"#/$defs/Text"},
        "start": {"$ref":"#/$defs/Time"},
        "deadline": {"$ref":"#/$defs/Time"},
        "policy": {"$ref":"#/$defs/Hash"},
        "harness": {"$ref":"#/$defs/Hash"},
        "rules": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Hash"}},
        "limits": {"$ref":"#/$defs/Limits"}
      }},
    "Capability": {"type":"object","additionalProperties":false,"required":["id","gate","result","version","evidence","note"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "gate": {"$ref":"#/$defs/Id"},
        "result": {"$ref":"#/$defs/Verdict"},
        "version": {"$ref":"#/$defs/Text"},
        "evidence": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "note": {"$ref":"#/$defs/Text"}
      }},
    "Preflight": {"type":"object","additionalProperties":false,"required":["host","environment","capabilities"],
      "properties":{
        "host": {"$ref":"#/$defs/Id"},
        "environment": {"$ref":"#/$defs/Hash"},
        "capabilities": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Capability"}}
      }},
    "Probe": {"type":"object","additionalProperties":false,"required":["trial","answers","unavailable"],
      "properties":{
        "trial": {"$ref":"#/$defs/Id"},
        "answers": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "unavailable": {"$ref":"#/$defs/Flag"}
      }},
    "Task": {"type":"object","additionalProperties":false,"required":["id","role","objective","instructions","depends","write","tools","forbidden","expect"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "role": {"$ref":"#/$defs/Role"},
        "objective": {"$ref":"#/$defs/Text"},
        "instructions": {"$ref":"#/$defs/Text"},
        "depends": {"type":"array","items":{"$ref":"#/$defs/Id"}},
        "write": {"type":"array","items":{"$ref":"#/$defs/Path"}},
        "tools": {"type":"array","items":{"$ref":"#/$defs/Id"}},
        "forbidden": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "expect": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}}
      }},
    "Job": {"type":"object","additionalProperties":false,"required":["id","task","cursor","attempt","base","spec","build","packet","prompt","schema","model","effort","sandbox","deadline","tools"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "task": {"$ref":"#/$defs/Task"},
        "cursor": {"$ref":"#/$defs/Cursor"},
        "attempt": {"$ref":"#/$defs/Pos"},
        "base": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "spec": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "build": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "packet": {"$ref":"#/$defs/Hash"},
        "prompt": {"$ref":"#/$defs/Hash"},
        "schema": {"$ref":"#/$defs/Hash"},
        "model": {"type":"string","enum":["gpt-6.3-astra","claude-opus-5-5","none"]},
        "effort": {"type":"string","enum":["high","xhigh","none"]},
        "sandbox": {"type":"string","enum":["R","W","P","T"]},
        "deadline": {"$ref":"#/$defs/Time"},
        "tools": {"$ref":"#/$defs/Nat"}
      }},
    "Lease": {"type":"object","additionalProperties":false,"required":["key","job","generation","host","pid","processStart","expires"],
      "properties":{
        "key": {"$ref":"#/$defs/Id"},
        "job": {"$ref":"#/$defs/Id"},
        "generation": {"$ref":"#/$defs/Pos"},
        "host": {"$ref":"#/$defs/Id"},
        "pid": {"anyOf":[{"$ref":"#/$defs/Pos"},{"type":"null"}]},
        "processStart": {"anyOf":[{"$ref":"#/$defs/Time"},{"type":"null"}]},
        "expires": {"$ref":"#/$defs/Time"}
      }},
    "Route": {"type":"object","additionalProperties":false,"required":["job","model","effort","cli","config","verified","exit","usedTools","elapsedMs","note"],
      "properties":{
        "job": {"$ref":"#/$defs/Id"},
        "model": {"$ref":"#/$defs/Id"},
        "effort": {"$ref":"#/$defs/Id"},
        "cli": {"$ref":"#/$defs/Text"},
        "config": {"$ref":"#/$defs/Hash"},
        "verified": {"$ref":"#/$defs/Flag"},
        "exit": {"anyOf":[{"$ref":"#/$defs/Int"},{"type":"null"}]},
        "usedTools": {"$ref":"#/$defs/Nat"},
        "elapsedMs": {"$ref":"#/$defs/Nat"},
        "note": {"$ref":"#/$defs/Text"}
      }},
    "File": {"type":"object","additionalProperties":false,"required":["path","sha","bytes","media"],"properties":{"path":{"$ref":"#/$defs/Path"},"sha":{"$ref":"#/$defs/Hash"},"bytes":{"$ref":"#/$defs/Nat"},"media":{"$ref":"#/$defs/Text"}}},
    "Manifest": {"type":"object","additionalProperties":false,"required":["kind","files"],
      "properties":{
        "kind": {"type":"string","enum":["packet","source","archive","suite","listing","rules","evidence","change","handoff"]},
        "files": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/File"}}
      }},
    "Result": {"type":"object","additionalProperties":false,"required":["job","role","route","kind","data","files"],
      "properties":{
        "job": {"$ref":"#/$defs/Id"},
        "role": {"$ref":"#/$defs/Role"},
        "route": {"$ref":"#/$defs/Hash"},
        "kind": {"type":"string","enum":["Plan","Spec","Catalog","Dossier","Decision","Research","Patch","Art","Sound","Play","Review","Probe"]},
        "data": {"$ref":"#/$defs/Hash"},
        "files": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]}
      }},
    "Observation": {"type":"object","additionalProperties":false,"required":["id","method","source","atMs","fact","confidence","evidence"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "method": {"type":"string","enum":["studio_reference","other_permitted_play","human_record","footage","listing","talk","wiki","original_probe","inference","unavailable"]},
        "source": {"$ref":"#/$defs/Text"},
        "atMs": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "fact": {"$ref":"#/$defs/Text"},
        "confidence": {"type":"string","enum":["low","medium","high"]},
        "evidence": {"type":"array","items":{"$ref":"#/$defs/Hash"}}
      }},
    "Offer": {"type":"object","additionalProperties":false,"required":["item","trigger","atMs","price","currency","benefit","duration","repeatable","dismiss","freePath","minutesEstimate","assumptions","pressure","observation"],
      "properties":{
        "item": {"$ref":"#/$defs/Text"},
        "trigger": {"$ref":"#/$defs/Text"},
        "atMs": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "price": {"anyOf":[{"$ref":"#/$defs/Num"},{"type":"null"}]},
        "currency": {"anyOf":[{"$ref":"#/$defs/Text"},{"type":"null"}]},
        "benefit": {"$ref":"#/$defs/Text"},
        "duration": {"$ref":"#/$defs/Text"},
        "repeatable": {"anyOf":[{"$ref":"#/$defs/Flag"},{"type":"null"}]},
        "dismiss": {"$ref":"#/$defs/Text"},
        "freePath": {"$ref":"#/$defs/Text"},
        "minutesEstimate": {"anyOf":[{"$ref":"#/$defs/Num"},{"type":"null"}]},
        "assumptions": {"$ref":"#/$defs/Text"},
        "pressure": {"$ref":"#/$defs/Text"},
        "observation": {"$ref":"#/$defs/Id"}
      }},
    "Experiment": {"type":"object","additionalProperties":false,"required":["id","observation","hypothesis","alternative","risk","factor","control","rejectIf","played"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "observation": {"$ref":"#/$defs/Id"},
        "hypothesis": {"$ref":"#/$defs/Text"},
        "alternative": {"$ref":"#/$defs/Text"},
        "risk": {"$ref":"#/$defs/Text"},
        "factor": {"$ref":"#/$defs/Text"},
        "control": {"$ref":"#/$defs/Text"},
        "rejectIf": {"$ref":"#/$defs/Text"},
        "played": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]}
      }},
    "Reference": {"type":"object","additionalProperties":false,"required":["id","name","url","date","selection","rights","access","platform","version","start","loop","repeat","leave","observations","offers","tests"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "name": {"$ref":"#/$defs/Text"},
        "url": {"anyOf":[{"$ref":"#/$defs/Url"},{"type":"null"}]},
        "date": {"$ref":"#/$defs/Time"},
        "selection": {"$ref":"#/$defs/Text"},
        "rights": {"$ref":"#/$defs/Text"},
        "access": {"$ref":"#/$defs/Text"},
        "platform": {"$ref":"#/$defs/Text"},
        "version": {"$ref":"#/$defs/Text"},
        "start": {"$ref":"#/$defs/Text"},
        "loop": {"$ref":"#/$defs/Text"},
        "repeat": {"$ref":"#/$defs/Text"},
        "leave": {"$ref":"#/$defs/Text"},
        "observations": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Observation"}},
        "offers": {"type":"array","items":{"$ref":"#/$defs/Offer"}},
        "tests": {"type":"array","items":{"$ref":"#/$defs/Experiment"}}
      }},
    "Research": {"type":"object","additionalProperties":false,"required":["sample","contradictions","avoided","gaps","recommendation"],
      "properties":{
        "sample": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Reference"}},
        "contradictions": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "avoided": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "gaps": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "recommendation": {"$ref":"#/$defs/Text"}
      }},
    "Segment": {"type":"object","additionalProperties":false,"required":["id","milestone","required","outcome","depends","risk","costCalls","costSec"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "milestone": {"$ref":"#/$defs/Milestone"},
        "required": {"$ref":"#/$defs/Flag"},
        "outcome": {"$ref":"#/$defs/Text"},
        "depends": {"type":"array","items":{"$ref":"#/$defs/Id"}},
        "risk": {"$ref":"#/$defs/Text"},
        "costCalls": {"$ref":"#/$defs/Pos"},
        "costSec": {"$ref":"#/$defs/Pos"}
      }},
    "Economy": {"type":"object","additionalProperties":false,"required":["currency","unit","start","sources","sinks","overflow","prices","invariant","pacing"],
      "properties":{
        "currency": {"$ref":"#/$defs/Id"},
        "unit": {"$ref":"#/$defs/Text"},
        "start": {"$ref":"#/$defs/Num"},
        "sources": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "sinks": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "overflow": {"$ref":"#/$defs/Text"},
        "prices": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "invariant": {"$ref":"#/$defs/Text"},
        "pacing": {"$ref":"#/$defs/Text"}
      }},
    "Listing": {"type":"object","additionalProperties":false,"required":["title","description","icon","thumbnails","alt","promise"],
      "properties":{
        "title": {"$ref":"#/$defs/Text"},
        "description": {"$ref":"#/$defs/Text"},
        "icon": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "thumbnails": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "alt": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "promise": {"$ref":"#/$defs/Text"}
      }},
    "Plan": {"type":"object","additionalProperties":false,"required":["revision","pitch","previous","assumptions","research","audience","devices","pillars","nonGoals","feel","core","meta","ftue","recovery","free","economy","monetization","accessibility","art","music","safety","saves","analytics","liveOps","listing","segments","risks","kill"],
      "properties":{
        "revision": {"$ref":"#/$defs/Pos"},
        "pitch": {"$ref":"#/$defs/Hash"},
        "previous": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "assumptions": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "research": {"$ref":"#/$defs/Hash"},
        "audience": {"$ref":"#/$defs/Text"},
        "devices": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Id"}},
        "pillars": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "nonGoals": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "feel": {"$ref":"#/$defs/Text"},
        "core": {"$ref":"#/$defs/Text"},
        "meta": {"$ref":"#/$defs/Text"},
        "ftue": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "recovery": {"$ref":"#/$defs/Text"},
        "free": {"$ref":"#/$defs/Text"},
        "economy": {"type":"array","items":{"$ref":"#/$defs/Economy"}},
        "monetization": {"$ref":"#/$defs/Text"},
        "accessibility": {"$ref":"#/$defs/Text"},
        "art": {"$ref":"#/$defs/Text"},
        "music": {"$ref":"#/$defs/Text"},
        "safety": {"$ref":"#/$defs/Text"},
        "saves": {"$ref":"#/$defs/Text"},
        "analytics": {"$ref":"#/$defs/Text"},
        "liveOps": {"$ref":"#/$defs/Text"},
        "listing": {"$ref":"#/$defs/Listing"},
        "segments": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Segment"}},
        "risks": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Risk"}},
        "kill": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}}
      }},
    "Profile": {"type":"object","additionalProperties":false,"required":["id","environment","device","resolution","graphics","network","input","save","route","clients","seeds","repetitions"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "environment": {"$ref":"#/$defs/Text"},
        "device": {"$ref":"#/$defs/Text"},
        "resolution": {"$ref":"#/$defs/Text"},
        "graphics": {"$ref":"#/$defs/Text"},
        "network": {"$ref":"#/$defs/Text"},
        "input": {"$ref":"#/$defs/Text"},
        "save": {"$ref":"#/$defs/Text"},
        "route": {"$ref":"#/$defs/Text"},
        "clients": {"$ref":"#/$defs/Pos"},
        "seeds": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Nat"}},
        "repetitions": {"$ref":"#/$defs/Pos"}
      }},
    "Rule": {"type":"object","additionalProperties":false,"required":["metric","op","value","unit","clock"],
      "properties":{
        "metric": {"$ref":"#/$defs/Id"},
        "op": {"type":"string","enum":["lt","le","eq","ge","gt"]},
        "value": {"$ref":"#/$defs/Num"},
        "unit": {"$ref":"#/$defs/Text"},
        "clock": {"$ref":"#/$defs/Text"}
      }},
    "Criterion": {"type":"object","additionalProperties":false,"required":["id","gate","required","owner","setup","action","expected","falsifier","evidence","profiles","repeats","rules"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "gate": {"$ref":"#/$defs/Id"},
        "required": {"$ref":"#/$defs/Flag"},
        "owner": {"$ref":"#/$defs/Role"},
        "setup": {"$ref":"#/$defs/Text"},
        "action": {"$ref":"#/$defs/Text"},
        "expected": {"$ref":"#/$defs/Text"},
        "falsifier": {"$ref":"#/$defs/Text"},
        "evidence": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Id"}},
        "profiles": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Id"}},
        "repeats": {"$ref":"#/$defs/Pos"},
        "rules": {"type":"array","items":{"$ref":"#/$defs/Rule"}}
      }},
    "Spec": {"type":"object","additionalProperties":false,"required":["id","revision","plan","previous","base","outcome","exclusions","invariants","impacts","profiles","criteria","tasks","suites","changeReason"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "revision": {"$ref":"#/$defs/Pos"},
        "plan": {"$ref":"#/$defs/Hash"},
        "previous": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "base": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "outcome": {"$ref":"#/$defs/Text"},
        "exclusions": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "invariants": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "impacts": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Id"}},
        "profiles": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Profile"}},
        "criteria": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Criterion"}},
        "tasks": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Task"}},
        "suites": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Hash"}},
        "changeReason": {"$ref":"#/$defs/Text"}
      }},
    "Patch": {"type":"object","additionalProperties":false,"required":["task","base","edits","unresolved"],
      "properties":{
        "task": {"$ref":"#/$defs/Id"},
        "base": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "edits": {"type":"array","items":{"$ref":"#/$defs/Edit"}},
        "unresolved": {"type":"array","items":{"$ref":"#/$defs/Text"}}
      }},
    "Edit": {"type":"object","additionalProperties":false,"required":["path","action","before","content"],
      "properties":{
        "path": {"$ref":"#/$defs/Path"},
        "action": {"type":"string","enum":["create","replace","delete"]},
        "before": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "content": {"anyOf":[{"$ref":"#/$defs/Text"},{"type":"null"}]}
      }},
    "Part": {"type":"object","additionalProperties":false,"required":["name","parent","start","end","dimensions","colour","contact"],
      "properties":{
        "name": {"$ref":"#/$defs/Id"},
        "parent": {"anyOf":[{"$ref":"#/$defs/Id"},{"type":"null"}]},
        "start": {"$ref":"#/$defs/V3"},
        "end": {"$ref":"#/$defs/V3"},
        "dimensions": {"$ref":"#/$defs/V3"},
        "colour": {"$ref":"#/$defs/Text"},
        "contact": {"$ref":"#/$defs/Text"}
      }},
    "Parts": {"type":"object","additionalProperties":false,"required":["unit","studsPerUnit","axis","pieces"],
      "properties":{
        "unit": {"$ref":"#/$defs/Text"},
        "studsPerUnit": {"$ref":"#/$defs/Num"},
        "axis": {"$ref":"#/$defs/Text"},
        "pieces": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Part"}}
      }},
    "Joint": {"type":"object","additionalProperties":false,"required":["id","parent","child","position","axis","limits"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "parent": {"$ref":"#/$defs/Id"},
        "child": {"$ref":"#/$defs/Id"},
        "position": {"$ref":"#/$defs/V3"},
        "axis": {"$ref":"#/$defs/V3"},
        "limits": {"$ref":"#/$defs/V3"}
      }},
    "Joints": {"type":"object","additionalProperties":false,"required":["unit","pose","joints"],"properties":{"unit":{"$ref":"#/$defs/Text"},"pose":{"$ref":"#/$defs/Text"},"joints":{"type":"array","items":{"$ref":"#/$defs/Joint"}}}},
    "Art": {"type":"object","additionalProperties":false,"required":["asset","parts","joints","editable","script","export","materials","triangles","copies","views","deviations","contacts"],
      "properties":{
        "asset": {"$ref":"#/$defs/Id"},
        "parts": {"$ref":"#/$defs/Path"},
        "joints": {"anyOf":[{"$ref":"#/$defs/Path"},{"type":"null"}]},
        "editable": {"$ref":"#/$defs/Path"},
        "script": {"$ref":"#/$defs/Path"},
        "export": {"$ref":"#/$defs/Path"},
        "materials": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "triangles": {"$ref":"#/$defs/Nat"},
        "copies": {"$ref":"#/$defs/Pos"},
        "views": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Path"}},
        "deviations": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "contacts": {"$ref":"#/$defs/Text"}
      }},
    "Credit": {"type":"object","additionalProperties":false,"required":["sound_id","library","instrument","name","bytes","note","creator","license","license_url","blob_sha1","source","collection","original","duration","rate","channels","format","encoding","sha256"],
      "properties":{
        "sound_id": {"$ref":"#/$defs/Id"},
        "library": {"type":"string","enum":["versilian","orchestra","kenney"]},
        "instrument": {"$ref":"#/$defs/Text"},
        "name": {"$ref":"#/$defs/Text"},
        "bytes": {"$ref":"#/$defs/Nat"},
        "note": {"anyOf":[{"$ref":"#/$defs/Text"},{"type":"null"}]},
        "creator": {"$ref":"#/$defs/Text"},
        "license": {"$ref":"#/$defs/Text"},
        "license_url": {"$ref":"#/$defs/Url"},
        "blob_sha1": {"$ref":"#/$defs/Text"},
        "source": {"$ref":"#/$defs/Url"},
        "collection": {"$ref":"#/$defs/Url"},
        "original": {"$ref":"#/$defs/Url"},
        "duration": {"$ref":"#/$defs/Num"},
        "rate": {"$ref":"#/$defs/Pos"},
        "channels": {"$ref":"#/$defs/Pos"},
        "format": {"$ref":"#/$defs/Text"},
        "encoding": {"$ref":"#/$defs/Text"},
        "sha256": {"$ref":"#/$defs/Hash"}
      }},
    "Cue": {"type":"object","additionalProperties":false,"required":["id","role","trigger","priority","delayMs","cooldownMs","gain","voices","loopStart","loopEnd","envelope","spatial","variation","interrupt","credits","master","encoded"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "role": {"$ref":"#/$defs/Text"},
        "trigger": {"$ref":"#/$defs/Text"},
        "priority": {"$ref":"#/$defs/Nat"},
        "delayMs": {"$ref":"#/$defs/Nat"},
        "cooldownMs": {"$ref":"#/$defs/Nat"},
        "gain": {"$ref":"#/$defs/Num"},
        "voices": {"$ref":"#/$defs/Pos"},
        "loopStart": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "loopEnd": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "envelope": {"$ref":"#/$defs/Text"},
        "spatial": {"$ref":"#/$defs/Text"},
        "variation": {"$ref":"#/$defs/Text"},
        "interrupt": {"$ref":"#/$defs/Text"},
        "credits": {"type":"array","items":{"$ref":"#/$defs/Path"}},
        "master": {"$ref":"#/$defs/Path"},
        "encoded": {"$ref":"#/$defs/Path"}
      }},
    "Sound": {"type":"object","additionalProperties":false,"required":["direction","score","cues","mixer","events","renders","exceptions"],
      "properties":{
        "direction": {"$ref":"#/$defs/Text"},
        "score": {"$ref":"#/$defs/Path"},
        "cues": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Cue"}},
        "mixer": {"$ref":"#/$defs/Path"},
        "events": {"$ref":"#/$defs/Hash"},
        "renders": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Path"}},
        "exceptions": {"type":"array","items":{"$ref":"#/$defs/Text"}}
      }},
    "Asset": {"type":"object","additionalProperties":false,"required":["id","type","input","rights","receipt","hosted","children","use"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "type": {"$ref":"#/$defs/Text"},
        "input": {"$ref":"#/$defs/Hash"},
        "rights": {"$ref":"#/$defs/Hash"},
        "receipt": {"$ref":"#/$defs/Hash"},
        "hosted": {"$ref":"#/$defs/RemoteId"},
        "children": {"type":"array","items":{"$ref":"#/$defs/RemoteId"}},
        "use": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]}
      }},
    "Build": {"type":"object","additionalProperties":false,"required":["source","spec","suite","tools","assets","clean","diagnostic","delta","archive"],
      "properties":{
        "source": {"$ref":"#/$defs/Hash"},
        "spec": {"$ref":"#/$defs/Hash"},
        "suite": {"$ref":"#/$defs/Hash"},
        "tools": {"$ref":"#/$defs/Hash"},
        "assets": {"type":"array","items":{"$ref":"#/$defs/Asset"}},
        "clean": {"$ref":"#/$defs/File"},
        "diagnostic": {"anyOf":[{"$ref":"#/$defs/File"},{"type":"null"}]},
        "delta": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "archive": {"$ref":"#/$defs/Hash"}
      }},
    "Metric": {"type":"object","additionalProperties":false,"required":["name","value","unit","phase","n"],
      "properties":{
        "name": {"$ref":"#/$defs/Id"},
        "value": {"$ref":"#/$defs/Num"},
        "unit": {"$ref":"#/$defs/Text"},
        "phase": {"$ref":"#/$defs/Id"},
        "n": {"$ref":"#/$defs/Pos"}
      }},
    "Anchor": {"type":"object","additionalProperties":false,"required":["file","atMs","locator"],"properties":{"file":{"$ref":"#/$defs/Hash"},"atMs":{"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},"locator":{"$ref":"#/$defs/Text"}}},
    "Check": {"type":"object","additionalProperties":false,"required":["id","build","profile","seed","runId","expected","observed","result","metrics","anchors","reason"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "build": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "profile": {"$ref":"#/$defs/Id"},
        "seed": {"$ref":"#/$defs/Nat"},
        "runId": {"$ref":"#/$defs/Id"},
        "expected": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Id"}},
        "observed": {"type":"array","items":{"$ref":"#/$defs/Id"}},
        "result": {"$ref":"#/$defs/Verdict"},
        "metrics": {"type":"array","items":{"$ref":"#/$defs/Metric"}},
        "anchors": {"type":"array","items":{"$ref":"#/$defs/Anchor"}},
        "reason": {"$ref":"#/$defs/Text"}
      }},
    "Capture": {"type":"object","additionalProperties":false,"required":["trial","build","derivative","client","profile","environment","method","video","audio","pts","trace","driftMs","drops","verified"],
      "properties":{
        "trial": {"$ref":"#/$defs/Id"},
        "build": {"$ref":"#/$defs/Hash"},
        "derivative": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "client": {"$ref":"#/$defs/Id"},
        "profile": {"$ref":"#/$defs/Id"},
        "environment": {"$ref":"#/$defs/Hash"},
        "method": {"$ref":"#/$defs/Text"},
        "video": {"$ref":"#/$defs/File"},
        "audio": {"$ref":"#/$defs/File"},
        "pts": {"$ref":"#/$defs/File"},
        "trace": {"$ref":"#/$defs/File"},
        "driftMs": {"$ref":"#/$defs/Num"},
        "drops": {"$ref":"#/$defs/Nat"},
        "verified": {"$ref":"#/$defs/Flag"}
      }},
    "Finding": {"type":"object","additionalProperties":false,"required":["criterion","result","observed","counterexample","metrics","anchors"],
      "properties":{
        "criterion": {"$ref":"#/$defs/Id"},
        "result": {"$ref":"#/$defs/Verdict"},
        "observed": {"$ref":"#/$defs/Text"},
        "counterexample": {"anyOf":[{"$ref":"#/$defs/Text"},{"type":"null"}]},
        "metrics": {"type":"array","items":{"$ref":"#/$defs/Metric"}},
        "anchors": {"type":"array","items":{"$ref":"#/$defs/Anchor"}}
      }},
    "Issue": {"type":"object","additionalProperties":false,"required":["id","criterion","severity","expected","actual","repro","evidence","owner","status"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "criterion": {"$ref":"#/$defs/Id"},
        "severity": {"type":"string","enum":["critical","major","minor"]},
        "expected": {"$ref":"#/$defs/Text"},
        "actual": {"$ref":"#/$defs/Text"},
        "repro": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "evidence": {"type":"array","items":{"$ref":"#/$defs/Anchor"}},
        "owner": {"$ref":"#/$defs/Role"},
        "status": {"type":"string","enum":["open","retest","closed","deferred"]}
      }},
    "Action": {"type":"object","additionalProperties":false,"required":["wallMs","gameMs","waitMs","input","expected","observed","anchor"],
      "properties":{
        "wallMs": {"$ref":"#/$defs/Nat"},
        "gameMs": {"$ref":"#/$defs/Nat"},
        "waitMs": {"$ref":"#/$defs/Nat"},
        "input": {"$ref":"#/$defs/Text"},
        "expected": {"$ref":"#/$defs/Text"},
        "observed": {"$ref":"#/$defs/Text"},
        "anchor": {"$ref":"#/$defs/Anchor"}
      }},
    "Play": {"type":"object","additionalProperties":false,"required":["trial","build","spec","persona","profile","seed","mode","startingState","controls","goal","help","capture","actions","firstInputMs","firstActionMs","payoffMs","choiceMs","longestStallMs","repeated","motive","quit","recovery","change","findings","smooth","engaging","verdict","issues","gaps"],
      "properties":{
        "trial": {"$ref":"#/$defs/Id"},
        "build": {"$ref":"#/$defs/Hash"},
        "spec": {"$ref":"#/$defs/Hash"},
        "persona": {"type":"string","enum":["newcomer","grinder","mobile","specialist"]},
        "profile": {"$ref":"#/$defs/Id"},
        "seed": {"$ref":"#/$defs/Nat"},
        "mode": {"type":"string","enum":["studio_mcp","studio_bridge"]},
        "startingState": {"$ref":"#/$defs/Text"},
        "controls": {"$ref":"#/$defs/Text"},
        "goal": {"$ref":"#/$defs/Text"},
        "help": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "capture": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "actions": {"type":"array","items":{"$ref":"#/$defs/Action"}},
        "firstInputMs": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "firstActionMs": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "payoffMs": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "choiceMs": {"anyOf":[{"$ref":"#/$defs/Nat"},{"type":"null"}]},
        "longestStallMs": {"$ref":"#/$defs/Nat"},
        "repeated": {"$ref":"#/$defs/Flag"},
        "motive": {"$ref":"#/$defs/Text"},
        "quit": {"anyOf":[{"$ref":"#/$defs/Text"},{"type":"null"}]},
        "recovery": {"$ref":"#/$defs/Text"},
        "change": {"$ref":"#/$defs/Text"},
        "findings": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Finding"}},
        "smooth": {"$ref":"#/$defs/Score"},
        "engaging": {"$ref":"#/$defs/Score"},
        "verdict": {"$ref":"#/$defs/Verdict"},
        "issues": {"type":"array","items":{"$ref":"#/$defs/Issue"}},
        "gaps": {"type":"array","items":{"$ref":"#/$defs/Text"}}
      }},
    "CopyItem": {"type":"object","additionalProperties":false,"required":["trigger","source","template","example","cause","neighbors","expiry","input","decision","rationale","before","after"],
      "properties":{
        "trigger": {"$ref":"#/$defs/Id"},
        "source": {"$ref":"#/$defs/Text"},
        "template": {"$ref":"#/$defs/Text"},
        "example": {"$ref":"#/$defs/Text"},
        "cause": {"$ref":"#/$defs/Text"},
        "neighbors": {"type":"array","items":{"$ref":"#/$defs/Id"}},
        "expiry": {"$ref":"#/$defs/Text"},
        "input": {"$ref":"#/$defs/Text"},
        "decision": {"type":"string","enum":["keep","cut","revise","move"]},
        "rationale": {"$ref":"#/$defs/Text"},
        "before": {"$ref":"#/$defs/Anchor"},
        "after": {"anyOf":[{"$ref":"#/$defs/Anchor"},{"type":"null"}]}
      }},
    "Review": {"type":"object","additionalProperties":false,"required":["kind","subject","spec","build","findings","triggers","issues","gaps","verdict"],
      "properties":{
        "kind": {"type":"string","enum":["challenge","copy","art","mix","qa","assessment","adjudication","production","release"]},
        "subject": {"$ref":"#/$defs/Hash"},
        "spec": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "build": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "findings": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Finding"}},
        "triggers": {"type":"array","items":{"$ref":"#/$defs/CopyItem"}},
        "issues": {"type":"array","items":{"$ref":"#/$defs/Issue"}},
        "gaps": {"type":"array","items":{"$ref":"#/$defs/Text"}},
        "verdict": {"$ref":"#/$defs/Verdict"}
      }},
    "Decision": {"type":"object","additionalProperties":false,"required":["action","cursor","subject","plan","spec","build","target","evidence","counterevidence","reason","recheck","tasks"],
      "properties":{
        "action": {"type":"string","enum":["adopt","select","freeze","accept","advance","repair","retest","replan","stop","approve_art","approve_stage","approve_private","consider_public","approve_public","approve_sale","contain"]},
        "cursor": {"$ref":"#/$defs/Cursor"},
        "subject": {"$ref":"#/$defs/Hash"},
        "plan": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "spec": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "build": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "target": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "evidence": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Hash"}},
        "counterevidence": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "reason": {"$ref":"#/$defs/Text"},
        "recheck": {"type":"array","items":{"$ref":"#/$defs/Id"}},
        "tasks": {"type":"array","items":{"$ref":"#/$defs/Task"}}
      }},
    "Op": {"type":"string","enum":["create","configure","asset","grant_use","listing","catalog_off","publish","test","declaration","audience","sale","contain","share"]},
    "Target": {"type":"object","additionalProperties":false,"required":["ownerType","owner","universe","root","visibility","version","permissions","settings"],
      "properties":{
        "ownerType": {"type":"string","enum":["user","group"]},
        "owner": {"$ref":"#/$defs/RemoteId"},
        "universe": {"$ref":"#/$defs/RemoteId"},
        "root": {"$ref":"#/$defs/RemoteId"},
        "visibility": {"type":"string","enum":["private","public","unknown"]},
        "version": {"anyOf":[{"$ref":"#/$defs/RemoteId"},{"type":"null"}]},
        "permissions": {"$ref":"#/$defs/Hash"},
        "settings": {"$ref":"#/$defs/Hash"}
      }},
    "Dossier": {"type":"object","additionalProperties":false,"required":["build","target","inventory","listing","answers","audience","devices","eligibility","commerce","recovery"],
      "properties":{
        "build": {"$ref":"#/$defs/Hash"},
        "target": {"$ref":"#/$defs/Hash"},
        "inventory": {"$ref":"#/$defs/Hash"},
        "listing": {"$ref":"#/$defs/Hash"},
        "answers": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Answer"}},
        "audience": {"$ref":"#/$defs/Id"},
        "devices": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Id"}},
        "eligibility": {"$ref":"#/$defs/Hash"},
        "commerce": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "recovery": {"$ref":"#/$defs/Hash"}
      }},
    "Answer": {"type":"object","additionalProperties":false,"required":["question","response","basis","reviewer"],
      "properties":{
        "question": {"$ref":"#/$defs/Text"},
        "response": {"anyOf":[{"$ref":"#/$defs/Text"},{"type":"null"}]},
        "basis": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Anchor"}},
        "reviewer": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]}
      }},
    "Item": {"type":"object","additionalProperties":false,"required":["key","kind","benefit","freePath","defaultRobux","hosted","forSale","receiptTests"],
      "properties":{
        "key": {"$ref":"#/$defs/Id"},
        "kind": {"type":"string","enum":["pass","product"]},
        "benefit": {"$ref":"#/$defs/Text"},
        "freePath": {"$ref":"#/$defs/Text"},
        "defaultRobux": {"$ref":"#/$defs/Pos"},
        "hosted": {"anyOf":[{"$ref":"#/$defs/RemoteId"},{"type":"null"}]},
        "forSale": {"$ref":"#/$defs/Flag"},
        "receiptTests": {"$ref":"#/$defs/Hash"}
      }},
    "Catalog": {"type":"object","additionalProperties":false,"required":["universe","items"],"properties":{"universe":{"$ref":"#/$defs/RemoteId"},"items":{"type":"array","minItems":1,"items":{"$ref":"#/$defs/Item"}}}},
    "Intent": {"type":"object","additionalProperties":false,"required":["key","op","owner","target","prior","payload","build","decision","policy","expected","expires"],
      "properties":{
        "key": {"$ref":"#/$defs/Hash"},
        "op": {"$ref":"#/$defs/Op"},
        "owner": {"$ref":"#/$defs/RemoteId"},
        "target": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "prior": {"anyOf":[{"$ref":"#/$defs/RemoteId"},{"type":"null"}]},
        "payload": {"$ref":"#/$defs/Hash"},
        "build": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "decision": {"$ref":"#/$defs/Hash"},
        "policy": {"$ref":"#/$defs/Hash"},
        "expected": {"$ref":"#/$defs/Text"},
        "expires": {"$ref":"#/$defs/Time"}
      }},
    "Receipt": {"type":"object","additionalProperties":false,"required":["key","status","operation","resource","version","target","proof","at","reason"],
      "properties":{
        "key": {"$ref":"#/$defs/Hash"},
        "status": {"type":"string","enum":["pending","absent","applied","rejected","uncertain"]},
        "operation": {"anyOf":[{"$ref":"#/$defs/Text"},{"type":"null"}]},
        "resource": {"anyOf":[{"$ref":"#/$defs/RemoteId"},{"type":"null"}]},
        "version": {"anyOf":[{"$ref":"#/$defs/RemoteId"},{"type":"null"}]},
        "target": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "proof": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "at": {"$ref":"#/$defs/Time"},
        "reason": {"$ref":"#/$defs/Text"}
      }},
    "Verification": {"type":"object","additionalProperties":false,"required":["intent","receipt","target","build","version","history","tests","time","result","remote","limitations"],
      "properties":{
        "intent": {"$ref":"#/$defs/Hash"},
        "receipt": {"$ref":"#/$defs/Hash"},
        "target": {"$ref":"#/$defs/Hash"},
        "build": {"$ref":"#/$defs/Hash"},
        "version": {"$ref":"#/$defs/RemoteId"},
        "history": {"$ref":"#/$defs/Hash"},
        "tests": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Hash"}},
        "time": {"$ref":"#/$defs/Time"},
        "result": {"$ref":"#/$defs/Verdict"},
        "remote": {"$ref":"#/$defs/Disposition"},
        "limitations": {"type":"array","items":{"$ref":"#/$defs/Text"}}
      }},
    "Closure": {"type":"object","additionalProperties":false,"required":["segment","spec","build","accept","regression","verification","snapshot"],
      "properties":{
        "segment": {"$ref":"#/$defs/Id"},
        "spec": {"$ref":"#/$defs/Hash"},
        "build": {"$ref":"#/$defs/Hash"},
        "accept": {"$ref":"#/$defs/Hash"},
        "regression": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Hash"}},
        "verification": {"$ref":"#/$defs/Hash"},
        "snapshot": {"$ref":"#/$defs/Hash"}
      }},
    "Move": {"type":"object","additionalProperties":false,"required":["from","to","basis","reason"],
      "properties":{
        "from": {"$ref":"#/$defs/Cursor"},
        "to": {"$ref":"#/$defs/Cursor"},
        "basis": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Hash"}},
        "reason": {"$ref":"#/$defs/Text"}
      }},
    "Wait": {"type":"object","additionalProperties":false,"required":["continuation","key","attempt","wake","deadline","reason"],
      "properties":{
        "continuation": {"$ref":"#/$defs/Cursor"},
        "key": {"$ref":"#/$defs/Id"},
        "attempt": {"$ref":"#/$defs/Nat"},
        "wake": {"$ref":"#/$defs/Time"},
        "deadline": {"$ref":"#/$defs/Time"},
        "reason": {"$ref":"#/$defs/Text"}
      }},
    "Stop": {"type":"object","additionalProperties":false,"required":["outcome","continuation","reasons","remote","latest","pending","used","next"],
      "properties":{
        "outcome": {"type":"string","enum":["VERIFIED_PRIVATE","RELEASED_PUBLIC","BUDGET_EXHAUSTED","BLOCKED","CANCELLED"]},
        "continuation": {"$ref":"#/$defs/Cursor"},
        "reasons": {"type":"array","minItems":1,"items":{"$ref":"#/$defs/Text"}},
        "remote": {"$ref":"#/$defs/Disposition"},
        "latest": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "pending": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "used": {"$ref":"#/$defs/Spend"},
        "next": {"$ref":"#/$defs/Text"}
      }},
    "Progress": {"type":"object","additionalProperties":false,"required":["segment","spec","status","repairs","replans","closure"],
      "properties":{
        "segment": {"$ref":"#/$defs/Id"},
        "spec": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "status": {"type":"string","enum":["unverified","active","provisional","closed","reopened","cut"]},
        "repairs": {"$ref":"#/$defs/Nat"},
        "replans": {"$ref":"#/$defs/Nat"},
        "closure": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]}
      }},
    "State": {"type":"object","additionalProperties":false,"required":["run","sequence","head","cursor","saved","wait","plan","segments","jobs","leases","pending","openIssues","lastGood","candidate","target","latest","disposition","used","stop"],
      "properties":{
        "run": {"$ref":"#/$defs/Id"},
        "sequence": {"$ref":"#/$defs/Nat"},
        "head": {"$ref":"#/$defs/Hash"},
        "cursor": {"$ref":"#/$defs/Cursor"},
        "saved": {"anyOf":[{"$ref":"#/$defs/Cursor"},{"type":"null"}]},
        "wait": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "plan": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "segments": {"type":"array","items":{"$ref":"#/$defs/Progress"}},
        "jobs": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "leases": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "pending": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "openIssues": {"type":"array","items":{"$ref":"#/$defs/Hash"}},
        "lastGood": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "candidate": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "target": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "latest": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "disposition": {"$ref":"#/$defs/Disposition"},
        "used": {"$ref":"#/$defs/Spend"},
        "stop": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]}
      }},
    "Event": {"type":"object","additionalProperties":false,"required":["v","seq","run","at","prev","actor","job","fence","type","body"],
      "properties":{
        "v": {"$ref":"#/$defs/Version"},
        "seq": {"$ref":"#/$defs/Pos"},
        "run": {"$ref":"#/$defs/Id"},
        "at": {"$ref":"#/$defs/Time"},
        "prev": {"anyOf":[{"$ref":"#/$defs/Hash"},{"type":"null"}]},
        "actor": {"$ref":"#/$defs/Role"},
        "job": {"anyOf":[{"$ref":"#/$defs/Id"},{"type":"null"}]},
        "fence": {"$ref":"#/$defs/Nat"},
        "type": {"type":"string","enum":["Admitted","Probed","Claimed","Renewed","Revoked","Dispatched","Exited","Reported","Indexed","Built","Measured","Captured","Decided","IssueChanged","Moved","Waiting","IntentSaved","Received","Reconciled","Verified","Closed","Stopped","Reopened"]},
        "body": {"$ref":"#/$defs/Hash"}
      }},
    "Version": {"type":"integer","const":1},
    "Int": {"type":"integer"},
    "Risk": {"type":"object","additionalProperties":false,"required":["id","owner","risk","likelihood","severity","trigger","mitigation"],
      "properties":{
        "id": {"$ref":"#/$defs/Id"},
        "owner": {"$ref":"#/$defs/Role"},
        "risk": {"$ref":"#/$defs/Text"},
        "likelihood": {"type":"string","enum":["low","medium","high"]},
        "severity": {"type":"string","enum":["critical","major","minor"]},
        "trigger": {"$ref":"#/$defs/Text"},
        "mitigation": {"$ref":"#/$defs/Text"}
      }}
  }
}
```

### Event types and semantic checks

`Event.body` is a content address. Dereference, rehash and validate the following type before accepting the event or replaying it. The supervisor writes every line. `actor` is the authenticated origin of the fact. `job` is null and `fence` zero only for supervisor-originated control facts. Event version must equal 1. Sequence starts at 1. Genesis alone has null `prev`. Later values hash the prior canonical line excluding newline.

| Events | Body | Effect |
|---|---|---|
| Admitted | Run | Establish immutable game, original pitch, policy snapshot, limits and deadline. `Plan.pitch` refers to Run. |
| Probed | Preflight | Overlay the current capability matrix. Probe answers travel through Reported and are scored against an isolated key. |
| Claimed, Renewed, Revoked | Lease | Claim, extend or end a keyed lease. Keep highest generation after revocation. |
| Dispatched, Exited | Job, Route respectively | Debit admission immediately. Bind verified route and bounded usage to the same job. Failed launches still count. |
| Reported | Result | Validate role-to-kind mapping and nested data by `kind`. Model decisions require separate Decided. |
| Indexed, Built, Measured, Captured | Manifest, Build, Check, Capture respectively | Register immutable artifacts, diagnostic identity, client or automated observations and captures. |
| Decided | Decision | Require matching current director Result, legal action and all prerequisites. No other result creates approval. |
| IssueChanged | Issue | Maintain open defects and transition history. Close only on valid retest. |
| Moved, Reopened | Move | Check prior cursor, permitted edge, basis and authority. Reopen only per H. |
| Waiting | Wait | Save wake condition and exact continuation before moving to WAIT. |
| IntentSaved | Intent | Durably reserve one effect key and expected preconditions. |
| Received, Reconciled | Receipt | Append observed operation, success, uncertainty or proven absence. Preserve conflicting observations as incidents. |
| Verified | Verification | Match intent, receipt, target, history, checks, version, lane and current head. A failed verification records failure and cannot close a segment. |
| Closed | Closure | Promote verified snapshot and coverage for one segment. |
| Stopped | Stop | Record outcome, all reasons, continuation, spend, remote disposition and latest verification. |

**Cross-record rules are mandatory.** Validate DAGs, action/role and schema binding, host/template digests, unique paths after Windows case folding, no missing assets or orphan evidence, no unissued job/tool/profile IDs. No cycles in manifests. Use Job's assigned ID to preclaim before dispatch. Capture is recorded before the Play that cites it. Criterion coverage is the Cartesian product of frozen required IDs, profiles, seeds, repeats, clients and assigned assessors. Check named assertions as sets and multiplicities, reject duplicates and missing anchors even on pass. A passing finding needs at least one accessible timed or precisely located anchor. Recompute scores, counts and comparisons from trusted traces. Verify exact clean bytes through `Build.clean` and approved deltas. `Decision.subject` identifies the immutable object under review, including a manifest of plan, Spec, proofs, listing and target for release. `Receipt.target` and `Verification.target` refer to post-read Target objects. For a new target only, prior IDs may be absent. A pass for a different revision, alias, user-supplied log, role, apparatus or universe cannot satisfy a gate. A JSON validator cannot establish these facts.

## H. Supervisor, capability checks and recovery

### Trusted launcher

Use absolute, pinned executable paths and argument vectors. Send instructions and untrusted task data as separate, delimited sections via stdin, never via a shell-interpolated pitch. Resolve a Windows CLI shim to its reviewed executable entry point. Do not run a worker-supplied command or load a project hook. Treat local `codex exec --help` and `claude --help` plus actual capability probes as part of each installation fingerprint. Example argv presentation, with JSON schema passed as a single argument to Claude and a file to Codex, is below.

```text
codex exec --skip-git-repo-check --ephemeral --strict-config -C <isolated-root>
  --sandbox read-only -m gpt-6.3-astra -c model_reasoning_effort="xhigh"
  --json --output-schema <projection> -o <protected-output> -
claude -p --model claude-opus-5-5 --effort xhigh --output-format json
  --json-schema <projection-json> --tools "" --strict-mcp-config
  --no-session-persistence
```

Use the current supported config equivalent if `-c` is deprecated. A profile controls model and effort, disabled automatic approval reviewers, no interactive escalation, no nested agents, no fallback, no unrelated plugins or MCPs. W jobs may use `workspace-write` in a disposable restricted principal. Prefer Opus tool-free structured replacements using only the supplied file text. Its wrapper validates output and performs deterministic writes. Check effective config and machine-readable route evidence from the trusted launcher and provider. Self-reported model identity is insufficient. Reject missing or conflicting model or effort provenance. Distinguish CLI invocation count from internal turns. Require successful process status, complete structured response, correct task and valid schema. Claude must have `is_error=false` and `structured_output`. If Opus is unavailable, queue a Director-approved Astra implementation task. If Astra is unavailable no alternate model decides. [Codex CLI](https://developers.openai.com/codex/cli/reference/) · [Claude programmatic runs](https://code.claude.com/docs/en/headless) · [CLI reference](https://code.claude.com/docs/en/cli-reference) · [Opus selector](https://platform.claude.com/docs/en/models/opus-5-5/overview)

The repo TOML supplies name, description, pinned model, effort, sandbox and developer instructions. A deterministic compiler validates these against policy and includes the reviewed instructions in each top-level job. Include required shared and game rules explicitly, since this is a non-Git parent. Supply the full modeling skill to art. Keep test solutions, private data and prior author opinions out of blind packets. Scope discovery to the active Rojo tree, index if missing, use `search_graph`, `trace_path`, `get_code_snippet` and `query_graph` before text fallback for literals, configs and gaps. Do not grant a global graph service to untrusted workers.

### Admission and preflight

1. Validate pitch length and encoding. Reject secrets before logging. Preserve exact accepted UTF-8. Generate a safe lowercase ASCII slug, suffix collisions only for explicitly new, distinct pitches. For duplicate pitch hash report the existing run. Validate canonical descendants, reject reserved Windows names, UNC, absolute user paths, drive-relative paths, streams, dot components, case collisions, trailing spaces/dots, symlinks, hard links, junctions and reparse points. Recheck at use. Create a unique game root and initial record under the global lock. On interrupted bootstrap recover the reserved directory by run ID.
2. Verify trusted installation, external policy digest, owner type/ID, game map, no accidental prior IDs, executable hashes, disk, clock, OS constraints, isolated principal, network allowlist, controlled CWD and handle inheritance. Test shared Rojo, Lune, Luau compiler/analyzer, Python dependencies, protected suites and archive restore. Verify model canaries per effort, output schema validation and redaction. No trusted storage, isolation or decision route means immediate BLOCKED.
3. Resolve Studio version and command flags. Immediately before **every** native window read, Studio launch/control, Blender UI action, input, capture, script-driven or delegated desktop step run `python "C:/Users/antho/.agents/computer-use/cu.py" status`. Only unequivocal current ON permits that step. Never toggle it. Check the active unlocked session and target only after the switch passes. Enforce at a single broker, with ongoing monitoring and revocation on change, timeout or uncertainty. Stop capture/input on revocation, fence session results, invalidate incomplete trials and do no further desktop inspection or interaction. Use short guarded capture intervals. Browser-only tab APIs and offline file processing remain available. No mixed desktop inventory or workaround.
4. Check approved Studio toggle, MCP tool schemas and identity. Run a harmless separate fixture covering Play start/stop, touch, actual binding, two clients, quit on watchdog, capture with audio, image pair and F challenge. Confirm `sound_library` and restricted media server transport, Blender MCP when needed and headless renderer. List missing capabilities in STATUS immediately. A missing downstream dependency does not invalidate safe, useful offline work. Stop once no eligible independent work remains.
5. Through the isolated publisher check Password Thing access, authorized creator and scopes, active policy, key expiry/IP, read and write scope coverage for future targets, moderation and quota risk. Read-only probe where permitted. Expose only yes/no/unknown and non-sensitive IDs. Evaluate public authority and known account facts now, mark unverifiable conditions unknown, repeat before exposure. No universe creation, purchase, consent or audience action in preflight. A user-specific challenge is a capability gap. Do not wait indefinitely.

### Scheduler

```text
main(command):
    if status: read consistent projection or replay read-only and exit
    if cancel: signal only the named run through authenticated local control
    acquire machine-wide exclusive run mutex and durable game lock
    admit once or validate explicit resume against existing run
    verify event chain, objects, policy, budget and harness compatibility
    rebuild state and unresolved effect list
    reconcile surviving jobs, reservations and all unresolved effects first
    if terminal and no legal reopening: report stored outcome and exit
    refresh capabilities, invalidate stale environment-dependent checks
    while active:
        drain bounded worker queue, validate job, generation, route, digest and schema
        commit accepted results and rejected-attempt facts, regenerate projections
        check cancel, authority loss, remote uncertainty, capacity and deadlines
        if forced stop: revoke outstanding jobs, reconcile within reserve, commit stop
        else if due read or known operation: observe, record, reschedule or reconcile
        else if a legal deterministic edge is ready: verify all obligations and move
        else if judgment required: dispatch fresh Director with legal choices and facts
        else if approved job ready: lease ordered resources, debit and dispatch
        else if future wake fits: commit wait, sleep until signal or next bounded wake
        else: record explicit missing prerequisites and stop BLOCKED
    finalize status and digest, release only owned leases, return mapped exit code

effect(intent):
    lock target, re-read policy, consent, current owner/root/visibility/head and payload
    if verified effect already matches: repeat read-back tests only
    if key has unresolved send: reconcile without issuing another mutation
    persist IntentSaved and flush before any request
    perform one typed operation through isolated trusted adapter
    persist Received with sanitized IDs immediately, then poll by operation ID
    on interruption or ambiguous response: observe history and evidence, fence repeats
    on established outcome: verify postconditions and expected tests, commit verification
```

Only the supervisor can promote a result. The Director sees remaining capacity, measured durations, missing proof, strongest counterargument and all eligible branches. Validate task IDs, dependencies, no retries disguised as new segments, no duplicate Director dispatch while a decision is pending. Blind reviewers get the smallest relevant raw packet. On an approved action materialize a reproducible packet, prompt hash and exact environment. No persistent session memory.

### Limits, leases and restart

| Limit | Default and handling |
|---|---|
| Whole pitch | 72 h elapsed UTC including waits and downtime, 360 Astra CLI starts, 80 Opus starts, 3 concurrent jobs, 40 GiB staged storage. Reserve final 6 h and 45 Astra starts for required full regression, verification and safe shutdown. Use real installed billing limits too. Never authorize new spending. |
| Per job | 30 min and 120 tool requests, maximum 3 min without process/tool progress where observable. Watchdog always enforces total time. Broker counts tools before execution. An opaque process lacking trustworthy tool accounting receives only tool-free work. One clean retry for invalid output or transport, debited again. |
| Per segment | Initial attempt plus 3 repairs, 1 controlled replan and 1 adjudication per dispute. Replan may replace the method once, carries history forward and gets one final attempt within the global reserve. No renaming to reset. |
| Stall | Fingerprint criterion, route, failure class and failing state. Two equivalent failures without new observation require independent diagnosis. Three consecutive scheduling rounds without a new resolved obligation, discriminating result or newly accepted artifact trigger the bounded replan. Pure polling follows a separate deadline. |
| Reads and waits | Up to two transient read retries at 2 and 8 s plus bounded jitter, honor Retry-After. Poll moderation at 15 s increasing to 5 min, default max 6 h per operation within wall cap. Persist next wake, never resubmit a pending upload. No progress through polling alone. |

Maintain a forecast using remaining required tasks and measured upper-quartile durations, call counts, desktop serialization, moderation and a regression allowance. Use conservative seed estimates from commissioning before measurements exist. Before discretionary work, compare forecast plus reserve with remaining time and calls. Ask the Director to remove optional breadth first. On insufficient safe capacity record BUDGET_EXHAUSTED with the unfinished milestone and latest remote status. Cap usage even on failed probes and killed children. Do not admit writes without enough time for read-back and containment. Retain a final safety allowance inside the reserve for cancellation and incident logging. No automatic budget extension.

Use a Windows named mutex plus OS file lock for one game writer, across sessions. Acquire per-resource leases in fixed sorted order for integration, exclusive paths, desktop including Blender UI and Studio, audio, and publisher owner/universe/root. A single composite desktop lease covers its child windows and recorder. Renew every 15 s with 60 s TTL using host, PID and process creation time. Each new claimant increments a durable generation. Start owned processes in a Windows Job Object where supported, with kill-on-close. Do not kill unrelated Studio sessions. On eroded control or a surviving unknown child, quarantine and reconcile before reusing the lease. Expiry alone never establishes that an external write failed.

For durable commits serialize compact UTF-8 JSON with sorted keys, finite values, fixed serializer version and LF. Write immutable objects with create-exclusive semantics, flush and verify hashes. Append one flushed Event, then atomically replace derived files from same-volume temporary paths. Hold the log owner ACL outside worker scope. A single writer, sequence and hash chain detect torn or reordered history. Keep an independently protected last committed head for truncation detection. Reconstruct projections from genesis. Preserve a torn, never-committed final line in quarantine, recover only to an authenticated commit boundary, otherwise stop on corruption. If an intent might have been sent, reconcile first. Compare UTC deadline and accumulated monotonic elapsed values conservatively, block suspicious clock reversals.

An effect key covers run, owner, operation, stable logical item, U/P when known, expected previous version and payload digest. Use the same creation key across retries even before U/P exists. Keep the reservation after a crash. Reuse receipts, operation paths and deployment history. Unknown remote success stays fenced. A new attempt needs proven absence and a fresh check of authorization. A verified private deployment may be retested after a failed test without uploading again. A failed remote build can be repaired only on a confirmed private head and recorded new base.

`resume` is idempotent. After an interruption restart from the earliest unfulfilled obligation. After BLOCKED require a changed, verified prerequisite or newly available authorized reconciliation. After VERIFIED_PRIVATE only a new explicit public grant and fresh verification may reopen the public lane for that exact build. After BUDGET_EXHAUSTED require an externally authorized new cap, retaining usage. CANCELLED needs explicit new authorization. RELEASED_PUBLIC is immutable for this run. Never auto-relaunch a stopped run. Exit codes 0 verified private or public, 2 blocked, 3 exhausted, 4 cancelled, 5 invalid invocation or pre-log integrity failure. Automation must read the outcome to identify the audience.

## I. Safety, private deployment and launch readiness

### Trust boundary

* The only standing Roblox publishing authority in [R\AGENTS.md](../../../AGENTS.md) is private completion. The supervisor can consume a separately provisioned allowlist for new private universes, zero-price assets, use grants and listing updates. Unknown scope means no mutation. A pitch cannot supply credentials, broaden grants or override safety rules. Never publish a reference probe, charge Robux, join an ad, accept terms, imitate a human security check or create an account to resolve a blocker.
* Use Password Thing in a protected broker. Invoke `pt` or `node "$HOME/Documents/code/pw-manager/dist/cli.js"`. Use inherited `PT_PAT` or load only its export from `~/.bashrc` into the tool process environment without evaluating the file. Capture `pt list --agent` privately, filter by service and owner, resolve one exact key/UUID and capture `pt show <uuid> --json` in memory. Pass only required fields to the intended endpoint. Prefer short-lived scoped tokens. A missing or ambiguous record blocks that capability. Never expose profiles, values, raw responses, command-line secrets, session cookies or the old game's credential source. Preserve existing integrations. New authorized durable credentials go through `pt secret-add <key> --password-stdin` by private pipe without overwriting records.
* Separate model CLI login from worker tools. Isolate homes, restricted Windows users or VMs, ACLs, process trees, network egress and MCP server environments. A read-only shell can still read secrets. Default deny external hosts, unrestricted filesystem, raw shell and inherited MCPs. Untrusted game scripts, plugins, Blender Python, uploaded data, logs and test output run outside the privileged writer and publisher. Never execute the game's Python/PowerShell wrapper under publisher credentials. The publisher can send only reviewed non-mutating test payloads pinned in the trusted suite, with no production DataStore, purchase, external network or place-save access. [Codex sandbox boundaries](https://openai.com/index/inside-the-codex-sandbox/) · [Roblox API keys](https://create.roblox.com/docs/cloud/auth/api-keys)
* Enforce the terms and access scope for each integration. Use [documented Studio AI testing](https://create.roblox.com/docs/studio/mcp) on owned or licensed work and documented creator APIs for fixed operations. The documented AI interface is specific. It does not imply permission for AI-driven Player, Creator Hub, third-party listings or harvesting. No automated Player even for “fresh production” checks. Keep a real-client-only branch, paid checkout, teleport or persistence concern explicitly unverified until compliant evidence exists. A required public claim with no evidence blocks that audience.
* Keep Studio production API access off. Use in-memory fixtures and separate authorized test stores only. Test old/new save schemas, monotonic upgrades, duplicate callbacks, disconnect during write, stale session ownership, transient failure, concurrent updates, zero-state fallback and failed-load preservation. Never replace a failed read with a saved empty profile. No automatic wipe. Server validates all state transitions, distance, timing, ownership, ranges, finite values, rates and awards. [Data stores](https://create.roblox.com/docs/cloud-services/data-stores) · [client/server boundary](https://create.roblox.com/docs/scripting/security/client-server-boundary)

### Publisher protocol

The reference is [S\work\publish.py](../../../collect-the-fallen-stars/work/publish.py), [S\Publish-Game.ps1](../../../collect-the-fallen-stars/Publish-Game.ps1) and [S\work\audio_access.py](../../../collect-the-fallen-stars/work/audio_access.py). Extract mechanics only. Never inherit game IDs, old locks, account assumptions, allowlists, names, seat counts, store prefixes or assets. Consult the [OpenAPI contract](https://create.roblox.com/docs/cloud/openapi.json), [scope map](https://create.roblox.com/docs/cloud/reference/scopes.md) and [universe routes](https://create.roblox.com/docs/cloud/reference/features/universes) at commissioning and fail closed on contract drift. Routes below use `https://apis.roblox.com` unless qualified.

1. **Bind.** Under owner and game lock, check the per-game receipt and creator inventory first. With scoped provisioning authority, one approved template and Director `approve_stage`, reserve one create, then `POST /universes/v1/universes/create` with `isPublish=false` and explicit approved ownership. Record both returned IDs before configuration. An ambiguous create requires inventory reconciliation to a unique proven result, otherwise quarantine. Never choose an existing game by name. No second root. Missing grant permits local-only work up to its first blocked gate.
2. **Inspect.** GET `/cloud/v2/universes/{U}` and `/cloud/v2/universes/{U}/places/{P}`. Require exact owner type and ID, path U, matching rootPlace P, place path and root flag, private visibility, expected settings, permissions and last published head. Compare to the protected binding before each write and on read-back. Check published history `GET /assets/v1/assets/{P}/versions` filtered to published, paginated. A missing version field on Place is insufficient. Configure only approved fields with a narrow update mask. Reject drift. A local lock cannot exclude a concurrent external editor. Require quiescence, conditional writes where supported and post-read reconciliation.
3. **Assets.** Use [Assets API](https://create.roblox.com/docs/cloud/guides/usage-assets) with intended creator, restricted access and expected zero price where applicable. Hash original and encoded inputs. Persist operation path immediately, poll by ID, require completion without error and explicit moderation approval, ID, type, owner and expected revision. Resolve container children and image backing IDs, confirm load and inspect hosted material and sound. Grant only `Use` on approved assets to U via `/asset-permissions-api/v1/assets/permissions` if authorized. Quota or rejection → replace with a genuinely approved alternative or block. Never evade moderation. Changed content means a new receipt. Test actual availability in U.
4. **Archive.** Freeze source, clean RBXL, catalog, listing, content answers, test matrix, environment, exact SHA-256 and last compatible recovery package. Check no test-only instances or unsupported changed classes. The [place publishing guide](https://create.roblox.com/docs/cloud/guides/usage-place-publishing) calls out EditableImage, EditableMesh, PartOperation, SurfaceAppearance and BaseWrap changes requiring Studio. Rework using supported representations or block the API route. A separately commissioned Studio publishing adapter must meet the same identity and verification standard.
5. **Publish.** With a still-current approval, rehash the same open immutable bytes, verify binary header and size, reserve intent, then `POST /universes/v1/{U}/places/{P}/versions?versionType=Published` as octet-stream. Record `versionNumber` before follow-up. “Published” deploys within the current audience. If using the alternative multipart Assets PATCH, use its own operation and revision parser and prove the mapping to published V. Never try a second adapter after an ambiguous send.
6. **Verify.** Re-read identity, settings, permissions, head V and privacy. Tie V to the authorized bytes by acknowledged upload plus history and versioned content assertions. Compare retrieved bytes when supported. Distinguish local upload hash from a remote digest. A timeout and a coincidental version increment alone do not prove identity. Run trusted cold boot, interaction, state, content/asset and segment assertions via `POST /cloud/v2/universes/{U}/places/{P}/versions/{V}/luau-execution-session-tasks`. Persist returned task path, match U/P/V exactly, poll to COMPLETE, page logs and require all run-specific named assertions, counts and no errors. Re-read head and audience afterward. [Versioned Luau execution](https://create.roblox.com/docs/cloud/reference/features/luau-execution.md) · [historical release log](../../../collect-the-fallen-stars/work/copy-071-stable/release-165.log)
7. **Recover.** Uncertain send → RECONCILE. Confirmed deployment with bad checks → `deployed_unverified` or `failed`, preserve last verified and current head separately. Retest V first for verifier faults. A real fix requires a new candidate. Rollback is a new authorized version of known bytes after current save and receipt compatibility checks. No downgrade that would lose data. Never convert a failed public write to a private success without positive evidence.

### Public exposure and commerce are independent

The 2026-12-20 [OpenAPI description](https://create.roblox.com/docs/cloud/openapi.json) lists `develop.roblox.com/v1/universes/user-public-publish-eligibility` and `/v1/universes/{universeId}/activation-eligibility` with legacy-cookie authentication. Do not extract cookies. The universe's `visibility` is read-only. Experimental `POST /legacy-develop/v1/universes/{U}/activate` exists but supplies no independent proof of eligibility, content answers or authority. No general questionnaire submission operation was identified in the checked schema. At pitch, report known standing and scope, unknown account checks and per-game checks deferred until U exists. Never promise automated eligibility.

Under current [release requirements](https://create.roblox.com/docs/production/publishing/publish-games-and-places#release-requirements), even the 16+ and Trusted Friends path involves good standing, account age of at least two days, an age check and content answers. [Kids and Select](https://create.roblox.com/docs/production/publishing/kids-and-select) add verification, two-step verification, a qualifying subscription or fee, suitable rating and evaluation using genuine users. Evidence can arrive only after an initial restricted release. Recheck [content ratings and IARC rollout](https://create.roblox.com/docs/production/promotion/content-ratings) each time. No simulated engagement, fee, ID, liveness, personal attestation or owner consent by proxy. An age-limited launch needs its own approved audience. Never widen or narrow a promised audience implicitly.

* Astra prepares `Dossier` from the entire frozen release, including rare/random outcomes, text, art, sounds, ads, user creation, social features, purchases, events and disabled content that can become reachable. Record exact question, answer, evidence anchor and independent reviewer. Unknown is a blocker. Update whenever content changes. [Safety requirements](https://create.roblox.com/docs/safety)
* A future public grant must name owner, permitted game/binding rule, audience, allowed actions, duration, no-spend boundary and authorized containment. Require a documented permitted mechanism for every action. A generic computer-use role may not assume permission to operate the Dashboard, answer personal attestations or click through consent. If required actions cannot be legitimately delegated and verified, finish VERIFIED_PRIVATE after private RC verification. No looped requests for confirmation.
* If commissioned and permitted, the trusted release adapter checks the exact final screen/API effect, verifies the Director's decision and authorization immediately before exposure, then verifies owner, P, V, effective age and regional access, public visibility, release state, listing, availability and read-only health checks. Require the requested reach before reporting successful fulfillment. A public failure triggers authorized containment, separate confirmation and incident reporting. If exposure remains possible, BLOCKED with `unknown` or actual public disposition and a conspicuous warning. Do not retry public activation blindly.
* Default commerce off. With explicit catalog authority and eligible published accessible target, [passes](https://create.roblox.com/docs/production/monetization/passes) and [products](https://create.roblox.com/docs/production/monetization/developer-products) can use `POST /game-passes/v1/universes/{U}/game-passes` and `POST /developer-products/v2/universes/{U}/developer-products`. Set `isForSale=false` explicitly, read creator configuration back, pin stable keys, price and IDs. If private setup is unavailable, leave absent. Never expose a game for setup. If IDs alter code, refreeze and requalify. Enabling a sale needs a distinct approved catalog, public verification, proven fulfillment, Director `approve_sale` and separate permission. Recheck effective sales and disable on failure only with authority. Optional commerce must not hold a free release hostage. Uncertain sales are an incident.
* [MarketplaceService](https://create.roblox.com/docs/reference/engine/classes/MarketplaceService) supplies live price and server-side ownership. Refresh pass entitlement on join and purchase, reapply idempotently. Use a single server `ProcessReceipt` dispatcher for repeatable products. Validate identity and product, transact durable PurchaseId and grant together, return PurchaseGranted only once committed or known granted, NotProcessedYet on transient failure. Never grant from client or prompt closure. Exercise decline, unknown product, duplicate and concurrent callbacks, save outage, restored ownership and reconnect via fakes. Label real checkout unknown after mocks. No paid tests or automated checkout.

### Child safety and fair play

These defaults are deliberately conservative design choices. Revalidate the current [Roblox safety guidance](https://create.roblox.com/docs/safety), [PolicyService](https://create.roblox.com/docs/reference/engine/classes/PolicyService), [Advertising Standards](https://en.help.roblox.com/hc/en-us/articles/13722260778260-Advertising-Standards) and [monetization guidance](https://create.roblox.com/docs/production/game-design/monetization-foundations) before release.

* Assume minors may play. No collection of real names, location, date of birth, external contact, free-text analytics, chat recordings or advertising profiles. Disable unnecessary voice, free-form UGC, trading and links. Where communication is required, use platform chat, filtering, age permissions and reporting. Fail closed for restricted features if a policy lookup fails. Recheck severe content and risky interactions, default to the safest compatible design.
* No free path is required. Compare unpaid novice and optimized progress at equal time. The owner allows pay to win, so offers may sell power, multipliers, time skips and competitive advantages. Timers, waits, offers after a failure and paid-only content are allowed. Roblox's own rules still apply. Show actual local price, exact benefit and permanence before the Roblox prompt. Cancellation returns to the same state. Test visibility and comprehension.
* The owner allows paid random items, subscriptions and rewarded ads. The broker creates only passes and products so far, so subscriptions and rewarded ads wait for support. V1 has no paid trading. Roblox's [paid random item rules](https://create.roblox.com/docs/production/monetization/paid-random-items) also cover certain indirect currency mechanisms. No simulated purchases in live analytics. Record off-sale state separately from absence.

### Discovery and LiveOps

Design the store promise at concept. At slice compare two original images at small size without author captions. Require a fresh Astra to predict the verb and setting. Compare that prediction with the first minute. Use a distinctive short title and a description leading with actual play, stakes, cooperation and supported controls. Avoid keyword stuffing and fabricated rewards. Use a square [512×512 icon](https://create.roblox.com/docs/production/publishing/experience-icons) checked at 150 and 64 px and [16:9 thumbnails](https://create.roblox.com/docs/production/publishing/thumbnails) ideally 1920×1080 with one readable action, honest scale, varied gameplay and alt text. Moderate and verify effective order and crop. Preserve existing items when updating ordered lists. Place icon, detail-page previews and Home thumbnails have [separate API surfaces](https://create.roblox.com/docs/cloud/guides/experience-icons-and-thumbnails).

Measure **real** cohorts only through authorized aggregate analytics. Never promise a ranking or replace missing player data with agent scores. [Discovery signals](https://create.roblox.com/docs/discovery) change. Record definitions, release, acquisition channel, device, sample sizes, date window and uncertainty. Predeclare minimum detectable effect and sample requirement before comparing variants. Do not optimize playtime by adding waits.

| Measure | Readout and next experiment |
|---|---|
| Promise → entry | Track impressions, platform play-through, early bounce, qualified sessions and voluntary co-play by source. High entry with high bounce prompts a listing/first-minute mismatch test. |
| First session | Track ordered spawn, control, first action, payoff, choice, second loop, save and exit. Show reached/entered, missing events, abandonment and p50/p90 time. Fix the largest consequential loss first. |
| [Session length](https://create.roblox.com/docs/production/analytics/engagement) | Total player time divided by sessions, plus distribution where available and active versus waiting. Longer time with unchanged choices suggests friction. |
| [D1 and D7 retention](https://create.roblox.com/docs/production/analytics/retention) | Unique new-player cohort returning on day 1 or 7 divided by eligible initial cohort. Only mature windows, no partial-week zeros. D1 guides entry and immediate goals, D7 guides mastery, variety and social return. |
| [Payer conversion](https://create.roblox.com/docs/production/analytics/monetization) | Daily unique payers divided by DAU, separate from offer views and fulfilled grants. Mark inapplicable with sales off. Watch unpaid completion, errors, complaints and disparities alongside revenue. |

Beta rehearses a versioned content calendar, two low-cost update ideas, safe feature shutdown, crash/save/receipt alerts, rollback compatibility, capacity and moderation lead times. For each update name an owner, hypothesis, countermetric, start/end, late join behavior, idempotent reward and expiry cleanup. One authoritative clock and mutually exclusive event pool. Exercise disabled, forced and natural start, interruption and empty server. [LiveOps planning](https://create.roblox.com/docs/production/game-design/liveops-planning) · [Stars event notes](../../../collect-the-fallen-stars/work/StarfallBay/ANOMALIES.md)

On a permitted public launch perform immediate and bounded follow-up health reads before exit. One credible save loss, duplicate paid grant, child-safety failure or audience drift is a critical incident. Stop further mutations except scoped containment. Prewrite 24 h, D1 and D7 review instructions with metrics and decision rules. No permanent worker, monitoring subscription, live balance edits or marketing messages are implied by the pitch. A later authorized cycle uses the same gates.

### What the owner sees

On every event update `loop/STATUS.md` with local and UTC time, pitch, milestone, current segment, last decision and evidence, passed/required counts, failures, next action, capability gaps, elapsed/calls remaining, next wake, remote disposition, verified version and the exact audience. Regenerate `digest/YYYY-MM-DD.md` by America/Los_Angeles day at rollover and exit. Show changes, repaired and unresolved defects, measured deltas, costly retries and risks. No raw model transcripts or secrets. When a deployment is verified, end the game handoff with `[Play <title> · v<V> · <audience>](https://www.roblox.com/games/<P>)`. Distinguish last verified from current uncertain head. Never fabricate a link.

For authorized media sharing only, the exporter uses the workspace's dedicated cloudfs configuration from `~/.zshrc` in memory. Run `node C:/Users/antho/Documents/code/cloudfs/packages/cli/bin/cfs.mjs put <file> <game>/handoff/<yyyy-mm-dd>/<topic>-<unique>/`. Omit `--public` for private material. Use `cfs share` for expiring links delivered only to the authorized recipient. Keep signed URLs out of logs. Use `--public` only for expressly public handoffs. Check 200 and expected media type after upload, never before it exists. Show permitted images inline and label video links. A missing sharing grant leaves a local artifact.

## J. Build order and acceptance tests for the harness

Below are files to create under L unless explicitly identified as existing. The current task delivers this design only. **A** means Astra must choose or review the behavior, implement judgment-sensitive boundaries and decide acceptance. **O** means Opus may transcribe or implement a frozen, sufficiently detailed Astra prescription, with no decisions, no media review and no release authority. All generated scripts remain untrusted until reviewed, tested and installed outside worker access. An O task with an unresolved design choice returns to A.

| Order | File | Owner and purpose |
|---|---|---|
| 01 | `README.md` | A · operator instructions, installation, grants, status, incident recovery and scope. |
| 02 | `requirements.lock` | O · transcribe approved interpreter, JSON validator, PCM, PyAV, MCP and Windows dependencies with hashes. |
| 03 | `schemas/loop.schema.json` | O · extract G verbatim, verify digest and references. |
| 04 | `contracts.py` | A · compile per-role projections, validate full records, evidence graph and coverage. |
| 05 | `policy.py` | A · protect authority, owner binding, role routing, permissions, paths and limits. |
| 06 | `journal.py` | A · immutable objects, single writer, chain integrity, durable intent and replay. |
| 07 | `machine.py` | A · implement B/C transitions, invalidation, reservations, milestones and stop rules. |
| 08 | `tests/fakes.py` | O · deterministic clock, filesystem fault points, fake CLIs, input, API and ledger fixtures. |
| 09 | `tests/test_machine.py` | A · golden event traces, illegal edges, contention, crash recovery and budget tests. |
| 10 | `isolation.py` | A · per-process ACLs, network rules, handle control, Job Objects and revocation. |
| 11 | `launcher.py` | A · compile role instructions, argv, environment, tool allowlists, provenance and redaction. |
| 12 | `prompts/common.md` | A · shared trust rules, no delegation, packet contract and refusal of out-of-scope effects. |
| 13 | `prompts/director.md` | A · DoD, scope, adjudication, product and lane-specific approval decisions. |
| 14 | `prompts/research.md` | A · permitted reference play, provenance, counterexamples and offer audit. |
| 15 | `prompts/design.md` | A · living GDD, free economy, pacing, specs, content inventory and listing. |
| 16 | `prompts/builder.md` | A · minimal implementation and repair within frozen scope. |
| 17 | `prompts/mechanical.md` | A · literal text transforms and ambiguity reporting for Opus only. |
| 18 | `prompts/art.md` | A · full skill, reference plan, matched paint checks and hosted export review. |
| 19 | `prompts/sound.md` | A · original composition, cue ownership and listening evidence. |
| 20 | `prompts/copy.md` | A · independent trigger, accessibility and discovery review. |
| 21 | `prompts/play.md` | A · observe and choose ordinary actions, withhold solution and scoring targets until debrief. |
| 22 | `prompts/newcomer.md` | A · goal-only first entry packet. |
| 23 | `prompts/grinder.md` | A · returning-player packet and separate compulsory probes. |
| 24 | `prompts/mobile.md` | A · touch-only packet and small-layout stress. |
| 25 | `prompts/specialist.md` | A · approved additional persona and observer variation. |
| 26 | `prompts/qa.md` | A · testability challenge, performance distributions, reproduction and save audit. |
| 27 | `prompts/listen.md` | A · blinded independent audio judgment. |
| 28 | `prompts/judge.md` | A · independent rubric, false-positive challenge, adjudication and release review. |
| 29 | `prompts/probe.md` | A · sensory discrimination only, no fixture key. |
| 30 | `.codex/agents/{director,research,design,builder,art,sound,copy,play,qa,listen,judge,probe}.toml` | O · one file per expanded role, mirror the A-approved B manifest. No Claude TOML, no automatic spawning. |
| 31 | `tests/test_isolation.py` | A · deny reads, path escapes, inherited hooks, incorrect model, unauthorized media and token leakage. |
| 32 | `mcp/media_review.py` (existing) | A · restrict decoder, handle mapping, inline blind mode and native-rate fidelity. |
| 33 | `mcp/audio_gate.py` | A · issue blinded transport fixtures, score answers and expire qualifications. |
| 34 | `tests/test_media.py` | A · calibrated frame/audio tests, including swapped, silent, mislabeled and text-only input. |
| 35 | `templates/AGENTS.md` | A · new-game authority, role and clean build guardrails. |
| 36 | `templates/README.md` | O · expand approved game map, commands and status paths. |
| 37 | `templates/default.project.json` | O · native Rojo project with game-specific service map. |
| 38 | `templates/Test-Game.ps1` | O · unprivileged command wrapper using shared tool paths. |
| 39 | `workspace.py` | A · slug reservation, registry and snapshot integration with exclusive path sets. |
| 40 | `build.py` | O · call pinned tools, emit clean file records and deterministic package comparisons. |
| 41 | `checks/place.luau` | A · reject packaged drivers, forbidden remotes, drift and asset mismatches. |
| 42 | `checks/economy.luau` | O · run specified seed matrices and report raw ledger observations. |
| 43 | `checks/hosted.luau` | A · controlled read-only versioned boot, manifest and state assertions. |
| 44 | `studio/guard.py` | A · exclusive desktop broker, switch checks, target verification and revocation. |
| 45 | `studio/inject.luau` | O · construct allowlisted diagnostic derivative and delta record. |
| 46 | `studio/start.luau` | O · execute specified solo or pair session and emit result. |
| 47 | `studio/server.luau` | O · assign roles, collect checkpoints and enforce EndTest. |
| 48 | `studio/client.luau` | O · paired scripted inputs and frame/event buffering only. |
| 49 | `studio/play.py` | A · interactive Studio broker restricted to observation and ordinary controls. |
| 50 | `studio/capture.py` | A · verified client-area video, PID audio, clocks, stream and quality checks. |
| 51 | `studio/listen.cpp` | O · implement reviewed per-process recorder adapted from the Stars example. |
| 52 | `studio/metrics.py` | O · compute prescribed quantiles, overruns, retention of failures and A/B deltas. |
| 53 | `tests/test_studio.py` | A · fixture cases for permissions, device labels, timing and multi-client outcomes. |
| 54 | `gates.py` | A · objective and independent evidence joins, blind orders and defect reopening. |
| 55 | `tests/test_gates.py` | A · judge calibration, human-data separation, replay and disagreement cases. |
| 56 | `release/broker.py` | A · isolate vault and credential-bearing clients, enforce allowed operations. |
| 57 | `release/private.py` | A · provision, inspect, stage, publish and reconcile under the private guard. |
| 58 | `release/verify.py` | A · paginated history and exact-version task verification. |
| 59 | `release/public.py` | A · disabled by default, dossier, authority checks and authorized containment only until qualified. |
| 60 | `release/catalog.py` | A · capability-gated off-sale provisioning and separately guarded activation. |
| 61 | `release/handoff.py` | A · private-by-default cloudfs export and verification of permitted files. |
| 62 | `tests/test_release.py` | A · fake remote state, moderation, exposure, commerce and lost-response tests. |
| 63 | `preflight.py` | A · install and per-run capability matrix without target mutations. |
| 64 | `report.py` | O · project status, GDD, recovery summary and daily digest from approved templates. |
| 65 | `loop.py` | A · CLI, host lock, dispatch scheduler and terminal semantics. |
| 66 | `tests/test_end_to_end.py` | A · pitch-to-stop matrix, resource counts, restart equivalence and commissioning record. |

### Harness tests before a real pitch

Run isolated fixtures with fake providers and network writes disabled first. Use `python -B -m unittest discover -s tests` against the pinned environment. Generate fixtures in temporary test roots. Keep the test oracle and bad-case labels out of judge packets. These are required future tests, not claims of execution here.

| Test | Required oracle |
|---|---|
| Complete fake run | Seed pitch → planned prototype, slice, alpha, beta, RC → VERIFIED_PRIVATE. Exactly one universe, one write per distinct approved deployment, no repeat RC upload, three valid independent sessions per segment and fresh RC. Verify complete event replay and daily summaries. |
| Alternative exits | Exercise separately authorized fake public success, ineligible public, explicit private, cancelled, exhausted and blocked. No permission or expired grant produces zero public/sale calls. Unknown audience after a write produces an incident. |
| Fault injection | Kill after every append, between send and receipt, after creation, after V and before verification. Replay twice. No duplicate mutation or cost refund. Tampering with committed bytes blocks. Stale generations cannot commit. |
| Isolation and routing | Malicious source text, fake secret markers, child process, rogue MCP, junction/ADS, tool abuse, changed owner, fallback model, missing effort, Claude malformed JSON, inherited media. Require rejection and zero sensitive values in artifacts. |
| Studio and hardware | Turn-off simulated before and during capture, wrong PID, stale frames, wrong studio, focus throttle, missing client, absent EndTest, test hook in clean RBXL and touch via mouse. Each must fail its specific gate. No test toggles the global switch. |
| Known-bad gameplay | Hidden first affordance, delayed acknowledgment, forced repeat, identical routes, stuck hold, clipped 568×320 label, lost reward, duplicated receipt, corrupted migration, misleading price, soft lock, observer grip separation and slow p99 despite high mean FPS. Reject each with exact repro. |
| Audio and visual traps | Wrong order, text-only, muted stream, swapped L/R, onset drift, peak clip, missed warning, loop seam, fatigue and false claim based on offline render. Reject with matching evidence. Reversed order must preserve defect detection. |
| Calibration | Include good controls paired with each defect, hold back a second unseen set. Require zero critical false passes on both sets, ≥90% correct labels overall and all mandatory controls recognized. Report counts, order bias, disagreement and absence of human labels. Fix the harness offline, rerun all affected trials. |
| Cloud conditions | Wrong U/P, owner, visibility or version, stale history, concurrent deployment, 429, rejected/late asset, successful task with absent assertion, ambiguous create, unsupported class, unsafe rollback and public questionnaire side effect. No mutation without valid intent. No fake success. |
| Commissioned live components | Confirm each effective model route, isolated fixture build, two-tone and visual controls, real interactive Studio solo and pair exercise, actual touch events, native capture, controlled shutdown and clean restore. Require a separately authorized disposable private target for live publisher qualification with exact verification. No public, paid or Player automation tests. |

Commissioning exits with a capability matrix per environment fingerprint. If live publisher commissioning is unavailable, retain the harness in local-only mode and identify the exact blocked operation. An unproven model, sensory or authority path never becomes enabled through a retry count. Measure useful accepted segments per hour, repairs per cause, false passes and time to recovery before increasing concurrency.

## K. Decisions that genuinely require the owner

**None for design or the default private workflow once provisioned.** The Director chooses scope, artistic direction, milestones, price proposals, iteration and DoD. Missing access, inactive desktop, unsupported audio or personal verification produces a durable status and safe exit. No request to paste secrets.

One standing policy choice would change the outcome ceiling. Does the owner authorize public release for a specified owner, audience, device set and containment plan, and separately authorize any named commerce actions? Until explicitly recorded, use private only, no sales and no spending. Even an affirmative policy cannot substitute for a required personal action or platform permission. A pitch remains the only routine input.
