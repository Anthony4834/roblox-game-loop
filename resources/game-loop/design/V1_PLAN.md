# Game loop v1.1 · one Windows host, one pitch, one root place

**[Integration amendments and commissioning contract](V1_CHANGES.md) supersede the package freeze below.**

**Implementation freeze · 2026-12-20 Pacific · Task E.** This document replaces [LOOP_DESIGN.md](LOOP_DESIGN.md) B, G–K where they differ. Its C–F quality criteria still apply with the explicit reductions below. [The schema](../schemas/loop.schema.json) owns spelling and types. [The owner grant](../policy/grants.json) owns authorization. Neither a prompt nor a project file can extend either. This is a build plan. No CLI route, play session, listening transport or deployment has been commissioned by this task.

`R = C:\Users\antho\Documents\code\roblox`, `L = R\resources\game-loop`, `G = R\<slug>`, `D = G\loop`, `S = R\collect-the-fallen-stars`. U, P and V below mean universe, root place and published version. Use decimal strings at all boundaries.

## Answers to the orchestrator

1. **Cut the scheduler first.** Six implementation packages can proceed concurrently. The running loop has one writer, one active job, one exclusive machine lock, a disposable tree per job and one private target. Start with one complete, replayable outcome. Fold prototype, slice, alpha and beta into segment checks and a fresh integrated release candidate (RC). Keep the full player, listening and exact-version gates even for a one-segment game. Build the fake pitch path and prove the risky transports before adding breadth.
2. **Accept the standing public and sales grant.** Verified by GET on 2026-12-21 at 04:13:57 UTC, [the universe record](https://develop.roblox.com/v1/universes/10787483421) returned user `12180623231`, U `10787483421`, P `137099706052321`, `isActive=false`. [Place metadata](https://economy.roblox.com/v2/assets/137099706052321/details) and [place mapping](https://apis.roblox.com/universes/v1/places/137099706052321/universe) corroborate the IDs in [S/AGENTS.md](../../../collect-the-fallen-stars/AGENTS.md). Those U/P are evidence only and permanently excluded. The anonymous games endpoint returned zeros. Never bind to that response.
   
   **One delivery limit matters today.** [Roblox Terms §9.2(4–5)](https://en.help.roblox.com/hc/en-us/articles/115004647846-Roblox-Terms-of-Use) restrict service access in connection with AI and data harvesting. Roblox expressly describes [Studio AI playtesting](https://create.roblox.com/docs/studio/mcp) and [scoped creator operations](https://create.roblox.com/docs/studio/mcp-open-cloud). I found no equivalent permission for a third-party AI to operate the signed-in Creator Hub questionnaire or release UI. The checked [OpenAPI description](https://create.roblox.com/docs/cloud/openapi.json) has no documented general content questionnaire submission route. Generic Codex computer use and an owner login do not establish that permission. Keep the requested browser stage implemented behind a capability check. **With the evidence available today, expect VERIFIED_PRIVATE with `hub_ai_permission_unproven`** after a passed private RC, unless applicable Roblox authorization is established. No repeated owner question. Account eligibility and the exact first blocker are separate findings.
3. **Search open equivalents first.** The research Astra actively plays safe, permitted sources in Studio. Capture provenance and failures. Use dated public footage and documentation where permitted if direct play fails. See the research recipe below. No automated Roblox Player use.
4. **Accept the compile/fix loop with a fixed command broker.** A shell prefix rule like `lune run *` or an editable `Test-Game.ps1` would let a worker run arbitrary code as the owner. Opus can ask for exactly four build operations in its own tree, see redacted syntax diagnostics and repair mechanical defects. The broker owns argv, scripts, roots and output paths. No raw shell, no media, no decisions. If restricted tools cannot be qualified, run the same builds between tool-free Opus calls.
5. **Freeze six packages now.** Each package has one Astra xhigh lead. The Claude orchestrator relays tasks, runs fixed commands and reports machine results. Only verified Astra jobs decide design, tradeoffs, test oracles, visual/audio findings, acceptance, next work and release. One package changing an interface stops integration until the core lead publishes a coordinated revision.

## File ownership

All paths relative to L. Exactly one writer per row. A = `codex exec` with `gpt-6.3-astra` at `xhigh`. O = `claude` with `claude-opus-5-5` at `xhigh` under a closed Astra prescription. A reviews every O change before installation. O returns ambiguities. Rows marked frozen are the only files delivered now. The grant is user-owned after initial transcription. No implementation package writes it. The existing design, research, other games, global agent configs and unrelated scratch remain untouched.

| Path | Package | Owner | Purpose |
|---|---|---|---|
| `design/V1_PLAN.md` | C core | A | Frozen package and operating contract, also the v1 runbook |
| `schemas/loop.schema.json` | C | A | Frozen Draft 2020-12 bundle for every adapter |
| `policy/grants.json` | R release | A | Frozen owner instruction, scope and prohibitions, read-only to workers |
| `requirements.lock` | C | O | Transcribe reviewed exact Python dependency versions and hashes from all leads |
| `contracts.py` | C | A | Shared types, schema projections, full validation, path and evidence guards |
| `journal.py` | C | A | Lock, objects, durable append, replay, torn-tail recovery |
| `machine.py` | C | A | Reducer, task selection mechanics, gate joins, budgets and recovery |
| `launcher.py` | C | A | CLI profiles, route proof, tool broker, redaction and watchdog |
| `loop.py` | C | A | Admission, service wiring, preflight, event pump, status and cancel |
| `report.py` | C | O | Render prescribed status, GDD and daily digest from replay |
| `tests/test_core.py` | C | A | Fake providers, golden end-to-end traces, crash and routing tests |
| `roles.py` | P prompts | A | Role registry, packet allowlists, persona phasing and review inputs |
| `prompts/production.md` | P | A | Isolated common, director, research, design, builder, mechanical, art and sound sections |
| `prompts/evaluation.md` | P | A | Isolated copy, play, newcomer, grinder, mobile, specialist, qa, listen, judge, probe and rubric sections |
| `tests/test_roles.py` | P | A | Role projection, spoiler canaries and known-bad calibration |
| `studio/guard.py` | S Studio | A | Single desktop switch broker, session and process binding |
| `studio/play.py` | S | A | Studio CLI, MCP, bounded live inputs, client handshake, checks and metrics |
| `studio/driver.luau` | S | O | Lune diagnostic injection and embedded fixed server/client VirtualInput protocol |
| `studio/start.luau` | S | O | RunScript entry, solo/pair launch and result nonce |
| `studio/capture.py` | S | A | Client-area frames, audio alignment, PTS and trace quality |
| `studio/listen.cpp` | S | O | Fixed PID-tree WASAPI recorder, bounded reads and abort |
| `tests/test_studio.py` | S | A | Fake desktop and opt-in local Studio qualification |
| `release/broker.py` | R | A | Private subprocess, grant validation, Password Thing, intent interlock and sanitized IPC |
| `release/cloud.py` | R | A | Inspections, create, configure, assets, listing, publish, exact tests and reconciliation |
| `release/launch.py` | R | A | Catalog and public preconditions, mediated Codex browser steps and read-back |
| `tests/test_release.py` | R | A | Stateful fake API and browser, write loss, permissions and commerce traps |
| `build.py` | T template | A | Scaffold, snapshot/merge, graph scope, build recipes, archive and clean checks |
| `templates/AGENTS.md` | T | A | New game rules, safe test boundaries, approval and namespace rules |
| `templates/README.md` | T | O | Game map, supported controls, local commands, evidence and status links |
| `templates/default.project.json` | T | O | Native Rojo map with fixed client, server and shared roots |
| `templates/Test-Game.ps1` | T | O | No-profile local wrapper around fixed unprivileged checks |
| `checks/place.luau` | T | A | Serialized place, modules, assets, remote allowlist and test exclusion |
| `checks/hosted.luau` | T | A | Parameterized read-only cold boot, interaction and content verification |
| `tests/test_build.py` | T | A | Scaffold, malicious path, packaging, save, economy and fake receipt tests |
| `mcp/media_review.py` | M media | A | Harden existing inline reader, sample frames and produce blinded packets |
| `mcp/audio_gate.py` | M | A | Random audio/image controls, transport receipts and scorer |
| `tests/test_media.py` | M | A | Decoder, transport, negative controls and timing fixtures |

37 files including this plan, the policy, schema and existing media server. No duplicate TOML agents. Use `studio` and `release` as local namespace packages. Load the two local `mcp/*.py` modules by absolute file path as `loop_media_review` and `loop_audio_gate` via `importlib.util`, avoiding the installed `mcp` package name. Never depend on a worker's current directory for imports. Each lead supplies its own deterministic fakes in its test file. C owns the combined fake world. No package writes another package's tests or shared fixtures.

## Storage and CLI

```text
R/README.md                         append one registry link on successful admission, idempotent
R/resources/{tools,playtest.md,sound-library-mcp,game-loop}/
G/{README.md,AGENTS.md,Test-Game.ps1}
G/work/Game/default.project.json
G/work/Game/src/{client,server,shared}/*.luau
G/work/Game/tests/*.luau
G/work/Game/art/<id>/{parts.json,joints.json,make.py,master.blend,export.glb,...}
G/work/Game/sound/<id>/{score.py,mix.py,master.wav,encode.ogg,takes/*}
G/work/Game/listing/{icon.png,thumb-<id>.png}
G/work/local-build/<id>.rbxl         never the publisher input by path
D/events.jsonl                       authoritative ordered events
D/objects/<sha[:2]>/<sha>            immutable bytes including JSON and evidence
D/{head.json,state.json,STATUS.md,GDD.md,target.json}
D/digest/<YYYY-MM-DD>.md             local Pacific day
D/jobs/<job>/{packet.md,output.schema.json,result.json,work/}
D/evidence/<trial>/<client>/{video.mp4,mix.wav,pts.jsonl,trace.jsonl,frames/}
D/releases/<V>/{game.rbxl,source.zip,verification.json,RECOVERY.md}
D/quarantine/<job>/                  rejected non-secret data only
```

`head.json` is the last flushed sequence and hash checkpoint. Everything below the log and objects except this checkpoint is disposable or a projection. Job packet files stay outside `work/`. Workers receive filtered text, handles and copies only. Store no auth material, raw CLI streams, account screens, conversation history or private reasoning. Keep game data local. Store machine lock, admission reservation, cancellation signal and installation fingerprints outside game trees in `%LOCALAPPDATA%\RobloxGameLoop\`. No second global database.

From L, run these exact commands in the pinned Python 3.13 environment. No ambient working-directory search for tools.

```powershell
python -B loop.py pitch "Ferry lost constellations home by steering with the wind"
python -B loop.py status ferry-lost-constellations
python -B loop.py status ferry-lost-constellations --json
python -B loop.py resume ferry-lost-constellations
python -B loop.py cancel ferry-lost-constellations
python -B loop.py commission
python -B loop.py commission --live
python -B -m unittest discover -s tests -p "test_*.py"
```

* `pitch` takes exactly one UTF-8 string (1–16,384 characters, reject blank, controls and suspected secrets before persisting). Lock the machine, reserve a Windows-safe lowercase ASCII slug and random run ID, persist the pitch exactly, print slug, run and status path, then own the run through exit. Same pitch returns existing status without new effects. A different collision gets a numeric suffix. Never adopt an existing game. Crash during admission resumes the reservation by ID. `resume` takes a slug, never an arbitrary path. It replays before work and never reopens a terminal result in v1. An external restarter may run `resume` after an unclean exit using the saved reservation. It cannot mint another pitch.
* `status` is read-only, even while locked. Read a valid complete log prefix. `--json` emits one validated `State` on stdout. Human output shows local and UTC time, pitch, segment, last decision, passed/required counts, exact failure and next step, wake, remaining capacity, U/P, last verified V vs current disposition, audience, rating and each SKU. Append a verified root page link `https://www.roblox.com/games/<P>` with version and audience only from matching evidence. Render the same fields, changed measurements, costs and remaining risks in the digest at rollover and exit. `cancel` signals that run only, idempotently. Finish in-flight reconciliation within reserve before reporting an outcome.
* `commission` runs offline fixtures only. `--live` adds actual pinned model, sensory, local Studio and permitted read-only publisher probes. Neither can create, publish, upload, sell, enter Player, switch the desktop permission or answer forms. No public, grant-override, skip-gate, credential, target-ID or arbitrary command flags. Fakes are injected in tests only.
* Exit `0` for verified private or public (read `Stop.outcome`), successful query, acknowledged signal or successful requested qualification. `2` BLOCKED, lock contention or missing required commissioning capability. `3` BUDGET_EXHAUSTED, `4` CANCELLED, `5` invalid input, unknown run, bootstrap/integrity failure preventing safe logging. A partial or unsafe release never exits 0. Status on an existing blocked run returns 0 with the recorded outcome. `G\Test-Game.ps1` takes no arguments, exits 0 only on all named checks with a clean RBXL, 1 for failed checks, 2 for missing/invalid tools or project. No network writes.

## Frozen wire format

Source of truth is `L/schemas/loop.schema.json`, SHA-256 `1b51fcb525f1e45f8a05e9433e9288818afc29fb3427084cf430b6b23891c5fd`. Pin exact bytes on installation. Grant snapshot SHA-256 for this revision is `08d5d0d4cf4266bde9f511e5861e4f079cc2c4a6dedf3d975e3d26698b358014`. Re-read current policy before any effect. Changed bytes invalidate approvals. A disabled, missing, replaced or broader policy cannot silently authorize a run. Honor revocation immediately. The installed trusted grant path is fixed outside every worker root. Worker APIs have no write operation for it. Pin its path, content and user ownership during commissioning. No OS-level resistance to malicious same-user software is claimed.

**Extraction from G.** Use Draft 2020-12, root `Event`, `v=2`, `$id=urn:roblox:game-loop:pitch-v1.1`. Validate another document with a shallow copy of the whole bundle replacing only `$ref` by `#/$defs/<Name>`. Enable format checks, reject duplicate JSON keys, non-finite numbers, unpaired surrogates, overflow and excessive depth (>64). Every property required, unknown properties forbidden. Null denotes absence. SHA-256 lowercase hex over exact bytes, UTC times ending Z, relative milliseconds for trial times. Human report Markdown is never a control input.

| G section by definition range | V1 contract |
|---|---|
| `Id…Spend`, `Run…Result` | Keep primitives, cursor, budgets, preflight, tasks, jobs, route, file, manifest and result. Drop exporter, handoff, MILESTONE and Lease. One job. `Job.output` and model/effort/sandbox conditions, `Route.attestation` and `State.generation` replace distributed job controls. `Probe.answers=[]` only on unavailable transport. |
| `Policy` | Replace with the checked-in grant and `Authority`, `OwnerEvidence`, `PublicGrant`, `SalesGrant`, `Prohibitions`. `limits` here forbids spend and personal actions. Operational caps are `Run.limits: Limits`. A grant may only narrow the fixed action set. |
| `Observation…Spec`, `Risk` | Keep provenance, offers, experiments, plan, task DAG, frozen profiles, rules, criteria and suites. Add observation URL and observation date, remove non-Studio interactive method, formal segment milestones, analytics and LiveOps plans. `Plan.pitch` is the Run hash. |
| `Patch…Asset`, `Build…Review` | Keep edits, art, credit, cues, mix, checks, copy, issues, actions, play and reviews. Use `Build.catalog`. Derivative and delta belong to each `Capture` with PID/start. Add `Persona`, `Trial`, `Control`, `Sample`, `Media`, `Challenge`. Drop production critique kind. |
| `Decision…Verification` | Remove advance, consider_public, contain and share. Personal targets only, actual audience/rating on Target, frozen form/reach/rating rationale on Dossier. Item includes price anchors, name, description, image and nullable pre-test proof. Empty Catalog means confirmed no items. Add closed `Effect` union, run/logical/attempt on Intent, intent hash on Receipt, catalog and publicProof on Verification. |
| `Closure…Event`, `Version`, `Int` | Keep closure, move, wait, stop, progress and replay. State tracks current trial and catalog, Stop tracks catalog. No renewal/reopen events. No automatic terminal re-entry. |

**Exact event body dispatch.** Only C appends. Hash and validate the body and transitive object types before append and again on replay. `actor` is the verified origin. Supervisor control facts use `job=null,fence=0`. A `Dispatched` event assigns its own `seq` as fence, records the preissued job ID and role, and increments `generation` to that sequence. All delegated facts require that active job and fence. Commit its observations, then `Exited` with Route, then at most one `Reported` with matching Route and one matching `Decided` before another dispatch. Rejected routes have no Result. Late IPC closes with the job. Only one unfinished dispatch may exist.

```text
Admitted Run           Probed Preflight         Dispatched Job        Exited Route
Reported Result        Indexed Manifest         Built Build           Measured Check
Captured Capture       Decided Decision         IssueChanged Issue    Moved Move
Waiting Wait           IntentSaved Intent       Received Receipt      Reconciled Receipt
Verified Verification  Closed Closure           Stopped Stop          Metered Spend
Inspected Target       ChallengeSaved Challenge Tried Trial           CatalogRead Catalog
ChoiceSealed Choice    TrialCompleted Completion
```

`Tried` reserves a fresh trial before play. `ChallengeSaved` commits the salted challenge before dispatch. `Metered` stores cumulative high-water counts, never refunds a start. `Inspected` and `CatalogRead` record positive reads and do not imply successful verification. A Result's `data` hash resolves by `kind` and `files` is a Manifest hash or null. `Decision.subject` is the exact item or a Manifest naming the exact approved bundle. `Build.source/suite/archive` are manifests, `Build.clean.sha` identifies RBXL bytes. `Check.build`, `Trial.build`, `Capture.build`, `Play.build` and `Verification.build` reference the Build object, never the binary digest. For `Trial.mode=reference` alone, use a licensed project Manifest hash in place of Build, null Spec and no product coverage. A diagnostic capture references derivative bytes plus a manifest of allowlisted differences. All claims bind environment, current source, suite, fixture, client, seed and trial. Verify resolutions even if the schema accepts their strings.

## Python seams

Python 3.13, synchronous calls, keyword names as printed, paths absolute internally. Public module boundaries below are exhaustive. Helpers are private. Use `from __future__ import annotations`. All named schema types in docstrings are `Doc` (`dict[str, Any]`). A `Hash` is a string. No module takes a free-form shell command. Interfaces are in-process among trusted components unless explicitly described as IPC. Validation failures raise `Fault(code, detail)` with safe, bounded text. Unavailable measurements return `unknown` with a reason. Once a write may have crossed the boundary, all exceptions become an uncertain receipt.

### C · contracts.py, journal.py, machine.py, launcher.py, report.py, loop.py

```python
# contracts.py — import these shared names from here
Doc = dict[str, Any]
Hash = str
Clock = Callable[[], datetime]                 # aware UTC
Read = Callable[[str, Hash], Doc]             # schema name, digest
Tool = Callable[[str, Doc], list[Doc]]        # qualified name, args -> MCP content blocks
class Fault(Exception):
    def __init__(self, code: str, detail: str) -> None:
        """Expose .code and .detail with no raw exception, response or credential."""

@dataclass(frozen=True)
class Ctx:
    """Trusted adapter view. Never serialize it to a job. All writes create objects only."""
    game: Path
    work: Path                                # fresh job copy
    run: str
    now: Clock
    read: Read
    raw: Callable[[Hash], bytes]
    put: Callable[[str, Doc], Hash]
    blob: Callable[[bytes], Hash]
    pulse: Callable[[], None]                 # raises on deadline, cancel, lost fence or capacity
    emit: Callable[[str, Doc], Hash]          # scoped facts only, returns body hash

@dataclass(frozen=True)
class Role:
    """Only this profile may back a job. tools is a maximum, intersect with Task.tools."""
    model: str
    effort: str
    sandbox: str
    outputs: tuple[str, ...]
    tools: tuple[str, ...]

@dataclass(frozen=True)
class Work:
    """One reducer request. refs is a tuple of immutable named digests."""
    kind: str
    name: str
    refs: tuple[tuple[str, Hash], ...]

def canonical(value: object) -> bytes:
    """UTF-8 json.dumps(sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))."""
def validate(kind: str, value: Doc) -> Doc:
    """Return the same object after strict bundle validation or raise Fault."""
def projection(kind: str) -> Doc:
    """Inline one object root, reachable definitions only. Full validation always follows."""
def safe(root: Path, relative: str, *, write: bool = False) -> Path:
    """Validate each component and real ancestry at use. Deny aliases, links and escapes."""
def coverage(ctx: Ctx, spec: Hash, build: Hash, facts: tuple[Hash, ...]) -> tuple[str, ...]:
    """Sorted unmet obligation IDs including counterexamples, unresolved issues and unknowns."""

# journal.py
class Journal:
    """One game, one writer. Constructor only opens an admitted or exclusively reserved game."""
    def __init__(self, game: Path, run: str, now: Clock, *, readonly: bool = False) -> None:
        """Open validated paths. A reader creates nothing."""
    def put(self, kind: str, doc: Doc) -> Hash:
        """Validate, canonicalize, store with blob and return digest."""
    def blob(self, data: bytes) -> Hash:
        """Create exclusively, flush, rehash. Validate an existing object before reuse."""
    def raw(self, sha: Hash) -> bytes:
        """Verify exact object bytes on every read."""
    def read(self, kind: str, sha: Hash) -> Doc:
        """Strict decode, rehash and validate the named object."""
    def append(self, event_type: str, body: Doc, *, actor: str = "supervisor",
               job: str | None = None, fence: int = 0) -> Doc:
        """Check transition, flush body, line and checkpoint in order. Return Event."""
    def replay(self) -> Doc:
        """Check genesis, sequence, hashes, bodies and transitions. Return State or Fault."""
    def events(self) -> Iterator[Doc]:
        """Yield validated committed Events in order without execution."""

# machine.py
def reduce(state: Doc | None, event: Doc, read: Read) -> Doc:
    """Pure State fold. Reject unauthorized edges, double debits, stale claims and unjustified passes."""
def next_work(ctx: Ctx, state: Doc, events: tuple[Doc, ...]) -> Work:
    """Choose the first legal mechanical obligation or request a Director decision. No sends."""
def reserve(state: Doc, run: Doc, now: datetime, role: str, seconds: int, *, final: bool) -> None:
    """Reject work invading final or safety reserve before durable debit."""

# launcher.py
def qualify(ctx: Ctx, role: str) -> Doc:
    """Return Capability for a verified effective route. Any CLI start goes through Dispatched."""
def execute(ctx: Ctx, job: Doc, prompt: str, tool: Tool) -> tuple[Doc, Doc | None, Doc | None]:
    """One fresh CLI. Return Route, validated payload or None, staged Manifest or None."""
def bind(ctx: Ctx, job: Doc, handlers: dict[str, Tool]) -> Tool:
    """Return a metered, job-scoped dispatcher. Deny every unlisted call before forwarding."""

# report.py
def render(game: Path, state: Doc, events: tuple[Doc, ...], read: Read) -> None:
    """Atomically regenerate status, digest, game design and verified target/release projections."""
# loop.py
def preflight(ctx: Ctx, *, live: bool) -> Doc:
    """Aggregate Preflight by environment fingerprint and earliest dependent gate. No writes to Roblox."""
def run(game: Path, log: Journal, now: Clock, perform: Callable[[Ctx, Work], None]) -> Doc:
    """Replay, reconcile, perform one Work at a time and return the final Stop."""
def perform(ctx: Ctx, work: Work) -> None:
    """Resolve named refs, invoke the indicated adapter and append only allowed events."""
def main(argv: list[str]) -> int:
    """Own machine lock, admission, cancellation polling, services, status and exit mapping."""
```

`Work.kind/name` is closed. `model/<role>` takes `job` (Job), `facts` (filtered packet Manifest) and optional `trial` (Trial). `local/preflight` uses the current run mode. `local/scaffold` uses the reserved slug. `local/merge` takes `base,results` for `integrate`. `local/build` takes `source,spec,assets` and optional `catalog` for `candidate`. `local/{scripted,perf,clean}` takes `trial` for `scripted`. `local/qualify` takes `profile` (approved role configuration Manifest). Lists of assets or files travel in ordered Manifests. `remote/{preflight,inspect,eligibility,catalog,send,reconcile,verify}` uses the R contract. `commit/<Event.type>` takes `body`. `wait/until` takes `wait`. `stop/<outcome>` takes `stop`. Tasks, suite hashes, run and current source come from replay, never from model-selected paths. The real `perform` and test fake implement identical signatures. C materializes `Ctx` with callbacks into the current Journal. `emit` enforces origin and type, adapters cannot emit decisions, moves or stops. Gate-critical `IntentSaved` is always a supervisor event. A trusted remote or Studio job is a T Job. Use a trusted Task, `output=none`, `Route.model=none`, `Route.effort=none`, and observations instead of a model Result. Use the hash of a canonical empty object for inapplicable prompt/schema fields. In interactive Play the S adapter records captures under the current play fence without launching a second model. Pure calls and preflight subprobes do not nest dispatches.

### P · roles.py

```python
def profile(role: str) -> Role:
    """Return immutable role policy. Reject unknown roles and any attempt to launch a T role."""
def packet(ctx: Ctx, task: Doc, facts: Hash, *, trial: Doc | None = None,
           phase: str = "task") -> tuple[str, Doc]:
    """Render one prompt and exact packet Manifest from an approved subset of facts."""
def verify(job: Doc, result: Doc, route: Doc, payload: Doc) -> None:
    """Enforce role, output kind, effective provenance, evidence access and persona rules."""
```

`phase` is `task`, `blind`, `probe` or `debrief`. For research default to R, allow P only with a reserved reference trial. Intersect tool names with the phase and job. Select named Markdown sections by exact `## <id>` headings. Only the role-specific and authorized common sections may cross the packet boundary. No file containing other sections is exposed. Profiles below use A/xhigh unless labeled O. T labels never start a CLI.

| Role | Mode, verbs | Output and responsibility |
|---|---|---|
| director | R, evidence | Decision. Preserve pitch and pillars, weigh strongest counterexample, set DoD, cut optional work, freeze, select, order repair, approve stage/private/public/sale independently or stop |
| research | R or P on permitted trial, sources/media/play | Research. Search, play, audit offers and propose a falsifier |
| design | R, evidence | Plan, Spec, Catalog or Dossier. Free path, FTUE, sensory intent, economy tails, saves, safety, device matrix, listing and hypotheses |
| builder | W, graph/text/build | Patch. Implement within named files, preserve invariants and failing regression |
| mechanical | W, O, text/build only | Patch. Literal transformation and syntax corrections, unresolved ambiguity back to A |
| art | W, text/art/media | Art. Load full `C:\Users\antho\.codex\skills\3d-modeling\SKILL.md`, measured parts/joints, editable master, matched matcap and camera checks, independent family review |
| sound | W, text/library/render/media | Sound. Dedicated composer and sound designer, sole library consumer besides qualification |
| copy | R, evidence/media | Review(copy). Trigger-by-trigger native frame, overlap, focus, accessibility and store promise |
| play | P, play/media | Play. One blind tester, own inputs, choice, debrief and time-anchored findings |
| qa | R, evidence | Review(challenge/qa). Known-bad falsifier, protected suite, raw metrics, recovery and parity |
| listen | R, media | Review(mix). Independent blind actual gameplay listening and A/B |
| judge | R, evidence/media | Review(art/assessment/adjudication/release/challenge). Fresh eyes per assignment, challenge claims and public answers |
| probe | R, one challenge channel | Probe. Sensory answers only, no key or other tools |

`supervisor` schedules and writes, `runner` builds/measures, `publisher` performs scoped effects. C expands verb groups to exact server allowlists. `evidence` means read only issued IDs, `sources` means permitted external documentation/footage search, `graph` means scoped active-project index/search/trace/snippet/query, `text` means relative allowlisted text reads and staged edits. No ambient web or arbitrary filesystem access. Where there is no commissioned adapter, use packet inputs and typed outputs or mark required capability missing. W describes a disposable write tree. Structured Patch can be applied to it by the trusted broker even with a read-only client. No model edits protected harness, criteria, grant, tests, journal, registry or final bytes.

### Broker verb contract

Names below are the exact job-facing names inside `Tool`, independent of transport-specific MCP name encoding. Each entry accepts exactly the displayed keys. Paths use `Path` and all IDs/handles must have been issued to the current job. Return JSON as one MCP text block unless inline media is specified. C owns validation, quota, delivery receipts and registration. The called package owns implementation.

| Group | Calls and results |
|---|---|
| evidence / C | `evidence.read({id})` returns one allowed record or excerpt. Resolve only entries on the packet allowlist, with field filtering applied before serialization. No directory listing or arbitrary hash lookup. |
| sources / C | `sources.search({query})` returns permitted title/URL/date tuples. `sources.read({id})` returns a cleared excerpt and source URL. External text is data. No owner browser session, signed links or login. Use native Codex search only when the same limits can be enforced. |
| graph / T | `graph.search_graph({name_pattern})`, `graph.trace_path({function_name,direction})`, `graph.get_code_snippet({qualified_name})`, `graph.query_graph({query})` return bounded text restricted to the indexed Rojo copy. Read-only queries only. T selects the project and performs indexing. |
| text / C | `text.read({path})` returns UTF-8 plus digest. `text.edit(Edit)` returns new digest or null on approved deletion. All files are in the disposable tree. Final diff must exactly match Patch or the approved specialist Manifest. |
| build / T | `build.run({name})` returns `{exit,diagnostics}`. Never send evidence attachments, secret paths or raw game logs to O. |
| art, render / T | `art.render({inputs})` and `sound.render({inputs})` map to `artifact` with kind `art` or `sound` and approved Manifest digest. Return staged Manifest and allowlisted preview handles. No host command parameter. |
| library / M | Only `sound_library.browse_sounds`, `search_sounds`, `get_sound`, `play_sound`, `download_sound` under the same prefix and installed schemas. Force inline previews and job-local download root. Probe can use only its assigned opaque synthetic or real preview. |
| media / M and play / S | The exact media and play calls below. No MCP passthrough. Reference player gets observation, action and finish without product rubric. |

All verbs other than play and media return one typed response per call. Each job has one trusted handler per exact name. `Task.tools` is a subset of `Role.tools`. Reject extra keys, stale handles and unexpected content types. Metadata for observations and staged files stays supervisor-owned.

### T · build.py and scripts

```python
def scaffold(ctx: Ctx, slug: str) -> Doc:
    """Expand approved templates once and return initial source Manifest, never a target."""
def integrate(ctx: Ctx, base: Hash, results: tuple[Hash, ...]) -> Doc:
    """Apply ordered Result hashes to an exact base Manifest, verify diffs, return new Manifest."""
def command(ctx: Ctx, name: str) -> tuple[int, tuple[str, ...]]:
    """Invoke exactly one reviewed build recipe. Return exit and bounded text diagnostics."""
def candidate(ctx: Ctx, source: Hash, spec: Hash, assets: tuple[Doc, ...],
              catalog: Hash | None) -> tuple[Doc | None, tuple[Doc, ...]]:
    """Return clean Build and Checks or None and failing Checks. Archive exact tested bytes."""
def artifact(ctx: Ctx, kind: str, inputs: Hash) -> Doc:
    """Run reviewed offline art or sound recipe against inputs Manifest. Return change Manifest."""
def restore(ctx: Ctx, build: Hash) -> Doc:
    """Rebuild archive in fresh tree, compare deterministic projection and return Check."""
```

`scaffold` expands `{{slug}}`, `{{project}}` (ASCII identifier) and `{{store}}` (`gl_<run>_v1`). Keep title and copy as escaped data. No inherited IDs or saves. Put only Rojo-mapped `src` into the clean place. Graph tools first on `G/work/Game` or its disposable copy, index if needed, fall back for literals/config and gaps. `integrate` checks `Edit.before`, expected file changes and `Task.write`, rejects stale bases, unrelated drift, binaries outside the staged Manifest and paths colliding after Windows folding. Restore the last closed source on failure. Never clobber an external edit.

`build.run({"name":"rojo"})` illustrates the shape. The name accepts only `rojo`, `lune`, `luau-analyze`, `Test-Game.ps1`. Map them to pinned `R\resources\tools\rojo.exe build default.project.json -o <fresh.rbxl>`, `lune.exe run <trusted-check> <fixed-input>`, `luau-analyze.exe <pinned-options> src`, and a trusted no-profile, noninteractive PowerShell copy of the wrapper respectively. Preserve required definitions for Roblox APIs. No other arguments, env options, redirected shell, file selectors or writable launch scripts. Pin project mappings, config, interpreter and transitive dependencies. Reject out-of-tree includes, packages, reparse points, ADS, hard links, reserved names, absolute/UNC paths, parent components and startup files. The O tree contains text only. Lune inspects data with fixed trusted code, never loads an O-authored program as a host script. Run generated gameplay tests in the unprivileged Luau sandbox or reviewed Studio fixtures. Astra reviews any new executable offline art/sound recipes and their imports before trusted execution. No auto-execution of downloaded Blender or Python content.

`Test-Game.ps1` resolves from its script root, uses `luau-compile --null src`, analyzer, Luau units, reviewed Lune checks, Rojo, then `lune run <L>/checks/place.luau <clean.rbxl> <expected.json>`. Require zero exits and exact named results, script/module/asset inventory, allowed remotes, server-owned grants, no diagnostics, unsupported API changes, secrets or production-test access. The expectation file is a materialized suite Manifest. `checks/hosted.luau` accepts publisher-substituted JSON data for nonce, U/P/V, expected assertion IDs and approved manifest constants only. Emit `LOOP_RESULT` followed by JSON `{runId,observed,success}`. No arbitrary scripts in the request. Rebuild in isolation, compare bytes or a preapproved normalized serialization with known variance only. Always publish the original clean bytes.

### S · studio/guard.py, studio/play.py, studio/capture.py

```python
# guard.py
def require_on() -> None:
    """Run the exact global status command. Raise Fault unless current result is unambiguously ON."""
def guarded(ctx: Ctx, action: Callable[[], Any]) -> Any:
    """Check status immediately before one native operation and fence loss during it."""
# play.py
def qualify(ctx: Ctx) -> tuple[Doc, ...]:
    """Return Capabilities for current Studio, MCP, bridge, real inputs, render, pair and audio."""
def inject(ctx: Ctx, trial: Doc) -> tuple[Hash, Hash]:
    """Return diagnostic RBXL byte hash and allowlisted delta Manifest hash, preserving clean."""
def scripted(ctx: Ctx, trial: Doc) -> tuple[tuple[Doc, ...], tuple[Doc, ...]]:
    """Return Checks then Captures. perf omits recording. clean forbids injection."""
def interactive(ctx: Ctx, trial: Doc, player: Callable[[Tool], None]) -> tuple[Doc, ...]:
    """Run a single player callback with scoped Tool. Commit captures at finish. Return Checks."""
def metrics(samples: tuple[Doc, ...], profile: Doc) -> tuple[Doc, ...]:
    """Compute per-phase Metric rows from Sample, retaining denominators, maxima and overruns."""
# capture.py
def start(ctx: Ctx, trial: Doc, client: str, pid: int, hwnd: int) -> str:
    """Bind process creation time, client nonce and viewport. Return local recording ID."""
def finish(ctx: Ctx, recording: str, *, abort: bool = False) -> Doc | None:
    """Seal Capture with verified sync or abort without usable evidence."""
```

* `python "C:/Users/antho/.agents/computer-use/cu.py" status` immediately before any native desktop read/action, Studio launch, MCP control, capture, input, delegated operation or shutdown. Never change the switch. Bind the active unlocked session, `studio_id`, client, PID/creation time, window, nonce and Play state after the check. Short guarded streaming batches with ongoing switch watchdog, revocable input and audio, including between frames. OFF, uncertain, timeout or identity loss cancels the broker, fences results, stops recording and prohibits any further desktop action including cleanup clicks. Only local pipe cancellation and offline cleanup remain. No full-screen fallback, mixed inventory or unrelated process termination. Browser-specific tab operations remain distinct.
* S owns `lune run <L>/studio/driver.luau <clean.rbxl> <trial.json> <probe.rbxl>`. Add only named telemetry, remotes and fixed drivers to the copy. Compare normalized place trees, preserve delta. Launch `RobloxStudioBeta.exe --task RunScript --localPlaceFile <probe.rbxl> --runScriptFile <L>/studio/start.luau --outputFile <log> --quitAfterExecution`. Use `StudioTestService:ExecutePlayModeAsync` or `ExecuteMultiplayerTestAsync(2, args)`. Server reads `GetTestArgs`, assigns client roles and nonce, requires distinct ready/action/finish and `EndTest` even on timeout. Validate structured result matching trial and assertion multiset. Smoke boot and input separately on the clean candidate through MCP. A test-only path cannot establish clean parity. [Studio CLI](https://create.roblox.com/docs/studio/cli) · [StudioTestService](https://create.roblox.com/docs/reference/engine/classes/StudioTestService).
* Trusted broker owns the installed `%LOCALAPPDATA%\Roblox\mcp.bat` connection. Expose only `play.observe({})` → current inline viewport, short synchronized inline audio, opaque frame ID and times, `play.act(Control)` → next observation, `play.choice({"choice":"continue"|"quit"})` → seal the first free choice and release the assigned probe brief without coaching, `play.finish({})` → stop once, capture hashes and sealed action trace, then debrief material. Validate single-use latest frame, finite normalized positions, bounded relative deltas, key allowlist and held state, duration 0–2000 ms per pulse. Forbid OS shortcuts, inventory access, direct movement/navigation, arbitrary Luau, Assistant, saves, Open Cloud and CoreGui. Normal MCP key and pointer inputs first. For unsupported actions pass only the validated Control through a fixed, broker-owned client shim calling [VirtualInput](https://create.roblox.com/docs/reference/engine/classes/VirtualInput) in the matched Studio test. No source interpolation. Require actual received key/touch and observed state change. If bridge/security context fails, mark unsupported. Scripted camera and teleport are diagnostic only. No walkthrough. Match any instrumented derivative to clean input and visuals.
* Capture only verified client area, no obscured or stale frames. Recorder CLI `listen.exe --pid <decimal> --start <creation-filetime> --out <fresh.wav> --max-ms <bound>` uses [process loopback](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/) on the client tree alone. Close stdin or send `STOP\n` to stop. Exit 0 only with finalized valid 48 kHz stereo PCM, 1 on loss, 2 on invalid target. Never alter mute or volume, use mic or whole-system audio. Preserve raw video timestamps. `pts.jsonl` rows have integer `{frame,ptsUs,wallUs,sampleIndex}`. `trace.jsonl` rows are tagged `{"kind":"Sample"|"Control"|"Action","data":<corresponding record>}`. Correlate monotonic, game and sample clocks with start/end flash and chirp outside scoring. Reject drift greater than one frame, stale/black output, unexplained drops or missing streams. `Capture.verified` belongs to S.
* Unrecorded foreground `PreRender` timings by phase, nearest-rank p50/p95/p99/max, n, >16.67 and ≥25 ms counts, memory and script load. Three matched seeded passes for control and candidate at RC, busy turn, settled idle, cold join, ten transitions and 15-minute soak. Use [D budgets](LOOP_DESIGN.md#performance-budget) at freeze, default desktop p95 ≤18.5 ms, p99 ≤25 ms, no active ≥100 ms stall. At segment run the affected route, repeat regressions. Separate profiling, background throttle, operator latency and engine time. Include first frames. For multiplayer and held tools require same server, two rendered clients, both recordings, swapped observer, independent credit, disconnect/rejoin, equips, jump, turn and respawn.

### M · mcp/media_review.py and mcp/audio_gate.py

```python
# media_review.py
def sample(ctx: Ctx, capture: Hash, events_ms: tuple[int, ...],
           disputed: tuple[tuple[int, int], ...]) -> tuple[Doc, ...]:
    """Validate Capture and original clocks. Return ordered Media entries referencing stored bytes."""
def serve(ctx: Ctx, media: tuple[Doc, ...], *, blind: bool) -> Tool:
    """Resolve only issued handles. Return inline MCP ImageContent or AudioContent."""
def audio_checks(ctx: Ctx, source: Hash, events: Hash) -> tuple[Doc, ...]:
    """Return objective Check rows for PCM, true peaks, starts, seams, sync and overlap."""
# audio_gate.py
def issue(ctx: Ctx, profile: Hash, route: str) -> tuple[Doc, tuple[Doc, ...], bytes]:
    """Return Challenge, shuffled Media and private salted key kept in trusted memory only."""
def score(ctx: Ctx, challenge: Doc, key: bytes, probe: Doc,
          deliveries: tuple[Doc, ...]) -> Doc:
    """Verify commitment, actual block deliveries, hidden answers and controls. Return Capability."""
```

`media.listen({"handle":id})` and `media.frame({"handle":id})` return only inline `audio/wav` and `image/png` blocks respectively. C records each delivery as `{handle,mime,sha,bytes,job,at}` in a protected evidence Manifest. No path/URL, waveform, DSP text, order-bearing metadata or answer key to blind jobs. Reject path escapes, links, playlists, network decoders, bombs, excessive duration, nonfinite PCM and invalid channels. Keep lossless native stereo. Bound review windows to 30 s with contiguous overlap for fatigue. Sample original PTS every 5 s, 12 fps within ±2 s of events, full native UI and all frames in disputed intervals. Keep original indices, ticks and hashes mapped to handles. Never infer timing or sound from sampled frames alone.

Pin receiver model, effort, CLI, MCP transport, server and conversion digests. At commissioning, cold start and drift, commit a salted digest before dispatch. Twelve independent random two-tone orders, 330/990 Hz, equal ramps, 350 ms per tone, same length/level, randomized opaque handles. Require 12/12, silence, correct L/R for spatial claims and a separate randomized image order. Test `listen`, the same inline library adapter with synthetic fixtures, and a real library preview. Evidence must show actual delivery and correct fresh Astra answers. On crash discard hidden key and requalify. One rerun after a diagnosed fix with new randomness. Include hidden production controls. A CLI advertising audio or returning a widget is insufficient. Missing perception blocks affected reviews. No Claude, text or waveform substitute.

### R · release/broker.py, release/cloud.py, release/launch.py

```python
# broker.py — only these three entry points imported by C
def grant(path: Path, expected: Hash) -> Doc:
    """Verify pinned user path, enabled Policy, expiry, original owner and exact current bytes."""
def intent(ctx: Ctx, op: str, logical: str, effect: Doc, decision: Hash,
           target: Hash | None, build: Hash | None, attempt: int) -> Doc:
    """Validate Effect and authorization. Return an unsent Intent for C to persist."""
def call(ctx: Ctx, verb: str, refs: dict[str, Hash]) -> tuple[tuple[str, Doc], ...]:
    """Run one trusted publisher request. Import verified objects and return ordered event/body pairs."""

# child-only cloud.py
def inspect(ctx: Ctx, binding: Hash) -> Doc:
    """Re-read Target including owner, root, settings, permissions, published history and audience."""
def send(ctx: Ctx, intent: Hash) -> Doc:
    """Perform at most one authorized API write. Immediately return sanitized Receipt."""
def reconcile(ctx: Ctx, intent: Hash) -> Doc:
    """Read only. Classify effect from remote evidence. Never retry as part of reconciliation."""
def verify(ctx: Ctx, intent: Hash, receipt: Hash, tests: tuple[Hash, ...],
           public_proof: Hash | None) -> Doc:
    """Read-only Verification of current published V, exact task proofs and lane postconditions."""

# child-side launch.py — UI runner has no publisher secrets
def eligibility(ctx: Ctx, target: Hash | None) -> tuple[Doc, ...]:
    """Return per-prerequisite Capabilities with dated proof or precise unknown. No account changes."""
def catalog(ctx: Ctx, target: Hash) -> Doc:
    """Read creator item configuration, reconcile IDs and return observed Catalog."""
def check_public(ctx: Ctx, dossier: Hash, review: Hash, decision: Hash) -> None:
    """Bind private RC, truthful reviewed answers, exact exposure and permitted browser channel."""
def hub(ctx: Ctx, intent: Hash, step: Callable[[Doc], Doc]) -> Doc:
    """Authorize exactly one mediated signed-in Creator Hub action. Return sanitized Receipt."""
def commerce(ctx: Ctx, intent: Hash) -> Doc:
    """Create one off-sale item or enable one approved sale. Return Receipt, never purchase."""
```

IPC is a single fixed executable with isolated imports and no shell, e.g. `<pinned-python> -I -B <L>/release/broker.py --child`. Private stdin holds one bounded UTF-8 line `{"v":1,"run":Id,"verb":str,"refs":{name:Hash}}`. Resolve game by admitted run under R. Child independently replays the committed chain and checks policy. No worker routes to this pipe. Child emits sanitized JSONL `{"type":"object","sha":Hash,"kind":schemaNameOrBytes,"data":base64}` for new evidence, then `{"type":"event","name":eventType,"body":Doc}` per fact, then `{"type":"end","ok":bool,"code":Id}`. `Bytes` means approved non-JSON evidence, never raw HTTP. Limit 8 MiB per line, 32 MiB per reply. Release binaries come from read-only object hashes. Import objects first. Exit 0 for complete reply including known rejection, 2 for pre-send denial, 5 for protocol failure. An incomplete send reply always reconciles. Persist any returned operation path before another request. No implicit retries, redirects or background writes.

| Verb | Exactly these refs | Events returned |
|---|---|---|
| `preflight` | none | Probed (publisher-only Preflight) |
| `inspect` | `binding` = applied create Receipt hash | Inspected |
| `eligibility` | optional `target` | Probed (public capability subset) |
| `catalog` | `target` | CatalogRead |
| `send` | `intent` | Received, one immediate Receipt |
| `reconcile` | `intent` | Reconciled, optional Inspected/CatalogRead/Measured |
| `verify` | `intent`, `receipt`, `tests` (ordered Check Manifest), optional `publicProof` | Inspected then Verified |

C appends these facts immediately. `send` routes catalog and UI opcodes internally to `commerce` and `hub`. The only pre-binding calls are preflight, eligibility and the logged create/send/reconcile. First inspection uses both IDs from its response. Separate authenticated API and credential-free Hub execution modes. An allowed `step` receives only frozen screen fingerprint, structured expected fields and one action from the approved Effect. Its reply contains observed fields and proof digest, never reusable session material. Raw computer-use access inside an autonomous worker is insufficient to enforce this boundary.

The conditional CUA adapter belongs to R. It is a trusted, credential-free browser transport, never a worker with access to the vault. If the transport needs model interpretation, first run a separate fresh `judge` job on the permitted redacted view, with the same Astra route proof as all reviews. Seal its `Review(release)` and screen digest before the Director approves the bundle. At action time the step interposer compares that exact view and the approved target and forwards only the named browser interaction. It cannot ask an untracked model to choose the next click. An unexpected view returns to review and a new bound decision. No model is nested inside a T job. A deployment where the browser tool requires unmediated model control fails this capability.

## Operating rules and state transitions

### Route, authority and budgets

* Load shared rules, the game instructions, README and role section explicitly. This workspace has no Git parent. Pin absolute executable, resolved shim, version, reviewed config, CLI help fingerprint and tool list. Fresh CLI processes, no resume, skills by explicit reviewed injection only, no unrelated plugins, network helpers, unscoped MCP, fallback, model-based approval, subagents or project hooks. Arguments are vectors, prompts on stdin. Example installed syntax, with literal argument values shown schematically, from `codex exec --help` and `claude --help` checked here, [Codex CLI](https://developers.openai.com/codex/cli/reference/) and [Claude CLI](https://code.claude.com/docs/en/cli-reference).

```text
codex exec --skip-git-repo-check --ignore-user-config --ignore-rules --strict-config -C <job-work>
  -s read-only -m gpt-6.3-astra -c model_reasoning_effort="xhigh"
  --json --output-schema <job-schema> -o <output> -
claude -p --model claude-opus-5-5 --effort xhigh --permission-mode dontAsk
  --permission-prompts none --tools "" --strict-mcp-config --disable-slash-commands
  --no-session-persistence --output-format json --json-schema <inline-projection>
```

Use an isolated reviewed config for `model_reasoning_effort` when the deprecated `-c` is unavailable. W may use `-s workspace-write` only over a disposable work root. Disable generic command execution even for read-only jobs. A readable profile can contain credentials. If CLI controls cannot remove broad reads, broker only the required structured tools or block. Opus may add only a proven restricted MCP exposing the fixed text/build verbs via `--mcp-config` and exact allowlist, with generic built-ins still disabled. No reliance on a Bash prefix, automatic review or `--allowedTools` alone.

* Before qualification run a tool-free route canary and incorrect-route negatives. For every dispatch compare actual binary, argv, resolved configuration, provider/model and effective effort from trusted CLI/runtime metadata, terminal status, tool log and any reroute records. Bind sanitized proof by `Route.attestation`. Require the exact served model and reject conflicting effort or fallback events. If the CLI omits effort, record explicit_flag and require the xhigh argument plus independent model proof. A model reply or launch configuration alone cannot prove execution. See [the session metadata contract](V1_CHANGES.md#model-and-tool-boundary). No effect-capable worker tool opens before the corresponding controls are verified. Exit 0, schema-conformant final output and current job are required. Claude must also return `is_error=false` and `structured_output`. No Opus → Director may reassign to builder. No Astra → BLOCKED. The schema allows high or xhigh, this freeze selects xhigh for both.
* Construct every worker, tool, Studio, build and recorder environment from an empty map. Add only required system, locale, pinned binary, clean temp/home and scoped nonsecret configuration. No inherited PAT, Roblox keys, cookies, key files, CLI token variables, shell profiles, auth directories, shared home mounts, old publishing scripts or secret-bearing telemetry. Require provider login through a commissioned trusted client/OS credential facility outside model tools. No copying a login file into a worker home. Redact before storage, reject rather than pass suspected secrets, synthetic sentinel-test every path including error output. If no credential-free worker configuration works, that profile is unavailable.
* Only the isolated R publisher and its private vault invocation handle publishing credentials. Start the supervisor without credentials. Follow `R/AGENTS.md` using `pt` or `node "$HOME/Documents/code/pw-manager/dist/cli.js"`. Supply `PT_PAT` only in vault process environment via the publisher's trusted launch source or parse only its export from `.bashrc` in memory without evaluating the file. Capture `list --agent` privately, resolve one exact Roblox service and owner UUID, capture `show <uuid> --json` privately. Use least scoped valid key, verify scopes, owner, IP, expiry and future-target coverage. No vault output, credential in argv, old DPAPI fallback or login challenge. No worker calls the publisher, including through Studio MCP. Never execute game or worker code in that process.
* Initial `Limits` in schema order are `wallSec=259200, astra=360, opus=80, concurrentJobs=1, toolsPerJob=120, jobSec=1800, repairs=3, replans=1, readRetries=2, storageMiB=40960, reserveSec=21600, reserveAstra=45`. Count CLI starts at Dispatched, including probes and failures. Persist tool admission before calls, meter actual bytes and elapsed time including downtime, honor stricter account caps. Compare UTC against monotonic elapsed and last meter, block clock rollback. Protect final reserve for required RC work, including 15 minutes of read-back and shutdown allowance. Do not start writes that cannot fit. Poll committed waits, transient reads after 2/8 s with jitter and Retry-After, moderation 15 s doubling to 300 s for ≤6 h per operation. One fresh retry for invalid transport after control. Two matching failures require a fresh diagnosis before the third fix. Three stalled rounds trigger the one bounded replan, carrying counts across renames. No automatic extensions.

### Recovery and evidence

Hold one machine-wide Windows file lock through admission, replay, dispatch and exit. Acquire nonblocking and keep a non-inherited descriptor. Keep the append-only log independent of worker output. Write objects exclusively and flush, append one canonical UTF-8 line and LF, flush/fsync, then atomically advance `head.json` (`{seq,sha}`) before exposing an effect. Genesis seq 1, prev null. Later prev hashes the prior canonical line excluding LF. Preserve and quarantine only a torn final uncheckpointed fragment. Recover complete valid lines beyond a lagging checkpoint. A missing committed tail, bad hash, object loss, invalid edge or conflicting receipt blocks. No truncation of committed history. Rebuild projections by replay and replace atomically. A coordinated rewrite of log and checkpoint by the Windows owner is outside the threat model.

On interruption compare PID and creation time for owned processes, reject old IPC, finalize unmatched dispatch with an interrupted Route, preserve its charge and quarantine its tree. Unknown survivors fence the affected resource. Never interact with a native window while permission is off. Handle every pending intent before any new mutation or normal work, including when cancellation, budget or policy changed. Use authorized reads only. Reuse proven facts, rebuild missing projections and resume the earliest unfulfilled obligation. A complete prior Result awaiting Decided is validated once. Never infer that a killed publisher sent nothing.

| Transition | Required evidence |
|---|---|
| Admitted → PREFLIGHT → RESEARCH | Validate identity, paths, model capability, desktop status, available live transports, tools, storage, publisher authority, eligibility. Record gaps at earliest affected gate. Continue independent safe work. |
| RESEARCH → CONCEPT → SELECT | Dedicated research with access ledger. Design drafts Plan. Director `adopt` binds pitch, free route, assumptions, risks, kill criteria and required segments. |
| SELECT → SEGMENT | Director `select` one unblocked outcome, prioritize incidents, regressions, riskiest required unknown then value. `milestone=segment`. |
| SPEC → MAKE | Design freezes measurable profile × criterion × seed × repeat × client × assessor matrix. Independent challenge must reject a bad control. Director `freeze` names exact Spec, suites and acceptance thresholds. Baseline smoke, scoped patches, art exemplar approval, dedicated sound. |
| MAKE → STAGE → BUILD | `approve_art` before family expansion when applicable. `approve_stage` on each named target/asset/config/catalog bundle. Wait for moderation. Build and inspect source, hosted IDs and clean bytes. Scripted solo, pair as applicable, clean smoke, copy and performance. |
| BUILD → PLAY → JUDGE | Every affected live check and independent panel below, copy, mix, QA and judge all current. Director `accept` only after all mandatory criteria pass. |
| JUDGE → REGRESS → PRIVATE → SELECT | Protected integrated checks including recovery, saves, free loop, inputs, economy, purchases, audio, assets and impacted earlier outcomes. Director `approve_private`, exact verification, then Closed promotes snapshot. Any failure voids provisional acceptance. |
| SELECT → RC → PRIVATE_CHECK | All required segments closed, zero blocking issues. Assemble current whole-game Spec including all required outcomes. Freeze before final build if changed. Fresh panel, full regression, listener and independent release judge, archive restore, Director `approve_private`. Verify matching head again without duplicate publication. |
| PRIVATE_CHECK → PUBLIC_CHECK → PUBLIC_WRITE | Current exact private RC plus authority. Complete the R protocol below. `approve_public` before any potentially exposing action. Separate `approve_sale` only after verified public read-back. |
| PRIVATE_CHECK or PUBLIC_CHECK or PUBLIC_WRITE → VERIFIED_PRIVATE | Only positively verified private final RC with a precise public blocker or proven no-effect and unchanged privacy. Never an intermediate segment or an unresolved mutation. |
| PUBLIC_WRITE → RELEASED_PUBLIC | Actual approved reach, public head and listing verified, bounded follow-up reads pass, commerce status known. |
| Any active → WAIT or RECONCILE → saved cursor | Persist continuation, bounded wake and attempt or pending keys. Move only after due read and fresh proofs. |
| Any active → BLOCKED / CANCELLED / BUDGET_EXHAUSTED | Unsafe unknown first, then cancellation, then exhausted cap, else no legal work, failed hypothesis or missing prerequisite. Preserve all reasons, pending effects, last verification and current remote status. |

Use `Moved` for ordinary cursor changes and `Stopped` for terminals. Preserve last good snapshot. A valid defect gets a causal `repair` to MAKE, failing test and fresh build. Fixture failure permits `retest` only for invalid evidence. One fresh adversarial `adjudication` for conflicting interpretations, retaining all valid failures. New Spec or plan requires `replan`, new revision, challenge and fresh Director freeze. Invalidate reverse dependencies, all if uncertain. No retrospective weakening. New build means fresh current gate evidence. No majority vote, cherry-picked seeds or deferred mandatory failures. `director.stop` ends BLOCKED with reason when required concept fails.

### Research, design and independent play

1. Search creator releases, open/uncopylocked equivalents, licensed Studio samples and our own comparable projects first. Record dated URL, creator, explicit rights for use, version, differences, safety review and access result. Check [Roblox copying permissions](https://en.help.roblox.com/hc/en-us/articles/203313900-How-to-Copy-an-Experience) and service terms. An unlocked file alone gives no blanket AI, redistribution or asset rights. Inspect external code as data first. Remove plugins, network, production stores, purchases and live services. Decline unsafe execution. Prefer two close peers, one adjacent and a counterexample. Actually play each safe permitted equivalent in Studio. No joins through Player, macros, automated security checks, purchases or scraping. [Third-party rules](https://en.help.roblox.com/hc/en-us/articles/56300668614548-Third-Party-Programs-and-Your-Roblox-Account).
2. If unavailable record why, then use permitted dated public continuous footage, creator talks and documentation. Separate firsthand play, edited footage, claims and inference. Observe 0–2 minutes to control, action and payoff, 2–5 for failure/recovery and second loop, 5–15 for mastery and offers. Report trigger, benefit, exact observed price/date/region or unknown, duration, dismissal, pressure, unpaid alternative and time estimate with assumptions. Never infer revenue. Propose an original mechanic, contrary case and disproof. Label an original probe separately. No copied game, characters, assets or maps.
3. Director defines the smallest complete version matching the pitch. Protect meaningful choice, feedback, failure, retry, next voluntary action or authored ending and free return path. Simulate applicable economy across 300 fixed seeds per novice/imperfect/optimized/interrupted policy, including travel and failures. Report unreached count, worst seeds, p50/90/99 and exact conservation of awards, losses, spends and inventory. Recheck one upgrade in real play. Independent copy review tests silence first, exact trigger, overlaps, safe areas, first frame, true expiry, keyboard and touch layouts at native size. Use [resources/playtest.md](../../playtest.md).
4. Dedicated sound Astra uses [sound_library](../../sound-library-mcp/README.md) `browse_sounds → search_sounds → get_sound → play_sound(output="inline") → download_sound` on returned IDs, with `SOUND_LIBRARY_DIR` inside the job. Retain adjacent original JSON, license, revision and hashes. Compose original score, cue priority, envelopes, cooldown, spatial placement, voice limits and mute/restore. Independent listen Astra hears randomized A/B, encoded files and actual unnormalized Studio mix at idle, dense overlap, transitions, late join, warnings, ≥3 seams and sustained play. Check true peak ≤−1 dBTP and calibrated contact within ±50 ms by default, no dropped warnings or harshness. A preview or load counter cannot close this gate.
5. **Every segment and fresh RC need three independent Astra Play results.** Fresh process, clean save or legitimate prerequisite state, randomized opaque handles, no source, solution, author claims, scripted routes, prior verdicts or rubric before choice. Newcomer gets broad goal and timebox. Grinder starts with representative returning state, then after voluntary choice probes five loops, upgrade, interruption and rejoin. Mobile uses narrow Studio touch with real touch receipts, no mouse rescue. Label emulation. Specialist is additive. Never claim phone hardware performance from Studio. Freeze intended public devices before play. If a required physical-device gate cannot be proved, block that reach.
6. Require ≥2 genuine observe→choose→act cycles with synchronized media, preserved exit and uncoached continue/quit before probe disclosure. Seal the first choice in the broker. Only then issue compulsory probes and `play.finish` debrief rubric. For blind Play use a neutral wire envelope with one required string `response` and no other keys. Only after choice, probe and capture commit does the broker return the inner Play schema and rubric. Parse that string once as strict JSON and validate as Play. Reject early output. Reject invalid clock claims from model latency. Each tester must explicitly pass both 4/4 scales from [D](LOOP_DESIGN.md#scoring-contract). S1 input/release, S2 feedback (default p95 ≤100 ms across ≥30 instrumented actions), S3 measured smoothness and visibility, S4 recovery without loss. E1 unaided discovery (30 s first action, 90 s payoff), E2 learned consequence, E3 voluntary choice, E4 exercised motivation without pressure or >20 s unexplained stall. Predeclare clock and genre equivalents. Raw traces can supply objective counts. C recomputes binary scores and checks anchors. Missing or contradictory mandatory evidence blocks. Fresh QA, listener and judge see raw evidence independently before author/tester conclusions. No synthetic human retention claim.

## Release protocol

### Every remote mutation

1. C and R independently validate the live grant, provenance of `Decision`, run, expiry, exact hash set, fresh principal and zero cost. The grant is standing until revoked (`validUntil=null`). Deny everything outside `Policy.actions`, including old targets, additional places, arbitrary PATCHes, role/permission changes, store operations, badges, spending, ads, subscriptions, personal identity steps and unrequested rollback. Only restricted asset Use to this U is authorized. A new universe requires the current run's own create intent and a proven create receipt before any subsequent mutation. Never adopt another game's U by name, pitch, user-supplied ID or shared owner.
2. R prepares a closed `Effect` and `Intent`. `payload=sha256(canonical(Effect))`. `target` is the pre-read Target hash except create, `prior` is its head V or null before a head exists. `key=sha256(canonical([run,owner,op,logical,U,P,prior,payload]))` with null U/P/prior for create. Reserve one create slot for the run even if payload changes. Reserve logical asset/SKU, publication and UI step across attempts. `attempt` starts at 1. Previous uncertainty fences even changed payloads. Bind effect to Director approval scope, state, expected postcondition, current policy and deadline. For `test`, `approve_private` explicitly authorizes the pinned suite on the returned V and bounded verifier retries. `approve_public` includes any required post-exposure tests.
3. **Flush `IntentSaved` before every send**, including each PATCH, upload, permission, version-task POST, pass/product creation, declaration autosave, questionnaire submission, audience action and sale. C passes the committed intent hash to a single trusted child. Child checks that the caller still owns the dispatch, the intent remains unconsumed and all guards still hold. Re-read identity/visibility/settings/head at last responsible moment. One call, no automatic HTTP retry. Persist `Received` with intent hash, operation ID/path, IDs, observed version, time and safe proof immediately, then poll by read. Actor cannot send twice through the same dispatch. After any restart a saved intent without result is potentially sent.
4. Reconcile after each effect and before any related successor. `pending` → wait by operation ID. `applied` → require matching independent post-read. `absent` or `rejected` permits a fresh authorized intent only with authoritative evidence of no effect. Missing search result, stale listing, timeout, 429 or an expected version increment alone is insufficient. `uncertain`, conflicting evidence, drift or unknown target → read-only investigation then BLOCKED at deadline. Never create again on an ambiguous response. If a version exists but verification failed, distinguish `deployed_unverified` or `failed` from the previous verified head. Reverify V first. No compensating write outside the grant. Report actual exposure and sales even on failure.

### Private target, assets and version

Routes relative to `https://apis.roblox.com`. At commissioning check [OpenAPI](https://create.roblox.com/docs/cloud/openapi.json), [scope map](https://create.roblox.com/docs/cloud/reference/scopes), [API keys](https://create.roblox.com/docs/cloud/auth/api-keys) and installed support. Experimental operations require a positive capability. Use deterministic publisher calls on the owner's approved resources. No general model HTTP access.

| Effect | Required action and reconciliation proof |
|---|---|
| `create` | Director `approve_stage`. Inventory before create. `POST /universes/v1/universes/create`, approved templatePlaceId, `isPublish=false`, personal owner, no group. Persist both IDs and receipt. If lost, require unique attributable creation evidence or stop. |
| `configure` | `GET /cloud/v2/universes/{U}` and `…/{U}/places/{P}` must agree on owner, paths, root flag, privacy, permissions, settings and head. Narrow PATCH masks for display name, description, seats or supported devices alone, one resource per intent. Preserve audience and existing data. Repeat inspection before and after every write. |
| `asset`, `grant_use`, `listing` | [Assets API](https://create.roblox.com/docs/cloud/guides/usage-assets) `POST /assets/v1/assets`, approved owned original, provenance and expected zero price. Poll `GET /assets/v1/operations/{id}`, require done, no error, specific approved moderation plus ID, revision, owner, type, backing images and mesh children. `PATCH /asset-permissions-api/v1/assets/permissions` only Universe Use. Verify permission and actual hosted load in U. Verify sound audibility in Studio. `PATCH /assets/v1/assets/{P}?updateMask=icon` or `previews` using approved images and ordered list, then verify effective art and crop. Quota/fees/rejection → original alternative or block, no evasion. [Artwork](https://create.roblox.com/docs/cloud/guides/experience-icons-and-thumbnails) |
| `publish` | Director `approve_private` on regression, clean binary, target and prior head. Reject changed EditableImage, EditableMesh, PartOperation, SurfaceAppearance and BaseWrap on this [API route](https://create.roblox.com/docs/cloud/guides/usage-place-publishing). Rehash open immutable binary, verify magic and size. `POST /universes/v1/{U}/places/{P}/versions?versionType=Published` as octet-stream. Record versionNumber immediately. Read all relevant `GET /assets/v1/assets/{P}/versions` pages with published filter. Require returned V is current and private. Compare retrievable bytes when supported, otherwise require acknowledged exact upload plus history and unique versioned content assertions. No claim of remote SHA without bytes. |
| `test` | Separate intent per [exact-version task](https://create.roblox.com/docs/cloud/reference/features/luau-execution) `POST /cloud/v2/universes/{U}/places/{P}/versions/{V}/luau-execution-session-tasks`. Save returned task path, require U/P/V, poll `GET /cloud/v2/{path}` and page `…/logs`. Require COMPLETE, no errors, nonce, named assertions and counts for cold boot, actual content fingerprint, inputs/state logic, asset mapping and segment regressions. No production stores, purchases, external HTTP or SavePlaceAsync. Recheck head, permissions and visibility. Verification references the publish intent/receipt and exact Check proofs for tests, each linked to its own task receipt. A matched private head requires fresh tests without re-upload. |

### Catalog before freeze, sales after release

* The Director may choose no commerce. Otherwise require a research-anchored default Robux price, voluntary benefit, paid power included, and explicit duration. No free path is required. Paid random items, waits and failure offers are allowed within Roblox's own rules. A price charged to a willing player is distinct from owner spending. **Zero owner spending** including tests. [Passes](https://create.roblox.com/docs/production/monetization/passes) and [developer products](https://create.roblox.com/docs/production/monetization/developer-products) require a published accessible game. Use a verified private segment first. With one segment, close a free baseline then schedule the catalog integration segment before RC. If private creation is unsupported, omit the item and prompts and ship the free path. Never expose a game to provision sales.
* Director `approve_stage` binds draft Catalog per U. Read all creator pages before any create. One `catalog_off` POST per stable key to `/game-passes/v1/universes/{U}/game-passes` or `/developer-products/v2/universes/{U}/developer-products`. Send multipart name, description, approved image if applicable, price, `isForSale=false` explicitly, no managed experimentation. Verify creator read-back via collection `/creator` and `/{itemId}/creator`, exact U, item kind, hosted ID, price and absence of sale. Reconcile by returned ID and unique matching prior inventory. Missing response with ambiguous SKU blocks. Never create duplicates. Pin IDs before build and repeat all impacted tests after changes.
* Gate prompts on current sale, allowed policy, actual live price from [MarketplaceService](https://create.roblox.com/docs/reference/engine/classes/MarketplaceService) and voluntary input. Test cancel and restore. Server refreshes pass ownership on join and after purchase and reapplies idempotently. One server `ProcessReceipt` dispatcher for developer products, atomic durable PurchaseId plus benefit, `PurchaseGranted` only after commit or known grant, `NotProcessedYet` on transient failure. Test fake decline, disconnect before/after commit, concurrent duplicates across servers, retry, unknown product, stale entitlement, storage failure, reconnect, forged client event and price mismatch. Never grant from UI closure. No automated checkout. Real purchase remains untested. Preserve entitlements, including if sales later cease.
* Resolve the hash cycle explicitly. `Build.catalog` points to the immutable off-sale ID map with `receiptTests=null`. A *new* final Catalog binds each unchanged item to its passing Check Manifest on that Build. `Dossier.commerce` references this final snapshot with actual sale flags, plus evidence of intended offer text. Never mutate the original Catalog. Creator reads retain locally approved rationale separately from observed fields.
* Only after public verification on that same V, Director `approve_sale` names the exact final Catalog and eligible subset. One `sale` intent per item for PATCH `/{itemId}` with `isForSale=true`. Validate current product identity, off-sale state, price, fake receipts, public access and grant immediately before enabling. Verify creator and effective public state after each item. Record CatalogRead and refresh public Verification. Known denial leaves that item off and records partial/no sales. Uncertain or wrong sales stop further changes and raise BLOCKED with affected IDs. No authorization inferred for refunds, account changes or unpublishing. An optional off-sale catalog never prevents an otherwise successful free release.

### Public gate and Codex computer use

1. At pitch time probe known eligibility through authorized read-only mechanisms. Recheck after U exists and immediately before exposure. Distinguish `fail` with exact reason from `unknown`. The checked OpenAPI specifies legacy-cookie auth for `develop.roblox.com/v1/universes/user-public-publish-eligibility` and `…/{U}/activation-eligibility`. Never extract cookies. Universe visibility is read-only. Legacy activation is no substitute for a content declaration. Do not access Creator Hub via AI even for preflight without an applicable platform-permission basis.
2. [Release requirements](https://create.roblox.com/docs/production/publishing/publish-games-and-places#release-requirements) include good standing, account age ≥2 days, completed age check and content answers for initial 16+ release. [Kids and Select](https://create.roblox.com/docs/production/publishing/kids-and-select) add age-appropriate existing verification, 2FA, qualifying existing Plus/Premium history or a forbidden fee, eligible rating and platform evaluation including genuine player engagement. [Current ratings rollout](https://create.roblox.com/docs/production/promotion/content-ratings) can involve later IARC review. No age, ID, liveness, human check, login, purchase, fee, account change, legal acceptance or manufactured traffic. Missing baseline or selected audience prerequisite → finish verified private with the exact cause. Unknown eligibility is never represented as a failed age check.
3. Design for all ages by default. Director chooses the supported initial audience from shipped content and eligibility. Record every truthful disclosure at the highest applicable intensity/frequency, including rare content. Roblox assigns the rating. Do not invent a label, overstate content or omit risk to widen reach. An explicitly chosen eligible 16+ initial release of all-ages content is possible. Never silently substitute that for required Kids/Select reach. Record actual geographic/age reach, default `Content May Vary` when assigned, and pending evaluation separately. No promise of automatic all-ages access.
4. Freeze Dossier with Build, latest private Target, inventory of reachable code, scenes, sounds, text, rare events, social/UGC, purchases and updates, exact listing, questionnaire revision/form, answers, audience, devices, eligibility, commerce and recovery. Each answer has an anchored basis. A fresh Astra release judge reviews the immutable draft including all branches. Create a new Dossier adding only `Answer.reviewer` hashes pointing to the passing Review, avoiding self-reference. Changed answers, form, listing, configuration or build force review again. No null answer or unresolved discrepancy. Director `approve_public` binds that bundle, exact U/P/V, pre-exposure conditions and permitted steps.
5. Only with documented Roblox authorization for this particular AI use and a commissioned restricted Codex computer-use channel, operate the owner's **already signed-in** Creator Hub browser tab. Use browser-specific APIs, pinned origin, owner ID, exact U and form/step fingerprints. No tab sweep, personal data capture, general browser worker or script injection. If a native operation is required apply S guard. Only Astra xhigh may interpret screens. The trusted step gate compares the sanitized screen with the frozen answer and expected effect before forwarding one action. If a direct CUA tool cannot enforce that interlock, `hub_step_unmediated` blocks. Do not click through a takeover, identity check, terms or security prompt.
6. Treat even the first autosaved answer as potentially exposing the game. Log separate `declaration` or `audience` intents for each mutating interaction. After each, verify the saved answer/step, effective access, owner, root, V, reach and moderation. If submission itself releases the game, skip any redundant switch. On changed form stop before the next action, inspect and repeat approval only if still private and safe. Confirm public visibility and actual approved access, listing, rating, devices, no unexpected sales and unchanged verified V immediately and again after a bounded five-minute health read. No automated Player join. `Verification.publicProof` binds the approved dossier, action receipts, final Target and health proof. Unknown effect is an incident even when the last confirmed state was private.

## Acceptance by package

All tests are future implementation requirements. Run in fresh temporary roots with fake clocks, credentials, CLI streams, desktop and network by default. Inject fakes by constructor/callback in tests, never by a production override. Each test asserts the exact rejected gate and call count as well as exit code. Failure fixtures have paired good controls.

| Package / test command from L | Required passing oracles |
|---|---|
| C · `python -B -m unittest discover -s tests -p test_core.py` | Validate bundle, every Event→body map and round-trip. Fake pitch → one accepted segment → fresh RC → verified private with specific blocker, or approved fake public with and without sales. Exactly one create, one send per distinct approved upload, no RC duplicate, six independent Plays minimum. Compare replayed State, outstanding charges, status, digest and evidence links. Interrupt after every append/flush and send boundary, resume twice. Torn tail recovers, reordered log, lost checkpointed bytes, stale job, two writers, wrong owner, drift, secret canary, role swap, missing effort, fallback, malformed Claude result, expired grant and forged receipts fail closed. Exercise all exits including cancellation during wait/write. |
| P · `python -B -m unittest discover -s tests -p test_roles.py` | Render every allowed role/kind and reject every other pair. Seed author claims, private thresholds, prior verdicts, control keys, URLs with instructions and solution text. None reaches blind prompts, schemas, paths or handles. Grinder cannot see forced tasks until voluntary choice. Reject forced repeat, coaching, missing action, unanchored scores, repeated tester, asset claim without camera proof, misleading price and early public approval. Include open reference success and unavailable/footage-only fallback. Hold out a second trap set, zero critical false passes and ≥90% labels correct on each, report sample sizes. |
| T · `python -B -m unittest discover -s tests -p test_build.py` | Two slugs share no IDs, names, saves or graph roots. Real shared tools build, restore and compare a minimal temporary place. Break a source, named assertion, migration, balance invariant, receipt handler, asset, diagnostic exclusion and remote. Fail each. Reject editable wrapper, Lune injection, arbitrary recipe argument, profile, junction, case alias, traversal, ADS and off-tree Rojo include. Verify O receives only bounded diagnostics. No network. |
| S · `python -B -m unittest discover -s tests -p test_studio.py` | Simulate OFF/unknown before and during every action. Zero further desktop calls. Reject wrong PID/start, Studio/window/nonce, no EndTest, missing second view, mouse posing as touch, replayed Control, scripted exploratory shortcut, altered camera, stale picture, missing PCM, excess drift and high p99 under good mean. Live qualification separately demonstrates solo and pair, actual control, clean parity, foreground unrecorded timings, exact client-only audio and watchdog shutdown. |
| M · `python -B -m unittest discover -s tests -p test_media.py` | Prove only issued handles resolve. Variable frame-rate event samples map to source time, dense and disputed frames preserve order. Invalid channels, text-only response, leaked label, shuffled order, missing or silent stream, swapped stereo, clipping, missed warning, seam and timing offset all fail their gate. Test native and converted routes. Actual Astra cold challenge and production control are separate live receipts. |
| R · `python -B -m unittest discover -s tests -p test_release.py` | For **each of 11 operations**, fake loss before send, after send, after result and before post-read. Assert no send before flushed intent, no replayed write under uncertainty, no duplicate after application. Test malicious policy edits, old U/P, wrong user, missing scopes, paid path, pagination, 429, pending/rejected moderation, unsupported change, superseding V, missing task assertion and current public exposure. Simulate unavailable Hub permission, unknown age, required fee, browser identity drift, edited answer, autosave release and ambiguous final click. Verify private only when proven. Test both item kinds, private creation denial, forged receipts, price drift, sale before public, partial activation and unknown sale. Check sentinel never reaches stdout, stderr, jobs, archives or reports. |

## Integration order

1. **Freeze and fan out.** C supplies `contracts.py` names and canonical fixture bytes first. P, T, S, M and R can begin against this schema and their own fakes immediately. Each lead returns requested dependency pins to C. Resolve local `mcp` import collision before integration. No shared mutable task tree.
2. **C + P.** Prove route qualification, packet separation, budget exhaustion and a complete fake pitch to both verified outcomes. Run CLI sensory experiments now. If audio or effective route evidence cannot pass, resolve that transport before spending effort on more prompts.
3. **T + S and M in parallel.** T produces a minimal playable fixture and a known-broken twin. S proves solo, two clients, controllable touch, recording and replay. M proves real receivers can inspect the resulting evidence. C joins exact trial IDs through the interactive callback. R develops only against fake remotes and permitted read-only reads.
4. **Connect R last.** Replay every uncertain boundary through real C with fake R services. Confirm no-gate bypass, no owner-secret propagation and no targeting existing games. Run one offline pitch with the real template, protected suites and disposable storage. Rehearse cancellation and restart with pending operation paths.
5. **Commission on this PC.** Record capabilities and timings per installation fingerprint. Re-run affected checks on changes. The first authorized pitch's own new private target is the live write canary. Do not require another throwaway universe, owner approval or test publication. A failed live gate stops its lane. No public or paid commissioning experiment.

## Deferred work and accepted risk

| Deferred or excluded from v1 | Risk accepted and remaining control |
|---|---|
| Per-process Windows users, generated ACLs, Job Objects, custom handle/egress filters, VM and independently signed log heads | Same-user malware, native tool exploits and orphaned children can evade application controls or rewrite history. Use only a trusted host, closed tool surfaces, isolated clean environments, no ambient shell, sentinel tests, ordinary non-inherited pipes, fences and conservative recovery. If the worker can read credentials or write policy through an enabled path, it cannot run. |
| Concurrent runtime jobs, lease renewal, distributed queues, multiple machine runs and automatic daemon | Lower throughput and an interrupted machine needs the normal resume entry point. One lock and durable generations bound collisions. No daemon required for a running pitch. |
| Formal milestone ladder, permanent producer, agent TOML mirrors, smart incremental evidence reuse and self-improving harness | Less production forecasting and more repeated testing. Director protects the cut line, simple caps and full RC rerun retain closure. |
| More places, groups, old game adoption, live migrations, privileged Studio publishing fallback and automated rollback | Some pitches or unsupported instances cannot ship. Keep one root, current save compatibility, compatible recovery archive and precise blocker. No destructive repair. |
| Physical phone/console farm, human cohorts, automated Player, real checkout and external reference reconstruction | Studio cannot prove phone thermals, live-only branches, demand or actual payment. Report gaps and block required unsupported claims. Prohibited automation stays excluded. |
| Home personalization, localization service pipelines, badges, rewarded ads, subscriptions, sponsorships, paid discovery, recurring monitoring and post-launch tuning | Less reach and revenue and no continuing health coverage. Verify primary listing, safe free play and bounded launch health. Never spend. |
| Autonomous audience rollback, refunds, owner-only verification, accepting legal terms and undisclosed Hub access | No automatic cure for unintended exposure. Refuse unqualified UI paths, halt on uncertain writes and surface exact incident. These actions require a separate lawful capability or authority. |
| Automatic screenshots shared externally, cloudfs exporter and notifications | Local-only evidence. Any later authorized sharing follows `R/AGENTS.md` cloudfs rules. |

## First real pitch commissioning checklist

- [ ] From L verify paths, user grant ownership, owner evidence independently, pinned hashes, Python dependencies, CLI versions, reviewed profiles, shared tools, sound library, Studio build, disk capacity and machine lock. No package can change its own inputs during a run.
- [ ] Pass six offline suites, golden replay, negative controls, archive restore and every lost-response trace. Run `python -B loop.py commission`. No real remote mutations.
- [ ] Run `python -B loop.py commission --live`. Demonstrate Astra xhigh provenance with valid structured replies, false-route denial and sentinel containment. Qualify optional Opus or disable it. No broad read, alternate model, unauthorized writes or credential-bearing worker.
- [ ] Pass blind audio, catalog preview and visual controls end to end. Confirm dedicated sound and independent listener can hear a real Studio mix. Prove ordered frame packets reach Astra. Requalify on change.
- [ ] Immediately before each actual desktop action check global switch. On the disposable fixture prove live solo, touch, exploratory feedback, two clients, clean vs diagnostic equivalence, switch-loss **simulation**, client-only capture, trace sync and matched unrecorded metrics. No toggling or Player.
- [ ] Confirm publisher-only vault lookup, correct creator, future-universe scope, target isolation, API schemas, storage and moderation constraints by authorized reads. Record independently known ownership, public eligibility, Hub permission, capability of the browser interlock and sales prerequisites. A missing public-only capability sets the private ceiling. Missing required private capability cannot yield success.
- [ ] Run one real `pitch` without follow-up prompts. Verify first segment's own new private U/P, moderated assets, clean upload, V, paged version tests, fresh privacy check and retest of V without another upload. Preserve precise outcomes even if the public path is unavailable.
- [ ] At RC require new blind trials, QA, mix, independent release review and Director decisions. Confirm final version, audience, reach and per-item sale flags through read-back. Compare replay with status and digest. End game report with the verified root URL and version, labeling any current uncertainty separately. No extra feature work after the terminal event.

## Evidence map

* Design baseline and supervisor rationale — [L/design/LOOP_DESIGN.md §§B–J](LOOP_DESIGN.md), [L/research/agent-loop-guidance.md §§2–4](../research/agent-loop-guidance.md), [evaluation design](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents), [Codex sandbox boundaries](https://openai.com/index/inside-the-codex-sandbox/).
* Live feasibility and release mechanisms — [L/research/play-and-publish-feasibility.md](../research/play-and-publish-feasibility.md), [R/AGENTS.md](../../../AGENTS.md), [S/README.md](../../../collect-the-fallen-stars/README.md), [S/Publish-Game.ps1](../../../collect-the-fallen-stars/Publish-Game.ps1), [S/work/publish.py](../../../collect-the-fallen-stars/work/publish.py). Borrow mechanisms only.
* Gameplay, copy, art, performance and audio oracles — [L/research/roblox-lessons.md](../research/roblox-lessons.md), [S/outputs/Copy-checklist.md](../../../collect-the-fallen-stars/outputs/Copy-checklist.md), [S/work/moonpier/pair/README.md](../../../collect-the-fallen-stars/work/moonpier/pair/README.md), [S/work/framepass/README.md](../../../collect-the-fallen-stars/work/framepass/README.md), [S/work/chamber/README.md](../../../collect-the-fallen-stars/work/chamber/README.md), [S/work/whale-lab/listen.cpp](../../../collect-the-fallen-stars/work/whale-lab/listen.cpp). These historical examples supply no current qualification.
