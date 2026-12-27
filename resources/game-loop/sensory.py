"""Private challenge custody and mapping of reviewer handles to native observations."""
import re
import secrets
from pathlib import Path

import launcher
import roles
from contracts import Fault, _require, _loads, canonical, validate
from machine import _manifest, unjudged



SLIPS = 3  # Of the 15 hidden sounds in a long review. Guessing right 12 times has well under a 1% chance
CLIPS = 24  # Session clips of about 28 seconds in one sound review, next to every sound file


def challenge(ctx, route, mode, preview=None):
    from loop import _fingerprint
    settings = canonical(dict(mode=mode,rate=48000))
    files = [dict(path="media/receiver.json",bytes=len(settings),sha=ctx.blob(settings),media="application/json")]
    env = _fingerprint()
    files.append(dict(path="installation.json",bytes=len(env),sha=ctx.blob(env),media="application/json"))
    if preview:
        files.append(dict(path="media/preview.wav",bytes=len(preview),sha=ctx.blob(preview),media="audio/wav"))
    profile = ctx.put("Manifest",dict(kind="packet",files=files))
    return launcher._media("audio_gate").issue(ctx,profile,route)


def prepare(ctx,log,job,refs):
    role = job["task"]["role"]
    if role not in ("copy","judge","listen"):
        return ()
    facts = ctx.read("Manifest",refs["facts"])["files"]
    items = [ctx.read("Media",f["sha"]) for f in facts if f["path"].startswith("media-")]
    if not items:
        _require(job["task"]["objective"] not in ("art","copy","mix"),"missing_media")
        return ()
    controls = []
    for kind,route in (("audio","listen"),("image","visual")):
        if not any(i["kind"]==kind for i in items):
            continue
        ch,hidden,key = challenge(ctx,route,"production")
        log.append("ChallengeSaved",ch)
        controls.append((ch,hidden,key))
        for pos,h in zip(sorted(secrets.SystemRandom().sample(range(len(items)+len(hidden)),len(hidden))),hidden):
            items.insert(pos,h)
    _require(len(items)<=job["tools"]-3,"media_quota")
    entries = [(f["path"],f["sha"]) for f in facts if not f["path"].startswith("media-")]
    entries.extend((f"media-{j}.json",ctx.put("Media",i)) for j,i in enumerate(items))
    refs["facts"] = _manifest(ctx,"packet",entries)
    text,packet = roles.packet(ctx,job["task"],refs["facts"])
    job.update(prompt=ctx.blob(text.encode()),packet=ctx.put("Manifest",packet))
    refs["job"] = ctx.put("Job",job)
    return tuple(controls)


def scope(ctx,job,refs,data):
    if job["task"]["role"] in ("copy","listen","qa","judge"):
        facts = ctx.read("Manifest",refs["facts"])["files"]
        given = ctx.read("Assignment",next(f["sha"] for f in facts if f["path"]=="assignment.json"))
        _require(data["subject"]==given["subject"] and data["kind"]==given["review"],"review_assignment")


def viewing(media,receipts):
    """The last delivery of each handle, in packet order. Reopening one, or opening one late, is no fault."""
    last={r["handle"]:r for r in receipts}
    unopened=[m["handle"] for m in media if m["handle"] not in last]
    _require(not unopened,"missing_media","Open every handle in the packet. Not opened yet: "+", ".join(unopened))
    return [last[m["handle"]] for m in media]


LABEL=re.compile("(low-high|high-low|silence|left|right|sound|red|blue)\\b")


def label(text):
    found=LABEL.match(text.strip().lower())
    return found[1] if found else text


def form(job,data,media,receipts):
    """What a reviewer can still correct. It names no control, because the rule is the same for every clip."""
    if job["task"]["role"] not in ("copy","listen","qa","judge") or not media:
        return
    viewing(media,receipts)
    rows={f["criterion"]:f["observed"] for f in data["findings"]}
    absent=[m["handle"] for m in media if m["handle"] not in rows]
    _require(not absent,"missing_observation","Give every handle its own Finding. Missing: "+", ".join(absent))
    vague=[m["handle"] for m in media if m["kind"]=="audio" and not LABEL.match(rows[m["handle"]].strip().lower())]
    _require(not vague,"label","Start observed with low-high, high-low, silence, left, right or sound. Not so in: "
             +", ".join(vague))


