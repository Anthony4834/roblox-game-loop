"""Job-local rendering, library acquisition and exact output staging."""
import base64
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import blender_recipe
import build
import host
import launcher
from contracts import Fault, _HOME, _loads, _require, _sha, canonical, safe
from journal import _atomic

BLENDER = host.paths()["blender"]
MATCAP = host.paths()["matcap"]
MCP = host.BLENDER_MCP


def installed():
    build._pin(BLENDER, host.PINS["blender"])
    build._pin(MATCAP, host.PINS["matcap"])


def render(ctx, directory, source):
    try:
        shots = ["shot-"+a[0]+".png" for kind, a in blender_recipe.recipe(source.decode()) if kind == "shot"]
    except (SyntaxError, ValueError, TypeError, RecursionError):
        raise Fault("recipe_syntax","Only literal box, sphere, cylinder, mesh and shot calls, each name once, "
                    "at most 2000 calls and 131072 bytes") from None
    installed()
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        root = Path(tmp)
        scene = root/"output"
        scene.mkdir()
        (scene/"make.py").write_bytes(source)
        env = build._environment(root)
        env.update(BLENDER_USER_RESOURCES=str(root), BLENDER_USER_CONFIG=str(root),
                   BLENDER_USER_SCRIPTS=str(root), PYTHONDONTWRITEBYTECODE="1")
        argv = [str(BLENDER), "--background","--factory-startup","--offline-mode","--disable-autoexec",
                "--python-exit-code","7","--python",str(_HOME/"blender_recipe.py")]
        with subprocess.Popen(argv, cwd=scene, creationflags=subprocess.CREATE_NO_WINDOW, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as p:
            end = time.monotonic()+180
            try:
                while p.poll() is None:
                    ctx.pulse()
                    _require(time.monotonic() < end, "blender_timeout")
                    time.sleep(.2)
            finally:
                if p.poll() is None:
                    p.kill()
            _require(p.returncode == 0, "art_recipe")
        files = build._scan(scene,artifact=True)
        _require(files.pop("make.py") == source and set(files) == {*blender_recipe.OUTPUT, *shots}
                 and files["export.glb"].startswith(b"glTF"), "recipe_output")
        for name in (*blender_recipe.OUTPUT[3:9], *shots):
            launcher._media("media_review")._clean_image(files[name])
        return files


def _store(ctx, path, data):
    p = safe(ctx.work, path, write=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    _atomic(p, data)



def inspect_scene(ctx, directory, arguments):
    """Optional foreground inspection of this exact generated master, through Blender MCP."""
    import asyncio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from studio import guard
    master = safe(directory,"master.blend")
    _require(MCP.is_file(),"blender_mcp_missing")
    # Use only non-live registry discovery. Never attach based on the active window.
    async def read():
        with tempfile.TemporaryDirectory(dir=ctx.work.parent) as tmp, open(os.devnull,"w") as err:
            env=build._environment(Path(tmp))
            env.update(BLENDER_MCP_WORKSPACE=str(ctx.work/"art"), BLENDER_MCP_DISABLE_TELEMETRY="1",
                       BLENDER_MCP_RUNTIME_DIR=str(Path(os.environ["LOCALAPPDATA"])/"BlenderMCP/instances"),
                       PYTHONDONTWRITEBYTECODE="1")
            params=StdioServerParameters(command=str(MCP),cwd=directory,env=env)
            async with stdio_client(params,errlog=err) as (rx,tx), ClientSession(rx,tx) as channel:
                await channel.initialize()
                async def command(verb,**fields):
                    guard._check(ctx)
                    result=await channel.call_tool(verb,fields)
                    _require(not result.isError and result.content,"blender_mcp_call")
                    return result.structuredContent or json.loads(result.content[0].text)
                registry=await command("list_blender_instances",validate_live=False)
                matches=[r for r in registry["instances"] if Path(r["blend_file"])==master and
                         Path(r["binary_path"])==BLENDER and r["allow_ai_control"] and
                         not r["claim_owner"] and not r["dirty"]]
                if len(matches)!=1:
                    return dict(available=False,reason="no_matching_open_master")
                row=matches[0]
                await command("claim_blender_instance",instance_id=row["instance_id"],
                              expected_file_session_id=row["file_session_id"])
                try:
                    active=await command("get_active_blender_instance")
                    _require(active["active"] and Path(active["blend_file"])==master and
                             all(active[k]==row[k] for k in ("instance_id","file_session_id")),"blender_scope")
                    tool="get_object_info" if arguments else "get_scene_info"
                    scene=await command(tool,user_prompt="Inspect this job's generated model",**arguments)
                    if set(scene)=={"result"} and isinstance(scene["result"],str):
                        scene=json.loads(scene["result"])
                    return dict(available=True,info={k:scene[k] for k in (
                        "name","object_count","objects","materials_count","materials","type","location",
                        "rotation","scale","world_bounding_box","mesh") if k in scene})
                finally:
                    await command("release_blender_instance")
    return guard.guarded(ctx,lambda:asyncio.run(asyncio.wait_for(read(),timeout=25)))

def _kit():
    """The drawing and packing scripts of the shared menu kit."""
    import importlib.util
    found = {}
    for name in ("draw","sheet"):
        spec = importlib.util.spec_from_file_location("ui_kit_"+name,_HOME.parent/"ui-kit/art"/(name+".py"))
        found[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(found[name])
    return found


def register(ctx, job, handlers):
    task = job["task"]
    kind = task["role"]
    if kind not in ("sound","art"):
        return
    media = launcher._media("media_review")
    writes = set(task["write"])
    recipe = "make.py" if kind == "art" else "mix.json"
    paths = [p for p in writes if p.endswith("/"+recipe)]
    _require(len(paths) == 1 and re.fullmatch(kind+r"/[\w-]+/"+re.escape(recipe), paths[0]),"recipe_scope")
    prefix = paths[0][:-len(recipe)]
    directory = safe(ctx.work, prefix[:-1], write=True)
    directory.mkdir(parents=True,exist_ok=True)
    previews = {}
    generated = {}
    def preview(name, args):
        _require(args["handle"] in previews,"media_handle")
        return media.serve(ctx, (previews[args["handle"]],), blind=True)(name,args)
    if kind == "sound":
        handlers["media.listen"] = preview
        library = media.serve(ctx, (), blind=False)
        def invoke(name, args):
            result = library(name,args)
            if name != "sound_library.download_sound":
                return result
            record = _loads(result[0]["text"].encode())
            data = safe(ctx.work,record["path"]).read_bytes()
            credit = safe(ctx.work,record["metadata"]).read_bytes()
            stem = prefix+"takes/"+record["sound_id"]
            original = stem+".original"+Path(record["path"]).suffix
            samples, rate, _ = media._decode(data,180)
            pcm = media._wave(media._convert(samples,rate,48000),48000)
            for path, value in ((original,data),(original+".json",credit),(stem+".wav",pcm)):
                _store(ctx,path,value)
            return launcher._block(dict(take="takes/"+record["sound_id"]+".wav", frames=len(media._decode(pcm,180)[0]),
                                        original=original, credit=original+".json", sha=ctx.blob(data)))
        handlers.update({k:invoke for k in launcher._LIBRARY})
    else:
        handlers["media.frame"] = preview
        def inspect(name,args):
            _require(generated.get(prefix+"master.blend") == _sha(safe(directory,"master.blend").read_bytes()),
                     "stale_render")
            return launcher._block(inspect_scene(ctx,directory,args))
        handlers["blender.get_scene_info"] = inspect
        handlers["blender.get_object_info"] = inspect

    def generate(name,args):
        _require(args["inputs"] == paths[0], "recipe_path")
        raw = safe(ctx.work, paths[0]).read_bytes()
        if kind == "art":
            # A task planned before the single mesh existed does not list it, and does without.
            extra = {p for p in ("model.glb","colours.png") if prefix+p not in writes}
            _require(all(prefix+p in writes for p in blender_recipe.OUTPUT if p not in extra), "recipe_scope")
            _loads(safe(directory,"parts.json").read_bytes())
            files = {p:b for p,b in render(ctx,directory,raw).items() if p not in extra}
            made = {"listing/"+p[5:] for p in files if p.startswith("shot-")}
            asked = {p for p in writes if re.fullmatch(r"listing/(?:icon|thumb-[\w-]+)\.png",p)}
            _require(made == asked,"listing_shot","Use one shot call for each listing picture you were asked for. "
                     "Asked "+(", ".join(sorted(asked)) or "none"))
        else:
            plan = _loads(raw)
            takes = {row["take"]:safe(directory,row["take"]).read_bytes() for row in plan["events"]}
            _require(all(re.fullmatch(r"takes/[0-9a-f]{12}\.wav",n) for n in takes),"mix",
                     "Every take is takes/<sound_id>.wav for a sound you downloaded in this job")
            files = build._mix(plan,takes,ctx.pulse)
            build.audible(files["master.wav"])
            files["provenance.json"] = canonical(dict(recipe=ctx.blob(raw),
                inputs={n:ctx.blob(b) for n,b in build._scan(directory,artifact=True).items() if n.startswith("takes/")},
                outputs={n:ctx.blob(b) for n,b in files.items()}))
        generated.clear()
        previews.clear()
        for filename, data in files.items():
            path = "listing/"+filename[5:] if filename.startswith("shot-") else prefix+filename
            _require(path in writes,"recipe_scope")
            _store(ctx,path,data)
            generated[path] = ctx.blob(data)
            if filename.endswith(".png"):
                item = media._media(ctx,data,"image",0,0)
            elif filename.endswith((".wav",".ogg")):
                pcm,rate,fmt = media._decode(data,180)
                if filename.endswith(".wav"):
                    continue  # The game plays the encoded file, so that is the one to hear, all of it
                for at in range(0,len(pcm),rate*30):
                    clip = pcm[at:at+rate*30]
                    item = media._media(ctx,media._wave(clip,rate,fmt),"audio",round(1000*at/rate),round(1000*len(clip)/rate))
                    previews[item["handle"]] = item
                continue
            else:
                continue
            previews[item["handle"]] = item
        previews.update({i["handle"]:i for i in sheets})
        generate.recipe = ctx.blob(raw)
        more = dict(levels=build._levels(files["master.wav"])) if kind == "sound" else {}
        return launcher._block(dict(more, files=generated, events=generate.recipe, previews=list(previews),
                                    inspection=_loads(files["inspection.json"]) if kind=="art" else None))
    def draw(name,args):
        """Draws the menu icons named in icons.txt, at most four in a call, and packs them into one sheet when all are there."""
        _require(args["inputs"] == prefix+"icons.txt" and {prefix+"icons.txt",prefix+"icons.png"} <= writes,"recipe_path",
                 "Write art/<id>/icons.txt with one line for each icon, name: what it shows. Your task must list it and icons.png")
        rows = [r.strip() for r in safe(ctx.work,args["inputs"]).read_text("utf8").splitlines() if r.strip()]
        wants = {}
        for row in rows:
            found = re.fullmatch(r"([a-z][a-z0-9]{0,23}): *(.{3,200})",row)
            _require(found and found[1] not in wants and len(rows) <= 36,"icons","Each line is a short lower-case name, a colon "
                     "and one object, for example  bee: a round bee pet with crossed eyes. At most 36 lines, each name once")
            wants[found[1]] = found[2]
        import runtime
        kit = _kit()
        todo = {n:w for n,w in wants.items() if (n,w) not in drawn}
        batch = dict(list(todo.items())[:4])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            for n,data in kit["draw"].many("icon",batch,exe=runtime.binary(False),env=runtime.environment(Path(tmp)),wait=200).items():
                if data:
                    drawn[n,batch[n]] = data
            ctx.pulse()
            left = [n for n,w in wants.items() if (n,w) not in drawn]
            if left:
                return launcher._block(dict(done=len(wants)-len(left),left=left,next="Call art.draw again for the rest"))
            folder = Path(tmp)
            for n,w in wants.items():
                (folder/(n+".png")).write_bytes(drawn[n,w])
            names = kit["sheet"].pack([folder/(n+".png") for n in wants],folder/"sheet")
            data = (folder/"sheet").read_bytes()
        launcher._media("media_review")._clean_image(data)
        _store(ctx,prefix+"icons.png",data)
        item = media._media(ctx,data,"image",0,0)
        previews[item["handle"]] = item
        sheets[:] = [item]
        return launcher._block(dict(sheet=prefix+"icons.png",names=names,previews=[item["handle"]],
                                    redo="To draw one again, change its line and call art.draw again"))
    drawn, sheets = {}, []
    if kind == "art":
        handlers["art.draw"] = draw
    generate.recipe = None
    generate.files = generated
    generate.input = paths[0]
    def checked(name,args):
        code = "art_recipe" if kind == "art" else "mix"
        try:
            return generate(name,args)
        except (KeyError,TypeError,AttributeError,FileNotFoundError):
            raise Fault(code,"Recipe is incomplete or names a missing file") from None
        except Fault as err:
            if err.code in ("json","duplicate_key","json_type"):
                raise Fault(code,err.detail) from None
            raise
    # stage() reads the live attributes, so both functions share them.
    checked.__dict__ = generate.__dict__
    handlers[kind+".render"] = checked


def written(ctx, job, data):
    """Take a Patch's files from the workspace, so the author never has to retype them exactly in the answer."""
    base = {f["path"]:f["sha"] for f in ctx.read("Manifest",job["base"])["files"]}
    write = job["task"]["write"]
    _require(all(e["path"] in write for e in data["edits"]),"patch_path")
    for e in data["edits"]:
        file = safe(ctx.work,e["path"],write=True)
        now = _sha(file.read_bytes()) if file.is_file() else None
        if e["action"] == "delete":
            file.unlink(missing_ok=True)
        elif e["content"] is not None and now == base.get(e["path"]):
            _store(ctx,e["path"],e["content"].encode())  # Given only in the answer, never written with the tools
    files = build._scan(ctx.work)
    edits = [dict(path=p,action="replace" if p in base else "create",before=base.get(p),
                  content=None if job["task"]["role"] == "builder" else files[p].decode())
             for p in write if p in files and _sha(files[p]) != base.get(p)]
    gone = {e["path"] for e in data["edits"] if e["action"] == "delete"}
    data["edits"] = edits + [dict(path=p,action="delete",before=base[p],content=None) for p in write
        if p in base and p not in files and (p in gone or p.endswith((".luau",".json",".txt",".md")))]


def stage(ctx, job, data, handlers):
    if job["sandbox"] != "W":
        return None
    role = job["task"]["role"]
    original = {f["path"]:f["sha"] for f in ctx.read("Manifest",job["base"])["files"]}
    if job["output"] == "Patch":
        for e in data["edits"]:
            _require(original.get(e["path"]) == e["before"],"edit_base")
        staged = {k:v for k,v in build._scan(ctx.work).items() if _sha(v)!=original.get(k)}
        if staged:
            _require(set(staged) == {e["path"] for e in data["edits"] if e["action"] != "delete"},"patch_diff")
        return build._manifest(ctx,"change",staged) if staged else None
    generated = handlers[role+".render"]
    root = generated.input.rsplit("/",1)[0]
    files = {root+"/"+p:b for p,b in build._scan(safe(ctx.work,root),artifact=True).items()}
    for path in generated.files:
        if path.startswith("listing/"):
            files[path]=safe(ctx.work,path).read_bytes()
    _require(generated.files and _sha(files[generated.input]) == generated.recipe
             and all(_sha(files[p]) == h for p,h in generated.files.items()),"stale_render")
    if role == "sound":
        _require(data["events"] == generated.recipe and all(p in files for p in
                 [data["score"], data["mixer"], *data["renders"]]), "sound_proof")
        for cue in data["cues"]:
            _require(cue["master"] in generated.files and cue["encoded"] in generated.files
                     and cue["credits"] and all(p in files for p in cue["credits"]), "sound_proof")
    else:
        _require(data["triangles"] == _loads(files[root+"/inspection.json"])["triangles"]
                 and data["script"] == generated.input and data["editable"] == root+"/master.blend"
                 and data["export"] == root+"/export.glb" and data["parts"] == root+"/parts.json"
                 and {root+"/paint-"+k+".png" for k in ("left","right")} <= set(data["views"])
                 and set(data["views"]) <= generated.files.keys(), "art_proof")
    return build._manifest(ctx,"change",{p:b for p,b in files.items() if _sha(b)!=original.get(p)})
