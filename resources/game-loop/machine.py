"""The v1 ordered fold and scheduler. No execution or network calls in this module."""
from __future__ import annotations

import draft as release_draft
from collections import Counter
import math
from collections.abc import Iterable
from copy import deepcopy
from datetime import datetime, timedelta
from secrets import token_hex
from typing import Any

import host
from contracts import (EFFORTS, OPUS, Ctx, Doc, Fault, Hash, Read, Work, _GRANT, _HOME, _clean, _loads, _require,
                       _sha, canonical, coverage, projection, validate)
from journal import _BODY, _time

# Only jobSec, toolsPerJob and concurrentJobs bind, and they bound one job. The run itself has no cap.
# The rest stay in the Run record so earlier runs still replay.
_LIMITS = dict(wallSec=259200, astra=220, opus=220, concurrentJobs=1, toolsPerJob=500,
               jobSec=14400, repairs=3, replans=1, readRetries=2, storageMiB=40960,
               reserveSec=21600, reserveAstra=25, reserveOpus=20)
_FREE = 5 * 2**30  # Bytes of disk below which nothing starts and a build waits
_SPEND = dict(elapsedSec=0, astra=0, opus=0, tools=0, storageMiB=0)
_OWNER = host.OWNER
_PANEL = ("newcomer", "grinder", "mobile")
_FIRST = "specialist"  # The one tester of a version that has just gone to Roblox
_EXTRA = 3  # Parts the designer may add to the first Plan. Without an end the game would never reach its review
_OUTPUT = dict(research="Research", builder="Patch", mechanical="Patch", art="Art",
               sound="Sound", copy="Review", qa="Review", listen="Review", judge="Review",
               play="Play", director="Decision", probe="Probe")
_SCOPES = dict(runner="Indexed Built Measured Captured Probed",
               publisher="Probed Received Reconciled Verified Inspected CatalogRead Measured",
               play="Captured Measured Indexed ChoiceSealed", research="Captured Measured Indexed", judge="Indexed",
               copy="Indexed", listen="Indexed", sound="Indexed", art="Indexed", probe="Indexed")
_AUTH = dict(create="approve_stage", configure="approve_stage", asset="approve_stage",
             grant_use="approve_stage", listing="approve_stage", catalog_off="approve_stage",
             publish="approve_private", test="approve_private", declaration="approve_public",
             audience="approve_public", sale="approve_sale")
_BLIND = dict(type="object", properties={"response": {"type": "string"}},
              required=["response"], additionalProperties=False)


def _cursor(phase: str, segment: str | None = None, step: str | None = None,
            milestone: str = "concept") -> Doc:
    return dict(phase=phase, segment=segment, step=step, milestone=milestone)


def limit(run: Doc, key: str) -> int:
    """A run admitted under smaller limits gets the present ones."""
    return max(run["limits"][key], _LIMITS[key])


def reserve(state: Doc, run: Doc, now: datetime, seconds: int) -> None:
    elapsed = (now - datetime.fromisoformat(run["start"])).total_seconds()
    _require(seconds >= 0 and elapsed >= state["used"]["elapsedSec"], "clock_rollback")
    _require(seconds <= limit(run, "jobSec"), "job_limits")


def _prior(event: Doc, read: Read) -> list[Doc]:
    if hasattr(read, "events"):
        return read.events
    prev = event["prev"]
    events = []
    while prev:
        item = read("Event", prev)
        _require(_sha(canonical(item)) == prev and len(events) < event["seq"], "history")
        events.append(item)
        prev = item["prev"]
    return events[::-1]


class _View:
    def __init__(self, state: Doc, events: Iterable[Doc], read: Read):
        self.s, self.e, self.r = state, list(events), read
        self.c = state["cursor"]
        self.phase, self.step = self.c["phase"], self.c["step"]
        self.rc = self.c["milestone"] == "rc"
        self.run = release_draft.active_run(read("Run", self.e[0]["body"]), state)
        self.start = next((e["seq"] for e in reversed(self.e) if e["type"] == "OwnerRevised" or e["type"] == "Moved" and
                           read("Move", e["body"])["from"]["phase"] not in ("WAIT", "RECONCILE")), 0)
        # From the end, because every event makes a view and a long run has very many of them.
        self.epoch = next((e["seq"] for e in reversed(self.e) if e["type"] == "Moved"
                           and read("Move", e["body"])["to"]["step"] in ("SPEC", "MAKE", "BUILD") or e["type"] == "OwnerRevised"), 0)
        self.progress = next((p for p in state["segments"] if p["segment"] == self.c["segment"]), None)
        self.spec = self.progress["spec"] if self.progress else None
        self.build = state["candidate"]

    def last_seq(self, kind: str) -> int:
        return next((e["seq"] for e in reversed(self.e) if e["type"] == kind), 0)

    def rows(self, kind: str, since: int = 0) -> Iterable[tuple[str, Doc]]:
        for e in reversed(self.e[since:]):
            if e["type"] == kind:
                yield e["body"], self.r(_BODY[kind], e["body"])

    def last(self, kind: str, since: int = 0) -> tuple[str, Doc] | tuple[None, None]:
        return next(self.rows(kind, since), (None, None))

    def result(self, kind: str, since: int = 0) -> Iterable[tuple[str, Doc]]:
        for _, result in self.rows("Reported", since):
            if result["kind"] == kind:
                yield result["data"], self.r(kind, result["data"])

    def decision(self, action: str, since: int | None = None) -> tuple[str, Doc] | tuple[None, None]:
        return next(((h, d) for h, d in self.rows("Decided", self.start if since is None else since)
                     if d["action"] == action), (None, None))

    def applied(self, op: str, since: int = 0) -> tuple[str, Doc] | tuple[None, None]:
        return next(((h, d) for h, d in self.rows("Reconciled", since)
                     if d["status"] == "applied" and self.r("Intent", d["intent"])["op"] == op), (None, None))

    def source(self) -> Hash | None:
        return next((h for h, m in self.rows("Indexed") if m["kind"] == "source"), None)

    def facts(self) -> tuple[Hash, ...]:
        hashes = []
        for e in self.e[self.epoch:]:
            if e["type"] in ("Measured", "IssueChanged"):
                hashes.append(e["body"])
            elif e["type"] == "Reported":
                result = self.r("Result", e["body"])
                if result["kind"] in ("Review", "Play"):
                    hashes.append(result["data"])
        return tuple(hashes)


def _pass(check: Doc) -> bool:
    return (check["result"] == "pass" and bool(check["anchors"])
            and Counter(check["expected"]) == Counter(check["observed"])
            and len(check["expected"]) == len(set(check["expected"])))


def _review_ok(d: Doc) -> bool:
    return (d["verdict"] == "pass" and not d["gaps"] and not d["issues"]
            and all(f["result"] == "pass" and f["anchors"] and not f["counterexample"]
                    for f in d["findings"]))


def _sources(v: _View) -> list[Doc]:
    return [e for e in v.e if e["type"] == "Indexed" and v.r("Manifest", e["body"])["kind"] == "source"]


def handed(v: _View) -> int:
    """Where the current source came in by hand rather than from a job."""
    last = _sources(v)[-1:]
    return last[0]["seq"] if last and last[0]["actor"] == "supervisor" else 0


def _set_aside(v: _View) -> Doc | None:
    """The source this part's unmerged art and sound were made on, before a version made by hand went out first."""
    found = _sources(v)
    if found[-1]["seq"] > v.start:
        return None  # The part has merged since it was taken up again
    for e in reversed(v.e):
        if e["type"] == "Moved":
            m = v.r("Move", e["body"])
            if (m["from"]["segment"], m["from"]["step"]) == (v.c["segment"], "MAKE") and m["to"]["segment"] != v.c["segment"]:
                return next((x for x in reversed(found) if x["seq"] < e["seq"] and x["actor"] != "supervisor"), None)
    return None


def adoptable(v: _View) -> bool:
    """Whether a version made by hand can become the source now. It must not strand a builder's unmerged work."""
    # Once a version is on Roblox only its later checks are left, and the owner's next version need not wait for them.
    out = v.step != "PRIVATE" or not v.rc and bool(v.last("Verified", v.start)[0])
    if (v.phase == "RC" or v.phase == "SEGMENT" and handed(v)) and out and v.last("Closed")[0] \
            and (v.phase == "RC" or v.c["segment"] == v.last("Closed")[1]["segment"]):
        # The owner's next version replaces the last one at once. The review of the whole game starts again on it.
        return not v.s["jobs"] and not v.s["pending"]
    return bool(not v.s["jobs"] and not v.s["pending"] and v.last("Closed")[0]
                and (v.phase == "SELECT" or v.phase == "SEGMENT" and (v.step in ("MAKE", "STAGE") or v.step == "SPEC"
                     and v.last("Closed")[1]["segment"] == v.c["segment"]))  # A hand-made version was sent back
                and not any(r["kind"] == "Patch" for _, r in v.rows("Reported", v.start)))


def gives_way(v: _View) -> bool:
    """Whether a running job ends when a new version made by hand arrives. A new part's own work is finished first."""
    return adoptable(v) and not _under_way(v)


def finished(v: _View) -> bool:
    """Whether every part is on Roblox and only the review of the whole game is left. That one is for a public release."""
    if handed(v) > v.start:
        return False  # A version made by hand goes out first
    if v.phase == "RC":
        return v.step != "PRIVATE"
    if turning(v):
        return False
    return v.phase == "SELECT" and not _under_way(v) and all(
        p["status"] == "closed" for p in v.s["segments"] if
        next(x for x in v.r("Plan", v.s["plan"])["segments"] if x["id"] == p["segment"])["required"])


def _open(v: _View) -> list[Doc]:
    """The parts of the Plan that can be started now."""
    closed = {p["segment"] for p in v.s["segments"] if p["status"] == "closed"}
    return [p for p in v.r("Plan", v.s["plan"])["segments"] if p["id"] not in closed and set(p["depends"]) <= closed]


def _under_way(v: _View) -> str | None:
    """The part whose frozen Spec was set aside to publish a version made by hand."""
    return next((p["segment"] for p in v.s["segments"] if p["status"] == "active" and p["spec"]), None)


def _handover(v: _View) -> str:
    """The part a version made by hand goes on with: the open one if its builder's work is in the source, else the last closed."""
    part = _under_way(v)
    frozen = next((e["seq"] for e in reversed(v.e) if e["type"] == "Decided" and
                   (d := v.r("Decision", e["body"]))["action"] == "freeze" and d["cursor"]["segment"] == part), 0) if part else 0
    jobs = {j["id"] for _, j in v.rows("Dispatched", frozen) if j["cursor"]["segment"] == part} if frozen else set()
    patch = next((e["seq"] for e in v.e[frozen:] if e["type"] == "Reported" and
                  (r := v.r("Result", e["body"]))["kind"] == "Patch" and r["job"] in jobs), 0) if jobs else 0
    merged = patch and any(e["actor"] != "supervisor" and e["seq"] > patch for e in _sources(v))
    return part if merged else v.last("Closed")[1]["segment"]


def _rounds(v: _View) -> int:
    """How often the Director returned this segment's Spec since its last freeze, or its source or judged build at all.

    Repairs of failed tests happen at other steps and do not count.
    """
    # The code of a part is reviewed once it is on Roblox. Before 25 December 2026 that was at STAGE, so both count.
    alike = {"STAGE": ("STAGE", "PRIVATE"), "PRIVATE": ("STAGE", "PRIVATE")}
    step, n = v.step if v.step in ("SPEC", "MAKE", "STAGE", "PRIVATE") else "JUDGE", 0
    for e in reversed(v.e):
        if e["type"] == "OwnerRevised":
            break
        if e["type"] != "Decided":
            continue
        d = v.r("Decision", e["body"])
        if (d["cursor"]["segment"], d["cursor"]["milestone"]) != (v.c["segment"], v.c["milestone"]):
            continue
        if step == "SPEC" and d["action"] == "freeze":
            break
        n += d["action"] in _FIX and d["cursor"]["step"] in alike.get(step, (step,))
    return n


def settled(v: _View) -> bool:
    """Reviewers always find something more. After these rounds their open issues travel with the build.

    Tests, measurements and frame times still have to pass.
    """
    return v.step == "SPEC" or _rounds(v) >= 2


def open_issues(review: Doc) -> str:
    rows = [f"{i['severity']} · {i['criterion']} · Expected {i['expected']} Actual {i['actual']}"
            for i in review["issues"] if i["status"] != "closed"]
    rows += [f"{f['criterion']} · {f['counterexample'] or f['observed']}" for f in review["findings"]
             if f["result"] != "pass" and not review["issues"]]
    return "\n".join("- " + r for r in [*rows, *review["gaps"]])


def _clears(d: Doc) -> bool:
    """A reviewer who found nothing wrong. Something nobody could measure is a gap, not a fault in the game."""
    return (d["verdict"] != "fail" and all(f["result"] != "fail" for f in d["findings"])
            and all(i["severity"] == "minor" or i["status"] == "closed" for i in d["issues"]))


def clocked(read: Read, d: Doc) -> None:
    """The choice was timed when it was sealed. Testers mix up its game and wall times, so the record fills it in."""
    _, sealed = _View(read.state, read.events, read).last("ChoiceSealed", read.state["generation"])
    if sealed and sealed["trial"] == read.state["trial"]:
        d["choiceMs"] = sealed["gameMs"]


def _play(v: _View, d: Doc, measured: bool = True) -> None:
    trial = v.r("Trial", v.s["trial"])
    _require(trial["mode"] == "explore" and trial["id"] == d["trial"] and
             all(trial[k] == d[k] for k in ("spec", "build", "persona", "profile", "seed")), "play_trial")
    _require(not any(p["trial"] == d["trial"] for _, p in v.result("Play")), "duplicate_play")
    captures = {h: c for h, c in v.rows("Captured", v.s["generation"])}
    _require(d["capture"] and all(c in captures and captures[c]["verified"] and
             captures[c]["trial"] == d["trial"] for c in d["capture"]), "play_capture")
    _,sealed = v.last("ChoiceSealed", v.s["generation"])
    _require(sealed and sealed["trial"] == v.s["trial"] and d["choiceMs"] == sealed["gameMs"]
             and (sealed["choice"] == "quit") == bool(d["quit"]),"choice_binding")
    if d["verdict"] != "pass":
        return
    files = {captures[h][k]["sha"] for h in d["capture"] for k in ("video", "audio", "trace", "pts")}
    _require(hasattr(v.r, "log"), "trace_access")
    trace = v.r.log.raw(captures[d["capture"][0]]["trace"]["sha"])
    rows = [_loads(line) for line in trace.splitlines()]
    for row in rows:
        _require(set(row) == {"kind", "data"} and row["kind"] in ("Action", "Control", "Sample"), "trace")
        validate(row["kind"], row["data"])
    choices = [(i, row["data"]) for i, row in enumerate(rows)
               if row["kind"] == "Sample" and row["data"]["name"] == "choice"]
    _require(len(choices) == 1 and choices[0][1]["value"] == 1 and
             d["choiceMs"] == choices[0][1]["gameMs"], "choice")
    pos = choices[0][0]
    controls = [(i, row["data"]) for i, row in enumerate(rows)
                if row["kind"] == "Control" and row["data"]["kind"] not in ("wait", "stop")
                and row["data"]["phase"] != "up"]
    _require(len({ctrl["frame"] for i, ctrl in controls if i < pos}) >= 2
             and any(i > pos for i, _ in controls)
             and sum(row["kind"] == "Action" for row in rows[:pos]) >= 2, "play_cycles")
    if d["persona"] == "mobile":
        _require(any(ctrl["kind"] == "touch" for _, ctrl in controls)
                 and all(ctrl["kind"] not in ("key", "button") for _, ctrl in controls), "touch")
    delays = sorted(row["data"]["value"] for row in rows if row["kind"] == "Sample"
                    and row["data"]["name"] == "feedback" and row["data"]["unit"] == "ms")
    _require(len(delays) >= 30 and delays[0] >= 0 and delays[math.ceil(len(delays)*.95)-1] <= 100,
             "feedback_trace")
    observed = {(a["data"]["wallMs"],a["data"]["gameMs"],a["data"]["input"],a["data"]["anchor"]["locator"])
                for a in rows if a["kind"]=="Action"}
    _require(all((a["wallMs"],a["gameMs"],a["input"],a["anchor"]["locator"]) in observed
                 and a["anchor"]["file"] == captures[d["capture"][0]]["trace"]["sha"] for a in d["actions"]),
             "trace_actions")
    scores = Counter(f["criterion"] for f in d["findings"] if f["result"] == "pass" and
                     any(a["file"] in files and a["atMs"] is not None for a in f["anchors"]))
    _require(_review_ok(d) and d["smooth"] == d["engaging"] == 4
             and all(scores[c + str(i)] == 1 for c in "SE" for i in range(1, 5))
             and len(d["actions"]) >= 2 and not d["help"] and d["repeated"] and not d["quit"]
             and all(a["anchor"]["file"] in files for a in d["actions"])
             and all(d[k] is not None for k in ("firstInputMs", "firstActionMs", "payoffMs", "choiceMs"))
             and d["firstInputMs"] <= d["firstActionMs"] <= 30000
             and d["firstActionMs"] <= d["payoffMs"] <= 90000
             and d["payoffMs"] <= d["choiceMs"] and d["longestStallMs"] <= 20000, "play_score")
    if not measured:
        return  # The harness measures the finished session next. The fold then tests that too.
    feedback = [m for _, check in v.rows("Measured", v.s["generation"])
                if check["runId"] == d["trial"] and _pass(check) for m in check["metrics"]
                if "feedback" in m["name"].lower() and "95" in m["name"]]
    _require(feedback and all(m["n"] >= 30 and m["unit"] == "ms" and 0 <= m["value"] <= 100
                              for m in feedback), "play_feedback")