def verify(ctx,job,refs,data,media,receipts):
    role = job["task"]["role"]
    if role not in ("copy","listen","qa","judge","probe"):
        return
    scope(ctx,job,refs,data)
    facts = ctx.read("Manifest",refs["facts"])["files"]
    if not media:
        return
    _require(all(d["job"]==job["id"] for d in receipts),"delivery_origin")
    receipts = viewing(media,receipts)
    scores=[]
    for ch,hidden,key in ctx.challenges:
        names = {m["handle"] for m in hidden}
        if role=="probe":
            probe=data
        else:
            rows = {f["criterion"]:f for f in data["findings"]}
            _require(all(m["handle"] in rows for m in media),"missing_observation")
            probe=dict(trial=ch["trial"],unavailable=False,answers=[label(rows[m["handle"]]["observed"]) for m in hidden])
        result=launcher._media("audio_gate").score(ctx,ch,key,probe,tuple(r for r in receipts if r["handle"] in names),
                                                       slips=SLIPS if ch["route"]=="listen" and role!="probe" else 0)
        _require(result["result"]=="pass",result["note"])
        scores.append(ctx.put("Capability",result))
    _require(scores,"media_unqualified")
    if role!="probe" and data["verdict"]=="pass":
        hidden={m["handle"] for _,items,_ in ctx.challenges for m in items}
        real={m["handle"] for m in media}-hidden
        _require(real and any(f["criterion"] not in hidden|real and
                 any(a["locator"] in real and a["file"]==data["subject"] and a["atMs"] is not None
                 for a in f["anchors"]) for f in data["findings"]),"media_anchor")
        if role=="copy":
            for f in facts:
                if f["path"]=="catalog.json":
                    for item in ctx.read("Catalog",f["sha"])["items"]:
                        metrics=[m for finding in data["findings"] for m in finding["metrics"]
                                 if m["phase"]==item["key"] and m["name"] in ("displayedRobux","liveRobux")]
                        _require(len(metrics)==2 and all(m["value"]==item["defaultRobux"] for m in metrics),
                                 "price_evidence")
    evidence=[("delivery-map.json",ctx.blob(canonical(dict(job=job["id"],facts=refs["facts"],
                                media=list(media),receipts=receipts))))]
    evidence.extend((f"score-{j}.json",h) for j,h in enumerate(scores))
    ctx.emit("Indexed",ctx.read("Manifest",_manifest(ctx,"evidence",evidence)))


_EXAMPLE=Path(__file__).resolve().parent/"genre/examples/approved.png"


def samples(ctx,v,role,goal,subject):
    reader = launcher._media("media_review")
    clips=[]
    views=[]
    if goal=="art":
        files={f["path"]:f for f in ctx.read("Manifest",v.source())["files"]}
        made=dict(unjudged(v),**{subject:ctx.read("Art",subject)})
        for path in dict.fromkeys(p for art in made.values() for p in art["views"]):
            if path in files:
                views.append(reader._media(ctx,ctx.raw(files[path]["sha"]),"image",0,0))
        if views and not v.rc and _EXAMPLE.is_file():
            views.insert(0,reader._media(ctx,_EXAMPLE.read_bytes(),"image",0,0))  # The finish the owner approved
    if role=="listen":
        for f in ctx.read("Manifest",v.source())["files"]:
            if f["path"].endswith(("/master.wav","/encode.ogg")):
                pcm,rate,fmt=reader._decode(ctx.raw(f["sha"]),180)
                for start in range(0,len(pcm),28*rate):
                    part=pcm[start:start+rate*30]
                    clips.append(reader._media(ctx,reader._wave(part,rate,fmt),"audio",start*1000//rate,
                                               round(len(part)*1000/rate)))
        secrets.SystemRandom().shuffle(clips)
    if role=="judge":
        for _,c in v.rows("Measured",v.epoch):
            if c["id"]=="studio.clean":
                views.extend(reader._media(ctx,ctx.raw(a["file"]),"image",0,0) for a in c["anchors"])
    captures=[(h,c) for h,c in v.rows("Captured",v.epoch) if c["build"]==v.build and c["verified"]]
    heard=[]
    for h,cap in captures:
        rows=[_loads(line) for line in ctx.raw(cap["trace"]["sha"]).splitlines()]
        times=tuple(sorted({r["data"]["wallMs"] for r in rows if r["kind"]=="Action"}))
        listen=role=="listen"
        selected=reader.sample(ctx,h,times,(),0 if listen else max(2,72//len(captures)),listen)
        ctx.blob(canonical(dict(capture=h,samples=list(selected))))
        (heard if listen else views).extend(selected)
    # An hour of play does not fit in one review. The meter has already covered every second of it.
    count=min(len(heard),CLIPS)
    clips.extend(heard[round(i*(len(heard)-1)/max(1,count-1))] for i in range(count))
    return views+clips


def measure(ctx,trial,capture):
    """Silence and peak tests are mandatory. Unmeasured event tests cannot satisfy a Spec."""
    source=capture["audio"]["sha"]
    trace=[_loads(b) for b in ctx.raw(capture["trace"]["sha"]).splitlines()]
    events=[r for r in trace if r["kind"]=="Sample" and r["data"]["name"] in
            ("contact","warning","seam","overlap")]
    rows=b"".join(canonical(r)+b"\n" for r in events)
    files=[("trial.json",ctx.put("Trial",trial)),("source.wav",source),("events.jsonl",ctx.blob(rows))]
    for f in ctx.read("Manifest",ctx.read("Build",trial["build"])["source"])["files"]:
        if f["path"].endswith("/master.wav"):
            files.append(("cues/"+f["path"].split("/")[1]+".wav",f["sha"]))
    evidence=_manifest(ctx,"evidence",files)
    checks=launcher._media("media_review").audio_checks(ctx,source,evidence)
    for c in checks:
        if c["result"]!="unknown":
            ctx.emit("Measured",c)
