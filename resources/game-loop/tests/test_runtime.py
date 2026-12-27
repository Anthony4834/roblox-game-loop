"""Offline route, transport, recipe and commissioning negatives."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import blender_recipe
import bridge
import commission
import launcher
import roles
import runtime
import specialists
from contracts import Fault, _HOME, canonical, projection


class Runtime(unittest.TestCase):
    def setUp(self):
        # A PC may have only one of the two clients, or no Studio yet. These tests start none of them.
        real=runtime.identify
        def identify(opus):
            return real(opus) if runtime.binary(opus).is_file() else dict(model=runtime.MODELS[opus],version="absent",sha="0"*64)
        from studio import play
        spots=[patch.object(runtime,"identify",identify)]
        try:
            play._installation()
        except (Fault,OSError):
            spots+=[patch.object(play,"_installation",return_value=()),patch.object(play,"_fingerprint",return_value={})]
        for spot in spots:
            spot.start()
            self.addCleanup(spot.stop)

    def answered(self, role, kind, answers, final=True):
        """Run one real execute() with a stand-in client that returns these answers in turn."""
        import launcher, roles, test_roles
        from types import SimpleNamespace
        from dataclasses import replace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()/"job/work"
            root.mkdir(parents=True)
            memory = test_roles.Memory(root)
            job = test_roles.job_result(role, kind, answers[0])[0]
            job.update(prompt=memory.blob(b"Original job"), schema=memory.blob(canonical(roles._BLIND if role == "play" else {})))
            read = lambda *a: None
            read.state = dict(generation=3)
            ctx = replace(memory.ctx, read=read)
            asked = []
            def launch(ctx, inst, prompt, schema, tool, jid):
                (ctx.work.parent/"result.json").write_bytes(b"x")
                self.assertFalse((ctx.work.parent/"provider").exists())
                (ctx.work.parent/"provider").mkdir()
                asked.append(prompt)
                d = answers[min(len(asked), len(answers))-1]
                raw = dict(response=canonical(d).decode()) if role == "play" else d
                raw = dict(is_error=False, structured_output=raw) if job["model"] == launcher.OPUS else raw
                return dict(effortEvidence="metadata"), canonical(raw)
            tool = SimpleNamespace(calls=[{}]*8, receipts=[], finished=lambda: True)
            error = route = data = None
            with patch.object(launcher, "_installed", return_value=dict(profile=dict(version="1"))), \
                    patch("runtime.launch", launch), contextlib.redirect_stdout(io.StringIO()):
                try:
                    route, data, _ = launcher.execute(ctx, job, "Original job", tool,
                                                      lambda d: roles.content(job, d, len(tool.calls)))
                except Fault as exc:
                    error = exc.code
            proof = json.loads(memory.data[route["attestation"]]) if route else {}
            return error, data, asked, proof

    def test_a_refused_answer_goes_back_to_its_author(self):
        import test_roles
        good = test_roles.decision()
        bad = dict(good, tasks=[dict(test_roles.task("qa"), write=["src/a.luau"])])
        error, data, asked, proof = self.answered("director", "Decision", [bad, good])
        self.assertEqual((error, data, len(asked)), (None, good, 2))
        self.assertTrue(asked[1].startswith("Original job"))
        self.assertIn('not task["write"] or role.sandbox == "W"', asked[1])
        self.assertIn("src/a.luau", asked[1])
        self.assertEqual([r["code"] for r in proof["refused"]], ["role_write"])
        error, _, asked, _ = self.answered("director", "Decision", [bad])
        self.assertEqual((error, len(asked)), ("refused.role_write", 3))
        early = dict(good, action="approve_sale")
        error, data, asked, _ = self.answered("director", "Decision", [early, good])
        self.assertEqual((error, data, len(asked)), (None, good, 2))  # Refused, never recorded, and asked again

    def test_a_missing_model_proof_is_made(self):
        import test_roles
        made = []
        def installed(opus):
            if not made:
                raise Fault("commission_route_required", "none")
            return dict(profile="proved")
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime, "installed", installed), \
                patch.object(runtime, "qualify", lambda ctx, opus: made.append((ctx.work.is_dir(), opus))):
            ctx = test_roles.Memory(Path(tmp).resolve()).ctx
            with self.assertRaisesRegex(Fault, "commission_route_required"):
                launcher._installed("design")
            self.assertEqual(launcher._installed("design", ctx), dict(profile="proved"))
        self.assertEqual(made, [(True, True)])

    def test_a_tester_is_not_told_the_threshold(self):
        import test_roles
        slow = dict(test_roles.play(), longestStallMs=25000)
        error, data, asked, _ = self.answered("play", "Play", [slow, dict(test_roles.play())])
        self.assertEqual((error, len(asked)), (None, 2))
        self.assertNotIn("20_000", asked[1])
        self.assertNotIn("Rule", asked[1])
        self.assertIn("play session is over", asked[1])

    def test_codex_json_code_mode(self):
        # 0.178.0-alpha.5, payloads and generated thread id omitted.
        start=[dict(type="thread.started"),dict(type="turn.started")]
        end=[dict(type="item.completed",item=dict(id="item_5",type="agent_message")),
             dict(type="turn.completed",usage={})]
        meta=[dict(model_provider="openai"),dict(model="gpt-6.3-astra",effort="xhigh")]
        warning=dict(type="item.completed",item=dict(type="error",severity="warning",
            message="Under-development features enabled: skip_host_skill_discovery"))
        self.assertTrue(runtime.observed(False,start+[runtime._compact(warning)]+end,meta)["complete"])
        broken=dict(type="item.completed",item=dict(type="error",message="lost the connection"))
        with self.assertRaisesRegex(Fault,"unexpected_tool"):
            runtime.observed(False,start+[runtime._compact(broken)]+end,meta)
        self.assertIn("lost the connection",runtime._odd([runtime._compact(broken)]))
        self.assertEqual(runtime.observed(False,start+end,meta)["effortEvidence"],"metadata")
        def wrap(i,phase):
            return dict(type="item."+phase,item=dict(id=f"item_{i}",type="tool_call",tool="exec"))
        def frame(phase,status):
            return dict(type="item."+phase,item=dict(id="item_3",type="mcp_tool_call",
                        server="media_review",tool="frame",status=status))
        calls=[wrap(1,"started"),wrap(1,"completed"),wrap(2,"started"),frame("started","in_progress"),
               frame("completed","completed"),wrap(2,"completed")]
        allowed={("media_review","frame")}
        self.assertTrue(runtime.observed(False,start+calls+end,meta,allowed)["complete"])
        for half in (calls[:-1],calls[1:],calls[:2]+calls[3:]):  # Finished work, with one half of a pair unreported
            self.assertTrue(runtime.observed(False,start+half+end,meta,allowed)["complete"])
        for bad,scope in ((calls,()),(calls,{("media_review","listen")}), (calls[:2],allowed),
                          (calls[:4]+[frame("completed","failed"),calls[5]],allowed),
                          (calls+[dict(type="item.completed",item=dict(type="command_execution"))],allowed),
                          (calls+[dict(type="item.started",item=dict(id="x",type="tool_call",tool="shell"))],allowed)):
            with self.assertRaisesRegex(Fault,"unexpected_tool"):
                runtime.observed(False,start+bad+end,meta,scope)

    def test_live_selection(self):
        import loop
        self.assertNotIn("publisher",commission.select(skip=["publisher"]))
        self.assertEqual(commission.select(only=["publisher"]),{"installation","publisher"})
        self.assertEqual(commission.select(only=["studio.mcp"]),
                         {"installation","recorder","studio.fixture","studio.mcp"})
        self.assertNotIn("studio.mix",commission.select(skip=["studio.solo"]))
        self.assertTrue(commission.select(only=["media"]).isdisjoint({"publisher","studio.mcp"}))
        for args in ((False,["publisher"],[]),(True,["publishe"],[]),(True,["publisher"],["opus"])):
            with self.assertRaisesRegex(Fault,"arguments"):
                commission.run(*args)
        with tempfile.TemporaryDirectory() as tmp, patch.object(loop,"_LOCAL",Path(tmp)), \
                patch.object(commission,"run",return_value=0) as run:
            self.assertEqual(loop.main(["commission","--live","--skip","publisher"]),0)
            run.assert_called_once_with(True,["publisher"],[],False)

    def test_studio_discovery_failure_keeps_diagnostics_and_blocks_only_selected_trials(self):
        from studio import play
        def fixture(ctx):
            binary=ctx.blob(canonical(dict(clean=dict(path="beacon.rbxl",sha=ctx.blob(b"control")))))
            return binary,binary,binary
        def empty(ctx,beacon,*,discovery):
            discovery.update(toolCounts=[0,0,0],fixtureRunning=True,fixtureClosed=True)
            return [dict(id="studio.mcp",result="unknown",note="studio_mcp_no_tools")]
        matrix=dict(steps={s:dict(result="not_run") for s in commission.STEPS})
        with tempfile.TemporaryDirectory() as tmp, patch.object(commission,"_HOME",Path(tmp)), \
                patch.object(commission,"LIVE",Path(tmp)/"matrix.json"), \
                patch.object(commission,"recorder",return_value="recorder"), \
                patch.object(commission,"fixture",side_effect=fixture), \
                patch.object(play,"qualify",side_effect=empty), \
                patch.object(commission,"studio",side_effect=AssertionError) as trial, \
                patch.object(commission,"_publisher",side_effect=AssertionError) as publisher:
            (Path(tmp)/".runs").mkdir()
            self.assertFalse(commission.live(matrix,commission.select(only=["studio.solo"])))
            result=json.loads(commission.LIVE.read_bytes())
            self.assertEqual(result["live"],"fail")
            self.assertEqual(result["studioDiscovery"]["toolCounts"],[0,0,0])
            self.assertEqual(result["steps"]["studio.mcp"]["reason"],"studio_mcp_no_tools")
            self.assertEqual(result["steps"]["studio.solo"],dict(result="not_run",blockedBy="studio.mcp"))
            self.assertEqual(result["steps"]["studio.pair"],dict(result="skipped"))
            trial.assert_not_called()
            publisher.assert_not_called()

    def test_studio_failure_keeps_independent_trials_and_blocks_mix(self):
        from studio import play
        def fixture(ctx):
            binary=ctx.blob(canonical(dict(clean=dict(path="beacon.rbxl",sha=ctx.blob(b"control")))))
            return binary,binary,binary
        def trial(ctx,built,name,diagnostics):
            if name == "solo":
                raise Fault("frame_drop","simulated bad recording")
            return dict(checks=["proof"],captures=[])
        matrix=dict(steps={s:dict(result="not_run") for s in commission.STEPS})
        with tempfile.TemporaryDirectory() as tmp, patch.object(commission,"_HOME",Path(tmp)), \
                patch.object(commission,"LIVE",Path(tmp)/"matrix.json"), \
                patch.object(runtime,"qualify",return_value={"proof":{"complete":True}}), \
                patch.object(commission,"recorder",return_value="recorder"), \
                patch.object(commission,"fixture",side_effect=fixture), \
                patch.object(play,"qualify",return_value=[dict(id="studio.mcp",result="pass",note="ok")]), \
                patch.object(commission,"studio",side_effect=trial) as run, \
                patch.object(commission,"_mix",side_effect=AssertionError) as mix:
            (Path(tmp)/".runs").mkdir()
            self.assertFalse(commission.live(matrix,commission.select(only=["studio"])))
            self.assertEqual([c.args[2] for c in run.call_args_list],
                             ["solo","negative","pair","clean","perf","touch","explore"])
            self.assertEqual(matrix["steps"]["studio.mix"]["blockedBy"],"studio.solo")
            mix.assert_not_called()

    def test_offline_workers_must_run_every_test(self):
        batches=[["a.T.x","a.T.y"],["b.T.z"]]
        good=dict(skipped=[],failures=0,errors=0,traces={},locations={})
        traces={k:dict(privateStop="AWAITING_APPROVAL",ownerApproved=k=="RELEASED_PUBLIC",draft="d",
                       calls={"send."+op:1 for op in ("declaration","audience","sale")} if k=="RELEASED_PUBLIC" else {})
                for k in ("AWAITING_APPROVAL","RELEASED_PUBLIC")}
        def suite(last):
            def worker(args,**kwargs):
                self.assertEqual(kwargs["env"]["LOOP_LIVE"],"0")
                out,names=args[4],args[5:]
                if names==["b.T.z"]:
                    if last is None:
                        return
                    if isinstance(last,Exception):
                        raise last
                    Path(out).write_bytes(canonical(dict(good,**last)))
                else:
                    Path(out).write_bytes(canonical(dict(good,total=2,traces=traces)))
            matrix={}
            with tempfile.TemporaryDirectory() as tmp, patch.object(commission,"OFFLINE",Path(tmp)/"offline.json"), \
                    patch.object(commission,"_batches",return_value=batches), \
                    patch.object(commission.subprocess,"run",side_effect=worker):
                return commission.offline(matrix),matrix
        ok,matrix=suite(dict(total=1))
        self.assertTrue(ok)
        self.assertEqual(matrix["tests"]["total"],3)
        for last in (None,dict(total=0),subprocess.TimeoutExpired("test",1),OSError()):
            with self.subTest(last=str(last)):
                ok,matrix=suite(last)
                self.assertFalse(ok)
                self.assertEqual((matrix["offline"],matrix["tests"]["failed"]),("fail",["b.T.z"]))
        self.assertFalse(suite(dict(total=1,failures=1,locations={"b.T.z":[]}))[0])
        self.assertFalse(suite(dict(total=1,skipped=["b.T.z"]))[0])

    def test_sources_cover_tests_but_not_notes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(commission,"_HOME",Path(tmp)):
            for name in ("loop.py","tests/test_a.py","prompts/a.md","README.md","design/a.md",".runs/a.json"):
                path=Path(tmp)/name
                path.parent.mkdir(exist_ok=True)
                path.write_text("one")
            for name,counts in (("loop.py",True),("tests/test_a.py",True),("prompts/a.md",True),
                                ("README.md",False),("design/a.md",False),(".runs/a.json",False)):
                with self.subTest(name=name):
                    before=commission.sources()
                    (Path(tmp)/name).write_text("two")
                    self.assertEqual(before!=commission.sources(),counts)

    def test_resume_reruns_failures_and_their_dependents(self):
        import loop
        from studio import play
        from release import broker
        proven=dict(sources="s",installation="i")
        calls=[]
        broken={"solo","perf"}
        def fixture(ctx):
            calls.append("fixture")
            binary=ctx.blob(canonical(dict(clean=dict(path="beacon.rbxl",sha=ctx.blob(b"control")))))
            return binary,binary,binary
        def trial(ctx,built,name,diagnostics):
            calls.append(name)
            if name in broken:
                raise Fault("frame.p95","slow")
            return dict(checks=["proof"],captures=["cap"])
        def note(name,value):
            return lambda *a,**k:(calls.append(name),value)[1]
        matrix=dict(offline="pass",steps={s:dict(result="not_run") for s in commission.STEPS})
        with tempfile.TemporaryDirectory() as tmp, patch.object(commission,"_HOME",Path(tmp)), \
                patch.object(commission,"LIVE",Path(tmp)/"matrix.json"), \
                patch.object(commission,"_proven",return_value=proven) as proof, \
                patch.object(commission,"_bases",return_value={s:"b" for s in commission.STEPS}), \
                patch.object(commission,"offline",side_effect=AssertionError), \
                patch.object(broker,"grant"), patch.object(specialists,"installed"), \
                patch.object(commission.build,"_tools",return_value={}), \
                patch.object(runtime,"qualify",side_effect=note("route",{"proof":{"complete":True}})), \
                patch.object(commission,"preview",return_value=b""), \
                patch.object(commission,"probe",side_effect=note("probe","heard")), \
                patch.object(commission,"recorder",side_effect=note("recorder","recorder")), \
                patch.object(commission,"fixture",side_effect=fixture), \
                patch.object(play,"qualify",side_effect=note("mcp",[dict(id="studio.mcp",result="pass",note="ok")])), \
                patch.object(commission,"studio",side_effect=trial), \
                patch.object(commission,"_mix",side_effect=note("mix","mixed")), \
                patch.object(commission,"_publisher",side_effect=note("publisher","ok")), \
                patch.object(commission,"_eligibility",side_effect=note("eligibility","ok")):
            (Path(tmp)/".runs").mkdir()
            with self.assertRaisesRegex(Fault,"resume_unavailable"):
                commission.resumable()
            self.assertFalse(commission.live(matrix))
            first=json.loads(commission.LIVE.read_bytes())
            self.assertEqual({s for s in commission.STEPS if first["steps"][s]["result"]!="pass"},
                             {"studio.solo","studio.perf","studio.mix"})
            proof.return_value=dict(proven,sources="edited")
            with self.assertRaisesRegex(Fault,"commission_drift"):
                commission.run(True,resume=True)
            proof.return_value=proven
            for args in ((False,),(True,["publisher"]),(True,[],["opus"])):
                with self.assertRaisesRegex(Fault,"arguments"):
                    commission.run(*args,resume=True)
            calls.clear()
            broken.remove("solo")
            self.assertEqual(commission.run(True,resume=True),2)
            self.assertEqual(calls,["solo","perf","mix"])
            # A pass taken from a step that runs again is not kept.
            second=json.loads(commission.LIVE.read_bytes())
            self.assertEqual(second["run"],first["run"])
            self.assertEqual(second["steps"]["studio.perf"]["earlier"][0]["reason"],"frame.p95")
            stale=json.loads(json.dumps(second))
            stale["steps"]["studio.solo"]=dict(result="fail",reason="x")
            commission.LIVE.write_bytes(canonical(stale))
            self.assertEqual(commission.resumable()["steps"]["studio.mix"]["result"],"not_run")
            commission.LIVE.write_bytes(canonical(second))
            # Files that change during a pass void it, and nothing can be resumed from it.
            proof.side_effect=[proven,proven,dict(proven,sources="edited")]
            broken.clear()
            self.assertEqual(commission.run(True,resume=True),2)
            void=json.loads(commission.LIVE.read_bytes())
            self.assertNotIn("proven",void)
            self.assertNotIn("installation",void)
            proof.side_effect=None
            with self.assertRaisesRegex(Fault,"resume_unavailable"):
                commission.resumable()
            commission.LIVE.write_bytes(canonical(second))
            calls.clear()
            self.assertEqual(commission.run(True,resume=True),0)
            self.assertEqual(calls,["perf"])
            done=json.loads(commission.LIVE.read_bytes())
            self.assertEqual((done["live"],done["installation"]),("pass","i"))
            self.assertEqual([r["result"] for r in done["steps"]["studio.perf"]["earlier"]],["fail","fail"])
            with self.assertRaisesRegex(Fault,"already_passed"):
                commission.resumable()
            # Three failures of one step need a cause, not another try.
            spent=dict(second["steps"]["studio.perf"])
            spent["earlier"]=spent["earlier"]*2
            commission.LIVE.write_bytes(canonical(dict(second,steps=dict(second["steps"],**{"studio.perf":spent}))))
            with self.assertRaisesRegex(Fault,"resume_limit"):
                commission.resumable()

    def test_unchanged_steps_are_reused(self):
        from datetime import datetime, timedelta, UTC
        now=datetime(2026,1,2,tzinfo=UTC)
        files={p:"a"*64 for p in ("commission.py","contracts.py","loop.py","bridge.py","studio/play.py",
                                 "studio/listen.exe","checks/place.luau","tests/test_core.py","new.py")}
        cli=dict(version="one")
        from studio import play
        with tempfile.TemporaryDirectory() as tmp, patch.object(commission,"_HOME",Path(tmp)), \
                patch.object(commission,"LIVE",Path(tmp)/"matrix.json"), \
                patch.object(commission,"_files",side_effect=lambda:dict(files)), \
                patch.object(commission.build,"_tools",return_value={}), \
                patch.object(runtime,"identify",side_effect=lambda opus:dict(cli)), \
                patch.object(play,"_installation",return_value=()), patch.object(play,"_fingerprint",return_value={}):
            run="commission-"+"a"*24
            (Path(tmp)/".runs"/run).mkdir(parents=True)
            (Path(tmp)/"studio").mkdir()
            (Path(tmp)/"studio/listen.exe").write_bytes(b"recorder")
            self.assertIsNone(commission.carried(commission._bases(),now))
            basis=commission._bases()
            steps={s:dict(result="pass",evidence="x",basis=basis[s]) for s in commission.STEPS}
            steps["recorder"]["evidence"]=runtime._sha(b"recorder")
            def save(**change):
                commission.LIVE.write_bytes(canonical(dict(dict(run=run,began=(now-timedelta(hours=1)).isoformat(),steps=steps),**change)))
            save()
            def redone(path=None):
                old=dict(files)
                if path:
                    files[path]="b"*64
                try:
                    kept=commission.carried(commission._bases(),now)
                    return None if kept is None else set(commission.STEPS)-set(kept["steps"])-commission.FRESH
                finally:
                    files.clear()
                    files.update(old)
            media={"astra","opus"}|commission.GROUPS["media"]
            self.assertEqual(redone(),set())
            self.assertEqual(redone("tests/test_core.py"),set())
            # Agent plumbing leaves the Studio trials standing. Studio code leaves the model probes standing.
            for path in ("loop.py","bridge.py"):
                self.assertEqual(redone(path),media|{"studio.mix"})
            self.assertEqual(redone("studio/play.py"),(commission.GROUPS["studio"]-{"studio.fixture"})|{"recorder"})
            for path in ("commission.py","contracts.py","new.py","checks/place.luau"):
                self.assertIsNone(redone(path))
            cli["version"]="two"
            self.assertEqual(redone(),media|{"studio.mix"})
            cli["version"]="one"
            # An interrupted pass keeps what it finished. A failure takes its dependents with it.
            save(steps=dict(steps,**{"studio.pair":dict(result="not_run"),"studio.solo":dict(result="fail")}))
            self.assertEqual(redone(),{"studio.pair","studio.solo","studio.mix"})
            save(began=(now-timedelta(hours=25)).isoformat())
            self.assertIsNone(redone())
            save()
            (Path(tmp)/"studio/listen.exe").write_bytes(b"other")
            self.assertEqual(redone(),(commission.GROUPS["studio"]-{"studio.fixture"})|{"recorder"})

    def test_mix_rejects_foreign_capture(self):
        from unittest.mock import Mock
        from contracts import Ctx
        from dataclasses import fields
        ctx=Ctx(**{f.name:Mock() for f in fields(Ctx)})
        log=Mock()
        log.read.return_value=dict(build="foreign",profile="solo",client="c1")
        with self.assertRaisesRegex(Fault,"capture_binding"):
            commission._mix(ctx,log,"beacon","test")
        log.read.assert_called_once_with("Capture","test")

    def test_skip_publisher_runs_only_credential_free_eligibility(self):
        from release import broker
        rows=[dict(id="hub_permission",gate="PUBLIC_CHECK",result="unknown",note="hub_ai_permission_unproven"),
              dict(id="existing_qualification",gate="PUBLIC_CHECK",result="unknown",note="existing_qualification_unknown")]
        matrix=dict(steps={s:dict(result="not_run") for s in commission.STEPS})
        with tempfile.TemporaryDirectory() as tmp, patch.object(commission,"_HOME",Path(tmp)), \
                patch.object(commission,"LIVE",Path(tmp)/"matrix.json"), \
                patch.object(commission,"_publisher",side_effect=AssertionError) as publisher, \
                patch.object(broker,"call",return_value=[("Probed",dict(capabilities=rows))]) as call:
            (Path(tmp)/".runs").mkdir()
            self.assertTrue(commission.live(matrix,commission.select(only=["eligibility"])))
            publisher.assert_not_called()
            self.assertEqual(call.call_count,1)
            self.assertEqual(call.call_args.args[1:],("eligibility",{}))
            self.assertEqual(matrix["hub"],"owner_approval_per_game")
            self.assertEqual(matrix["live"],"partial")
            self.assertEqual(matrix["steps"]["publisher"],{"result":"skipped"})
            self.assertEqual(matrix["steps"]["eligibility"]["result"],"pass")
            with self.assertRaisesRegex(Fault,"commission_live_required"):
                commission.required(None)
            rows[0]["note"]="another_cause"
            with self.assertRaisesRegex(Fault,"another_cause"):
                commission._eligibility(None,matrix)

    def test_provider_events(self):
        rows=[dict(type="turn.completed")]
        with self.assertRaisesRegex(Fault,"effective_model"):
            runtime.observed(False,rows)
        for effort in (None,"xhigh"):
            proof=runtime.observed(False,rows,[dict(model=runtime.MODELS[0],effort=effort)])
            self.assertEqual(proof["effortEvidence"],"metadata" if effort else "explicit_flag")
        for bad in (dict(effort="low"),dict(model="other"),dict(fallback=True),
                    dict(type="item.completed",item={"type":"command_execution"})):
            with self.assertRaises(Fault):
                runtime.observed(False,rows+[bad],[dict(model=runtime.MODELS[0])])
        with self.assertRaises(Fault):
            runtime.observed(False,[dict(type="turn.completed"),dict(type="item.completed",
                item=dict(type="agent_message",text=json.dumps(dict(model=runtime.MODELS[0]))))])

    def test_claude_events(self):
        # 2.1.301 stream-json, text, tool payloads and ids omitted.
        init=dict(type="system",subtype="init",model=runtime.MODELS[1],tools=["StructuredOutput","mcp__evidence__read"],
                  mcp_servers=[dict(name="evidence",status="connected",source="dynamic")])
        def call(name,i):
            return dict(type="assistant",message=dict(model=runtime.MODELS[1],content=[
                dict(type="text",text="private"),dict(type="tool_use",id=i,name=name,input=dict(id="private"))]))
        def back(i):
            return dict(type="user",message=dict(content=[dict(type="tool_result",tool_use_id=i,content="private")]))
        read=[call("mcp__evidence__read","a"),back("a")]
        reply=[call("StructuredOutput","b"),back("b")]
        done=dict(type="result",is_error=False,structured_output={},permission_denials=[],modelUsage={runtime.MODELS[1]:{}})
        after=dict(type="system",subtype="post_turn_summary")
        def run(*rows,scope=frozenset({("evidence","read")})):
            rows=[runtime._compact(r) for r in rows]
            self.assertNotIn("private",json.dumps(rows))
            return runtime.observed(True,rows,(),scope)
        self.assertEqual(run(init,*read,*reply,done,after)["effortEvidence"],"explicit_flag")
        bare=dict(init,tools=["StructuredOutput"],mcp_servers=[])
        self.assertTrue(run(bare,*reply,done,scope=frozenset())["complete"])
        for code,rows in (("opus_tools",(dict(init,tools=[*init["tools"],"Bash"]),*reply,done)),
                          ("opus_tools",(dict(init,mcp_servers=[dict(name="evidence",status="pending")]),*reply,done)),
                          ("opus_tools",(bare,*reply,done)),
                          ("unexpected_tool",(init,call("Bash","c"),back("c"),done)),
                          ("unexpected_tool",(init,call("mcp__media_review__listen","c"),back("c"),done)),
                          ("unexpected_tool",(*read,init,done)),
                          ("unexpected_tool",(init,dict(done,permission_denials=[dict(tool_name="Bash")]))),
                          ("effective_model",(*reply[1:],done)),
                          ("effective_model",(init,read[0],done)),
                          ("effective_model",(init,*reply)),
                          ("effective_model",(init,dict(done,is_error=True))),
                          ("effective_model",(init,dict(done,structured_output=None))),
                          ("effective_model",(init,dict(done,modelUsage={"other":{}}))),
                          ("effective_model",(init,dict(done,modelUsage={runtime.MODELS[1]:{},"other":{}}))),
                          ("route_failed",(init,done,*read)),
                          ("route_fallback",(init,dict(type="system",subtype="model_fallback"),done))):
            with self.subTest(code=code,rows=len(rows)), self.assertRaisesRegex(Fault,code):
                run(*rows)

    def test_one_client_does_every_role(self):
        import roles
        for here,models in (((False,True),{runtime.MODELS[0],runtime.MODELS[1]}),((False,),{runtime.MODELS[0]}),
                            ((True,),{runtime.MODELS[1]})):
            with self.subTest(here=here),patch.object(runtime,"clients",return_value=here):
                self.assertEqual({roles.profile(r).model for r in roles._ROLES},models)
                self.assertEqual({runtime.serves(x) for x in (False,True)},set(here))
                # Only a Claude job that would need its ears is told that it has none.
                deaf={r for r in roles._ROLES if roles._senses(r,set(roles.profile(r).tools))}
                self.assertEqual(deaf,{"research","art","sound","copy","play","listen","judge","probe"} if here==(True,) else set())

    def test_clients_found_here(self):
        for signed,use,want in (((False,True),"both",(False,True)),((True,),"both",(True,)),((False,),"both",(False,)),
                                ((False,True),"chatgpt",(False,)),((False,True),"claude",(True,)),((),"claude",(True,))):
            with self.subTest(signed=signed,use=use),patch.object(runtime,"ready",lambda opus:opus in signed), \
                    patch.object(runtime.host,"USE",use):
                self.assertEqual(runtime.signed_in(),want)
        with patch.object(runtime,"ready",return_value=False),self.assertRaisesRegex(Fault,"client_missing"):
            runtime.signed_in()

    def test_a_client_without_audio_gets_measurements(self):
        import base64, io, sight
        from PIL import Image
        gate=launcher._media("audio_gate")
        def told(answer):
            block=dict(type="audio",mimeType="audio/wav",data=base64.b64encode(gate._tone(answer,48000)).decode())
            shown=sight.shown("media.listen",[block])
            self.assertEqual([b["type"] for b in shown],["text"])
            self.assertIn("No native audio",shown[0]["text"])
            text=shown[0]["text"]
            return json.loads(text[text.index("{"):])
        for answer,first in (("low-high",[330,990]),("high-low",[990,330])):
            self.assertTrue(all(abs(e["hz"]-hz)<8 for e,hz in zip(told(answer)["sounds"],first)))
        self.assertEqual(told("silence")["sound"],"silence")
        for side in ("left","right"):
            self.assertEqual(told(side)["sounds"][0]["side"],side)
        big=io.BytesIO()
        Image.new("RGB",(3000,1500),"red").save(big,"PNG")
        frame=dict(type="image",mimeType="image/png",data=base64.b64encode(big.getvalue()).decode())
        for name,mime in (("play.observe","image/jpeg"),("media.frame","image/png")):
            out=sight.shown(name,[dict(type="text",text="x"),frame])
            self.assertEqual((out[0]["text"],out[1]["mimeType"]),("x",mime))
            self.assertEqual(Image.open(io.BytesIO(base64.b64decode(out[1]["data"]))).size,(1568,784))

    def test_provider_schemas_use_only_accepted_formats(self):
        # OpenAI refuses the whole request over one unsupported format, such as "uri".
        def formats(node):
            if isinstance(node, dict):
                if isinstance(node.get("format"), str):
                    yield node["format"]
                node = list(node.values())
            if isinstance(node, list):
                for child in node:
                    yield from formats(child)
        for kind in sorted({output for role in roles._ROLES.values() for output in role.outputs}):
            with self.subTest(kind):
                wire = runtime._wire(canonical(projection(kind)))
                self.assertLessEqual(set(formats(wire)), {"date", "date-time"})
                self.assertNotIn(b'"uniqueItems"', canonical(wire))

    def test_opus_arguments_fit_windows(self):
        import roles
        from contracts import projection
        def tool(name,args):
            raise AssertionError
        for role,policy in roles._ROLES.items():
            tool.names={n for n in launcher._NAMES if launcher._group(n) in policy.tools}
            with self.subTest(role=role), tempfile.TemporaryDirectory() as tmp, bridge.Bridge(tool,Path(tmp)) as server:
                issued=server.claude[server.claude.index("--allowedTools")+1].split(",")
                self.assertEqual(len(issued),len(tool.names))
                for output in policy.outputs:
                    path=Path(tmp)/"schema.json"
                    path.write_bytes(canonical(projection(output)))
                    args=runtime.argv("claude.exe",True,Path(tmp),path,path,server.claude)
                    self.assertLess(len(subprocess.list2cmdline(args)),32000)
                    self.assertEqual(args[args.index("--model")+1],"claude-opus-5-6")
                    self.assertEqual(args[args.index("--effort")+1],"xhigh")
                    self.assertEqual(args[args.index("--tools")+1],"")

    def test_route_cache_and_flags(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(runtime,"LOCAL",Path(tmp)):
            ctx=type("C",(),dict(run="test"))()
            profile=dict(version="one",sha="b"*64,model=runtime.MODELS[0])
            def fake(*args):
                return dict(model=profile["model"],complete=True,effort="xhigh",exe=profile["sha"],
                            config=runtime._sha(canonical(profile))),b'{"answer":"ready"}'
            with patch.object(runtime,"identify",return_value=profile),patch.object(runtime,"launch",side_effect=fake) as launch:
                runtime.qualify(ctx,False)
                runtime.qualify(ctx,False)
                runtime.installed(False)
                self.assertEqual(launch.call_count,1)
                profile["version"]="two"
                with self.assertRaisesRegex(Fault,"commission_route"):
                    runtime.installed(False)
                runtime.qualify(ctx,False)
                self.assertEqual(launch.call_count,2)
            args=runtime.argv("codex.exe",False,Path(tmp),Path(tmp),Path(tmp),[])
            self.assertIn("--ignore-user-config",args)
            self.assertIn("suppress_unstable_features_warning=true",args)
            self.assertIn("shell_tool",args)
            self.assertEqual(args[args.index("-m")+1],"gpt-6.3-astra")
            self.assertIn('model_reasoning_effort="xhigh"',args)
            with patch.dict(os.environ,PT_PAT="test-sentinel"):
                self.assertNotIn("PT_PAT",runtime.environment(Path(tmp)))

    def test_client_updates_do_not_reach_a_proven_build(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(runtime,"LOCAL",Path(tmp)/"local"):
            installed={}
            for opus,name in ((False,"codex.exe"),(True,"claude.exe")):
                installed[opus]=Path(tmp)/str(opus)/name
                installed[opus].parent.mkdir()
                installed[opus].write_bytes(b"one")
            (installed[False].parent/"helper.exe").write_bytes(b"helper")
            with patch.object(runtime,"source",side_effect=installed.get):
                self.assertEqual(runtime.binary(True),installed[True])
                runtime.pin()
                for opus in installed:
                    installed[opus].write_bytes(b"two")
                    self.assertNotEqual(runtime.binary(opus),installed[opus])
                    self.assertEqual(runtime.binary(opus).read_bytes(),b"one")
                self.assertTrue((runtime.binary(False).parent/"helper.exe").is_file())
                runtime.pin()
                for opus in installed:
                    self.assertEqual(runtime.binary(opus).read_bytes(),b"two")

    def test_mcp_stdio(self):
        calls=[]
        def handler(name,fields):
            calls.append((name,fields))
            return launcher._block("confirmed")
        handler.names={"play.observe"}
        with bridge.Bridge(handler,_HOME) as server:
            self.assertIn('mcp_servers.play.tools.observe.approval_mode="approve"',server.overrides)
            self.assertFalse(any("default_tools_approval_mode" in o for o in server.overrides))
            arg=next(o for o in server.overrides if o.startswith("mcp_servers.play.args="))
            argv=json.loads(arg.split("=",1)[1])
            with subprocess.Popen([sys.executable,*argv],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
                body=[dict(jsonrpc="2.0",id=i,method=method,params=params) for i,(method,params) in enumerate([
                     ("initialize",dict(protocolVersion="2025-06-18")),("tools/list",{}),
                     ("tools/call",dict(name="observe",arguments={}))])]
                received=[]
                thread=threading.Thread(target=lambda:received.append(proc.communicate(
                    b"".join(canonical(x)+b"\n" for x in body),timeout=10)))
                thread.start()
                while thread.is_alive():
                    server.pump()
                rows=[json.loads(row)["result"] for row in received[0][0].splitlines()]
                self.assertEqual([t["name"] for t in rows[1]["tools"]],["observe"])
                self.assertEqual(calls,[("play.observe",{})])
                self.assertEqual(rows[2]["content"],launcher._block("confirmed"))

    def test_correctable_mistakes_return_to_the_caller(self):
        import queue
        import services
        def served(tool,args):
            with tempfile.TemporaryDirectory() as tmp:
                server=bridge.Bridge(tool,Path(tmp))
                reply=queue.Queue()
                server.inbox.put(("sources.search",args,reply))
                server.pump()
                return json.loads(reply.get_nowait())
        search=services.sources(SimpleNamespace())
        answer=served(search,dict(query="x"*151))
        self.assertTrue(answer["isError"])
        self.assertEqual(answer["content"][0]["text"],"source_query: Use a query of 1 to 150 characters")
        def spent(name,args):
            raise Fault("tool_budget","No tool calls left")
        self.assertIn("No tool calls left",served(spent,{})["content"][0]["text"])
        def wrong(name,args):
            raise Fault("control_code","Studio trial rejected")
        text=served(wrong,{})["content"][0]["text"]
        self.assertTrue(text.startswith("control_code: ") and "Space" in text and "Touch" not in text, text)
        def refuse(name,args):
            raise error
        with contextlib.redirect_stdout(io.StringIO()):
            for code in ("tool_denied","text_scope","missing","path","unavailable_tool","anything_new"):
                error=Fault(code,"Contract violation")
                with self.subTest(code=code):
                    self.assertTrue(served(refuse,{})["isError"])
            error=KeyError("private value")
            text=served(refuse,{})["content"][0]["text"]
            self.assertTrue("KeyError" in text and "private" not in text, text)
            for code in ("secret","tool_closed","cancel","desktop_off","timeout"):
                error=Fault(code,"Contract violation")
                with self.subTest(code=code),self.assertRaisesRegex(Fault,code):
                    served(refuse,{})
        self.assertTrue(bridge.correctable("play.act","control_code"))
        self.assertTrue(bridge.correctable("play.observe","time_up"))
        self.assertFalse(bridge.correctable("play.act","frame_drop"))

    def test_channels(self):
        for names,expected in (({"art.render","media.frame","blender.get_scene_info"},
                             {"art","media_review","blender_mcp"}),
                            ({"sound.render","media.listen",*launcher._LIBRARY},
                             {"sound","media_review","sound_library"})):
            self.assertEqual(set(bridge.schemas(names)),expected)

    def test_blender_literals(self):
        self.assertEqual(list(blender_recipe.recipe('box("Beam",[1,-1,1],[3,2,1],"#ffffff")'))[0][0],"box")
        for bad in ("import os","print('x')","open('file')","box(str(1),[],[],1)",
                    'mesh("X",[[0,0,0]],[[0,1,2]],"#ffffff")',"a=1","bpy.ops.wm.quit_blender()",
                    'shot("front",[1,1,1],[0,0,0],"#ffffff")','shot("icon",[1,1,1],[1,1,1],"#ffffff")'):
            with self.assertRaises((ValueError,TypeError)):
                list(blender_recipe.recipe(bad))

    def test_smooth_solids(self):
        cup='lathe("Cup",[0,0,0],[[1,0],[1,.1],[1,1.9],[1,2]],"#42afdb")'
        self.assertEqual(list(blender_recipe.recipe(cup))[0][0],"lathe")
        for bad in ('cage("X",[[0,0,0],[1,0,0],[0,1,0]],[[0,1,2]],"#ffffff")','lathe("X",[0,0,0],[[1,0]],"#ffffff")',
                    'lathe("X",[0,0,0],[[-1,0],[1,1]],"#ffffff")'):
            with self.assertRaises((ValueError,TypeError)):
                list(blender_recipe.recipe(bad))
        points,quads=blender_recipe.turned([0,0,0],[[1,0],[1,1]])
        edges={}
        for q in quads:
            for a,b in zip(q,q[1:]+q[:1]):
                edges[a,b]=edges.get((a,b),0)+1
        self.assertTrue(all(n==1 and edges.get((b,a))==1 for (a,b),n in edges.items()))  # Closed, and all facing out
        with tempfile.TemporaryDirectory() as tmp:
            outputs=specialists.render(SimpleNamespace(pulse=lambda:None),Path(tmp),(cup+'\nbox("Lid",[0,0,2.2],[1,1,.2],"#ff0000")').encode())
            from PIL import Image
            with Image.open(io.BytesIO(outputs["colours.png"])) as image:
                blue,red=image.convert("RGB").getpixel((1,1)),image.convert("RGB").getpixel((5,1))
                self.assertTrue(blue[2]>200 and red[0]>240 and red[1]<20,(blue,red))
            self.assertTrue(outputs["model.glb"].startswith(b"glTF"))
            self.assertGreater(json.loads(outputs["inspection.json"])["triangles"],1000)

    def test_a_long_file_can_be_written(self):
        edit=dict(path="src/client/Main.client.luau",action="create",before=None,content="x"*120000)
        launcher._shaped("Edit",edit)
        with self.assertRaisesRegex(Fault,"tool_schema"):
            launcher._shaped("Edit",dict(edit,content="x"*120001))

    def test_real_blender(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            raw=b'sphere("Hull",[0,0,0],[1,2,1],"#42afdb")'
            outputs=specialists.render(SimpleNamespace(pulse=lambda:None),Path(tmp),raw)
            self.assertEqual(set(outputs),set(blender_recipe.OUTPUT))
            info=json.loads(outputs["inspection.json"])
            self.assertEqual(info["matcap"],"metal_carpaint.exr")
            self.assertGreater(info["triangles"],0)
            self.assertTrue(outputs["export.glb"].startswith(b"glTF"))
            self.assertTrue(outputs["paint-left.png"].startswith(b"\x89PNG"))
            turned=b'box("Bar",[0,0,0],[4,1,1],"#ff0000",[0,90,0])\nshot("icon",[0,-9,0],[0,0,0],"#0000ff")'
        with tempfile.TemporaryDirectory() as tmp:
            outputs=specialists.render(SimpleNamespace(pulse=lambda:None),Path(tmp),turned)
            from PIL import Image
            for name,size in (("front.png",(640,640)),("shot-icon.png",(512,512))):
                with Image.open(io.BytesIO(outputs[name])) as image:
                    self.assertEqual(image.size,size)
                    red,green,_=image.convert("RGB").getpixel((size[0]//2,size[1]//2))
                    self.assertTrue(red>150 and green<90,(name,red,green))  # The colour survives the export
            info=json.loads(outputs["inspection.json"])
            self.assertGreater(info["dimensions"][2],3.9)  # Turned upright

    def test_commission_denies_mutation(self):
        from release import broker
        with patch.object(broker,"_credential",side_effect=AssertionError), \
                patch.object(broker,"_admitted",side_effect=AssertionError):
            with self.assertRaisesRegex(Fault,"commission_read_only"):
                broker._serve(broker._request("commission-"+"1"*24,"send",dict(intent="b"*64)))

    def test_commission_receiver(self):
        import loop, test_core, test_media
        from journal import Journal
        from contracts import Ctx
        from dataclasses import replace
        run="commission-"+"7"*24
        now=test_core._Clock()
        with tempfile.TemporaryDirectory() as tmp:
            game=Path(tmp)/run
            game.mkdir()
            with Journal(game,run,now) as log:
                loop._admit(dict(slug=run,pitch="Commissioning fixture test"),log,now)
                ctx=Ctx(game,game/"work",run,now,log._history,log.raw,log.put,log.blob,lambda:None,log.append)
                ctx.work.mkdir()
                def execute(ctx,j,prompt,tool,check=None):
                    info=json.loads(prompt.split("Job data\n")[-1])
                    answers=[]
                    for handle in info["handles"]:
                        args=dict(sound_id=handle,output="inline") if len(handle)==12 else dict(handle=handle)
                        block=tool(info["verb"],args)[0]
                        answers.append(test_media.Challenges().hearing(block,48000,name in ("mix","preview")))
                    route=dict(loop._route(log,j),exit=0,verified=True,usedTools=len(tool.calls),
                               attestation=ctx.blob(canonical(dict(job=j["id"],cli="fixture"))))
                    return route,dict(unavailable=False,trial=info["trial"],answers=answers),None
                with patch.object(launcher,"execute",execute):
                    for name in ("listen","visual","library","preview","mix"):
                        clip=test_media._wav(test_media._tone(500)) if name in ("mix","preview") else None
                        result=commission.probe(ctx,log,name,clip)
                        self.assertEqual(ctx.read("Result",result)["kind"],"Probe")
                self.assertEqual(log.replay()["used"]["astra"],5)
                binary,spec,twin=commission.fixture(replace(ctx,read=log._history))
                self.assertEqual(json.loads(log.raw(binary))["spec"],spec)
                self.assertNotEqual(json.loads(log.raw(binary))["clean"]["sha"],json.loads(log.raw(twin))["clean"]["sha"])

    def test_a_patch_uses_the_workspace_and_a_retry_continues_it(self):
        from dataclasses import replace
        import loop
        import specialists
        import test_roles
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            ctx=replace(test_roles.Memory(root).ctx,read=None)
            base={"default.project.json":b"{}","src/a.luau":b"a","src/b.luau":b"b","src/c.luau":b"c"}
            manifest=dict(files=[dict(path=p,sha=runtime._sha(b)) for p,b in base.items()])
            task=dict(id="t",role="builder",write=["src/a.luau","src/b.luau","src/c.luau","src/d.luau","src/e.luau"])
            job=dict(id="new",task=task,base="base",output="Patch")
            old=dict(job,id="old")
            docs={"base":manifest,"old":old,"other":dict(old,id="other",base="else")}
            ctx=replace(ctx,read=lambda kind,key:docs[key])
            for name,extra in (("old",{"src/a.luau":b"A","src/d.luau":b"D"}),("other",{"src/b.luau":b"X"})):
                for p,b in {**base,**extra}.items():
                    path=root/"loop/jobs"/name/"work"/p
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_bytes(b)
            events=[dict(type="Dispatched",actor="builder",job=n,body=n) for n in ("old","other")]
            view=lambda more=():type("V",(),dict(e=events+list(more)))
            self.assertEqual(loop._unfinished(ctx,view(),job),{"src/a.luau":b"A","src/d.luau":b"D"})
            (root/"loop/quarantine").mkdir()
            (root/"loop/jobs/old").rename(root/"loop/quarantine/old")
            self.assertEqual(loop._unfinished(ctx,view(),job),{"src/a.luau":b"A","src/d.luau":b"D"})
            (root/"loop/quarantine/old").rename(root/"loop/jobs/old")
            self.assertEqual(loop._unfinished(ctx,view([dict(type="Reported",actor="builder",job="old",body="")]),job),{})
            ctx=replace(ctx,work=root/"loop/jobs/old/work")
            edit=lambda p,action,content:dict(path=p,action=action,before="0"*64,content=content)
            data=dict(edits=[edit("src/a.luau","replace","retyped wrongly"),edit("src/b.luau","delete",None),
                             edit("src/e.luau","create","E")])
            for _ in range(2):  # The second pass is what a corrected answer gets
                specialists.written(ctx,job,data)
                self.assertEqual({e["path"]:(e["action"],e["content"]) for e in data["edits"]},
                    {"src/a.luau":("replace",None),"src/d.luau":("create",None),"src/e.luau":("create",None),
                     "src/b.luau":("delete",None)})
            self.assertEqual((ctx.work/"src/a.luau").read_bytes(),b"A")
            self.assertEqual((ctx.work/"src/e.luau").read_bytes(),b"E")
            with self.assertRaisesRegex(Fault,"patch_path"):
                specialists.written(ctx,job,dict(edits=[edit("tests/x.luau","create","x")]))
