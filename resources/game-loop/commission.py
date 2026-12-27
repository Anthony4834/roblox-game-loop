"""Offline acceptance, plus explicit read-only live commissioning. No remote send verbs."""
from __future__ import annotations

import base64
import contextlib
import io
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import build
import launcher
import machine
import runtime
import sensory
import specialists
from contracts import Ctx, Fault, _HOME, _SCHEMA, _GRANT, _loads, _require, _sha, canonical, safe
from journal import Journal, _atomic, _time

OFFLINE=_HOME/".runs/commission.json"
LIVE=runtime.LOCAL/"commission-live.json"
STEPS=("installation","astra","opus","visual","listen","library","preview","recorder","studio.fixture",
       "studio.mcp","studio.solo","studio.negative","studio.pair","studio.clean","studio.perf","studio.touch","studio.explore",
       "studio.mix","publisher","eligibility")
OPTIONAL={"eligibility"}
GROUPS={"media":{"visual","listen","library","preview"},
        "studio":{s for s in STEPS if s.startswith("studio.")}}
DEPS={s:{"astra"} for s in GROUPS["media"]}
DEPS.update({s:{"studio.mcp"} for s in GROUPS["studio"]-{"studio.fixture","studio.mcp"}})
DEPS["studio.mcp"]={"recorder","studio.fixture"}
DEPS["studio.mix"]={"astra","studio.solo"}
ATTEMPTS=3
# Quick, or a reading of the outside world. These run on every pass.
FRESH={"installation","publisher","eligibility"}
# Files a group of steps never reaches. Everything else counts, so an unknown new file reruns every step.
_UNUSED={"model":("tests/","release/","studio/","checks/","templates/"),
         "studio":("tests/","release/","prompts/","loop.py","launcher.py","bridge.py","runtime.py","services.py",
                   "specialists.py","roles.py","sensory.py","report.py","draft.py","blender_recipe.py"),
         "studio.mix":("tests/","release/")}
_UNUSED["studio.fixture"]=(*_UNUSED["studio"],"studio/")
# A reused pass keeps its journal, whose own clock and job totals are limited.
CARRY=timedelta(hours=24)


def select(skip=(), only=()):
    """Resolve dependencies before starting any providers. Never infer publisher access."""
    _require(not (skip and only) and all(s in STEPS or s in GROUPS for s in (*skip,*only)), "arguments")
    def expand(names):
        return set().union(*(GROUPS.get(s,{s}) for s in names))
    chosen=expand(only) if only else set(STEPS)-expand(skip)
    if only:
        chosen.add("installation")
    while True:
        before=chosen.copy()
        for name,required in DEPS.items():
            if name in chosen:
                if only:
                    chosen.update(required)
                elif not required<=chosen:
                    chosen.remove(name)
        if before==chosen:
            break
    _require("installation" in chosen,"arguments")
    return chosen


def _worker(out, names):
    """Run named offline tests in this process. Only ids and file / line locations leave it."""
    sys.path.insert(0,str(_HOME/"tests"))
    runtime.clients=lambda:(False,True)  # The tests cover both, whichever this PC has
    tempfile.tempdir=str(OFFLINE.parent)
    stream=io.StringIO()
    with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
        result=unittest.TextTestRunner(stream=stream).run(unittest.defaultTestLoader.loadTestsFromNames(names))
    bad=result.errors+result.failures+[(t,"") for t in result.unexpectedSuccesses]
    Path(out).write_bytes(canonical(dict(
        total=result.testsRun,skipped=[t.id() for t,_ in result.skipped],failures=len(bad)-len(result.errors),
        errors=len(result.errors),traces=getattr(sys.modules.get("test_integration"),"TRACES",{}),
        locations={t.id():[f"{Path(p).name}#{n}" for p,n in re.findall(r'File "([^"]+)", line ([0-9]+)',trace)
                           if Path(p).is_relative_to(_HOME)] for t,trace in bad})))


