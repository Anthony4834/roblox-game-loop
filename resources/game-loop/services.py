"""Job-scoped research and protected suite proposal tools."""
import re
from urllib.parse import quote

import httpx

import build
import launcher
from contracts import Fault, _clean, _loads, _require, _HOME, canonical, validate
from journal import _time


def sources(ctx):
    issued={}
    def call(name,args):
        if name=="sources.read":
            _require(args["id"] in issued,"source_scope","Read only ids returned by sources.search in this job")
            return launcher._block(issued[args["id"]])
        query=args["query"]
        _require(0<len(query)<=150,"source_query","Use a query of 1 to 150 characters")
        rows=[]
        def offer(title,url,excerpt,rights):
            _clean(excerpt)
            doc=dict(title=title,url=url,excerpt=excerpt[:6000],rights=rights,checkedAt=_time(ctx.now()))
            h=ctx.blob(canonical(doc))
            issued[h]=doc
            rows.append(dict(id=h,title=title,url=url,date=doc["checkedAt"]))
        # Local, curated, cleared research notes. Never crawl links or use browser state.
        for p in ("roblox-lessons.md","play-and-publish-feasibility.md"):
            lines=(_HOME/"research"/p).read_text("utf8").splitlines()
            for line in lines:
                if not any(w in line.lower() for w in query.lower().split()):
                    continue
                url=re.search(r"https://[^ )\]]+",line)
                if url and len(rows)<4:
                    offer(p,url[0],line,"Local secondary notes. Verify before relying on claims.")
        try:
            with httpx.Client(timeout=12,trust_env=False,follow_redirects=False,
                              headers={"User-Agent":"RobloxGameLoop/1.1 (local game research)"}) as client:
                reply=client.get("https://en.wikipedia.org/w/api.php",params=dict(action="query",
                    generator="search",gsrsearch=query,gsrlimit=4,prop="extracts",explaintext=1,
                    exchars=4500,exlimit=4,format="json",formatversion=2))
                if reply.status_code==200 and len(reply.content)<100000:
                    for row in reply.json().get("query",{}).get("pages",[]):
                        offer(row["title"],"https://en.wikipedia.org/wiki/"+quote(row["title"].replace(" ","_")),
                              row.get("extract",""),"Wikipedia contributors, CC BY-SA. Facts only.")
        except (httpx.HTTPError,ValueError,KeyError):
            pass
        return launcher._block(dict(sources=rows,studio="No cleared third-party build registered"))
    return call


def inherited_suite(ctx,base):
    # Protected units are owned by a Spec, never written into a developer checkout.
    for event in reversed(getattr(ctx.read,"events",())):
        if event["type"]=="Closed":
            spec=ctx.read("Closure",event["body"])["spec"]
            return build._suite(ctx,spec)
    return {p:ctx.raw(f["sha"]) for f in ctx.read("Manifest",base)["files"]
            if (p:=f["path"]).startswith("tests/")}


def suite(ctx,job,args):
    # Append pure Luau units. No file writes to a worker tree or execution as host code.
    proposed=_loads(args["content"].encode())
    _require(set(proposed)=={"sources","remotes","units","cases"},"suite_recipe")
    tests=inherited_suite(ctx,job["base"])
    inv=_loads(tests["tests/inventory.json"])
    for key in ("sources","remotes"):
        inv[key]=sorted(set(inv[key]+proposed[key]))
    for k,cases in proposed["cases"].items():
        validate("Id",k)
        _require(k not in inv["cases"],"protected_case")
        inv["cases"][k]=cases
    for unit in proposed["units"]:
        p=unit["path"]
        _require(re.fullmatch(r"tests/[\w-]+\.luau",p) and p not in tests,"protected_unit")
        inv["units"][p]=unit["ids"]
        tests[p]=unit["content"].encode()
    tests["tests/inventory.json"]=canonical(inv)
    return launcher._block(dict(suite=ctx.put("Manifest",build._manifest(ctx,"suite",tests))))


def register(ctx,job,handlers):
    if job["task"]["role"]=="research":
        search=sources(ctx)
        handlers.update({"sources.search":search,"sources.read":search})
    if job["output"]=="Spec":
        def propose(name,args):
            try:
                return suite(ctx,job,args)
            except (KeyError,TypeError,AttributeError):
                raise Fault("suite_recipe","Malformed sources, remotes, units or cases") from None
            except Fault as err:
                if err.code in ("json","duplicate_key","json_type","schema"):
                    raise Fault("suite_recipe",err.detail) from None
                raise
        handlers["evidence.suite"]=propose