def frame_limit(row: Doc) -> float:
    """Shared Studio policy. Only the initial join gets a cold-start allowance."""
    if row["phase"] == "join":
        return {"frame.p95": 1000/30, "frame.p99": 500, "frame.max": 500,
                "frame.ge100": 1, "frame.joinMs": 10000}.get(row["name"], math.inf)
    return {"frame.p95": 18.5, "frame.p99": 25, "frame.max": math.nextafter(100, 0)}.get(row["name"], math.inf)


def frame_ok(row: Doc) -> bool:
    return 0 <= row["value"] <= frame_limit(row)


def _performance(v):
    """Match each phase by profile, seed and repetition. Compare medians, never pooled frames."""
    from statistics import median
    baseline=next((c["build"] for h,c in v.rows("Closed") if c["build"]!=v.build),None)
    if not baseline:
        return
    builds=(baseline,v.build)
    trials={}
    profiles={b:v.r("Spec",v.r("Build",b)["spec"])["profiles"] for b in builds}
    for _,t in v.rows("Tried"):
        if t["mode"]=="perf" and t["build"] in builds and t["repeat"]<=3:
            trials[t["id"]]=t
    groups={}
    for _,c in v.rows("Measured"):
        t=trials.get(c["runId"])
        if not t or c["build"]!=t["build"] or not _pass(c):
            continue
        for m in c["metrics"]:
            if m["name"] not in ("frame.p95","frame.p99","script.p95","gpu.p95","cpu.p95","memory.p95"):
                continue
            key=(t["profile"],t["seed"],m["name"],m["unit"],m["phase"])
            groups.setdefault(key,{}).setdefault((t["build"],t["repeat"]),m["value"])
    for key,series in groups.items():
        if not all(any(p["id"]==key[0] and key[1] in p["seeds"] for p in profiles[b]) for b in builds):
            continue
        # An earlier version may have been measured once, or not at all if nothing in it could slow the game down.
        runs=[[series[b,n] for n in (1,2,3) if (b,n) in series] for b in builds]
        if not all(runs):
            continue
        before,after=map(median,runs)
        _require(after<=before*1.10,"performance_regression")


def unjudged(v: _View) -> list[tuple[str, Doc]]:
    """The art in the build that is newer than the last art review. One review covers it all."""
    files = {f["path"] for f in v.r("Manifest", v.source())["files"]}
    new: dict[str, tuple[str, Doc]] = {}
    for _, result in v.rows("Reported"):  # Newest first
        if result["kind"] == "Review" and v.r("Review", result["data"])["kind"] == "art":
            break
        if result["kind"] == "Art" and (art := v.r("Art", result["data"]))["export"] in files:
            new.setdefault(art["export"], (result["data"], art))
    return list(new.values())


def _panel(v: _View) -> None:
    plays = list(v.result("Play", v.epoch))
    reviews = list(v.result("Review", v.epoch))
    # A part of the game goes to the owner's private version on its tests. Testers and reviewers judge the whole game.
    late = settled(v) or not v.rc
    _require(not v.s["openIssues"] and v.build and v.spec, "unresolved")
    _require(not v.rc or set(_PANEL) <= {p["persona"] for _, p in plays}
             and all(p["build"] == v.build and p["spec"] == v.spec and (late or _review_ok(p)) for _, p in plays),
             "play_panel")
    # A tester who quit still counts if the session then failed and another tester took over.
    _require(all(c["choice"] != "quit" or any(p["trial"] == c["trial"] for _, p in plays)
                 for _, c in v.rows("ChoiceSealed", v.epoch)), "unreported_quit")
    routes = [v.r("Route", result["route"]) for _, result in v.rows("Reported")
              if result["kind"] == "Play"]
    _require(len(routes) == len({r["attestation"] for r in routes}), "tester_reuse")
    required = {"qa", "mix", "copy", "assessment", "release"} if v.rc else set()
    _require(required <= {d["kind"] for _, d in reviews} and all(
        (late or _clears(d)) and d["build"] == v.build and d["spec"] == v.spec for _, d in reviews), "reviews")
    _require(all(_pass(check) for _, check in v.rows("Measured", v.epoch)), "counterexample")
    measurements = [c for _, c in v.rows("Measured", v.epoch)]
    later = set()
    for _, trial in v.rows("Tried", v.epoch):  # Newest first
        key = tuple(trial[k] for k in ("build", "spec", "profile", "seed", "repeat", "mode", "persona"))
        if key in later and not any(c["runId"] == trial["id"] for c in measurements):
            continue  # The harness failed before it measured anything, and the same trial ran again.
        if trial["mode"] == "perf" and not any(c["runId"] == trial["id"] for c in measurements):
            continue  # Studio was not in front. The release draft lists what has no evidence.
        later.add(key)
        matching = [c for c in measurements if c["runId"] == trial["id"] and not c["id"].startswith("audio.") and
                    c["profile"] == trial["profile"] and c["seed"] == trial["seed"]]
        _require(len(matching) == 1 and Counter(matching[0]["expected"]) == Counter(trial["expected"]),
                 "trial_checks")
        if trial["mode"] == "perf":
            metrics = matching[0]["metrics"]
            for name in ("frame.p95", "frame.p99", "frame.max"):
                _require(any(m["name"]==name and m["unit"]=="ms" for m in metrics), "performance")
            _require(all(frame_ok(m) for m in metrics if m["name"].startswith("frame.")), "performance")
    if late:
        return
    _performance(v)


def unproven(v: _View) -> tuple[str, ...]:
    """The Spec's required criteria that no passing evidence covers."""
    _require(hasattr(v.r, "log"), "coverage", "Raw evidence reader required")
    log = v.r.log
    ctx = Ctx(log.game, log.game, log.run, log.now, v.r, log.raw, log.put, log.blob, lambda: None, log.append)
    return coverage(ctx, v.r("Build", v.build)["spec"], v.build, v.facts())


def _dag(rows: list[Doc]) -> None:
    pending = {d["id"]: set(d["depends"]) for d in rows}
    _require(len(pending) == len(rows), "duplicate_id")
    done = set()
    while pending:
        ready = {k for k, deps in pending.items() if deps <= done}
        _require(ready, "dependencies")
        done.update(ready)
        for k in ready:
            del pending[k]


def _planned(v: _View, plan: Doc) -> None:
    """What a first Plan and a revised one must hold."""
    _require(plan["pitch"] == v.e[0]["body"] and any(h == plan["research"] for h, _ in v.result("Research"))
             and any(p["required"] for p in plan["segments"]), "plan")
    _dag(plan["segments"])
    if v.phase == "CONCEPT":
        return
    old = v.r("Plan", v.s["plan"])
    _require(plan["previous"] == v.s["plan"] and plan["revision"] == old["revision"] + 1, "plan_revision",
             "Set previous to the digest of the Plan in force and raise revision by one")
    _require(plan["listing"] == old["listing"] and plan["devices"] == old["devices"], "plan_listing",
             "Copy listing and devices from the Plan in force. A builder task changes store text with listing/store.json")
    closed = {p["segment"] for p in v.s["segments"] if p["status"] == "closed"}
    _require([p for p in old["segments"] if p["id"] in closed] == [p for p in plan["segments"] if p["id"] in closed],
             "plan_closed", "Copy the parts that are already on Roblox word for word: " + ", ".join(sorted(closed)))
    _require(len(plan["segments"]) <= _room(v), "plan_parts", f"At most {_room(v)} parts in all. Drop or join some")


def _room(v: _View) -> int:
    """How many parts a revised Plan may have."""
    first = next(d["subject"] for e in v.e if e["type"] == "Decided"
                 and (d := v.r("Decision", e["body"]))["action"] == "adopt")
    return len(v.r("Plan", first)["segments"]) + _EXTRA


def turning(v: _View) -> bool:
    """Whether the design is looked at again now: once after each part went to Roblox, before the next one starts.

    Until 26 December 2026 the first Plan was never touched again, and the owner had to change its direction by hand.
    A game the owner's sessions now work on by hand is theirs, so it gets no turn.
    """
    if v.phase != "SELECT" or not v.s["plan"] or v.s["revision"] or _under_way(v) or handed(v):
        return False
    closed = v.last_seq("Closed")
    adopted = next((e["seq"] for e in reversed(v.e) if e["type"] == "Decided"
                    and v.r("Decision", e["body"])["action"] == "adopt"), 0)
    if adopted > closed or not _open(v) and len(v.s["segments"]) >= _room(v):
        return False
    tries = _failed(v, "design", closed) + sum(1 for _ in v.result("Plan", closed)) - 1
    return tries < 2  # A turn that will not work does not hold the next part


def _failed(v: _View, role: str, since: int) -> int:
    """How many jobs of this role ended without an answer. Those that were cut off from outside do not count."""
    jobs = {j["id"] for _, j in v.rows("Dispatched", since) if j["task"]["role"] == role}
    return sum(r["job"] in jobs and not r["verified"] and r["note"] not in ("superseded", "interrupted")
               for _, r in v.rows("Exited", since))


def heard(v: _View, since: int = 0) -> str:
    """What testers and judges said since then, in their own words. Newest first."""
    rows = []
    for _, p in v.result("Play", since):
        rows.append(f"PLAYED {p['persona']} on {p['profile']}" + (f", version {p['seed']} of the main loop" if p["profile"] == VARIANTS else "") + f" · engaging "
                    f"{p['engaging']}/4 · {'quit, ' + p['quit'] if p['quit'] else 'went on'}\nWants {p['motive']}\n"
                    f"Strength {p['change']}")
        rows += [f"- {i['severity']} · {i['criterion']} · {i['actual']}" for i in p["issues"] if i["status"] != "closed"]
    for _, d in v.result("Review", since):
        if d["kind"] in ("art", "assessment", "copy", "mix") and (d["issues"] or not _review_ok(d)):
            rows.append(f"LOOKED {d['kind']}\n" + open_issues(d))
    return "\n".join(rows)[:9000]


def _decide(v: _View, d: Doc, s: Doc) -> None:
    a, subject = d["action"], d["subject"]
    _require(d["cursor"] == v.c and d["target"] == s["target"], "decision_scope")
    if a == "adopt":
        _require((v.phase == "CONCEPT" or turning(v)) and any(h == subject for h, _ in v.result("Plan", v.start)), "adopt")
        plan = v.r("Plan", subject)
        _planned(v, plan)
        kept = {p["segment"]: p for p in s["segments"]}  # A revised Plan keeps what is already on Roblox
        s["plan"] = subject
        s["segments"] = [kept.get(p["id"]) or dict(segment=p["id"], spec=None, status="unverified", repairs=0,
                                                   replans=0, closure=None) for p in plan["segments"]]
    elif a == "select":
        _require(v.phase == "SELECT" and d["plan"] == s["plan"], "select")
    elif a == "freeze" and v.phase=="SELECT":
        _require(subject == _assembly(None,v) and any(r["kind"]=="challenge" and
                 r["subject"]==subject for _,r in v.result("Review",v.start)),"rc_freeze")
    elif a == "freeze":
        _require(v.step == "SPEC" and any(h == subject for h, _ in v.result(
                 "Spec", 0 if _rounds(v) > 1 else v.start)), "freeze")
        spec = v.r("Spec", subject)
        _require(spec["plan"] == s["plan"] and spec["base"] == v.source()
                 and any(x["required"] for x in spec["criteria"]), "spec_scope")
        _dag(spec["tasks"])
        _require("builder" in {x["role"] for x in spec["tasks"]}, "specialists")
        _require(any(r["kind"] == "challenge" and r["subject"] == subject
                     for _, r in v.result("Review", 0 if _rounds(v) > 1 else v.start)), "challenge")
        for p in s["segments"]:
            if p["segment"] == v.c["segment"]:
                p.update(spec=subject, status="active")
    elif a == "accept":
        _require(v.step == "JUDGE" and d["spec"] == v.spec and d["build"] == v.build, "accept")
        _panel(v)
        if not v.rc:
            for p in s["segments"]:
                if p["segment"] == v.c["segment"]:
                    p.update(status="provisional")
    elif a == "approve_private":
        _require(v.step == "REGRESS" and d["build"] == v.build and d["spec"] == v.spec
                 and v.decision("accept", v.epoch)[0] and v.s["target"], "private_approval")
        # A part goes out on the checks of its build. Its recorded plays come after that.
        checks = list(v.rows("Measured", v.start)) or not v.rc and list(v.rows("Measured", v.epoch))
        _require(checks and all(_pass(c) for _, c in checks), "regression")
        _panel(v)
    elif a in ("approve_public", "approve_sale"):
        public = a == "approve_sale"
        _require(s["approval"] and s["draft"], "owner_approval_required")
        frozen = v.r("ReleaseDraft", s["draft"])
        _require(subject == (v.r("Dossier", frozen["dossier"])["commerce"] if public else frozen["dossier"]),
                 "owner_approval_scope")
        _require(v.rc and v.phase == ("PUBLIC_WRITE" if public else "PUBLIC_CHECK")
                 and d["build"] == v.build and s["latest"] and s["disposition"] ==
                 ("verified_public" if public else "verified_private"), "exposure")
        if public:
            catalog = v.r("Catalog", subject)
            _require(_commerce(v, subject), "commerce")
            _require(catalog["items"] and all(i["hosted"] and i["receiptTests"] and
                     not i["forSale"] for i in catalog["items"]), "commerce")
        else:
            dossier = v.r("Dossier", subject)
            proposals = [c["evidence"] for c in v.last("Probed",v.start)[1]["capabilities"] if c["id"]=="hub_steps"]
            _require(len(proposals)==1 and proposals[0] and all(v.r("Effect",h)["dossier"]==subject
                     for h in proposals[0]) and d["evidence"][-len(proposals[0]):]==proposals[0],"hub_proposals")
            draft = {**dossier, "answers": [{**a, "reviewer": None} for a in dossier["answers"]]}
            draft_hash = _sha(canonical(draft))
            _require(any(h == draft_hash for h, _ in v.result("Dossier", v.start))
                     and len({a["reviewer"] for a in dossier["answers"]}) == 1
                     and all(a["reviewer"] in d["evidence"] and
                             v.r("Review", a["reviewer"])["subject"] == draft_hash for a in dossier["answers"])
                     and v.last_seq("Verified") > v.last_seq("OwnerApproved")
                     and any(not any(c["id"] == "hub_steps" for c in p["capabilities"])
                             and all(c["result"] == "pass" for c in p["capabilities"]
                                     if c["gate"].lower() in ("public", "public_check"))
                             for _, p in v.rows("Probed", v.last_seq("Verified"))), "public_bundle")
            _require(dossier["target"] == s["target"] and dossier["build"] == v.build and
                     all(i["response"] and i["reviewer"] and any(h == i["reviewer"]
                     and r["kind"] == "release" for h, r in v.result("Review", v.start))
                         for i in dossier["answers"]), "dossier")
    elif a in ("repair", "replan", "retest"):
        _require(v.progress and d["recheck"] and d["counterevidence"], "diagnosis")
        if a != "retest":
            field = "repairs" if a == "repair" else "replans"
            p = next(p for p in s["segments"] if p["segment"] == v.c["segment"])
            p[field] += 1
    elif a == "approve_stage":
        _require(v.step == "STAGE" and d["build"]==v.build,"stage")
        try:
            v.r("Effect",subject)
        except Fault:
            files = v.r("Manifest",subject)["files"]
            _require(files and len({v.r("Effect",f["sha"])["op"] for f in files}) == 1
                     and all(v.r("Effect",f["sha"])["op"] in ("asset","grant_use","configure") for f in files),"stage")
    elif a == "approve_art":
        _require(v.step == "MAKE" and any(h == subject for h, _ in v.result("Art", v.start)), "art")
    else:
        _require(a == "stop", "decision")