def _batches():
    """Every discovered test once. The slow files split per test, longest first. The rest stay whole."""
    def flat(suite):
        for t in suite:
            yield from flat(t) if isinstance(t,unittest.TestSuite) else (t.id(),)
    with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
        found=list(flat(unittest.defaultTestLoader.discover(str(_HOME/"tests"),pattern="test_*.py")))
    _require(found and len(found)==len(set(found)) and not any("_FailedTest" in n for n in found),"test_discovery")
    groups={}
    for name in found:
        file=name.split(".")[0]
        groups.setdefault(name if file in ("test_integration","test_core") else file,[]).append(name)
    order=("test_integration.","test_core.Core.test_owner","test_build","test_runtime","test_core.Core.test_p")
    return sorted(groups.values(),key=lambda g:next((i for i,p in enumerate(order) if g[0].startswith(p)),len(order)))


def offline(matrix):
    batches=_batches()
    def run(names):
        with tempfile.TemporaryDirectory(dir=OFFLINE.parent) as tmp:
            out=Path(tmp)/"result.json"
            try:
                # Below normal priority: the owner may be using this computer.
                subprocess.run([sys.executable,"-B","-c","import sys,commission; commission._worker(sys.argv[1],sys.argv[2:])",
                                str(out),*names],cwd=_HOME,env=dict(os.environ,LOOP_LIVE="0"),timeout=1200,
                               stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                row=_loads(out.read_bytes())
                if row["total"]==len(names):
                    return row
            except (OSError,subprocess.TimeoutExpired,Fault):
                pass
            # A crashed, hung or short worker fails every test it was given.
            return dict(total=0,skipped=[],failures=0,errors=len(names),traces={},locations={n:[] for n in names})
    with ThreadPoolExecutor(max(1,min(6,(os.cpu_count() or 2)//2))) as pool:
        rows=list(pool.map(run,batches))
    failed=[n for r in rows for n in r["locations"]]
    skipped=[n for r in rows for n in r["skipped"]]
    if failed:
        matrix["locations"]={n:v for r in rows for n,v in r["locations"].items()}
        print(matrix["locations"],flush=True)
    traces={k:v for r in rows for k,v in r["traces"].items()}
    matrix.update(tests=dict(total=sum(r["total"] for r in rows),skipped=len(skipped),
                    failures=sum(r["failures"] for r in rows),errors=sum(r["errors"] for r in rows),failed=failed),
                  traces=traces)
    ok=(not failed and matrix["tests"]["total"]==sum(map(len,batches)) and set(traces)=={"AWAITING_APPROVAL","RELEASED_PUBLIC"}
        and all(t["privateStop"] == "AWAITING_APPROVAL" and t["ownerApproved"] == (k == "RELEASED_PUBLIC")
                and t["draft"] for k, t in traces.items())
        and not traces["AWAITING_APPROVAL"]["calls"].get("remote.proposal")
        and all(traces["RELEASED_PUBLIC"]["calls"].get("send."+op, 0) > 0
                for op in ("declaration","audience","sale"))
        and all("test_studio.Live." in n for n in skipped))
    matrix["offline"]="pass" if ok else "fail"
    print("Offline tests",matrix["tests"],flush=True)
    return ok


_BUILT=("93aefddf11d894c5687eec13468d95d1fc35af0ef734e29fbf6e25f713ad29f2",
        "625ff5e11c2ee2fbd250d3742f23cff6ccbf082faa0d90b79f407fca11543bd9")


def recorder():
    # Build in an isolated directory and install only the recorder. Never start capture here.
    target=_HOME/"studio/listen.exe"
    (_HOME/".runs").mkdir(exist_ok=True)
    if target.is_file() and (_sha((_HOME/"studio/listen.cpp").read_bytes()),_sha(target.read_bytes()))==_BUILT:
        return _BUILT[1]  # The copy in the repository. A fresh clone gives both files the same age
    if target.is_file() and target.stat().st_mtime_ns>=(_HOME/"studio/listen.cpp").stat().st_mtime_ns:
        return _sha(safe(_HOME,"studio/listen.exe").read_bytes())
    vc=Path("C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat")
    _require(vc.is_file(),"compiler_missing")
    with tempfile.TemporaryDirectory(dir=_HOME/".runs") as tmp:
        root=Path(tmp)
        (root/"listen.cpp").write_bytes((_HOME/"studio/listen.cpp").read_bytes())
        (root/"compile.cmd").write_bytes((f'@call "{vc}" && cl /nologo /std:c++17 /EHsc /W4 /O2 listen.cpp '
                       '/link ole32.lib mmdevapi.lib avrt.lib\r\n').encode())
        env=build._environment(root)
        for k in ("ProgramFiles","ProgramFiles(x86)","ProgramData","ProgramW6432","SystemDrive","COMSPEC",
                  "PROCESSOR_ARCHITECTURE","PATHEXT","windir"):
            if k in os.environ:
                env[k]=os.environ[k]
        r=subprocess.run([Path(os.environ["SystemRoot"])/"System32/cmd.exe","/d","/c","compile.cmd"],
                       cwd=root,env=env,timeout=120,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        _require(r.returncode==0,"recorder_build")
        _atomic(target,safe(root,"listen.exe").read_bytes())
        return _sha(target.read_bytes())


def fingerprint():
    from loop import _fingerprint
    from studio import play
    pins=play._fingerprint(*play._installation())
    return _sha(canonical(dict(harness=_sha(_fingerprint()),studio=pins,tools=build._tools(),
                          cli=runtime.identify(runtime.serves(False)),policy=_GRANT,
                          library=launcher._media("media_review")._PINS)))


def _files():
    skip={".runs","design","research","__pycache__"}
    files=[]
    for root,dirs,names in os.walk(_HOME):
        dirs[:]=[d for d in dirs if d not in skip]
        files.extend(Path(root)/n for n in names if not (Path(root)==_HOME and n.endswith(".md")))
    return {p.relative_to(_HOME).as_posix():_sha(p.read_bytes()) for p in files}


def sources():
    """Everything a pass depends on, tests and templates included. Notes and run records are left out."""
    return _sha(canonical(_files()))


def _bases():
    """What each step's result rests on: the loop files it can reach and the programs it drives."""
    from studio import play
    files=_files()
    # The recorder step proves the compiled program. Compiling it must not void the steps before it.
    files.pop("studio/listen.exe",None)
    tools=build._tools()
    model=dict(cli=[runtime.identify(opus) for opus in runtime.clients()],library=launcher._media("media_review")._PINS)
    desk=dict(studio=play._fingerprint(*play._installation()))
    rests={}
    for name in STEPS:
        group=name if name in _UNUSED else "studio" if name in GROUPS["studio"]|{"recorder"} else "model"
        used={p:h for p,h in files.items() if not p.startswith(_UNUSED[group])}
        programs=dict(tools=tools,policy=_GRANT,**(model if group in ("model","studio.mix") else {}),
                      **(desk if group.startswith("studio") else {}))
        rests[name]=_sha(canonical(dict(files=used,programs=programs)))
    return rests


def carried(bases, now):
    """The last pass's matrix, reduced to the results that still stand. None when a new journal is needed."""
    try:
        old=_loads(LIVE.read_bytes())
        _require(re.fullmatch("commission-[a-f0-9]{24}",old["run"]) and (_HOME/".runs"/old["run"]).is_dir()
                 and now-datetime.fromisoformat(old["began"])<CARRY,"commission_scope")
        stand={s for s in STEPS if s not in FRESH and old["steps"][s]["result"]=="pass"
               and old["steps"][s].get("basis")==bases[s]}
        exe=_HOME/"studio/listen.exe"
        if not exe.is_file() or old["steps"]["recorder"].get("evidence")!=_sha(exe.read_bytes()):
            stand.discard("recorder")
    except (OSError,Fault,KeyError,TypeError,ValueError):
        return None
    # Evidence taken from a step that runs again is stale.
    while gone:={s for s in stand if DEPS.get(s,set())-stand}:
        stand-=gone
    # The fixture is expanded once per journal.
    if "studio.fixture" not in stand:
        return None
    keep={k:old[k] for k in ("run","began","performance","studioDiscovery","timing") if k in old}
    return dict(keep,steps={s:old["steps"][s] for s in STEPS if s in stand})


def _proven():
    try:
        return dict(sources=sources(),installation=fingerprint())
    except (Fault,OSError):
        return None


def resumable():
    """Reopen the last live run. Passes stand only while the sources and the installation are unchanged."""
    _require(LIVE.exists(),"resume_unavailable")
    matrix=_loads(LIVE.read_bytes())
    _require(matrix.get("offline")=="pass" and matrix.get("proven"),"resume_unavailable")
    _require(matrix["live"]!="pass","already_passed")
    _require(matrix["proven"]==_proven(),"commission_drift")
    redo={s for s in STEPS if matrix["steps"][s]["result"]!="pass"}
    # Evidence taken from a step that runs again is stale.
    while grown:={s for s in STEPS if s not in redo and DEPS.get(s,set())&redo}:
        redo|=grown
    for name in redo:
        row=matrix["steps"][name]
        earlier=row.get("earlier",[])
        if row["result"] in ("pass","fail"):
            earlier=[*earlier,{k:row[k] for k in ("result","reason","detail","seconds") if k in row}]
        _require(name in OPTIONAL or sum(r["result"]=="fail" for r in earlier)<ATTEMPTS,"resume_limit",name)
        matrix["steps"][name]=dict(result="not_run",**(dict(earlier=earlier) if earlier else {}))
    return matrix


def required(ctx):
    from studio import guard
    _require(LIVE.exists(),"commission_live_required")
    matrix=_loads(LIVE.read_bytes())
    _require(matrix["steps"]["studio.fixture"]["result"]=="pass","commission_live_required")
    with guard.streaming():
        guard.require_on()
    # Only the commissioned, locally authored beacon can be used as an original research control.
    run=matrix["run"]
    _require(re.fullmatch("commission-[a-f0-9]{24}",run),"commission_scope")
    log=Journal(_HOME/".runs"/run,run,ctx.now,readonly=True)
    binary=matrix["steps"]["studio.fixture"]["evidence"][0]
    file=_loads(log.raw(binary))["clean"]
    _require(file["path"]=="beacon.rbxl" and ctx.blob(log.raw(file["sha"]))==file["sha"],"reference_digest")
    subject=ctx.put("Manifest",dict(kind="suite",files=[file]))
    return dict(id="live",result="pass",gate="local",version="v1.2",
                evidence=[ctx.blob(canonical(matrix)),subject],note="Commissioned receiver, Studio and publisher probes")


def preview(ctx):
    call=launcher._media("media_review").serve(ctx,(),blind=False)
    def read(name,**args):
        return _loads(call("sound_library."+name,args)[0]["text"].encode())
    # A sustained recording gives the listener time to distinguish the silent twin.
    read("browse_sounds",library="versilian")
    row=read("search_sounds",query="concert harp",library="versilian",page_size=5)["sounds"][0]
    sid=row["sound_id"]
    read("get_sound",sound_id=sid)
    reply=call("sound_library.play_sound",dict(sound_id=sid,output="inline",seconds=3))
    return base64.b64decode(reply[0]["data"],validate=True)


def probe(ctx, log, name, sample=None):
    from loop import _dispatch,perform
    route={"preview":"library","mix":"listen"}.get(name,name)
    challenge,media,key=sensory.challenge(ctx,route,"preview" if sample else "cold",sample)
    entries=[("challenge.json",log.append("ChallengeSaved",challenge)["body"])]
    entries.extend((f"media-{i}.json",ctx.put("Media",m)) for i,m in enumerate(media))
    facts=machine._manifest(ctx,"packet",entries)
    v=machine._View(ctx.read.state,ctx.read.events,ctx.read)
    task=dict(id="probe"+name,role="probe",objective="Perceive",instructions="Report in order",depends=[],
              tools=["library" if route=="library" else "media"],write=[],expect=["Probe"],forbidden=[])
    job=machine._job(ctx,v,"probe","Probe",task,facts)
    _dispatch(replace(ctx,challenges=((challenge,media,key),)),log,v,
              machine._work("model","probe",job=ctx.put("Job",job),facts=facts),perform)
    return ctx.read.events[-1]["body"]


def fixture(ctx):
    src=build.scaffold(ctx,ctx.game.name)
    files=build._load(ctx,ctx.put("Manifest",src),"source")
    tests={p:b for p,b in files.items() if p.startswith("tests/")}
    raw,suite,_=build._run("Test-Game.ps1",files,tests,[],ctx.pulse)
    profiles=[dict(id=key,clients=n,device=key,graphics="auto",environment="Studio",resolution="native",
                  network="local",save="fresh",route="smoke",input="touch" if key=="touch" else "keyboard",
                  seeds=[7],repetitions=1) for key,n in (("solo",1),("touch",1),("pair",2))]
    # A disposable diagnostic fixture cannot be promoted to Built or acquire publisher authority.
    spec=ctx.blob(canonical(dict(profiles=profiles)))
    binary=ctx.blob(canonical(dict(spec=spec,clean=build._file(ctx,"beacon.rbxl",raw))))
    # A known-bad twin must boot but fail the interaction invariant.
    path="src/server/Main.server.luau"
    _require(files[path].count(b"local enabled = true")==1,"negative_fixture")
    files[path]=files[path].replace(b"local enabled = true",b"local enabled = false")
    broken=build._run("Test-Game.ps1",files,tests,[],ctx.pulse)[0]
    twin=ctx.blob(canonical(dict(spec=spec,clean=build._file(ctx,"broken.rbxl",broken))))
    return binary,spec,twin


def studio(ctx,pair,name,diagnostics=None):
    from studio import play
    binary,spec,twin=pair
    if name=="negative":
        binary=twin
    profile=name if name in ("pair","touch") else "solo"
    mode="explore" if name in ("explore","touch") else name if name in ("clean","perf") else "scripted"
    expected={"scripted":["boot","input","release","change","interaction"],"clean":["clean"],
              "perf":["perf"],"explore":["input","release","change"]}[mode]
    expected+=["pair","swap","independent"] if name=="pair" else ["touch","interaction"] if name=="touch" else []
    trial=dict(id=secrets.token_hex(12),build=binary,spec=spec,profile=profile,mode=mode,seed=7,repeat=1,
               persona=("mobile" if name=="touch" else "newcomer") if mode=="explore" else None,
               goal="Test feedback",durationMs=90000,fixture=spec,expected=expected)
    captures=[]
    def emit(typ,cap):
        _require(typ=="Captured","commission_event")
        captures.append(cap)
        return ctx.blob(canonical(cap))
    local=replace(ctx,read=lambda k,h:_loads(ctx.raw(h)) if h in pair else ctx.read(k,h),emit=emit)
    if mode=="explore":
        def interact(tool):
            response=tool("play.observe",{})
            for i in range(3):
                if i==2:
                    tool("play.choice",dict(choice="continue"))
                    response=tool("play.observe",{})
                frame=_loads(response[0]["text"].encode())["frame"]
                touch=name=="touch"
                response=tool("play.act",dict(frame=frame,kind="touch" if touch else "key",
                    code="1" if touch else "W",ms=180,phase="pulse",x=.5 if touch else None,y=.8 if touch else None))
            tool("play.finish",{})
        checks=play.interactive(local,trial,interact)
    else:
        try:
            checks,captures=play.scripted(local,trial,diagnostics=diagnostics)
        except Fault as exc:
            if name!="pair" or exc.code!="capture_startup_gap" or diagnostics is None:
                raise
            # Commission only. The old trial and both recordings are discarded.
            # A new trial ID also prevents evidence directory reuse.
            from studio import guard
            guard._check(local)
            diagnostics["pairRetry"]=dict(discarded=trial["id"],reason=exc.code,limit=1)
            checks,captures=play.scripted(local,dict(trial,id=secrets.token_hex(12)),diagnostics=diagnostics)
    if name=="perf" and diagnostics is not None and checks:
        diagnostics["performance"] = dict(
            check=ctx.put("Check",checks[0]),
            metrics=[m for m in checks[0]["metrics"] if m["name"] in
                     ("frame.p95","frame.p99","frame.max","frame.ge100","frame.joinMs","script.p95")])
    if name=="negative":
        _require(len(checks)==1 and checks[0]["result"]=="fail" and
                 set(expected)-set(checks[0]["observed"])=={"interaction"},"negative_control")
    else:
        _require(checks and all(machine._pass(c) for c in checks),checks[0]["reason"] if checks else "missing_check")
    _require(len(captures)==(0 if mode in ("clean","perf") else 2 if profile=="pair" else 1)
             and all(c["verified"] for c in captures),"capture_binding")
    return dict(checks=[ctx.put("Check",c) for c in checks],captures=[ctx.put("Capture",c) for c in captures])


def _mix(ctx, log, binary, cap):
    # The commissioning beacon deliberately has no release Build. Read only
    # this typed Capture against that fixture, keeping journal rules intact.
    def read(kind, digest):
        _require(kind=="Capture" and digest==cap, "commission_scope")
        capture = log.read(kind, digest)
        _require(capture["build"]==binary and capture["profile"]=="solo"
                 and capture["client"]=="c1", "capture_binding")
        return capture
    reader=launcher._media("media_review")
    actual=reader.sample(replace(ctx,read=read),cap,(),())
    audio=next(m for m in actual if m["kind"]=="audio")
    pcm,rate,fmt=reader._decode(ctx.raw(audio["file"]),30)
    return probe(ctx,log,"mix",reader._wave(pcm[:rate*20],rate,fmt))


def _publisher(ctx, matrix):
    from release import broker
    report = broker.call(ctx, "preflight", {})[0][1]
    rows = report["capabilities"]
    # Preserve the sanitized scope diagnosis even when step() records a failure.
    access = broker._proof(ctx.raw(report["environment"]))["access"]
    matrix["publisher"] = access
    _require(access["newUniverses"] and {"creator", "catalog_read"} <=
             {c["id"] for c in rows if c["result"] == "pass"},
             next((c["note"] for c in rows if c["gate"] == "STAGE" and c["result"] != "pass"),
                  "publisher_scope"))
    return rows


def _eligibility(ctx, matrix):
    from release import broker
    rows=broker.call(ctx,"eligibility",{})[0][1]["capabilities"]
    hub,=(c for c in rows if c["id"]=="hub_permission")
    if hub["result"]=="unknown" and hub["note"]=="hub_ai_permission_unproven":
        _require(all(c["result"]=="unknown" for c in rows if c["gate"]=="PUBLIC_CHECK"),
                 "eligibility_conflict")
        matrix["hub"]="owner_approval_per_game"
        return matrix["hub"]
    matrix["hub"]=hub["note"]
    _require(all(c["result"]=="pass" for c in rows if c["gate"]=="PUBLIC_CHECK"),matrix["hub"])
    return rows


def live(matrix, selected=None, resume=False):
    import loop
    from studio import play
    from release import broker
    if selected is None:
        selected=set(STEPS)
    kept={s for s in STEPS if resume and matrix["steps"][s]["result"]=="pass"}
    matrix.pop("proven",None)
    bases=_bases()
    for name in set(STEPS)-selected:
        matrix["steps"][name]=dict(result="skipped")
    def checkpoint():
        _atomic(LIVE,canonical(matrix))
    def step(name,func):
        if name in STEPS and name not in selected:
            return None
        if name in kept:
            return matrix["steps"][name]["evidence"]
        earlier=matrix["steps"][name].get("earlier")
        start=time.monotonic()
        try:
            result=func()
            row=dict(result="pass",evidence=result,basis=bases[name])
        except Exception as exc:
            result=None
            row=dict(result="fail",reason=exc.code if isinstance(exc,Fault) else "probe_unavailable")
            if isinstance(exc,Fault):
                row["detail"]=exc.detail
        row["seconds"]=round(time.monotonic()-start,3)
        if earlier:
            row["earlier"]=earlier
        matrix["steps"][name]=row
        checkpoint()
        print(name,row["result"],row.get("reason",""),flush=True)
        return result
    matrix["live"]="incomplete"
    checkpoint()
    def installation():
        broker.grant(loop._GRANT_PATH,_GRANT)
        specialists.installed()
        import roles
        _require(_sha(roles._read(roles._SKILL))==roles._SKILL_HASH,"skill_changed")
        _require(sys.version_info[:2]==(3,13) and Path(sys.executable).resolve()==broker._PYTHON,"publisher_installation")
        import shutil
        _require(shutil.disk_usage(_HOME).free>=machine._FREE,"storage")
        return _sha(canonical(build._tools()))
    step("installation",installation)
    run=matrix["run"] if resume else "commission-"+secrets.token_hex(12)
    _require(re.fullmatch("commission-[a-f0-9]{24}",run),"commission_scope")
    game=_HOME/".runs"/run
    game.mkdir(exist_ok=resume)
    matrix["run"]=run
    matrix.setdefault("began",_time(loop._now()))
    with Journal(game,run,loop._now) as log:
        if resume:
            _require(log._scan().state,"resume_unavailable")
        else:
            loop._admit(dict(slug=run,pitch="Disposable commissioning fixture"),log,loop._now)
        hist=log._history
        def deny(*args):
            raise Fault("commission_scope","Unexpected effect")
        end=time.monotonic()+3600
        ctx=Ctx(game,game/"work",run,loop._now,hist,log.raw,log.put,log.blob,
                lambda:_require(time.monotonic()<end,"commission_timeout"),deny)
        ctx.work.mkdir(exist_ok=resume)
        def qualify(opus):
            root=game/"loop/jobs"/secrets.token_hex(12)/"work"
            root.mkdir(parents=True)
            # With one client, both rows prove that one: it does both parts.
            return runtime.qualify(replace(ctx,work=root),runtime.serves(opus))["proof"]
        astra=step("astra",lambda:qualify(False))
        step("opus",lambda:qualify(True))
        if astra:
            for name in ("visual","listen","library","preview"):
                step(name,lambda:probe(ctx,log,name,preview(ctx) if name=="preview" else None))
        recorder_hash=step("recorder",recorder)
        # The recorder may have just been compiled. Nothing may change from here to the end.
        proven=_proven()
        built=step("studio.fixture",lambda:list(fixture(ctx)))
        def handshake():
            beacon=_loads(ctx.raw(built[0]))["clean"]
            _require(beacon["path"]=="beacon.rbxl", "commission_scope")
            caps=play.qualify(ctx,ctx.raw(beacon["sha"]),discovery=matrix.setdefault("studioDiscovery",{}))
            mcp=next(c for c in caps if c["id"]=="studio.mcp")
            _require(mcp["result"]=="pass",mcp["note"])
            return mcp
        if recorder_hash and built and step("studio.mcp",handshake):
            for name in ("solo","negative","pair","clean","perf","touch","explore"):
                key = "studio." + name
                if key not in selected:
                    continue
                # Trials are separate local launches. A failed capability must not
                # hide the others. Switch loss still stops all desktop work.
                if not step(key, lambda:studio(ctx,built,name,matrix)):
                    reason = matrix["steps"][key]["reason"]
                    if reason.startswith("desktop_") or reason in (
                            "studio_launch","studio_start","studio_id","studio_ambiguous"):
                        break
            if astra and matrix["steps"]["studio.solo"]["result"]=="pass":
                def mix():
                    cap=matrix["steps"]["studio.solo"]["evidence"]["captures"][0]
                    return _mix(ctx,log,built[0],cap)
                step("studio.mix",mix)
            elif "studio.mix" in selected:
                matrix["steps"]["studio.mix"]["blockedBy"] = "studio.solo" if astra else "astra"
        if matrix["steps"]["studio.mcp"]["result"] == "fail":
            for name in GROUPS["studio"] & selected:
                row=matrix["steps"][name]
                if row["result"]=="not_run":
                    row["blockedBy"]="studio.mcp"
        step("publisher",lambda:_publisher(ctx,matrix))
        step("eligibility",lambda:_eligibility(ctx,matrix))
    passed=all(matrix["steps"][k]["result"]=="pass" for k in selected-OPTIONAL)
    partial=bool(set(STEPS)-selected-OPTIONAL)
    if _bases()!=bases:
        # A file changed while the pass ran. No result can be tied to one version of it.
        for row in matrix["steps"].values():
            row.pop("basis",None)
        proven=None
    if proven and _proven()==proven:
        matrix["proven"]=proven
        if passed and not partial:
            matrix["installation"]=proven["installation"]
    elif not partial:
        passed=False
        print("commission_drift",flush=True)
    matrix["live"]=("partial" if partial else "pass") if passed else "fail"
    checkpoint()
    return passed


def run(with_live, skip=(), only=(), resume=False):
    from loop import _now,_fingerprint
    _require((with_live or not (skip or only)) and not (resume and (not with_live or skip or only)),"arguments")
    if resume:
        matrix=resumable()
        print("Rerunning",*(s for s in STEPS if matrix["steps"][s]["result"]!="pass"),flush=True)
        ok=live(matrix,resume=True)
        print(LIVE,flush=True)
        return 0 if ok else 2
    selected=select(skip,only)
    OFFLINE.parent.mkdir(exist_ok=True)
    matrix=dict(at=_time(_now()),schema=_SCHEMA,policy=_GRANT,harness=_sha(_fingerprint()),
                live="not_run",hub="unqualified",steps={k:dict(result="not_run") for k in STEPS})
    previous=tempfile.tempdir
    tested=sources()
    ok=False
    if with_live and OFFLINE.is_file():
        last=_loads(OFFLINE.read_bytes())
        if last.get("offline")=="pass" and last.get("tested")==tested:
            matrix.update({k:last[k] for k in ("offline","tests","traces","tested")})
            ok=True
            print("Offline tests unchanged since they passed at",last["at"],flush=True)
    if not ok:
        try:
            tempfile.tempdir=str(OFFLINE.parent)
            ok=offline(matrix)
        finally:
            tempfile.tempdir=previous
        if sources()==tested:
            matrix["tested"]=tested
        _atomic(OFFLINE,canonical(matrix))
        print(OFFLINE,flush=True)
    if with_live and ok:
        runtime.pin()
        reuse=None if skip or only else carried(_bases(),_now())
        if reuse:
            steps=reuse.pop("steps")
            matrix.update(reuse)
            matrix["steps"].update(steps)
            print("Still valid",*steps,flush=True)
        ok=live(matrix,selected,resume=bool(reuse))
        print(LIVE,flush=True)
    return 0 if ok else 2
