"""Real scheduler, prompts, journal, audio/video, template, Rojo/Lune and release adapters."""
from __future__ import annotations

import base64
import io
import json
import re
import tempfile
import unittest
from collections import Counter
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf
from PIL import Image

import blender_recipe
import build
import launcher
import loop
import machine
import provision
import roles
import runtime
from contracts import Fault, _HOME, canonical, _loads, _sha, validate
from journal import Journal, _time
from release import broker, launch
from studio import play
import test_core as core
import test_media as media
import test_roles as packets
import test_release as remote

_doc=core._doc
TRACES={}


class World(core._World):
    def __init__(self,log,public):
        super().__init__(log,public,public)
        self.cloud=remote.Remote()
        self.cloud.platform_permission=False
        self.cloud.u["createTime"]=_time(log.now())
        self.studio=media.Sampling()
        self.studio.file=lambda path,data,mime="application/json":dict(path=path,sha=log.blob(data),media=mime,bytes=len(data))
        self.frame=self.studio.capture(440)[0]
        self.frame["environment"]=self.sample
        self.segment=0
        self.paint=set()
        self.seen_paint=set()
        self.failure=None
        self.rounds=[]

    def perform(self,ctx,work):
        self.calls[work.kind+"."+work.name]+=1
        try:
            if work.name=="preflight" and work.kind=="local":
                return self.probe(ctx,"local")
            if work.kind=="wait":
                self.clock.time=datetime.fromisoformat(ctx.read("Wait",dict(work.refs)["wait"])["wake"])
                return
            return loop.perform(ctx,work)
        except Exception as e:
            self.failure=(work.name,repr(e))
            raise

    def request(self,ctx,verb,refs):
        api=self.cloud
        s=broker._Session(tuple(ctx.read.events),ctx.read.state,api=api,channel=api)
        token=broker._active.set(s)
        try:
            broker._job(ctx,verb,refs)
            if verb=="proposal":
                s.api=None
                def views(t,dossier):
                    api.screen=dict(origin=launch._ORIGIN,signedIn=True,owner=broker._OWNER,universe=remote.U,
                      root=remote.P,version=t["version"],challenge=False,form=dossier["form"],step="show",listing=dossier["listing"],
                      devices=["desktop"],settings=t["settings"],permissions=t["permissions"],moderated=True,sales=[],
                      visibility="private",saved={"Violence":"None"},control="audience",question="Violence")
                    api.autosave = False
                    ordered = [dict(api.screen, step="answer", saved={}, control="answer"),
                               dict(api.screen, step="submit", control="submit"), api.screen]
                    api.screen = ordered[0]
                    def observe(universe, step):
                        if step != api.screen["step"]:
                            api.screen = next(view for view in ordered if view["step"] == step)
                        return api.screen
                    api.observe = observe
                    return ordered
                api.planned_views=views
            if verb=="send":
                intent=ctx.read("Intent",refs["intent"])
                op=intent["op"]
                together=list(ctx.read.state["pending"])
                self.rounds.append((op,len(together)))
                self.calls["send."+op]+=len(together)
                broker._armed.difference_update((ctx.game,ctx.run,h) for h in together)
                if op=="test":
                    e=ctx.read("Effect",intent["payload"])
                    api.result.update(runId=e["nonce"],observed=e["expected"])
                if op in ("declaration", "audience"):
                    s.api=None
            return broker._dispatch(ctx,verb,refs)
        finally:
            broker._active.reset(token)

    def scripted(self,ctx,t):
        check=self.check(t["build"],t["id"],t["profile"],t["seed"],t["expected"])
        if t["mode"]=="perf":
            check["metrics"]=[dict(name="frame."+k,value=n,unit="ms",phase=phase,n=65)
                              for phase in ("join","idle","active") for k,n in (("p95",15),("p99",20),("max",24))]
        caps=() if t["mode"]!="scripted" else (dict(self.frame,trial=t["id"],build=t["build"],profile=t["profile"]),)
        return (check,),caps

    def interactive(self,ctx,t,invoke):
        rows=[]
        def call(name,args):
            if name=="play.choice":
                rows.append(dict(kind="Sample",data=_doc("Sample",name="choice",gameMs=6,wallMs=6)))
                return launcher._block(dict(choice="continue",gameMs=6,wallMs=6,sealed=True))
            if name=="play.finish":
                self.trace=ctx.blob(b"".join(canonical(r)+b"\n" for r in rows))
                cap=dict(self.frame,trial=t["id"],profile=t["profile"],build=t["build"],trace=self.file("trace",self.trace))
                self.capture=ctx.emit("Captured",cap)
                return launcher._block(dict(capture=[self.capture],traces=[self.trace],sealed=True))
            if name=="play.act":
                n=int(args["frame"][1:])
                act=_doc("Action",self.sample,wallMs=n,gameMs=n,input=args["kind"],anchor=dict(self.anchor,atMs=n))
                rows.extend([dict(kind="Control",data=args),dict(kind="Action",data=act),
                         dict(kind="Sample",data=_doc("Sample",name="feedback",value=43,unit="ms"))])
            return launcher._block(dict(frame="view"))
        invoke(call)
        return (self.check(t["build"],t["id"],t["profile"],t["seed"],t["expected"]),)

    def audio(self,ctx,verb,args,root):
        sid="abcdef123456"
        wav=media._wav(media._tone(180))
        if verb=="search_sounds":
            return launcher._block(dict(sounds=[dict(sound_id=sid)]))
        info=dict(sound_id=sid,license="CC0 1.0",rate=48000,channels=2,bytes=len(wav),sha256=_sha(wav))
        if verb=="play_sound":
            return [*launcher._block(info),dict(type="audio",mimeType="audio/wav",data=base64.b64encode(wav).decode())]
        if verb=="download_sound":
            (root/"note.wav").write_bytes(wav)
            (root/"note.wav.json").write_bytes(canonical(info))
            info.update(path=str(root/"note.wav"),metadata=str(root/"note.wav.json"))
        return launcher._block(info)

    def execute(self,ctx,j,prompt,tool,check=None):
        x=self.sample
        v=machine._View(ctx.read.state,ctx.read.events,ctx.read)
        task=j["task"]
        k,goal=j["output"],task["objective"]
        info=json.loads(prompt.split("Job data\n")[-1])
        binding=info.get("binding",{})
        subject=binding.get("subject")
        if k=="Research":
            d=packets.research()
            for obs in d["sample"][0]["observations"]:
                obs["evidence"]=[x]
        elif k=="Plan":
            d=super()._model(ctx,j)
            d["devices"]=["desktop"]
            d["listing"].update(icon=None,alt=["Ferry on the bay"],thumbnails=[])
            if self.sales:
                d["segments"].append(dict(d["segments"][0],id="shop",depends=["fake"]))
        elif k=="Spec":
            self.segment+=1
            d=super()._model(ctx,j)
            d["tasks"] = d["tasks"][:2]
            d["suites"]=[binding["suite"]]
            name=f"sound/theme{self.segment}/"
            d["tasks"][0].update(tools=["text","build","graph"],write=["src/server/Main.server.luau"])
            d["tasks"][1].update(tools=["text","library","render","media"],
                write=[name+file for file in ("mix.json","master.wav","encode.ogg","provenance.json")])
            if self.segment == 1:
                d["tasks"].append(dict(d["tasks"][0],id="sculpt",depends=[],role="art",tools=["text","art","media"],
                    write=["art/boat/"+f for f in ("parts.json","make.py",*blender_recipe.OUTPUT,"icons.txt","icons.png")]+["listing/icon.png","listing/thumb-1.png"]))
            if self.segment==2:
                cases=["cancel","decline","storage_failure","forged_input","price_mismatch","failure",
                       "price","retry","disconnect","reconnect","forged","restore","stale"]
                ids=["flag"]+["commerce.{{sku:flag}}."+c for c in cases]
                d["tasks"][0]["write"].append("src/server/Ledger.luau")
                params={"cancel":"cancelled","decline":"cancelled","storage_failure":"readError",
                        "forged_input":"unverified","price_mismatch":"priceChanged","failure":"readError",
                        "price":"priceChanged","retry":"recovered","disconnect":"offline","reconnect":"recovered",
                        "forged":"unverified","restore":"recovered","stale":"expired"}
                def unit_test(case):
                    state=params.get(case,"owned")
                    ok=state in ("recovered","owned")
                    args=[state!="cancelled",state!="readError",state!="unverified",state!="offline",
                          state!="expired",24 if state=="priceChanged" else 25]
                    return "function() assert(L.pass("+",".join(json.dumps(a) for a in args)+")=="+json.dumps(ok)+") end"
                content='local L = require("../src/server/Ledger")\nreturn {'+",".join(
                   '["'+n+'"]='+unit_test(n.split(".")[-1]) for n in ids)+"}"
                unit=dict(path="tests/item.luau",ids=ids,content=content)
                spec=dict(sources=[],remotes=[],cases={},units=[unit])
                d["suites"]=[json.loads(tool("evidence.suite",dict(content=json.dumps(spec)))[0]["text"])["suite"]]
        elif k=="Patch":
            path=task["write"][0]
            old=json.loads(tool("text.read",dict(path=path))[0]["text"])
            body=old["content"]+f"\n-- Original route {self.segment}\n"
            if self.segment==1:
                body+='local note = Instance.new("Sound")\nnote.SoundId="rbxassetid://{{asset:sound/theme1/encode.ogg}}"\nnote.Parent=workspace\n'
                body+='local pictures = {"rbxassetid://{{asset:art/kit/icons.png}}", "rbxassetid://{{asset:art/boat/icons.png}}"}\nassert(pictures)\n'
            else:
                body+='local market = game:GetService("MarketplaceService")\nassert(market and {{sku:flag}} > 0)\n'
            change=dict(path=path,before=old["sha"],action="replace",content=body)
            tool("text.edit",change)
            edits=[dict(change,content=None if self.segment==1 else body[:-1]+" ")]  # The workspace file counts
            if len(task["write"])>1:
                ledger=task["write"][1]
                old=json.loads(tool("text.read",dict(path=ledger))[0]["text"])
                body=old["content"]
                policy="function Ledger.pass(confirmed, readable, trusted, connected, fresh, quote)\n    return confirmed and readable and trusted and connected and fresh and quote == 25\nend\n"
                patch=dict(path=ledger,before=old["sha"],action="replace",content=body.replace("return Ledger",policy+"return Ledger"))
                tool("text.edit",patch)
                edits.append(patch)
            d=_doc("Patch",x,base=j["base"],task=task["id"],edits=edits)
        elif k=="Art":
            folder="art/boat/"
            parts,script=task["write"][:2]
            for p,value in ((parts,'{"pieces":[{"name":"Hull"}]}'),(script,
                    'box("Hull",[0,0,0],[3,1,0.3],"#0099cc")\nsphere("Buoy",[0,0,0.4],[0.5,0.5,0.5],"#ff9900")\n'
                    'shot("icon",[3,-6,3],[0,0,0],"#88ccff")\nshot("thumb-1",[-3,-6,3],[0,0,0],"#88ccff")')):
                tool("text.edit",dict(path=p,action="create",before=None,content=value))
            tool("text.edit",dict(path=folder+"icons.txt",action="create",before=None,
                 content="".join(f"{n}: a round {n}\n" for n in ("bee","egg","crown","chest","paw"))))
            import specialists
            from unittest import mock
            kit = specialists._kit()
            kit["draw"].many = lambda kind,wants,**_: {n:(_HOME.parent/"ui-kit/icons"/(n+".png")).read_bytes() for n in wants}
            with mock.patch.object(specialists,"_kit",lambda:kit):
                first = json.loads(tool("art.draw",dict(inputs=folder+"icons.txt"))[0]["text"])
                sheet = json.loads(tool("art.draw",dict(inputs=folder+"icons.txt"))[0]["text"])
            assert first["left"] == ["paw"] and sheet["names"] == ["bee","egg","crown","chest","paw"], (first,sheet)
            tool("media.frame",dict(handle=sheet["previews"][0]))
            out=json.loads(tool("art.render",dict(inputs=script))[0]["text"])
            for handle in out["previews"]:
                tool("media.frame",dict(handle=handle))
            self.paint={_sha(launcher._media("media_review")._clean_image(ctx.raw(h)))
                        for n,h in out["files"].items() if "paint-" in n}
            d=_doc(k,x,parts=parts,script=script,editable=folder+"master.blend",export=folder+"export.glb",
                   triangles=out["inspection"]["triangles"],views=[p for p in out["files"] if p.endswith(".png")])
        elif k=="Sound":
            path=task["write"][0]
            lib=lambda verb,**kw:tool("sound_library."+verb,kw)
            lib("browse_sounds")
            lib("search_sounds",query="harp")
            sid="abcdef123456"
            lib("get_sound",sound_id=sid)
            lib("play_sound",sound_id=sid,output="inline")
            take=json.loads(lib("download_sound",sound_id=sid)[0]["text"])
            mix=dict(frames=24000,events=[dict(take=take["take"],at=0,fade=50,gain=.2,pan=0)])
            tool("text.edit",dict(path=path,action="create",before=None,content=json.dumps(mix)))
            out=json.loads(tool("sound.render",dict(inputs=path))[0]["text"])
            for handle in out["previews"]:
                tool("media.listen",dict(handle=handle))
            master,encoded=task["write"][1:3]
            d=_doc(k,x,score=path,mixer=path,renders=[master,encoded],events=out["events"])
            d["cues"][0].update(master=master,encoded=encoded,credits=[take["credit"]])
        elif k=="Catalog":
            d=dict(universe=remote.U,items=[dict(_doc("Item",x),key="flag",kind="pass",priceBasis=[self.anchor],
                      hosted=None,receiptTests=None,defaultRobux=25,forSale=False)])
        elif k=="Play":
            t=ctx.read("Trial",v.s["trial"])
            tool("play.observe",{})
            for n in range(1,32):
                if n==3:
                    tool("play.choice",dict(choice="continue"))
                    tool("play.observe",{})
                touch=goal=="mobile"
                tool("play.act",dict(frame="f"+str(n),kind="touch" if touch else "key",code="1" if touch else "W",
                             x=.5 if touch else None,y=.8 if touch else None,phase="pulse",ms=120))
            final=tool("play.finish",{})
            d=packets.play()
            d.update(trial=t["id"],build=v.build,spec=v.spec,persona=goal,profile=t["profile"],seed=t["seed"],
                     actions=json.loads(final[-1]["text"])[:2],capture=[self.capture],firstInputMs=1,firstActionMs=2,
                     payoffMs=4,choiceMs=5)
            for row in d["findings"]:
                row["anchors"]=[dict(self.anchor,file=self.trace,atMs=2)]
        elif k=="Review":
            d=packets.review(goal)
            d.update(subject=subject,build=v.build,spec=v.spec)
            where="scope"
            for entry in info.get("media",[]):
                handle=entry["handle"]
                block=tool(entry["verb"],dict(handle=handle))[0]
                data=base64.b64decode(block["data"])
                if block["type"]=="image":
                    if goal=="art" and _sha(data) in self.paint:
                        self.seen_paint.add(_sha(data))
                    im=Image.open(io.BytesIO(data))
                    label=("red" if im.getpixel((1,1))[0] else "blue") if im.width==256 else "scene"
                else:
                    pcm,rate=sf.read(io.BytesIO(data),always_2d=True)
                    label="sound"
                    if len(pcm)==rate*29//10:
                        pcm=pcm[:rate*8//10]  # original stereo before channel auditions
                        if not pcm.any(): label="silence"
                        elif not pcm[:,0].any(): label="right"
                        elif not pcm[:,1].any(): label="left"
                        else: label="low-high" if np.abs(np.fft.rfft(pcm[:14400,0])).argmax()<170 else "high-low"
                if label in ("sound","scene"):
                    where=handle
                d["findings"].append(dict(packets.finding(handle),observed=label))
            for f in d["findings"]:
                f["anchors"]=[dict(self.anchor,file=subject,locator=where)]
                for m in f["metrics"]: m["phase"]="flag"
            for trigger in d["triggers"]:trigger["before"]["file"]=subject
        elif k=="Dossier":
            d=_doc(k,x,build=v.build,target=v.s["target"],commerce=subject,listing=provision.listing(ctx,v),
                    answers=[_doc("Answer",x,question="Violence",response="None")],devices=["desktop"],
                    audience="all_ages",reach="US",eligibility=v.last("Probed",v.start)[0])
        elif k=="Decision":
            evidence=[x,*binding["evidence"]]
            if goal=="select":
                subject=ctx.put("Segment",self.plan["segments"][self.segment])
            d=_doc(k,x,subject=subject,action=goal,cursor=v.c,target=v.s["target"],build=v.build,
                   spec=v.spec,plan=v.s["plan"],evidence=evidence)
        else:
            raise AssertionError(k)
        route=dict(loop._route(self.log,j),exit=0,verified=True,usedTools=len(tool.calls),
                   attestation=ctx.blob(canonical(dict(job=j["id"],cli="fixture"))))
        if check and k!="Probe":
            check(validate(k,d))  # Every honest answer must pass the rules its author is held to
        return route,validate(k,d),None


class Integration(unittest.TestCase):
    def pitch(self,public):
        with tempfile.TemporaryDirectory() as temp:
            game=Path(temp)/"ferry"
            game.mkdir()
            clock=core._Clock()
            with Journal(game,"testpitch",clock) as log:
                loop._admit(dict(slug=game.name,pitch=core.PITCH),log,clock)
                (game/"loop/review").write_bytes(b"asked")
                world=World(log,public)
                token=broker._active.set(None)
                self.addCleanup(broker._active.reset,token)
                with patch.object(loop,"_fingerprint",return_value=loop._fingerprint()), \
                     patch.object(launcher,"execute",world.execute), patch.object(play,"scripted",world.scripted), \
                     patch.object(play,"interactive",world.interactive), patch.object(broker,"call",world.request), \
                     patch.object(launcher._media("media_review"),"_invoke",world.audio):
                    stop=loop.run(game,log,clock,world.perform)
                    self.assertEqual(stop["outcome"], "AWAITING_APPROVAL", (world.failure,stop,world.calls))
                    self.assertFalse(world.calls["send.sale"] or world.calls["send.audience"] or world.calls["remote.proposal"])
                    owner_digest = log.read("ReleaseDraft", log._history.state["draft"])["digest"]
                    if public:
                        loop._owner(log)
                        stop=loop.run(game,log,clock,world.perform)
                state=log._history.state
                view=machine._View(state,log._history.events,log._history)
                trace=dict(outcome=stop["outcome"],draft=owner_digest,ownerApproved=bool(state["approval"]),
                       privateStop="AWAITING_APPROVAL",events=state["sequence"],used=state["used"],calls=dict(world.calls),
                       segments=len(list(view.rows("Closed"))),captures=len(list(view.rows("Captured"))),
                       challenges=len(list(view.rows("ChallengeSaved"))),builds=len(list(view.rows("Built"))),
                       versions=[d["version"] for h,d in reversed(list(view.rows("Verified")))])
                self.assertEqual(stop["outcome"],"RELEASED_PUBLIC" if public else "AWAITING_APPROVAL",
                                 (world.failure,stop,trace,view.last("Exited")[1]["note"]))
                if not public:
                    self.assertEqual(len(world.paint),2)
                    self.assertEqual(world.paint,world.seen_paint)
                    trace["artJudgePaintViews"]=len(world.seen_paint)
                self.assertEqual(log.replay(),state)
                self.assertEqual(world.calls["send.publish"],1+int(public))
                self.assertEqual(world.calls["send.test"],2+int(public))
                self.assertEqual(world.calls["send.declaration"],2*int(public))
                self.assertEqual(world.calls["send.audience"],int(public))
                self.assertEqual(world.calls["send.sale"],int(public))
                self.assertEqual(world.calls["send.catalog_off"],int(public))
                self.assertEqual(world.calls["send.grant_use"],1)  # One call covers all five
                self.assertEqual(world.calls["send.asset"],5)
                self.assertGreater(max(n for op,n in world.rounds if op=="asset"),1)  # Several files in one round
                self.assertEqual({n for op,n in world.rounds if op!="asset"},{1})
                self.assertTrue((game/"loop/releases"/trace["versions"][-1]/"game.rbxl").read_bytes().startswith(b"<roblox!"))
                TRACES[stop["outcome"]]=trace

    def test_private(self):
        self.pitch(False)

    def test_public_sale(self):
        self.pitch(True)