def admissible(read: Read, job: Doc, d: Doc) -> None:
    """Test a finished answer against the fold's own rules while its author can still correct it."""
    v = _View(read.state, read.events, read)
    if job["output"] == "Decision":
        _require(d["action"] != "stop" or v.phase in ("CONCEPT", "PUBLIC_CHECK", "PUBLIC_WRITE"), "stop",
                 "The build does not stop. Return repair, replan or retest, or select the next segment")
        goal = job["task"]["objective"]
        _require(goal not in ("freeze", "approve_art", "accept", "approve_private") or d["action"] == goal
                 or not settled(v), "settled",
                 "This work has had its rounds of review. Return the assigned action. Its open issues are carried forward")
        _require(goal != "adopt" or d["action"] in ("adopt", "stop"), "adopt")
        _require(goal != "approve_art" or d["action"] in ("approve_art", "repair") and (d["action"] != "repair" or d["tasks"]),
                 "art", "Return approve_art, or repair with the tasks to do")
        _require(all(t["role"] in _MAKERS for t in d["tasks"]), "repair_role",
                 "Tasks may only have role builder, art or sound. Reviewers get their own turn after the build")
        _decide(v, d, deepcopy(v.s))
    elif job["output"] == "Play":
        _play(v, d, measured=False)
    elif job["output"] == "Review":
        _require(d["kind"] in job["task"]["expect"], "review_kind")
    elif job["output"] == "Plan":
        _planned(v, d)
        if v.phase == "CONCEPT":
            roots = [p for p in d["segments"] if not p["depends"]]
            _require(len(roots) == 1 and roots[0]["required"], "core_first",
                     "Exactly one part may depend on nothing, and it is required: the main loop. The others depend on it")
        marks = ("OWNER", "REFERENCE", "GUESS", "FACT", "CALCULATION")
        _require(all(a.startswith(marks) for a in d["assumptions"]), "who_decided",
                 "Start every line of assumptions with OWNER, REFERENCE, GUESS, FACT or CALCULATION")
    elif job["output"] == "Spec":
        _require(d["plan"] == v.s["plan"] and d["base"] == v.source()
                 and any(x["required"] for x in d["criteria"]), "spec_scope")
        _dag(d["tasks"])
        _require({"builder"} <= {x["role"] for x in d["tasks"]} <= set(_MAKERS), "specialists",
                 "Tasks need a builder task and may only have role builder, art or sound")
    elif job["output"] == "Patch":
        _require(d["task"] == job["task"]["id"] and d["base"] == job["base"]
                 and all(e["path"] in job["task"]["write"] for e in d["edits"]), "patch")


def _commerce(v: _View, subject: str) -> bool:
    snapshot = v.r("Build", v.build)["catalog"]
    _require(snapshot, "catalog_absent")
    original, final = v.r("Catalog", snapshot), v.r("Catalog", subject)
    _require(original == {**final, "items": [{**item, "receiptTests": None}
                                             for item in final["items"]]}, "catalog_changed")
    measured = dict(v.rows("Measured", v.epoch))
    for item in final["items"]:
        _require(item["receiptTests"], "receipt_tests")
        for f in v.r("Manifest", item["receiptTests"])["files"]:
            check = measured.get(f["sha"])
            _require(check and check["build"] == v.build and _pass(check)
                     and item["key"] in check["expected"], "receipt_tests")
    return bool(final["items"])


def _target(v: _View, target: Doc, *, creating: bool = False) -> None:
    _require(target["owner"] == _OWNER and target["universe"] != "10787483421"
             and target["root"] != "137099706052321", "owner")
    if not creating:
        _, receipt = v.applied("create")
        _require(receipt and receipt["target"], "unbound")
        bound = v.r("Target", receipt["target"])
        _require(all(bound[k] == target[k] for k in ("universe", "root", "owner")), "drift")


def _joins(v: _View, op: str) -> bool:
    """New uploads do not depend on each other, so several go to Roblox together. Nothing joins once the sending began."""
    waiting = v.s["pending"]
    first = next((e["seq"] for e in reversed(v.e) if e["type"] == "IntentSaved" and e["body"] == waiting[0]), 0)
    return (op == "asset" and 0 < len(waiting) < BATCH and v.last_seq("Dispatched") < first
            and all(v.r("Intent", h)["op"] == "asset" for h in waiting))


def _intent(v: _View, d: Doc, at: str) -> None:
    op, s = d["op"], v.s
    policy = v.r("Policy", v.run["policy"])
    _require(d["policy"] == v.run["policy"] == _GRANT and policy["enabled"] and op in policy["actions"]
             and d["run"] == s["run"] and d["owner"] == policy["owner"] == _OWNER
             and datetime.fromisoformat(at) < datetime.fromisoformat(d["expires"])
             <= datetime.fromisoformat(v.run["deadline"]), "grant")
    approval, decision = v.decision(_AUTH[op], v.epoch)
    _require(approval and approval == d["decision"] and (not s["pending"] or _joins(v, op)), "authorization")
    effect = v.r("Effect", d["payload"])
    _require(effect["op"] == op and d["target"] == s["target"], "effect")
    old = [i for _, i in v.rows("IntentSaved") if i["op"] == op and
           (op == "create" or d["logical"] == i["logical"])]
    _require(d["attempt"] == len(old)+1, "attempt")
    if old:
        h = _sha(canonical(old[0]))
        _require(old[0]["payload"] == d["payload"] and any(
            r["intent"] == h and r["status"] in ("absent", "rejected")
            for _, r in v.rows("Reconciled")), "duplicate_intent")
    u = p = None
    if op != "create":
        target = v.r("Target", s["target"])
        _target(v, target)
        u, p = target["universe"], target["root"]
        _require(d["prior"] == target["version"] and target["visibility"] ==
                 ("public" if op == "sale" else "private"), "drift")
    _require(d["key"] == _sha(canonical([s["run"], _OWNER, op, d["logical"], u, p,
                                         d["prior"], d["payload"]])), "intent_key")
    if op in ("audience", "declaration", "sale"):
        _require(s["approval"] and v.phase == "PUBLIC_WRITE", "owner_approval_required")
        frozen = v.r("ReleaseDraft", s["draft"])
        _require(d["build"] == frozen["build"] == v.build and d["prior"] == frozen["version"]
                 and (effect["catalog"] == v.r("Dossier", frozen["dossier"])["commerce"]
                      if op == "sale" else effect["dossier"] == frozen["dossier"]), "owner_approval_scope")
    if op == "test":
        _require(effect["version"] == d["prior"] and effect["suite"] == v.r("Build", v.build)["suite"]
                 and d["build"] == decision["build"] == v.build, "test_scope")
    elif op in ("audience", "declaration"):
        _require(d["payload"] in decision["evidence"] and effect["dossier"] == decision["subject"]
                 and v.phase == "PUBLIC_WRITE"
                 and s["disposition"] == "verified_private", "public_scope")
    elif op == "sale":
        _require(d["payload"] in decision["evidence"] and effect["catalog"] == decision["subject"]
                 and s["disposition"] == "verified_public"
                 and any(i["key"] == effect["item"] and i["hosted"] == effect["hosted"]
                         for i in v.r("Catalog", effect["catalog"])["items"]), "sale_scope")
    elif op == "publish":
        _require(v.step == "PRIVATE" and decision["subject"] == v.build
                 and d["build"] == decision["build"] == v.build
                 and decision["target"] == s["target"]
                 and effect["clean"] == v.r("Build", v.build)["clean"]["sha"], "publish_scope")
        # A repair that leaves the place file as it was still gets its own private version.
        _require(not any((x := v.r("Intent", r["intent"]))["payload"] == d["payload"] and x["build"] == d["build"]
                         for _, r in v.rows("Reconciled") if r["status"] == "applied"), "duplicate_upload")
    else:
        _require(v.step == "STAGE" and (decision["subject"] == d["payload"] or
                 any(f["sha"] == d["payload"] for f in v.r("Manifest", decision["subject"])["files"])),
                 "stage_scope")


def _receipt(v: _View, d: Doc, s: Doc, reconciled: bool) -> None:
    _require(d["intent"] in s["pending"], "unexpected_receipt")
    intent = v.r("Intent", d["intent"])
    _require(intent["key"] == d["key"] and (d["proof"] or d["status"] == "uncertain"), "receipt")
    received = next((r for _, r in v.rows("Received") if r["intent"] == d["intent"]), None)
    if received:
        _require(reconciled and all(not received[k] or not d[k] or received[k] == d[k]
                 for k in ("resource", "version", "operation")) and not (
                 received["status"] == "applied" and d["status"] in ("absent", "rejected")), "conflict")
    if d["target"]:
        target = v.r("Target", d["target"])
        _target(v, target, creating=intent["op"] == "create")
        if intent["op"] == "create":
            _require(target["visibility"] == "private", "exposure")
    if not reconciled or d["status"] in ("pending", "uncertain"):
        s["disposition"] = "unknown" if d["status"] == "uncertain" else "pending"
        return
    s["pending"] = [h for h in s["pending"] if h != d["intent"]]
    if d["status"] == "applied":
        if intent["op"] in ("publish", "create", "audience", "declaration"):
            _require(d["target"], "post_read")
        if d["target"]:
            s["target"] = d["target"]
        if intent["op"] == "create":
            _require(d["resource"] == target["universe"] and d["operation"] ==
                     f"universes/{target['universe']}/places/{target['root']}", "creation_binding")
        if intent["op"] == "publish":
            _require(d["version"] and target["version"] == d["version"]
                     and target["visibility"] == "private", "publish_read")
        if intent["op"] in ("declaration","audience") and target["visibility"]=="private":
            _require(s["latest"] and v.r("Verification",s["latest"])["target"]==d["target"],"private_step")
            s["disposition"]="verified_private"
        else:
            s["disposition"] = "deployed_unverified" if intent["build"] else "none"
    else:
        s["disposition"] = "failed"
    if s["pending"]:
        s["disposition"] = "pending"


def _verify(v: _View, d: Doc, s: Doc, h: str) -> None:
    receipt, r = v.applied("publish")
    _require(receipt and receipt == d["receipt"] and r["intent"] == d["intent"]
             and d["build"] == v.build == v.r("Intent", d["intent"])["build"]
             and d["target"] == s["target"] and not s["pending"], "verification_scope")
    t = v.r("Target", s["target"])
    _target(v, t)
    _require(t["version"] == d["version"] == r["version"] and d["catalog"] == s["catalog"], "head_drift")
    if d["result"] != "pass":
        s["disposition"] = "failed"
        return
    public = t["visibility"] == "public"
    _require(t["visibility"] != "unknown" and bool(d["publicProof"]) == public and
             d["remote"] == ("verified_public" if public else "verified_private"), "visibility")
    if s["approval"]:
        frozen = v.r("ReleaseDraft", s["draft"])
        reviewed = v.r("Verification", frozen["verification"])
        _require(d["version"] == frozen["version"] and d["build"] == frozen["build"]
                 and all(d[k] == reviewed[k] for k in ("intent", "receipt", "tests", "history"))
                 and (public or d["target"] == frozen["target"] and d["catalog"] == reviewed["catalog"]),
                 "owner_approval_scope")
    if public:
        _require(s["approval"] and v.phase == "PUBLIC_WRITE" and v.decision("approve_public", v.epoch)[0]
                 and (v.applied("audience")[0] or v.applied("declaration")[0])
                 and t["audience"] and t["rating"], "public_proof")
    else:
        _require(v.decision("approve_private", v.epoch)[0], "private_proof")
    tests = {h: c for h, c in v.rows("Measured", v.epoch)}
    _, task = v.applied("test", v.epoch)
    _require(task and set(d["tests"]) <= set(tests), "hosted_tests")
    effect = v.r("Effect", v.r("Intent", task["intent"])["payload"])
    ack = next((h for h, item in v.rows("Received", v.epoch) if item["intent"] == task["intent"]), None)
    _require(ack and task["proof"] == [ack, *d["tests"]] and all(
        any(a["file"] == ack for a in tests[key]["anchors"]) for key in d["tests"]), "hosted_receipt")
    _require(effect["version"] == t["version"] and all(
        _pass(tests[key]) and tests[key]["runId"] == effect["nonce"] and
        Counter(tests[key]["expected"]) == Counter(effect["expected"]) for key in d["tests"]), "test_nonce")
    s.update(latest=h, disposition=d["remote"])



_FIX = dict(repair="MAKE", retest="BUILD", replan="SPEC")


def _move(v: _View, s: Doc, d: Doc, at: str) -> None:
    to, old = d["to"], v.c
    _require(d["from"] == old and set(d["basis"]) <= {e["body"] for e in v.e}, "move_basis")
    phase, step = to["phase"], to["step"]
    if v.phase in ("WAIT", "RECONCILE"):
        _require(to == s["saved"] and (not s["pending"] or v.phase == "WAIT"), "continuation")
        if s["wait"]:
            _require(datetime.fromisoformat(at) >= datetime.fromisoformat(v.r("Wait", s["wait"])["wake"]),
                     "early_wake")
        s.update(saved=None, wait=None)
    elif phase == "RECONCILE":
        _require(s["pending"], "no_intent")
        s["saved"] = old
    elif handed(v) > v.start:
        _require(step in ("STAGE", "BUILD") and to["segment"] in (v.last("Closed")[1]["segment"], _under_way(v))
                 and to == _cursor("SEGMENT", to["segment"], step, "segment"), "adopt")
        s["candidate"] = None
    elif v.phase == "PREFLIGHT":
        _require(phase == "RESEARCH" and v.source() and v.last("Probed")[0], "preflight")
        _require(all(c["result"] == "pass" for _, probe in v.rows("Probed", v.last_seq("Repaired"))
                     for c in probe["capabilities"] if c["gate"].lower() not in ("public", "public_check", "sales", "optional", "stage")),
                 "capability")
    elif v.phase == "RESEARCH":
        _require(phase == "CONCEPT" and next(v.result("Research", v.start), None), "research")
    elif v.phase == "CONCEPT":
        _require(phase == "SELECT" and v.decision("adopt")[0], "concept")
    elif v.phase == "SELECT":
        plan = v.r("Plan", s["plan"])
        closed = {p["segment"] for p in s["segments"] if p["status"] == "closed"}
        selected = next((p for p in plan["segments"] if p["id"] == to["segment"]), None)
        _require(selected and set(selected["depends"]) <= closed, "selection")
        if _under_way(v):
            _require(to == _cursor("SEGMENT", _under_way(v), "MAKE", "segment"), "selection")
            s["candidate"] = None
        elif phase == "RC":
            _require(to["segment"]==v.last("Closed")[1]["segment"] and (len(closed)==1 and not s["revision"] or
                     v.decision("freeze")[0]),"rc_freeze")
            _require(to["milestone"] == "rc" and step == "BUILD" and not s["openIssues"]
                     and all(not p["required"] or p["id"] in closed for p in plan["segments"])
                     and to["segment"] in closed and v.build and s["latest"], "rc_gate")
        else:
            _, decision = v.decision("select")
            _require(phase == "SEGMENT" and step == "SPEC" and to["milestone"] == "segment"
                     and to["segment"] not in closed and decision
                     and decision["subject"] == _sha(canonical(selected)), "selection")
            s["candidate"] = None
    elif v.phase in ("SEGMENT", "RC"):
        action = v.last("Decided", v.start)[1]
        back = action and action["action"] in _FIX
        if v.step == "PRIVATE" and not back:
            if v.rc:
                _require(phase == "PRIVATE_CHECK" and s["disposition"] == "verified_private"
                         and v.last("Verified", v.start)[0] == s["latest"] and s["latest"], "private_rc")
            else:
                _require(phase == "SELECT" and v.last("Closed", v.start)[0], "not_closed")
        else:
            _require(to == {**old, "step": step}, "cursor")
            if back:
                # A run from before Specs could be repaired went on to MAKE. That step sends it back below.
                _require(step == _FIX[action["action"]] or v.step == "SPEC" and step == "SPEC", "fix")
            elif v.step == "MAKE" and not v.spec:
                _require(step == "SPEC", "unfrozen")
            elif v.step == "SPEC" and step == "BUILD":
                _require(_rebuild(v), "edge")
            else:
                _require(dict(SPEC="MAKE", MAKE="STAGE", STAGE="BUILD", BUILD="PLAY", PLAY="JUDGE",
                              JUDGE="REGRESS", REGRESS="PRIVATE").get(v.step) == step, "edge")
                if step == "MAKE":
                    _require(v.decision("freeze")[0], "unfrozen")
                elif step == "STAGE":
                    _require(any(m["kind"] == "source" for _, m in v.rows("Indexed", v.start)), "merge")
                elif step == "BUILD":
                    _require(v.applied("create")[0] and s["target"], "target")
                elif step == "PLAY":
                    _require(v.build and v.last("Built", v.start)[0] == v.build
                             and v.last("Measured", v.start)[0] and all(
                                 _pass(c) for _, c in v.rows("Measured", v.start)), "build_checks")
                elif step == "JUDGE":
                    _require(not v.rc or set(_PANEL) <= {p["persona"] for _, p in v.result("Play", v.start)}, "panel")
                else:
                    _require(v.decision("accept" if step == "REGRESS" else "approve_private")[0], "approval")
    elif v.phase == "PRIVATE_CHECK":
        _require(phase == "PUBLIC_CHECK" and v.rc and s["disposition"] == "verified_private", "private_rc")
    else:
        _require(v.phase == "PUBLIC_CHECK" and phase == "PUBLIC_WRITE" and v.rc
                 and s["approval"] and v.decision("approve_public")[0], "public_gate")
    if phase not in ("RECONCILE", "WAIT", "SEGMENT", "RC"):
        _require(to == _cursor(phase, milestone="rc" if phase.endswith(("_CHECK", "_WRITE"))
                               else "concept"), "cursor")
    s.update(cursor=to, trial=None)


def _stop(v: _View, d: Doc, s: Doc, h: str) -> None:
    _require(d["continuation"] == v.c and d["used"] == s["used"] and d["remote"] == s["disposition"]
             and all(d[k] == s[k] for k in ("catalog", "latest", "pending")), "stop_state")
    outcome = d["outcome"]
    if s["pending"] or s["disposition"] == "unknown":
        _require(outcome == "BLOCKED", "unsafe_stop")
    if outcome in ("AWAITING_APPROVAL", "RELEASED_PUBLIC"):
        public = outcome == "RELEASED_PUBLIC"
        _require(v.rc and v.phase in (("PUBLIC_WRITE",) if public else
                 ("PUBLIC_CHECK",)) and s["latest"] and
                 not s["openIssues"] and not s["pending"] and s["disposition"] ==
                 ("verified_public" if public else "verified_private"), "terminal_gate")
        proof = v.r("Verification", s["latest"])
        _require(proof["target"] == s["target"] and proof["build"] == v.build
                 and proof["catalog"] == s["catalog"] and proof["result"] == "pass", "terminal_proof")
        _require(s["draft"] and bool(s["approval"]) == public, "draft_required")
        frozen = v.r("ReleaseDraft", s["draft"])
        _require(frozen["version"] == proof["version"] and frozen["build"] == v.build, "draft_changed")
        if public:
            _require(all(i["forSale"] for i in v.r("Catalog", s["catalog"])["items"]), "sales_incomplete")
        else:
            _require(frozen["verification"] == s["latest"] and v.last_seq("Drafted") > v.start, "draft_required")
    s.update(stop=h, cursor={**v.c, "phase": outcome})


def reduce(state: Doc | None, event: Doc, read: Read) -> Doc:
    validate("Event", event)
    typ, h, seq = event["type"], event["body"], event["seq"]
    role, job, fence = event["actor"], event["job"], event["fence"]
    d = read(_BODY[typ], h)
    _require(_sha(canonical(validate(_BODY[typ], d))) == h, "body_hash")
    control = role == "supervisor" and job is None and fence == 0
    head = _sha(canonical(event))
    if state is None:
        _require(typ == "Admitted" and control and seq == 1 and event["prev"] is None, "genesis")
        _clean(d["pitch"])
        _require(d["policy"] == _GRANT and d["pitch"].strip() and all(
            d["limits"][k] <= n for k, n in _LIMITS.items()), "admission")
        return validate("State", dict(run=event["run"], sequence=1, head=head, cursor=_cursor("PREFLIGHT"),
            plan=None, saved=None, wait=None, segments=[], jobs=[], pending=[], openIssues=[], lastGood=None,
            candidate=None, target=None, latest=None, disposition="none", used=_SPEND.copy(), stop=None,
            generation=0, catalog=None, trial=None, draft=None, approval=None, revision=None, pausedUs=0))
    _require(event["prev"] == state["head"] and seq == state["sequence"] + 1
             and event["run"] == state["run"], "chain")
    s = deepcopy(state)
    s.update(sequence=seq, head=head)
    v = _View(state, _prior(event, read), read)
    active = s["jobs"]
    if typ == "Decided" and control:
        # The rules accept a part whose checks all passed, and pick the next part if there is only one to pick.
        # Whether a version may be published stays the Director's decision.
        _require(not state["stop"] and not active and not s["pending"] and
                 (d["action"] == "accept" and not v.rc or d["action"] == "adopt" and turning(v) or d["action"] == "select" and v.phase == "SELECT"
                  and [_sha(canonical(p)) for p in _open(v)] == [d["subject"]]), "decision_origin")
        _decide(v, d, s)
        return validate("State", s)
    if typ in ("OwnerApproved", "OwnerRevised"):
        _require(control and state["stop"] and v.phase == "AWAITING_APPROVAL" and
                 v.e[-1]["type"] == "Stopped" and not active and not s["pending"] and
                 not s["approval"] and d["draft"] == s["draft"], "owner_review_required")
        frozen = read("ReleaseDraft", s["draft"])
        delta = datetime.fromisoformat(event["at"]) - datetime.fromisoformat(v.e[-1]["at"])
        _require(delta >= timedelta(), "clock_rollback")
        s.update(stop=None, pausedUs=s["pausedUs"] + delta // timedelta(microseconds=1))
        if typ == "OwnerApproved":
            _require(d == release_draft.approval(frozen, s["draft"], _OWNER), "owner_approval_scope")
            s.update(approval=h, cursor=read("Stop", state["stop"])["continuation"])
        else:
            _clean(d["notes"])
            _require(d["notes"].strip(), "owner_notes")
            segment = v.last("Closed")[1]["segment"]
            part = next(p for p in s["segments"] if p["segment"] == segment)
            part.update(status="unverified", spec=None, closure=None)
            s.update(revision=h, candidate=None, cursor=_cursor("SEGMENT", segment, "SPEC", "segment"))
        return validate("State", s)
    if typ == "Repaired":
        # An error ends an attempt, not the game. Only the owner reopens a review.
        _require(control and state["stop"] == d["stop"] and v.e[-1]["type"] == "Stopped" and not active, "repair")
        stop = read("Stop", d["stop"])
        _require(stop["outcome"] not in ("AWAITING_APPROVAL", "RELEASED_PUBLIC"), "repair")
        delta = datetime.fromisoformat(event["at"]) - datetime.fromisoformat(v.e[-1]["at"])
        _require(delta >= timedelta(), "clock_rollback")
        s.update(stop=None, cursor=stop["continuation"],
                 pausedUs=s["pausedUs"] + delta // timedelta(microseconds=1))
        return validate("State", s)
    _require(not state["stop"], "chain")
    if typ == "Dispatched":
        task = d["task"]
        _require(not active and fence == seq and d["cursor"] == v.c and job == d["id"]
                 and role == task["role"] and role != "supervisor"
                 and not any(e["job"] == job for e in v.e), "dispatch")
        _require(not s["pending"] or role == "publisher" and task["objective"] in ("send", "reconcile"),
                 "pending")
        if role not in ("runner", "publisher"):
            _require(d["effort"] in EFFORTS and (d["output"] == _OUTPUT.get(role) or
                     role == "design" and d["output"] in ("Plan", "Spec", "Catalog", "Dossier")), "profile")
            now = datetime.fromisoformat(event["at"])
            reserve(state, v.run, now, max(0, int((datetime.fromisoformat(d["deadline"])-now).total_seconds())))
            s["used"]["opus" if d["model"] == OPUS else "astra"] += 1
        _require(d["tools"] <= limit(v.run, "toolsPerJob") and
                 datetime.fromisoformat(d["deadline"]) > datetime.fromisoformat(event["at"]), "job_limits")
        active.append(h)
        s["generation"] = seq
    elif typ == "Metered":
        _require(control and all(d[k] >= n for k, n in s["used"].items())
                 and all(d[k] == s["used"][k] for k in ("astra", "opus")), "debit")
        s["used"] = d
    elif typ in ("Reported", "Decided"):
        generation = s["generation"]
        _require(not active and generation == fence and fence, "stale_job")
        dispatched = read("Job", v.e[fence-1]["body"])
        route_h, route = v.last("Exited", fence)
        _require(route and route["verified"] and route["job"] == dispatched["id"] == job
                 and role == dispatched["task"]["role"] and v.c == dispatched["cursor"]
                 and not v.last("Decided", fence)[0], "stale_result")
        result = v.last("Reported", fence)[1]
        if typ == "Decided":
            _require(role == "director" and result and result["data"] == h, "decision_origin")
            _decide(v, d, s)
        else:
            _require(result is None and d["job"] == job and d["role"] == role
                     and d["kind"] == dispatched["output"] and d["route"] == route_h, "result")
            payload = read(d["kind"], d["data"])
            if d["kind"] == "Play":
                _play(v, payload)
            if d["kind"] == "Review":
                _require(payload["kind"] in dispatched["task"]["expect"], "review_kind")
            if d["kind"] == "Patch":
                _require(payload["task"] == dispatched["task"]["id"] and
                         payload["base"] == dispatched["base"]
                         and all(e["path"] in dispatched["task"]["write"] for e in payload["edits"]), "patch")
    elif active:
        dispatched = read("Job", active[0])
        _require(job == dispatched["id"] and role == dispatched["task"]["role"] and
                 s["generation"] == fence, "stale_job")
        if typ == "Exited":
            _require(d["job"] == job and d["usedTools"] <= dispatched["tools"], "exit_job")
            if d["verified"]:
                _require(d["attestation"] and d["exit"] == 0 and d["model"] == dispatched["model"]
                         and d["effort"] == dispatched["effort"] and
                         datetime.fromisoformat(event["at"]) <= datetime.fromisoformat(dispatched["deadline"]),
                         "route")
            active.clear()
        else:
            _require(typ in _SCOPES.get(role, "").split(), "origin")
            if role == "publisher":
                verbs = dict(send=["Received"], reconcile=["Reconciled", "Inspected", "Measured", "CatalogRead"],
                             verify=["Inspected", "Verified"], inspect=["Inspected"], preflight=["Probed"],
                             eligibility=["Probed"], proposal=["Probed"], catalog=["CatalogRead"])
                _require(typ in verbs.get(dispatched["task"]["objective"], []), "publisher_verb")
            if typ == "Indexed" and role != "runner":
                _require(d["kind"] == "evidence", "manifest_scope")
            if typ == "ChoiceSealed":
                _require(role=="play" and s["trial"]==d["trial"] and not v.last("ChoiceSealed",fence)[0]
                         and not v.last("Captured",fence)[0],"choice_replay")
            elif typ == "Built":
                _require(v.step == "BUILD" and d["spec"] == v.spec and d["source"] == v.source()
                         and (not v.rc or h == v.build or any(  # A candidate changes only through its own repair
                             x["action"] in _FIX and x["cursor"]["milestone"] == "rc"
                             for _, x in v.rows("Decided", v.last_seq("Closed")))), "build_scope")
                s.update(candidate=h, trial=None)
            elif typ == "Measured":
                if role=="research":
                    trial=read("Trial",s["trial"])
                    _require(v.phase=="RESEARCH" and trial["mode"]=="reference" and d["build"]==trial["build"]
                             and d["runId"]==trial["id"],"reference_measurement")
                else:
                    _require(d["build"] == v.build or d["build"] is None and d["result"] != "pass", "measurement")
            elif typ == "Captured":
                trial = read("Trial", s["trial"])
                _require(d["trial"] == trial["id"] and d["profile"] == trial["profile"] and
                         d["build"] == trial["build"] and not any(
                         c["trial"] == d["trial"] and c["client"] == d["client"] for _, c in v.rows("Captured")),
                         "capture_scope")
            elif typ == "Inspected":
                _target(v, d)
                if s["target"] and h != s["target"]:
                    s["disposition"] = "unknown"
                s["target"] = h
            elif typ == "CatalogRead":
                _require(s["target"] and d["universe"] == read("Target", s["target"])["universe"], "catalog")
                s["catalog"] = h
            elif typ in ("Received", "Reconciled"):
                _receipt(v, d, s, typ == "Reconciled")
            elif typ == "Verified":
                _verify(v, d, s, h)
    else:
        _require(control, "origin")
        if typ == "Moved":
            _move(v, s, d, event["at"])
        elif typ == "Indexed":
            _require(d["kind"] == "source" and adoptable(v), "adopt")
        elif typ == "Drafted":
            _require(v.last_seq("Drafted") <= v.start and
                     _sha(release_draft.body(v, {k: val for k, val in d.items() if k != "digest"})) == d["digest"],
                     "draft_digest")
            s.update(draft=h)
        elif typ == "Stopped":
            _stop(v, d, s, h)
        elif typ == "IntentSaved":
            _intent(v, d, event["at"])
            s.update(pending=[*s["pending"], h], disposition="pending")
        elif typ == "Waiting":
            _require(v.phase not in ("WAIT", "RECONCILE") and d["continuation"] == v.c and
                     datetime.fromisoformat(event["at"]) <= datetime.fromisoformat(d["wake"])
                     <= datetime.fromisoformat(d["deadline"]) <= datetime.fromisoformat(v.run["deadline"]), "wait")
            s.update(wait=h, saved=v.c, cursor={**v.c, "phase": "WAIT"})
        elif typ == "TrialCompleted":
            _require(s["trial"]==d["trial"] and not any(c["trial"]==d["trial"]
                     for _,c in v.rows("TrialCompleted")), "trial_replay")
            trial = read("Trial",s["trial"])
            since = v.last_seq("Tried")
            _require(d["checks"] and d["checks"] == [h for h,c in v.rows("Measured",since)
                       if c["runId"]==trial["id"]] and d["captures"] == [h for h,_ in v.rows("Captured",since)]
                     and v.last("Exited",since)[1]["verified"],"trial_partial")
        elif typ == "Tried":
            _require(not any(t["id"] == d["id"] for _, t in v.rows("Tried")), "duplicate_trial")
            if d["mode"] != "reference":
                _require(d["build"] == v.build and d["spec"] == v.spec and any(
                    p["id"] == d["profile"] and d["seed"] in p["seeds"]
                    for p in read("Spec", v.spec)["profiles"]), "trial_scope")
            s["trial"] = h
        elif typ == "IssueChanged":
            s["openIssues"] = [i for i in s["openIssues"] if read("Issue", i)["id"] != d["id"]]
            if d["status"] != "closed":
                s["openIssues"].append(h)
            else:
                _require(d["evidence"] and len(state["openIssues"]) > len(s["openIssues"]), "issue_proof")
        elif typ == "Closed":
            _require(v.step == "PRIVATE" and not v.rc and not s["openIssues"]
                     and d["segment"] == v.c["segment"] and d["spec"] == v.spec and d["build"] == v.build
                     and d["accept"] == v.decision("accept", v.epoch)[0] and d["snapshot"] == v.source()
                     and d["verification"] == s["latest"] and s["disposition"] == "verified_private"
                     and set(d["regression"]) <= {k for k, c in v.rows("Measured", v.epoch) if _pass(c)}, "closure")
            s["lastGood"] = d["snapshot"]
            next(p for p in s["segments"] if p["segment"] == d["segment"]).update(status="closed", closure=h)
        elif typ == "ChallengeSaved":
            _require(not any(c["trial"] == d["trial"] for _, c in v.rows("ChallengeSaved")), "challenge_reuse")
        else:
            raise Fault("origin", "Event outside its allowed dispatch")
    return validate("State", s)



BATCH = 12  # Uploads in one round. Roblox takes 60 a minute.


def _work(kind: str, name: str, **refs: Hash) -> Work:
    return Work(kind, name, tuple(refs.items()))


def _commit(ctx: Ctx, typ: str, doc: Doc) -> Work:
    return _work("commit", typ, body=ctx.put(_BODY[typ], doc))


def _manifest(ctx: Ctx, kind: str, entries: Iterable[tuple[str, Hash]]) -> Hash:
    return ctx.put("Manifest", dict(kind=kind, files=[
        dict(path=name, sha=sha, bytes=len(ctx.raw(sha)), media="application/json")
        for name, sha in entries]))


def _halt(ctx: Ctx, s: Doc, reason: str, outcome: str = "BLOCKED") -> Work:
    if s["pending"] or s["disposition"] == "unknown":
        outcome = "BLOCKED"
    stop = dict(outcome=outcome, continuation=s["cursor"], reasons=[reason],
                remote=s["disposition"], latest=s["latest"], pending=s["pending"], used=s["used"],
                next="Review RELEASE_DRAFT.md, then approve or revise" if outcome == "AWAITING_APPROVAL"
                else "Complete" if outcome == "RELEASED_PUBLIC"
                else "Inspect the recorded blocker and pending effects", catalog=s["catalog"])
    return _work("stop", outcome, stop=ctx.put("Stop", stop))


def _job(ctx: Ctx, v: _View, role: str, output: str, task: Doc, facts: Hash,
         prompt: str = "", trial: Doc | None = None) -> Doc:
    trusted = role in ("runner", "publisher")
    if trusted:
        model = effort = "none"
        sandbox = "T"
        prompt_sha = schema = ctx.blob(b"{}")
        packet_sha = facts
    else:
        import roles
        profile = roles.profile(role)
        _require(output in profile.outputs and set(task["tools"]) <= set(profile.tools), "role_policy")
        model, effort, sandbox = profile.model, profile.effort, profile.sandbox
        if role=="research" and trial:
            sandbox="P"
        prompt, packet = roles.packet(ctx, task, facts, trial=trial, phase="blind" if role == "play" else "task")
        packet_sha = ctx.put("Manifest", packet)
        _clean(prompt)
        prompt_sha = ctx.blob(prompt.encode())
        schema = ctx.blob(canonical(_BLIND if role == "play" else projection(output)))
    end = ctx.now() + timedelta(seconds=limit(v.run, "jobSec"))
    return dict(id=token_hex(16), task=task, cursor=v.c, attempt=1, base=v.source(), spec=v.spec,
                build=v.build, packet=packet_sha, prompt=prompt_sha, schema=schema, model=model,
                effort=effort, sandbox=sandbox, deadline=_time(end),
                tools=0 if trusted else limit(v.run, "toolsPerJob"), output=output)


def _brief(role: str, goal: str, instructions: str, forbidden: list[str] | None = None) -> Doc:
    import roles
    return dict(id=token_hex(12), role=role, objective=goal, instructions=instructions, depends=[], write=[],
                tools=list(roles.profile(role).tools), forbidden=forbidden or [], expect=[goal])


# The tests every game starts with. A Spec's copy of these always counts. The same list as in build.py.
_STARTERS = ("tests/inventory.json", "tests/fixture.luau")


def readable(read: Read, events: tuple[Doc, ...], base: Hash | None, spec: Hash | None) -> dict[str, Hash]:
    """Text a builder may read: the source, the Spec's tests, and what art and sound made since that source."""
    files = {f["path"]: f["sha"] for f in read("Manifest", base)["files"]} if base else {}
    own = {p: h for p, h in files.items() if p.startswith("tests/") and p not in _STARTERS}
    for h in read("Spec", spec)["suites"] if spec else ():
        files.update((f["path"], f["sha"]) for f in read("Manifest", h)["files"])
    files.update(own)  # Tests that came with a version made by hand count instead of the Spec's
    since = max((i for i, e in enumerate(events) if e["type"] == "Indexed" and e["body"] == base), default=0)
    for e in events[since:]:
        result = read("Result", e["body"]) if e["type"] == "Reported" else None
        if result and result["kind"] in ("Art", "Sound") and result["files"]:
            files.update((f["path"], f["sha"]) for f in read("Manifest", result["files"])["files"])
    return {p: h for p, h in sorted(files.items()) if p.endswith((".luau", ".json", ".txt", ".md", ".py"))}


_MAKERS = ("builder", "mechanical", "art", "sound")


def _carried(v: _View) -> list[Hash]:
    """Finished work on the current source and Spec that a repair sent past its merge. Oldest first.

    Work that has already failed to merge twice stays out.
    """
    # Art and sound sit in their own files, so they also fit a source that was replaced by hand after they were made.
    old = _set_aside(v)
    since = old["seq"] if old else next((e["seq"] for e in reversed(v.e)
                                         if e["type"] == "Indexed" and e["body"] == v.source()), 0)
    if _stuck(v, "merge", since):
        return []
    jobs = {j["id"] for _, j in v.rows("Dispatched", since) if j["spec"] == v.spec
            and (j["base"] == v.source() or old and j["base"] == old["body"] and j["task"]["role"] in ("art", "sound"))
            and j["cursor"]["segment"] == v.c["segment"] and j["cursor"]["step"] == "MAKE"}
    late = {h for h, _ in v.rows("Reported", v.start)}
    return [h for h, r in v.rows("Reported", since) if r["kind"] in ("Patch", "Art", "Sound")
            and r["job"] in jobs and h not in late][::-1]


def _look(v: _View, results: list[Hash]) -> Doc:
    """What the Director needs to know to let the art into the build, or to finish the kit in one more round."""
    made, notes = set(), []
    for h in results:
        r = v.r("Result", h)
        if r["files"]:
            made |= {f["path"] for f in v.r("Manifest", r["files"])["files"] if "/takes/" not in f["path"]}
        d = v.r(r["kind"], r["data"])
        if r["kind"] == "Patch":
            made |= {x["path"] for x in d["edits"]}
            notes += ["The builder reported · " + x for x in d["unresolved"]]
    if settled(v):
        return _brief("director", "approve_art", "This art has been returned twice. Return approve_art. Reviewers look at it "
                      "in the running game next, and what is still wrong comes back to you with the build.")
    return _brief("director", "approve_art", "approve_art puts the finished code, art and sound together in a playable build. "
                  "Independent reviewers then look at the art in the running game, so a missing review is no reason to return it. "
                  "Return repair only if the build would lack something players need. Then ask for all of it at once. Give art "
                  "tasks for every missing model and listing picture. Where the code uses a stand-in, or leaves out sound or art, "
                  "add a builder task that depends on them. Tasks may only have role builder, art or sound. Everything "
                  "finished is kept and merged first, so a builder task edits the files below. Code uses sound and art by "
                  "writing rbxassetid://{{asset:sound/theme/encode.ogg}} or rbxassetid://{{asset:art/cart/export.glb:0}} with the "
                  "real path.\nFinished files\n" + "\n".join(sorted(made)) + "\n" + "\n".join("- " + x for x in notes))


def _stuck(v: _View, name: str, since: int | None = None) -> str | None:
    """The reason a local step has now failed twice on the same input. Trying again cannot help.

    A repaired loop may succeed where the last one failed, so older failures stop counting.
    """
    since = max(v.start if since is None else since, v.last_seq("Repaired"))
    jobs = {j["id"]: j for _, j in v.rows("Dispatched", since)}
    notes = [r["note"] for _, r in v.rows("Exited", since) if not r["verified"] and r["job"] in jobs
             and jobs[r["job"]]["task"]["objective"] == name and r["note"] not in ("interrupted", "cancel", "adapter_error")]
    return notes[0] if len(notes) >= 2 and len(set(notes[:2])) == 1 else None


# Matched against the source file, Roblox played its own bundled sound, the game's cues and its music 13.5 dB below
# what Sound.Volume asks for, with every volume setting at full. Every Roblox game loses the same, so a recording is
# compared with other games only after adding it back.
LOSS = 13.5
SCALE = (f"LOUDNESS. Recordings read {LOSS} dB low, because Roblox lowers every sound by that much, in every game. "
         f"Sound.Volume is linear. Other games sit near {-24-LOSS:.1f} to {-16-LOSS:.1f} LUFS as recorded, so aim for the "
         f"middle of that range, with recorded true peaks at or under {-1-LOSS:.1f} dBTP. If a task or an earlier report "
         "gives -24 to -16 LUFS or a peak of -1 dBTP for a recording, or a gain worked out from them, these figures "
         "replace it.")


def _quiet(v: _View) -> str | None:
    """Players keep their volume where other games are comfortable, so a mix far below that is silence to them."""
    found = [m["value"] for _, c in v.rows("Measured", v.epoch) if c["id"] == "audio.pcm" and c["build"] == v.build
             for m in c["metrics"] if m["name"] == "integrated"]
    if not found or max(found) >= -32 - LOSS:
        return None
    return (f"The loudest recorded play measures {max(found):.0f} LUFS. Players will hardly hear it. Raise the volume in the "
            "code that plays the sounds, or render the sound file louder. " + SCALE)


def _fix(v: _View, why: str = "") -> Doc:
    """Ask for a repair with the reasons in hand, so nobody has to work out what failed."""
    rows = [f"{c['id']} on {c['profile']} · {c['reason']} · missing {sorted(set(c['expected'])-set(c['observed']))}"
            + "".join(f" · {m['name']} was {m['value']:.1f} {m['unit']} over {m['n']} frames in the {m['phase']} phase, "
                      f"where {frame_limit(m):.1f} is allowed"
                      for m in c["metrics"] if m["name"].startswith("frame.") and not frame_ok(m))
            for _, c in v.rows("Measured", v.start) if not _pass(c)]
    rows += [f"The {n} step failed · {code}" for n in ("merge", "build") if (code := _stuck(v, n))]
    rows += [text for text in [_quiet(v)] if text]
    code = next((d for _, d in v.result("Review") if d["subject"] == v.source()), None)
    if code and not _clears(code):
        rows += ["The review of the save and purchase code is still open. Fix these in the same round.\n" + open_issues(code)]
    patch = next(v.result("Patch"), (None, None))[1]
    rows += ["The builder reported · " + x for x in (patch["unresolved"] if patch else ())]
    if why:
        rows += [f"The panel was refused · {why}"]
        rows += [open_issues(d) for _, d in v.result("Review", v.epoch) if not _clears(d)]
        rows += [f"{p['persona']} rated smooth {p['smooth']}/4 and engaging {p['engaging']}/4 · {p['change']}"
                 + "".join(f"\n  - {i['severity']} · {i['actual']}" for i in p["issues"] if i["status"] != "closed")
                 for _, p in v.result("Play", v.epoch) if not _review_ok(p)]
    return _brief("director", "repair", "Return repair with only the tasks that need doing again. Art and sound that you do "
                  "not list are kept. Give a builder task the exact failure below and every file it may write. "
                  "Every task starts from the current source and cannot see what another task changed, so put work on the "
                  "same lines in one task. Return replan "
                  "only if a protected test or the Spec itself is wrong, because the builder cannot change those. "
                  "Return retest, with no tasks, to measure the same source again. That fits a frame time just over its "
                  "limit that nothing in the source explains, because other work on this computer can cause it.\n"
                  + "\n".join("- " + r for r in dict.fromkeys(rows)))


def _kept(v: _View, task: Doc) -> bool:
    """Art or sound from an earlier round that is in the source and whose assignment has not changed."""
    if task["role"] not in ("art", "sound") or not v.source():
        return False
    have = {f["path"]: f["sha"] for f in v.r("Manifest", v.source())["files"]}
    jobs = {j["id"]: j for _, j in v.rows("Dispatched") if j["task"]["role"] == task["role"]
            and j["cursor"]["segment"] == v.c["segment"]}
    def same(given: Doc) -> bool:  # _request adds the rulings to what the task itself says
        rest = given["instructions"].removeprefix(task["instructions"])
        return given["id"] == task["id"] and given["write"] == task["write"] and (
            given["instructions"].startswith(task["instructions"])
            and (not rest or rest.startswith("\n\nOWNER RULINGS.")))
    return any(r["kind"] in ("Art", "Sound") and r["job"] in jobs and r["files"] and same(jobs[r["job"]]["task"])
               and all(have.get(f["path"]) == f["sha"] for f in v.r("Manifest", r["files"])["files"])
               for _, r in v.rows("Reported"))


def _returned(v: _View) -> tuple[str, Doc] | tuple[None, None]:
    """The Decision that sent this segment back for a new Spec, while that Spec is being written and frozen."""
    h, d = v.last("Decided")
    back = v.step == "SPEC" and d and d["action"] in ("repair", "replan") and d["cursor"]["segment"] == v.c["segment"]
    return (h, d) if back else (None, None)


def _rebuild(v: _View) -> bool:
    """A failed build check sent a frozen Spec back, and the loop's own files have changed since that check.

    The check itself may have been wrong, so the same source is built again before anyone rewrites the Spec.
    """
    back = _returned(v)[1]
    if not (back and v.spec and back["cursor"]["step"] == "BUILD") or next(v.result("Spec", v.start), None):
        return False
    failed, body = next(((e["seq"], e["body"]) for e in reversed(v.e) if e["type"] == "Measured"), (0, None))
    if not failed or _pass(v.r("Check", body)):
        return False
    loops = [(e["seq"], v.r("Repair", e["body"])["harness"]) for e in v.e if e["type"] == "Repaired"]
    before = next((h for n, h in reversed(loops) if n < failed), v.run["harness"])
    return bool(loops) and loops[-1][0] > failed and loops[-1][1] != before


def _market(ctx: Ctx) -> str | None:
    """Prices seen in other games, which no agent here can look up. The pictures they cite lie beside the record."""
    file = ctx.game/"market.json"
    try:
        found = ctx.put("Research", _loads(file.read_bytes())) if file.is_file() else None
        for picture in sorted((ctx.game/"market").glob("*.jpg")) if found else ():
            ctx.blob(picture.read_bytes())
        return found
    except Fault:
        return None  # A bad record is no reason to stop a build


def _standards(ctx: Ctx) -> str:
    """How a game of this kind works, and what was seen in the games this one follows. No agent here can look them up."""
    try:
        text = (_HOME/"genre/incremental.md").read_text(encoding="utf-8")
    except OSError:
        return ""
    seen = ctx.game/"reference.md"
    try:
        own = seen.read_text(encoding="utf-8")[:24000] if seen.is_file() else ""
        _clean(own)
    except (OSError, UnicodeError, Fault):
        own = ""  # A bad sheet is no reason to stop a build
    return text + ("\n\n# Seen in the games this one follows\n\n" + own if own.strip() else "")


def _asked(ctx: Ctx) -> str:
    """The owner's exact words that the version made by hand answers."""
    try:
        text = (ctx.game/"owner-asks.md").read_text(encoding="utf-8")[:12000]
        _clean(text)
        return text.strip()
    except (OSError, UnicodeError, Fault):
        return ""


_GUIDED = ("director", "research", "design", "builder", "art")
_GUIDED_REVIEWS = ("qa", "judge", "copy")


def _request(ctx: Ctx, v: _View, role: str, objective: str, output: str | None = None,
             *, task: Doc | None = None, subject: str | None = None, trial: Doc | None = None) -> Work:
    import roles
    output = output or _OUTPUT[role]
    if not task:
        task = dict(id=token_hex(12), role=role, objective=objective,
                    instructions="Evaluate the assigned evidence. Return " + output,
                    depends=[], write=[], tools=list(roles.profile(role).tools), forbidden=[],
                    expect=[objective])
    notes, said = ctx.game/"owner-notes.md", task["instructions"]
    if role not in ("play", "probe") and notes.is_file():
        task = dict(task, instructions=task["instructions"] + "\n\nOWNER RULINGS. The owner decided these after seeing the "
                    "game. They outrank the Plan, the Spec and the Director wherever they differ.\n" +
                    notes.read_text(encoding="utf-8")[:40000])
    entries = []
    if role in _GUIDED + _GUIDED_REVIEWS and (guide := _standards(ctx)):
        entries.append(("standards.md", ctx.blob(guide.encode())))
    if role in _GUIDED_REVIEWS or role == "listen":
        # A reviewer never sees the task text, so what the owner decided has to come as records of its own. Without them
        # QA went on reporting rules that the owner had already thrown out.
        if notes.is_file():
            entries.append(("owner-rulings.md", ctx.blob(notes.read_text(encoding="utf-8")[:40000].encode())))
        if role == "judge" and not v.rc and v.step == "PRIVATE":
            entries.append(("first-look.md", ctx.blob(said.encode())))
    if role in ("design", "director") and (market := _market(ctx)):
        entries.append(("market.json", market))
        task = dict(task, instructions=task["instructions"] + "\n\nPRICES. The Research record " + market + " holds prices "
                    "seen in comparable games and Roblox's rules on paid random items, collected for this game outside the "
                    "loop. Cite it in priceBasis, with the observation id as the locator. Its recommendation is a proposal.")
    if role in ("design", "director") and v.s["revision"]:
        entries.append(("owner-revision.json", v.s["revision"]))
        prior = ctx.read("OwnerRevision", v.s["revision"])["draft"]
        entries.append(("prior-dossier.json", ctx.read("ReleaseDraft", prior)["dossier"]))
        task = dict(task, instructions=task["instructions"] +
                    " Read OwnerRevision first. Its feedback takes priority over Director preferences. "
                    "Retain all safety gates and prior regression coverage.")
    if role == "director" and v.s["approval"]:
        entries.append(("owner-approval.json", v.s["approval"]))
    if subject:
        entries.append(("subject.json",subject))
    if role not in ("play","probe"):
        import provision
        suite = None
        if v.source():
            # While a Spec is written its base is the last closed one. After that everyone reads the tests it froze.
            prior = v.spec if v.spec and v.step != "SPEC" else v.last("Closed")[0] and v.last("Closed")[1]["spec"]
            if prior:
                own={f["path"]:f for f in ctx.read("Manifest",v.source())["files"] if f["path"] not in _STARTERS}
                tests=[own.get(f["path"],f) for h in ctx.read("Spec",prior)["suites"]
                       for f in ctx.read("Manifest",h)["files"]]
            else:
                tests=[f for f in ctx.read("Manifest",v.source())["files"] if f["path"].startswith("tests/")]
            if tests:
                suite = ctx.put("Manifest",dict(kind="suite",files=tests))
        evidence = []
        if role=="director" and objective=="approve_sale":
            for item in ctx.read("Catalog",subject)["items"]:
                evidence.append(ctx.put("Effect",dict(op="sale",catalog=subject,item=item["key"],
                                                  hosted=item["hosted"],forSale=True)))
        if role=="director" and objective=="approve_public":
            evidence.append(next(v.result("Review",v.start))[0])
            evidence.extend(next(c["evidence"] for c in v.last("Probed",v.start)[1]["capabilities"]
                                 if c["id"]=="hub_steps"))
            steps = []
            for h in evidence[1:]:
                effect = ctx.read("Effect", h)
                steps.append(dict(hash=h, effect=effect))
            task = dict(task, instructions=task["instructions"] +
                        " Review the ordered Hub effects for the owner-approved dossier. " + canonical(steps).decode())
        scope = dict(output=output,review=objective if output=="Review" else None, subject=subject,
                cursor=v.c,base=v.source(),spec=v.spec,build=v.build,plan=v.s["plan"],target=v.s["target"],
                suite=suite,evidence=evidence)
        entries.append(("assignment.json",ctx.put("Assignment",scope)))
        if role=="director":
            entries.append(("state.json",ctx.put("State",v.s)))
        if role in ("design","director","qa") and v.source():
            entries.append(("source.json",v.source()))
            if suite:
                entries.append(("suite.json",suite))
        if v.phase=="SELECT" and objective in ("challenge","freeze"):
            for i,(h,c) in enumerate(v.rows("Closed")):
                entries.extend([(f"closed-spec-{i}.json",c["spec"]),(f"closed-build-{i}.json",c["build"])])
        if role=="director" and objective=="select":
            for part in ctx.read("Plan",v.s["plan"])["segments"]:
                entries.append(("segment-"+str(len(entries))+".json",ctx.put("Segment",part)))
        if role == "judge" and v.phase == "PUBLIC_CHECK" and objective == "release":
            dossier = ctx.read("Dossier", subject)
            entries.extend([("listing.json", dossier["listing"]), ("offers.json", dossier["commerce"]),
                            ("source.json", v.source())])
        if role in ("design","director") and v.s["plan"] and v.phase == "PUBLIC_CHECK":
            entries.append(("listing.json",provision.listing(ctx,v)))
        if role in ("design","director") and v.s["latest"]:
            entries.append(("verified.json",v.s["latest"]))
        if role in ("design","director") and v.step=="STAGE":
            needed = provision.symbols(ctx,provision.source(ctx,v))
            task = dict(task,instructions=task["instructions"]+" Required SKU keys "+str(sorted(needed["sku"])))
            if objective=="approve_stage" and subject:
                try:
                    effects=[ctx.read("Effect",subject)]
                except Fault:
                    effects=[ctx.read("Effect",f["sha"]) for f in ctx.read("Manifest",subject)["files"]]
                for e in effects:
                    task["instructions"] += " Exact proposed effect "+canonical(e).decode()
                    for k in ("catalog","rights","listing"):
                        if e.get(k) and not any(h==e[k] for _,h in entries):
                            entries.append((k+(str(len(entries)) if len(effects)>1 else "")+".json",e[k]))
        if role=="director":
            for h,r in v.rows("Reported",v.start):
                if r["kind"] in ("Art","Sound","Patch","Review","Dossier"):
                    entries.append((f"observed-{len(entries)}.json",r["data"]))
        if role not in ("mechanical",):
            for j,h in enumerate(evidence):
                entries.append((f"authority-{j}.json",h))
    returned, back = _returned(v)
    if back and role in ("design", "director", "qa"):
        # Reviewers get the last Spec and its tests to compare. They never see the Director's reasons or another verdict.
        last, spec = next(((h, d) for h, d in v.result("Spec") if h != subject), (None, None))
        more = [last, *(spec["suites"] if spec else ())]
        if role != "qa":
            cited = back["evidence"] + back["counterevidence"]
            more += [returned, *(h for h, _ in v.result("Review") if h in cited)]
        entries.extend((f"returned-{i}.json", h) for i, h in enumerate(more)
                       if h and not any(k == h for _, k in entries))
    if role not in ("play", "probe"):
        hashes = [v.e[0]["body"], v.s["plan"], v.spec, v.build, subject, v.s["target"], v.s["catalog"]]
        if role in ("director", "design"):
            hashes += [r["data"] for _, r in v.rows("Reported") if r["kind"] in ("Plan", "Research", "Spec")]
        if role == "design" and output == "Spec":
            hashes += [v.decision("select", 0)[0]]  # What the Director decided this part must hold
        if role == "director":
            hashes += list(v.facts())
        if role in ("judge", "listen", "copy", "qa", "design", "director"):
            hashes += [e["body"] for e in v.e[v.epoch:] if e["type"] in ("Measured", "Captured", "Probed")]
        for i, h in enumerate(dict.fromkeys(filter(None, hashes))):
            if any(k==h for _,k in entries):
                continue
            entries.append((f"fact-{i}.json", h))
    if "media" in task["tools"] and role in ("copy", "listen", "judge"):
        import sensory
        if role=="copy" and v.s["catalog"]:
            entries.append(("catalog.json",v.s["catalog"]))
        for item in sensory.samples(ctx,v,role,objective,subject):
            entries.append((f"media-{len(entries)}.json",ctx.put("Media",item)))
    if trial:
        entries.append(("trial.json", v.s["trial"]))
    if role=="qa" and objective=="challenge" and subject:
        spec=next((s for h,s in v.result("Spec") if h==subject),None)
        for i,h in enumerate(spec["suites"] if spec else ()):
            entries.append((f"proposed-{i}.json",h))
    if role=="director" and objective=="freeze":
        for h,r in v.result("Spec",v.start):
            for i,k in enumerate(r["suites"]):
                entries.append((f"proposed-{i}.json",k))
    facts = _manifest(ctx, "packet", entries)
    job = _job(ctx, v, role, output, task, facts, trial=trial)
    refs = dict(job=ctx.put("Job", job), facts=facts)
    if trial:
        refs["trial"] = v.s["trial"]
    return _work("model", role, **refs)


def _turn(v: _View) -> Doc:
    """The designer's look at the game as it is now, before more is added to it."""
    since = next((e["seq"] for e in reversed(v.e) if e["type"] == "Decided"
                  and v.r("Decision", e["body"])["action"] == "adopt"), 0)
    decided = [f"- {d['action']} {d['cursor']['segment'] or ''} · {d['reason'][:1200]}" for _, d in v.rows("Decided", since)
               if d["action"] in ("select", "freeze", "repair", "replan") and d["cursor"]["segment"]
               or d["action"] == "select" and len(d["reason"]) > 80][:6]
    closed = [p["segment"] for p in v.s["segments"] if p["status"] == "closed"]
    return _brief("design", "Plan", "DESIGN TURN. The last part is on the owner's private place. Before more is added, "
        "look at the game as it is. Return the Plan again, whole, with previous set to the digest of the Plan in force and "
        "revision raised by one. Copy listing, devices and the finished parts word for word. Finished: " + ", ".join(closed) +
        f". There may be at most {_room(v)} parts in all.\n"
        "1. Read what the testers and the judge said, the owner's rulings and the standards. Name the most boring moment, "
        "the thing players understood least and what they wanted next. Put that in risks.\n"
        "2. Take out what does not earn its place: a button, a currency, a rule, a word, a choice with an obvious answer. "
        "You may drop or replace anything marked GUESS in assumptions, also when it is already built, and say so there. "
        "Lines marked OWNER stay.\n"
        "3. If the main loop was built in several versions, choose one now by what the testers did and said. The next part "
        "removes the others.\n"
        "4. What must change goes into the next part, before new content. Make it a small part of its own if the "
        "change is large. Known problems stay in risks until a version has solved them.\n"
        "5. If the game is good as it is and nothing is left, change nothing and return the same parts.\n\n"
        "WHAT THEY SAID\n" + (heard(v, since) or "Nothing was recorded.") +
        "\n\nWHAT THE DIRECTOR DECIDED MEANWHILE\n" + ("\n".join(decided) or "Nothing."))


def _assembly(ctx, v):
    # The final segment is built on the last closed snapshot. Reuse that exact publication only if its frozen Spec
    # still holds every test of the earlier parts. Each Spec words its requirements anew, so QA compares those.
    closures = list(reversed(list(v.rows("Closed"))))
    last = closures[-1][1]
    final = v.r("Spec",last["spec"])
    _require(last["build"]==v.build and last["snapshot"]==v.source()==v.s["lastGood"],"rc_snapshot")
    previous, seen = set(), set()  # A part closes again on the same Spec when a version made by hand replaces it
    for h,c in closures:
        spec = v.r("Spec",c["spec"])
        _require(not previous or c["spec"] in seen or spec["base"] in previous, "rc_lineage")
        previous.add(c["snapshot"])
        seen.add(c["spec"])
        if spec.get("plan") != final.get("plan"):
            continue  # The design changed since, so a later Spec may have dropped a rule with its tests
        _require({p["id"] for p in spec["profiles"]} <= {p["id"] for p in final["profiles"]}, "rc_regression")
        def units(plan):
            return {f["path"]:f["sha"] for suite in plan["suites"] for f in v.r("Manifest",suite)["files"]}
        old,new = units(spec),units(final)
        _require(all(new.get(p)==h for p,h in old.items() if p!="tests/inventory.json"),"rc_suite")
        if "tests/inventory.json" in old:
            a,b=(_loads(v.r.log.raw(u["tests/inventory.json"])) for u in (old,new))
            _require(all(b[k].get(n)==x for k in ("units","cases") for n,x in a[k].items()),"rc_suite")
    manifest = dict(kind="evidence",files=[dict(path="closure-"+str(j)+".json",sha=h,
                        bytes=len(canonical(c)),media="application/json") for j,(h,c) in enumerate(closures)])
    return ctx.put("Manifest",manifest) if ctx else _sha(canonical(manifest))


# What the Studio driver can observe. A Spec may ask for more, which reviewers and unit tests then cover.
_DRIVER = {"boot", "input", "interaction", "release", "touch", "change", "perf", "pair", "swap", "independent", "clean"}


def modes(spec: Doc, profile: Doc) -> tuple[str, ...]:
    """The recorded runs one profile needs. Frame times are measured only where the Spec asks for them."""
    if profile["clients"] > 1:
        return ("scripted",)
    alone = [p["id"] for p in spec["profiles"] if p["clients"] == 1]
    gates = {p: {c["gate"].lower() for c in spec["criteria"] if c["required"] and p in c["profiles"]} for p in alone}
    timed = [p for p in alone if "perf" in gates[p]] or alone[:1]
    if profile["id"] not in timed:
        return ("scripted", "clean")
    return ("perf",) if gates[profile["id"]] == {"perf"} and len(alone) > 1 else ("scripted", "clean", "perf")


def changed(v: _View) -> set[str] | None:
    """The files that differ from the last version the owner got. None if there was none."""
    closed = v.last("Closed")[1]
    if not closed:
        return None
    old, new = ({f["path"]: f["sha"] for f in v.r("Manifest", h)["files"]} for h in (closed["snapshot"], v.source()))
    return {p for p in old.keys() | new.keys() if old.get(p) != new.get(p)}


def due(v: _View, spec: Doc) -> list[tuple[Doc, int, str, int]]:
    """The recorded runs this build needs. Each one opens Studio.

    The whole game gets every run. A version on the way to the owner gets one play on a phone, and one with two players
    if server code changed. The clean file has its own run later. Frame times wait for the whole game, because that run
    needs its window in front for minutes and starts again each time the owner uses the PC.
    """
    if v.rc:
        return [(p, seed, mode, n) for p in spec["profiles"] for seed in p["seeds"] for mode in modes(spec, p)
                for n in range(1, max(p["repetitions"], 3 if mode == "perf" else 1)+1)]
    files = changed(v)
    alone = [p for p in spec["profiles"] if p["clients"] == 1 and p["id"] != VARIANTS] or [
        p for p in spec["profiles"] if p["clients"] == 1]
    phone = next((p for p in alone if "touch" in p["input"].lower()), None) or next(iter(alone), None)
    rows = [(phone, "scripted")] if phone else []
    if files is None or not phone or any(p.startswith("src/server/") for p in files):
        rows += [(p, "scripted") for p in spec["profiles"] if p["clients"] > 1]
    return [(p, p["seeds"][0], mode, 1) for p, mode in rows]


def _missing(ctx: Ctx, v: _View, rows: list[tuple[Doc, int, str, int]]) -> Work | None:
    """The next of these recorded runs that this build has no measurement of."""
    trials = [t for _, t in v.rows("Tried", v.start)]
    checks = [c for _, c in v.rows("Measured", v.start)]
    for p, seed, mode, repeat in rows:
        if mode == "perf" and _unseen(v):
            continue
        if not any(t["mode"] == mode and t["profile"] == p["id"] and t["seed"] == seed and t["repeat"] == repeat
                   and any(c["runId"] == t["id"] for c in checks) for t in trials):
            return _trial(ctx, v, mode, None, p, seed, repeat)
    return None


def _after(ctx: Ctx, v: _View, ask: Callable[..., Work]) -> Work | None:
    """What a part still owes once the owner can play it: its recorded plays and the review of its save and purchase code.

    The owner wants to play first (25 December 2026). A fault found here is repaired and goes out as the next version.
    """
    ids = {t["id"] for _, t in v.rows("Tried", v.start) if t["mode"] != "explore"}  # What a tester says is advice
    if any(c["runId"] in ids and not _pass(c) for _, c in v.rows("Measured", v.start)):
        return ask("director", "repair", subject=v.build, task=_fix(v))
    spec = ctx.read("Spec", v.spec)
    alone = next((p for p in spec["profiles"] if p["clients"] == 1 and "touch" not in p["input"].lower()), None)
    work = _missing(ctx, v, [*due(v, spec), *([(alone, alone["seeds"][0], "clean", 1)] if alone else [])])
    if work:
        return work
    import provision
    return provision.code_review(ctx, v, ask) or _first_look(ctx, v, ask)


def _first_look(ctx: Ctx, v: _View, ask: Callable[..., Work]) -> Work | None:
    """One short play and one look at a version that is already on Roblox. What they find goes into the next version.

    They never hold anything. A tester or judge who fails twice is left out, and a newer version ends them.
    """
    files = changed(v)
    if (files is None or any(p.startswith("src/") for p in files)) and _failed(v, "play", v.start) < 2:
        profile = _tried_by(ctx.read("Spec", v.spec))
        for seed in profile["seeds"][:3] if profile and profile["id"] == VARIANTS else profile["seeds"][:1] if profile else ():
            if not any((p["profile"], p["seed"]) == (profile["id"], seed) for _, p in v.result("Play", v.start)):
                return _trial(ctx, v, "explore", _FIRST, profile, seed)
    asked = _asked(ctx)
    mark = "asks-" + _sha(asked.encode())[:24]
    if asked and any(j["task"]["id"] == mark for _, j in v.rows("Dispatched") if j["task"]["role"] == "judge"
                     and any(r["job"] == j["id"] for _, r in v.rows("Reported"))):
        asked = ""  # This request was already compared with the game
    new = unjudged(v)
    done = any(d["kind"] in ("art", "assessment") for _, d in v.result("Review", v.start))
    if done or not (new or asked or not handed(v)) or _failed(v, "judge", v.start) >= 2:
        return None
    text = "This version is already on the owner's private place. Your review improves the next one."
    if new:
        text += (" New models and pictures since the last look: " + ", ".join(a["export"] for _, a in new) +
                 ". Name the model or picture in each issue.")
    if asked:
        text += (" The owner asked for the following, word for word. For each sentence, compare what the game now shows "
                 "with exactly what it says. Report each one that is missing, half done or misread as a major issue, and "
                 "quote it in expected.\n" + asked)
    kind = "art" if new else "assessment"
    task = _brief("judge", kind, text)
    return ask("judge", kind, subject=new[0][0] if new else v.build, task=dict(task, id=mark) if asked else task)


VARIANTS = "variants"  # A profile with one seed for each version of the main loop, numbered from 1


def _tried_by(spec: Doc) -> Doc | None:
    """How the first tester plays: each version of the main loop while there are several, else on a phone."""
    alone = [p for p in spec["profiles"] if p["clients"] == 1]
    return (next((p for p in alone if p["id"] == VARIANTS), None)
            or next((p for p in alone if "touch" in p["input"].lower()), None) or next(iter(alone), None))


def _unseen(v: _View) -> bool:
    """Whether a frame-time run of this build ended because Studio was not in front. The owner was using the PC."""
    return any(r["note"] in ("studio_focus", "perf_background") for _, r in v.rows("Exited", v.start))


def _trial(ctx: Ctx, v: _View, mode: str, persona: str | None = None,
           profile: Doc | None = None, seed: int | None = None, repeat: int = 1) -> Work:
    spec = ctx.read("Spec", v.spec)
    if profile is None:
        profile = next((p for p in spec["profiles"] if p["clients"]==1 and ("touch" in p["input"].lower())
                        == (persona == "mobile")), None)
    _require(profile, "input_profile")
    seed = seed if seed is not None else profile["seeds"][0]
    current = ctx.read("Trial", v.s["trial"]) if v.s["trial"] else None
    if current and all(current[k] == val for k, val in dict(mode=mode, persona=persona,
            profile=profile["id"], seed=seed, repeat=repeat).items()):
        if persona:
            return _request(ctx, v, "play", persona, trial=current)
        return _work("local", mode, trial=v.s["trial"])
    expected = [c["id"] for c in spec["criteria"] if profile["id"] in c["profiles"]
                and c["owner"] == "runner" and c["gate"].lower() == mode and c["id"] in _DRIVER]
    if not expected:
        expected = {"scripted": ["boot"], "clean": ["clean"], "perf": ["perf"],
                    "explore": ["input", "change"]}[mode]
    if (persona == "mobile" or persona and "touch" in profile["input"].lower()) and "touch" not in expected:
        expected.append("touch")
    fixture = ctx.put("Fixture",dict(build=v.build,profile=profile["id"],seed=seed,repeat=repeat,
        mode=mode,route=profile["route"],save=profile["save"],assertions=expected,
        phases=["join","idle","active"] if mode=="perf" else [],
        control=ctx.read("Verification",v.s["latest"])["build"] if v.s["latest"] else None))
    fixture = _manifest(ctx,"suite",[("studio.json",fixture)])
    return _commit(ctx, "Tried", dict(id=token_hex(12), build=v.build, spec=v.spec, profile=profile["id"],
        seed=seed, repeat=repeat, mode=mode, persona=persona, goal="Explore and decide whether to continue",
        # One long soak on the release candidate. Other frame-time runs last as long as their phases need.
        durationMs={"perf":900000 if v.rc and repeat == 1 else 100000,"explore":600000 if persona in _PANEL else 300000}.get(mode,90000), fixture=fixture, expected=expected))


def _save(ctx: Ctx, v: _View, effect: Doc, logical: str, decision: str, beside: Iterable[tuple[Doc, str]] = ()) -> Work:
    """Save one intent, or an upload with others beside it that are sent in the same round."""
    from release import broker
    op = effect["op"]
    tries = Counter((d["op"], d["logical"]) for _, d in v.rows("IntentSaved"))
    saved = []
    for body, name in ((effect, logical), *beside):
        attempt = 1 + tries[op, name]
        # A setting is safe to send again. So is an upload, but each one counts towards Roblox's monthly limit.
        _require(attempt <= {"configure": 9, "listing": 9, "asset": 9}.get(op, 2), "attempt_limit")
        saved.append(ctx.put("Intent", broker.intent(ctx, op, name, body, decision, v.s["target"], v.build, attempt)))
    return _work("commit", "IntentSaved", body=saved[0], **{f"beside{n}": h for n, h in enumerate(saved[1:])})


def _remote(ctx: Ctx, v: _View, public: bool) -> Work:
    s = v.s
    publish, receipt = v.applied("publish")
    approval = v.decision("approve_private", v.epoch)[0]
    build = ctx.read("Build", v.build)
    if not publish or ctx.read("Intent", receipt["intent"])["build"] != v.build:
        return _save(ctx, v, dict(op="publish", clean=build["clean"]["sha"]), "publish-"+v.build, approval)
    _, task = v.applied("test", v.epoch)
    if not task:
        # The check itself may have been wrong, so failures from before the loop's own files changed do not count.
        since = max([v.start, *(e["seq"] for e in v.e if e["type"] == "Repaired")])
        failed = [r["reason"] for _, r in v.rows("Reconciled", since) if r["status"] == "absent"
                  and r["reason"].startswith("hosted ") and ctx.read("Intent", r["intent"])["op"] == "test"]
        if len(failed) >= 3:
            return _request(ctx, v, "director", "repair", subject=v.build, task=_brief("director", "repair",
                            "The private version is on Roblox. Roblox's own check of it failed three times. Repair the "
                            "cause.\n" + failed[0]))
        nonce = token_hex(12)
        expected = ["boot", "content", "interaction", "assets", "regression"]
        sealed = next((f["sha"] for f in ctx.read("Manifest", build["suite"])["files"] if f["path"] == "hosted.json"), None)
        if sealed:  # The Spec may add its own cases
            expected += sorted(set(_loads(ctx.raw(sealed))["cases"]) - set(expected))
        effect = dict(op="test", suite=build["suite"], version=receipt["version"], nonce=nonce, expected=expected)
        return _save(ctx, v, effect, "test-"+nonce, approval)
    effect = ctx.read("Effect", ctx.read("Intent", task["intent"])["payload"])
    tests = [h for h, c in v.rows("Measured", v.epoch) if c["runId"] == effect["nonce"]]
    _require(tests, "hosted_missing")
    refs = dict(intent=receipt["intent"], receipt=publish,
                tests=_manifest(ctx, "evidence", [(f"check-{i}.json", h) for i, h in enumerate(tests)]))
    if public:
        _, decision = v.decision("approve_public", v.epoch)
        receipts = [(h, r) for h, r in v.rows("Reconciled", v.start)
                    if ctx.read("Intent", r["intent"])["op"] in ("audience", "declaration")
                    and r["status"] == "applied"]
        _require(receipts, "public_receipts")
        wake = datetime.fromisoformat(receipts[0][1]["at"]) + timedelta(minutes=5)
        if ctx.now() < wake:
            return _commit(ctx, "Waiting", dict(continuation=v.c, key="health", attempt=1, wake=_time(wake),
                           deadline=v.run["deadline"], reason="Wait for five-minute public health read"))
        proofs = [("dossier.json", decision["subject"])]
        proofs += [(f"receipt-{i}.json", h) for i, (h, _) in enumerate(reversed(receipts))]
        refs["publicProof"] = _manifest(ctx, "evidence", proofs)
    return _work("remote", "verify", **refs)


def next_work(ctx: Ctx, state: Doc, events: tuple[Doc, ...]) -> Work:
    s = state
    v = _View(s, events, ctx.read)
    _require(not s["stop"] and not s["jobs"], "busy")
    phase, step = v.phase, v.step

    def move(to: Doc) -> Work:
        return _commit(ctx, "Moved", {"from": v.c, "to": to, "reason": "Current gate complete",
                                      "basis": [next(e["body"] for e in reversed(events)
                                                      if e["type"] != "Metered")]})

    def advance(step: str) -> Work:
        return move({**v.c, "step": step})

    def ask(role: str, goal: str, **kwargs: Any) -> Work:
        return _request(ctx, v, role, goal, **kwargs)

    if phase == "WAIT":
        wait = ctx.read("Wait", s["wait"])
        return (_work("wait", "until", wait=s["wait"]) if ctx.now() < datetime.fromisoformat(wait["wake"])
                else move(s["saved"]))
    if s["pending"]:
        return _work("remote", "reconcile", intent=s["pending"][0])
    if phase == "RECONCILE":
        return move(s["saved"])
    if handed(v) > v.start:
        return move(_cursor("SEGMENT", _handover(v), "STAGE", "segment"))
    # An answer about a version that a newer one replaced meanwhile is out of date.
    _, result = v.last("Reported", max(v.start, s["generation"]-1))
    if result and result["kind"] == "Decision" and not v.last("Decided", s["generation"])[0]:
        return _work("commit", "Decided", body=result["data"])
    if s["trial"] and v.last_seq("Tried")>v.last_seq("TrialCompleted") and v.last_seq("Exited")>v.last_seq("Tried") \
            and v.last("Exited")[1]["verified"]:
        trial = ctx.read("Trial",s["trial"])
        since = v.last_seq("Tried")
        if checks := [h for h,c in v.rows("Measured",since) if c["runId"]==trial["id"]]:  # None if it was given up
            return _commit(ctx,"TrialCompleted",dict(trial=s["trial"],checks=checks,
                        captures=[h for h,_ in v.rows("Captured",since)]))
    _, decision = v.last("Decided", v.start)
    if decision:
        action = decision["action"]
        if action == "stop" and phase == "CONCEPT":
            if v.last_seq("Reported") < v.last_seq("Decided"):
                return ask("design", "Plan", output="Plan", task=_brief("design", "Plan", "The Director turned down the "
                           "last Plan. Return a revised Plan that answers this.\n\n" + decision["reason"]))
        elif action == "stop" and v.last_seq("Decided") > v.last_seq("Repaired"):
            return _halt(ctx, s, decision["reason"])
        if action in ("repair", "retest", "replan"):
            return advance("SPEC" if step == "SPEC" else _FIX[action])
    _, reconciled = v.last("Reconciled", v.start)
    if reconciled and reconciled["status"] == "rejected":
        op=ctx.read("Intent",reconciled["intent"])["op"]
        if v.progress and v.phase in ("SEGMENT","RC"):
            return ask("director", "repair", subject=v.build or v.source(), task=_brief("director", "repair",
                       f"Roblox refused the {op} request: {reconciled['reason']}. Nothing changed there. Return a "
                       "repair with the work that makes the next request acceptable."))
        if v.last_seq("Reconciled") > v.last_seq("Repaired"):
            return _halt(ctx, s, reconciled["reason"])
    if phase == "PREFLIGHT":
        probes = list(v.rows("Probed", v.last_seq("Repaired")))
        if not probes:
            return _work("local", "preflight")
        for _, probe in probes:
            for c in probe["capabilities"]:
                if c["result"] != "pass" and c["gate"].lower() not in ("public", "public_check", "sales", "optional", "stage"):
                    return _halt(ctx, s, c["note"])
        if len(probes) == 1:
            return _work("remote", "preflight")
        if len(probes) == 2:
            return _work("remote", "eligibility")
        return move(_cursor("RESEARCH")) if v.source() else _work("local", "scaffold")
    if phase == "RESEARCH":
        if not next(v.result("Research"),None):
            return ask("research","Research")
        profile=next((c for _,p in v.rows("Probed") for c in p["capabilities"]
                      if c["id"]=="live" and len(c["evidence"])==2 and c["result"]=="pass"),None)
        if profile and not v.last("TrialCompleted",v.start)[0]:
            if not s["trial"]:
                return _commit(ctx,"Tried",dict(id=token_hex(12),build=profile["evidence"][1],spec=None,
                      profile="beacon",seed=7,repeat=1,mode="reference",persona=None,goal="Original feedback control",
                      durationMs=480000,fixture=profile["evidence"][0],expected=["input","change"]))
            task=dict(id=token_hex(12),role="research",objective="Original interaction control",
                      instructions="Play our local beacon. Report original_probe only with actual capture hashes and times. "
                                   "Observe, act and finish. No third-party or product play claims.",
                      write=[],depends=[],tools=["play"],expect=["Research"],forbidden=[])
            return ask("research","Research",task=task,trial=ctx.read("Trial",s["trial"]))
        return move(_cursor("CONCEPT"))
    if phase == "CONCEPT":
        plan = next(v.result("Plan"), None)
        if not plan:
            return ask("design", "Plan", output="Plan")
        return move(_cursor("SELECT")) if s["plan"] else ask("director", "adopt", subject=plan[0])
    if phase == "SELECT":
        if turning(v) and (_open(v) or not (ctx.game/"loop/review").is_file()):
            plan = next(v.result("Plan", v.start), None)
            try:
                _planned(v, plan[1] if plan else {})
            except (Fault, KeyError):
                return ask("design", "Plan", output="Plan", task=_turn(v))
            # The Director steers through what is in the Plan and picks the next part. A second opinion on the same
            # page would only cost time, so the loop's own rules adopt it.
            return _commit(ctx, "Decided", dict(action="adopt", cursor=v.c, subject=plan[0], plan=s["plan"], spec=None,
                build=v.build, target=s["target"], evidence=[plan[0]], counterevidence=[], recheck=[], tasks=[],
                reason="The design was looked at again after the last part, before the next one starts"))
        segments = ctx.read("Plan", s["plan"])["segments"]
        closed = {p["segment"] for p in s["segments"] if p["status"] == "closed"}
        if all(not p["required"] or p["id"] in closed for p in segments):
            last = v.last("Closed")[1]["segment"]
            if len(closed)>1 or s["revision"]:
                bundle = _assembly(ctx,v)
                if not next(v.result("Review",v.start),None):
                    return ask("qa","challenge",subject=bundle)
                if not v.decision("freeze")[0]:
                    return ask("director","freeze",subject=bundle)
            return move(_cursor("RC", last, "BUILD", "rc"))
        if _under_way(v):
            return move(_cursor("SEGMENT", _under_way(v), "MAKE", "segment"))
        _, chosen = v.decision("select")
        if not chosen:
            for part in segments:
                ctx.put("Segment", part)
            if len(_open(v)) == 1:
                part = ctx.put("Segment", _open(v)[0])
                return _commit(ctx, "Decided", dict(action="select", cursor=v.c, subject=part, plan=s["plan"], spec=None,
                    build=v.build, target=s["target"], evidence=[part], counterevidence=[], recheck=[], tasks=[],
                    reason="It is the only part that can be started now"))
            said = heard(v, v.last_seq("Verified"))
            return ask("director", "select", task=_brief("director", "select", "Select the next part. In reason, tell the "
                       "designer what that part must hold. The designer reads it before writing the Spec. Large faults that "
                       "players will meet come before new content.\n\nWHAT TESTERS AND JUDGES SAID SINCE THE LAST VERSION\n" +
                       (said or "Nothing yet.")))
        selected = next((p for p in segments if _sha(canonical(p)) == chosen["subject"]), None)
        _require(selected, "selection")
        return move(_cursor("SEGMENT", selected["id"], "SPEC", "segment"))
    if step == "SPEC":
        if _rebuild(v):
            return advance("BUILD")
        # An earlier version allowed more rounds. Such a run freezes the last reviewed Spec now.
        since = 0 if _rounds(v) > 1 and any(r["kind"] == "challenge" and r["subject"] == next(v.result("Spec"))[0]
                                            for _, r in v.result("Review")) else v.start
        spec = next(v.result("Spec", since), None)
        if not spec:
            _, back = _returned(v)
            task = next((t for t in back["tasks"] if t["role"] == "design"), None) if back else None
            if back:
                task = _brief("design", "Spec", "The Director returned the last Spec. Read that Decision and the "
                              "Review it cites. Return one complete revised Spec that answers every point. Set previous "
                              "to the last Spec's digest and raise revision by one.\n\n" +
                              (task["instructions"] if task else back["reason"]), task["forbidden"] if task else [])
            return ask("design", "Spec", output="Spec", subject=v.source(), task=task)
        if not next(v.result("Review", since), None):
            return ask("qa", "challenge", subject=spec[0])
        if v.decision("freeze")[0]:
            return advance("MAKE")
        return ask("director", "freeze", subject=spec[0], task=_brief("director", "freeze",
                   "Freeze this Spec. Do not send it back. Every open issue in the "
                   "Review goes to the builder as work, and QA tests the real build." if settled(v) else
                   "Freeze this Spec, or return it once. Return it only for a fault that would give players a broken or "
                   "wrong game. A gap that only lets an imagined bad build pass a test is not a reason. Open issues "
                   "go to the builder with a frozen Spec."))
    if step == "MAKE":
        if not v.spec:
            return advance("SPEC")
        jobs = {j["id"]: j for _, j in v.rows("Dispatched", v.start)}
        done = {jobs[r["job"]]["task"]["id"]: h for h, r in v.rows("Reported", v.start)
                if r["kind"] in ("Patch", "Art", "Sound")}
        merged = next((e["seq"] for e in reversed(v.e[v.start:]) if e["type"] == "Indexed" and e["body"] == v.source()), 0)
        if done and merged > max(e["seq"] for e in v.e if e["type"] == "Reported" and e["body"] in done.values()):
            return advance("STAGE")
        def merge(results: list[Hash]) -> Work:
            return _work("local", "merge", base=v.source(),
                         results=_manifest(ctx, "change", [(f"result-{i:02}.json", h) for i, h in enumerate(results)]))
        carried = _carried(v)
        if carried and not done and not _stuck(v, "merge"):
            return merge(carried)
        tasks = ctx.read("Spec", v.spec)["tasks"]
        _,repair = v.decision("repair",0)
        if repair and repair["spec"]==v.spec and repair["tasks"]:
            tasks=[t for t in repair["tasks"] if t["role"] in _MAKERS] or tasks
        else:
            tasks = [t for t in tasks if t["id"] in done or not _kept(v, t)] or tasks
        names = {t["id"] for t in tasks}
        for task in tasks:
            if task["id"] not in done and set(task["depends"]) & names <= set(done):
                if task["role"]=="mechanical":
                    task=dict(task,role="builder")  # v1 keeps implementation in one role
                if task["role"]=="sound":
                    # Every sound job may find a better recording. The Director sometimes forgets to say so.
                    import roles
                    task=dict(task,tools=list(roles.profile("sound").tools))
                review = next((r for _, r in v.result("Review") if r["kind"]=="challenge" and r["subject"]==v.spec), None)
                if task["role"]=="builder" and review and not _review_ok(review):
                    task=dict(task,instructions=task["instructions"]+"\n\nThe Spec was frozen with these review issues "
                              "open. Build the behavior each one expects.\n"+open_issues(review))
                _, frozen = v.decision("freeze", 0)
                if task["role"]=="builder" and frozen and frozen["subject"]==v.spec:
                    task=dict(task,instructions=task["instructions"]+"\n\nWHAT THE DIRECTOR SAID WHEN FREEZING IT\n"
                              +frozen["reason"][:6000])
                if task["role"]=="builder":
                    more={p for p in readable(ctx.read, v.e, v.source(), v.spec) if "/takes/" not in p}-set(task["write"])
                    task=dict(task,instructions=task["instructions"]+"\n\nUPLOADS. After this job the loop uploads the "
                              "game's own sound and art privately and fills in every {{asset:path}} placeholder. The owner "
                              "allows this. Keep the placeholders and add missing ones. If the Spec or this task says to "
                              "leave sound or art out because it would need an upload, this paragraph applies instead.\n\n"
                              "LOOK. Keep the look the source already has. New screens, models and places use its font, "
                              "colours, buttons, cards and helpers, so the whole game reads as one.\n\n" + SCALE +
                              "\n\ntext.read also opens these files. "
                              "Do not edit them.\n"+"\n".join(sorted(more)))
                return ask(task["role"], task["objective"], task=task)
        _require(len(done) == len(tasks), "dependencies")
        art = next(v.result("Art", v.start), None)
        if art and not v.decision("approve_art")[0]:
            return ask("director", "approve_art", subject=art[0], task=_look(v, [*carried, *reversed(done.values())]))
        if _stuck(v, "merge"):
            return ask("director", "repair", subject=v.source(), task=_fix(v))
        return merge([*carried, *reversed(done.values())])
    if step == "STAGE":
        import provision
        return provision.stage(ctx,v,ask,advance)
    if step == "BUILD":
        if any(not _pass(c) for _,c in v.rows("Measured",v.start)):
            return ask("director","repair",subject=v.build or v.source(),task=_fix(v))
        if not v.last("Built", v.start)[0]:
            if _stuck(v, "build"):
                return ask("director","repair",subject=v.source(),task=_fix(v))
            import provision
            assets = _manifest(ctx, "evidence", [("assets.json", ctx.blob(canonical(provision.assets(ctx,v))))])
            refs = dict(source=v.source(), spec=v.spec, assets=assets)
            if s["catalog"]:
                refs["catalog"] = s["catalog"]
            return _work("local", "build", **refs)
        if not v.rc:
            return advance("PLAY")  # Its recorded plays follow once it is on Roblox. See _after.
        if work := _missing(ctx, v, due(v, ctx.read("Spec", v.spec))):
            return work
        if not any(d["kind"]=="copy" for _,d in v.result("Review",v.start)):
            return ask("copy", "copy", subject=v.build)
        if new := unjudged(v):
            return ask("judge","art",subject=new[0][0],task=_brief("judge","art","Evaluate the assigned evidence. Return "
                       "Review. This one review covers all art made since the last one, " +
                       ", ".join(art["export"] for _,art in new) + ". Name the model or picture in each issue."))
        return advance("PLAY")
    if step == "PLAY":
        for persona in _PANEL if v.rc else ():
            if not any(d["persona"] == persona for _, d in v.result("Play", v.start)):
                return _trial(ctx, v, "explore", persona)
        return advance("JUDGE")
    if step == "JUDGE":
        for kind, role in (("mix", "listen"), ("qa", "qa"), ("assessment", "judge"), ("release", "judge")) if v.rc else ():
            if not any(r["kind"] == kind for _, r in v.result("Review", v.start)):
                quiet = _quiet(v) if kind == "mix" else None
                return ask(role, kind, subject=v.build, **({"task": _brief(role, kind, "Evaluate the assigned evidence. "
                           "Return Review. The packet has every sound file and an even sample of the play sessions. The "
                           "loudness meter covered them in full, so what lies between the clips is not a gap." +
                           (" The meter shows a fault, so report it as a major issue with verdict fail, next to "
                            "anything else you hear.\n" + quiet if quiet else ""))} if kind == "mix" else {}))
        if v.decision("accept")[0]:
            return advance("REGRESS")
        try:
            _panel(v)
        except Fault as exc:
            return ask("director","repair",subject=v.build,task=_fix(v, exc.code))
        if not v.rc:  # Its tests passed. The Director still approves the private version, and judges the whole game later.
            return _commit(ctx, "Decided", dict(action="accept", cursor=v.c, subject=v.build, plan=s["plan"], spec=v.spec,
                build=v.build, target=s["target"], evidence=[v.build], counterevidence=[], recheck=[], tasks=[],
                reason="It builds, and every automated test in the build passed"))
        return ask("director","accept",subject=v.build,task=_brief("director","accept",
                   "The tests and measurements pass and this build has had its rounds of repair. Accept it. Its open "
                   "issues are listed for the owner.") if settled(v) else _brief("director","accept",
                   "The tests and measurements pass and no reviewer found a fault. Accept this build unless a player would "
                   "meet a real problem. These points have no passing evidence yet. That alone is no reason for a repair. "
                   "They are listed for the owner.\n"+", ".join(unproven(v))))
    if step == "REGRESS":
        if any(not _pass(c) for _,c in v.rows("Measured",v.start)):
            return ask("director","repair",subject=v.build,task=_fix(v))
        if v.rc and not v.last("Measured", v.start)[0]:
            return _trial(ctx, v, "clean")
        return advance("PRIVATE") if v.decision("approve_private")[0] else ask(
            "director", "approve_private", subject=v.build, task=None if v.rc else _brief("director", "approve_private",
            "This version builds and every automated test in the build passed. It goes to the game's private place, which "
            "only the owner and the owner's testers can open. Nothing is sold or made public. The owner wants to play first, "
            "so the recorded plays in Studio and the review of the save and purchase code run right after it is published. "
            "That they are missing now is no reason to hold it. Return "
            "approve_private unless you already know that this version would damage saved progress. Do not study the "
            "evidence again. The whole game is reviewed before any release."))
    if step == "PRIVATE":
        if not v.last("Verified", v.start)[0]:
            return _remote(ctx, v, False)
        if v.rc:
            return move(_cursor("PRIVATE_CHECK", milestone="rc"))
        if v.last("Closed", v.start)[0]:
            return move(_cursor("SELECT"))
        if work := _after(ctx, v, ask):
            return work
        return _commit(ctx, "Closed", dict(segment=v.c["segment"], spec=v.spec, build=v.build,
                      accept=v.decision("accept", v.epoch)[0], verification=s["latest"], snapshot=v.source(),
                      regression=[h for h, c in v.rows("Measured", v.epoch) if _pass(c)]))
    if phase == "PRIVATE_CHECK":
        return move(_cursor("PUBLIC_CHECK", milestone="rc"))
    if phase == "PUBLIC_CHECK":
        # The reviewed answers stay immutable. The approval-time eligibility check is separate.
        if s["approval"] and v.last_seq("Verified") < v.last_seq("OwnerApproved"):
            return _remote(ctx, v, False)
        _, probe = v.last("Probed", max(v.start, v.last_seq("Verified"), v.last_seq("Repaired")))
        if not probe:
            return _work("remote", "eligibility", target=s["target"])
        if not s["approval"]:
            if v.last_seq("Drafted") > v.start:
                return _halt(ctx, s, "Private RC verified and draft sealed", "AWAITING_APPROVAL")
            import provision
            proposed = next(v.result("Dossier", v.start), None)
            catalog = provision.final_catalog(ctx, v)
            if not proposed:
                return ask("design", "Dossier", output="Dossier", subject=catalog)
            def again(why):
                return ask("design", "Dossier", output="Dossier", subject=catalog, task=_brief("design", "Dossier",
                           "Return the whole Dossier again with these corrected.\n" + why))
            if proposed[1]["commerce"] != catalog or proposed[1]["listing"] != provision.listing(ctx, v):
                return again("commerce is binding.subject. listing is the digest of the issued Listing.")
            review = next(((h, r) for h, r in v.result("Review", v.start) if r["subject"] == proposed[0]), None)
            if not review:
                return ask("judge", "release", subject=proposed[0])
            if not _review_ok(review[1]) and sum(1 for _ in v.result("Dossier", v.start)) < 3:
                return again(open_issues(review[1]))
            final = deepcopy(proposed[1])
            for answer in final["answers"]:
                answer["reviewer"] = review[0]
            bind = release_draft.binding(v, ctx.put("Dossier", final))
            return _commit(ctx, "Drafted", dict(bind, digest=ctx.blob(release_draft.body(v, bind))))
        subject = ctx.read("ReleaseDraft", s["draft"])["dossier"]
        blockers = [c for c in probe["capabilities"] if c["gate"].lower() in ("public", "public_check")
                    and c["result"] != "pass"]
        if blockers:
            return _halt(ctx, s, blockers[0]["note"])
        _require(any(c["gate"].lower() in ("public", "public_check") and c["result"] == "pass"
                     for c in probe["capabilities"]), "public_unknown")
        if not any(c["id"]=="hub_steps" for c in probe["capabilities"]):
            if ctx.read("Dossier", subject)["audience"] != "16plus":
                for cap in probe["capabilities"]:
                    if cap["gate"] == "optional" and cap["result"] != "pass":
                        return _halt(ctx, s, cap["note"])
            return _work("remote","proposal",dossier=subject)
        return move(_cursor("PUBLIC_WRITE", milestone="rc")) if v.decision("approve_public")[0] else ask(
            "director", "approve_public", subject=subject)
    if phase == "PUBLIC_WRITE":
        approval, d = v.decision("approve_public", v.epoch)
        if ctx.read("Target",s["target"])["visibility"]=="private":
            done = {ctx.read("Intent",r["intent"])["payload"] for _,r in v.rows("Reconciled",v.start)
                    if r["status"]=="applied"}
            approved=next(c["evidence"] for _,p in v.rows("Probed") for c in p["capabilities"] if c["id"]=="hub_steps")
            effect = next((ctx.read("Effect",h) for h in approved if h not in done and h in d["evidence"]),None)
            _require(effect, "approved_step")
            return _save(ctx, v, effect, effect["step"], approval)
        if s["disposition"] != "verified_public":
            return _remote(ctx, v, True)
        catalog = ctx.read("Catalog", s["catalog"])
        final = ctx.read("Dossier", d["subject"])["commerce"]
        enabled = {i["key"] for i in catalog["items"] if i["forSale"]}
        eligible = [i for i in ctx.read("Catalog", final)["items"] if i["key"] not in enabled
                    and not i["forSale"] and i["receiptTests"]] if final else []
        if eligible:
            approval, d = v.decision("approve_sale")
            if not d:
                return ask("director", "approve_sale", subject=final)
            item = eligible[0]
            return _save(ctx, v, dict(op="sale", catalog=d["subject"], item=item["key"],
                        hosted=item["hosted"], forSale=True), item["key"], approval)
        return _halt(ctx, s, "Verified public release", "RELEASED_PUBLIC")
    raise Fault("no_work", "No supported transition")

