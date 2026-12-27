"""Native provider clients. Retain only typed observations, never a transcript."""
from __future__ import annotations

import filecmp
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from datetime import datetime, UTC
from functools import cache
from pathlib import Path

import host
from contracts import ASTRA, OPUS, Fault, _HOME, _loads, _require, _sha, canonical, safe
from journal import _atomic
from bridge import Bridge

LOCAL = host.LOCAL
CODEX = host.profile() / ".codex"
CLAUDE = host.profile() / ".claude"
MODELS = (ASTRA, OPUS)
DISABLED = ("shell_tool", "unified_exec", "apps", "browser_use", "computer_use", "hooks", "plugins",
            "multi_agent", "js_repl", "view_image", "image_generation", "host_skills_read", "shell_snapshot")


def _found(name):
    exe = shutil.which(name)
    return Path(exe).resolve() if exe else None


def source(opus):
    if opus:
        exe = host.profile()/".local/bin/claude.exe"
        return exe if exe.is_file() else _found("claude.exe") or exe
    base = host.APPDATA/"OpenAI/Codex/bin"
    if not base.is_dir():  # The command line client without the desktop app
        return _found("codex.exe") or base/"codex.exe"
    for folder in sorted((p for p in base.iterdir() if p.is_dir()), key=lambda p:p.stat().st_mtime, reverse=True):
        if (folder/"codex.exe").is_file():
            return folder/"codex.exe"
    return base/"codex.exe"


def binary(opus):
    # Both clients update themselves. A long build stays on the copies its live pass proved.
    pinned = LOCAL/"cli"/("claude/claude.exe" if opus else "codex/codex.exe")
    return pinned if pinned.is_file() else source(opus)


def ready(opus):
    return binary(opus).is_file() and (CLAUDE/".credentials.json" if opus else CODEX/"auth.json").is_file()


def signed_in():
    """Which of Codex (False) and Claude Code (True) this PC can use. One is enough."""
    if host.USE != "both":
        return (host.USE == "claude",)
    found = tuple(opus for opus in (False, True) if ready(opus))
    if not found:
        raise Fault("client_missing", "Install and sign in to Codex or Claude Code")
    return found


clients = cache(signed_in)  # Fixed while the loop runs


def serves(opus):
    """The client that does the work meant for this one: itself, or the only one there is."""
    return opus if opus in clients() else not opus


def pin():
    """Copy the installed clients for the next live pass. Only full commissioning calls this."""
    for opus in clients():
        exe = source(opus)
        _require(exe.is_file(), "cli_missing")
        target = LOCAL/"cli"/("claude" if opus else "codex")
        target.mkdir(parents=True, exist_ok=True)
        # Codex needs its helper programs beside it.
        for file in [exe] if opus else [p for p in exe.parent.iterdir() if p.is_file()]:
            if (target/file.name).is_file() and filecmp.cmp(file, target/file.name, shallow=False):
                continue
            temp = target/("tmp-"+secrets.token_hex(16))
            try:
                shutil.copy2(file, temp)
                os.replace(temp, target/file.name)
            finally:
                temp.unlink(missing_ok=True)


def environment(root, opus=False):
    # Only the native CLI resolves its own provider login. No inherited tokens or profile scripts.
    env = dict(ROBLOX_LOOP_WORKER="1", SystemRoot=os.environ["SystemRoot"], WINDIR=os.environ["SystemRoot"],
               TEMP=str(root), TMP=str(root), HOME=str(root), USERPROFILE=str(root),
               LOCALAPPDATA=str(root), APPDATA=str(root), PATH=str(Path(os.environ["SystemRoot"])/"System32"))
    if opus:
        # Connect every issued tool before the first turn. Never spill a long evidence record to a file.
        env.update(CLAUDE_CONFIG_DIR=str(CLAUDE), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                   ENABLE_TOOL_SEARCH="false", MCP_CONNECTION_NONBLOCKING="false", MCP_TIMEOUT="60000",
                   MCP_TOOL_TIMEOUT="240000", MAX_MCP_OUTPUT_TOKENS="200000")
    else:
        env["CODEX_HOME"] = str(CODEX)
    return env


def identify(opus):
    try:
        exe = binary(opus)
        env = environment(LOCAL, opus)
        def info(*args):
            return subprocess.run([str(exe), *args], cwd=LOCAL, env=env, capture_output=True, timeout=20,
                       stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, check=True).stdout
        version = info("--version").decode().strip()
        _require(re.fullmatch(r"[a-zA-Z0-9 .()+_-]{1,96}", version), "cli_version")
        return dict(exe=str(exe), sha=_sha(exe.read_bytes()), version=version,
                    help=_sha(info(*(["--help"] if opus else ["exec", "--help"]))),
                    model=MODELS[opus], effort=host.EFFORT, code={p:_sha((_HOME/p).read_bytes())
                    for p in ("runtime.py","bridge.py","launcher.py","sight.py")})
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Fault("cli_missing", "Installed provider unavailable") from None


def argv(exe, opus, root, schema, out, overrides):
    if opus:
        return [str(exe), "-p", "--model", MODELS[1], "--effort", host.EFFORT, "--permission-mode", "dontAsk",
                "--permission-prompts", "none", "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                "--disable-slash-commands", "--no-session-persistence", "--output-format", "stream-json", "--verbose",
                "--system-prompt", "Complete the assigned job using only its issued tools. Return the structured result.",
                "--json-schema", schema.read_text("utf8"), *overrides]
    args = [str(exe), "exec", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
            "--strict-config", "-C", str(root), "-s", "read-only", "-m", MODELS[0],
            "-c", f'model_reasoning_effort="{host.EFFORT}"', "-c", "project_doc_max_bytes=0",
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"', "-c", 'history.persistence="none"',
            # This opt-in emits a startup item of type "error" even on a successful turn.
            # Suppress the CLI's feature warning at source. Keep rejecting error items.
            "-c", 'features.skip_host_skill_discovery=true', "-c", "suppress_unstable_features_warning=true"]
    for feature in DISABLED:
        args.extend(["--disable", feature])
    return [*args, *overrides, "--json", "--output-schema", str(schema), "-o", str(out), "-"]


def observed(opus, rows, metadata=(), allowed=()):
    models, efforts = set(), set()
    complete = False
    wrappers = {}
    saw_mcp = False
    wrapped = False
    ready = False
    pending = set()
    names = {f"mcp__{s}__{v}" for s, v in allowed}
    def fields(data):
        for key in ("model", "model_slug", "modelSlug", "effective_model"):
            if data.get(key):
                models.add(data[key])
        for key in ("effort", "reasoning_effort", "reasoningEffort", "model_reasoning_effort"):
            if data.get(key):
                efforts.add(data[key])
        _require(not any(data.get(k) for k in ("fallback", "rerouted", "fallback_model",
                 "fallbackModel", "model_reroute")), "route_fallback")
        if data.get("model_provider"):
            _require(data["model_provider"] == ("anthropic" if opus else "openai"), "route_provider")
    for row in rows:
        fields(row)
        typ = row.get("type")
        _require(typ not in ("error", "turn.failed", "model_reroute", "model.rerouted", "model.changed"),
                 "route_failed")
        if opus:
            _require(not complete or typ not in ("assistant", "user", "result"), "route_failed")
            if typ == "system":
                _require("fallback" not in str(row.get("subtype")), "route_fallback")
                if row.get("subtype") == "init":
                    _require(set(row["tools"])-{"StructuredOutput"} == names
                             and {s["name"] for s in row["mcp_servers"]} == {s for s, _ in allowed}
                             and all(s["status"] == "connected" for s in row["mcp_servers"]), "opus_tools")
                    ready = True
            elif typ == "assistant":
                for call in row["calls"]:
                    _require(ready and call["name"] in names | {"StructuredOutput"}, "unexpected_tool")
                    pending.add(call["id"])
            elif typ == "user":
                pending.difference_update(row["results"])
            elif typ == "result":
                models.update(row.get("modelUsage", {}))
                _require(not row.get("permission_denials"), "unexpected_tool")
                complete = ready and not pending and row.get("is_error") is False and isinstance(
                    row.get("structured_output"), dict)
        elif typ == "turn.completed":
            complete = True
            fields(row.get("usage") or {})
        elif typ in ("session_meta", "turn_context", "turn.started", "response.completed", "session_configured"):
            fields(row.get("payload") or row.get("response") or {})
        elif typ in ("item.started", "item.completed", "item.updated"):
            item = row["item"]
            kind = item["type"]
            if kind == "tool_call":
                # Codex Code Mode emits a pair around discovery and each actual MCP call.
                # Native command executions are separate events and remain forbidden. A long session sometimes leaves
                # one half of a pair out, which says nothing about what was called.
                key = item.get("id")
                wrapped = True
                _require(allowed and item.get("tool") in ("exec", "wait") and
                         isinstance(key, str) and key and not item.get("server"), "unexpected_tool")
                _require(wrappers.setdefault(key, item["tool"]) == item["tool"], "unexpected_tool")
            elif kind == "mcp_tool_call":
                _require((item.get("server"), item.get("tool")) in allowed, "unexpected_tool")
                saw_mcp |= typ == "item.completed" and item.get("status") == "completed"
            else:  # A long session also reports that it shortened its own history, and other warnings
                _require(kind in ("reasoning","agent_message","todo_list","compaction","context_compaction")
                         or kind == "error" and item.get("severity") == "warning", "unexpected_tool")
    _require(not wrapped or saw_mcp, "unexpected_tool")
    for row in metadata:
        fields(row)
    _require(complete and models == {MODELS[opus]}, "effective_model_unproven")
    _require(not efforts or efforts == {host.EFFORT}, "effective_effort")
    return dict(model=MODELS[opus], provider="anthropic" if opus else "openai", effort=host.EFFORT,
                effortEvidence="metadata" if efforts else "explicit_flag", complete=True)


def session(rows, started, cwd):
    # Only a fresh thread emitted by this child. Never walk unrelated session contents.
    ids = [r["thread_id"] for r in rows if r.get("type") == "thread.started"]
    _require(len(ids) == 1 and re.fullmatch("[0-9a-f-]{36}", ids[0]), "route_thread")
    paths = []
    for stamp in (started, time.time()):
        for zone in (None, UTC):
            date = datetime.fromtimestamp(stamp, zone).strftime("%Y/%m/%d")
            paths.extend((CODEX/"sessions"/date).glob("rollout-*-"+ids[0]+".jsonl"))
    for path in set(paths):
        safe(CODEX, path.relative_to(CODEX).as_posix())
        _require(path.stat().st_ctime >= started-2, "session_stale")
        with path.open("rb") as stream:
            first = json.loads(stream.readline())
            _require(first["type"] == "session_meta" and first["payload"]["id"] == ids[0]
                     and Path(first["payload"]["cwd"]).resolve() == cwd.resolve(), "session_binding")
        try:
            with path.open("rb") as stream:
                for line in stream:
                    if not any(k in line[:160] for k in (b'"turn_context"', b'"session_meta"', b'"event_msg"')):
                        continue
                    row = json.loads(line)
                    payload = row["payload"]
                    if row["type"] in ("turn_context","session_meta"):
                        yield payload
                    elif payload.get("type") in ("model_reroute","model_rerouted","model_changed"):
                        raise Fault("route_fallback","Unexpected model change")
                    elif payload.get("type") in ("task_started","turn_started","turn_complete","token_count"):
                        yield payload
        finally:
            path.unlink()


def _odd(rows):
    """What a refused run reported besides its ordinary steps, for the log."""
    kinds = ("reasoning", "agent_message", "todo_list", "tool_call", "mcp_tool_call")
    odd = [r.get("item") or r for r in rows if r.get("type") in ("error", "turn.failed")
           or isinstance(r.get("item"), dict) and r["item"].get("type") not in kinds]
    return json.dumps(odd[-4:] + [r.get("item") or r.get("type") for r in rows[-3:]])[:1500]


def _compact(row):
    """Drop message text and tool payloads as they arrive."""
    if isinstance(row.get("item"), dict):
        return dict(row, item={k:row["item"][k] for k in ("id","type","tool","server","status","severity")
                               if k in row["item"]} | ({"message":str(row["item"].get("message"))[:300]}
                               if row["item"].get("type") == "error" else {}))
    if row.get("type") in ("assistant", "user") and isinstance(row.get("message"), dict):
        blocks = [b for b in row["message"]["content"] if isinstance(b, dict)]
        if row["type"] == "user":
            return dict(type="user", results=[b["tool_use_id"] for b in blocks if b["type"] == "tool_result"])
        return dict(type="assistant", model=row["message"]["model"], calls=[
            dict(id=b["id"], name=b["name"]) for b in blocks if b["type"].endswith("tool_use")])
    return row


def _wire(schema):
    """Provider output schemas support only a subset. Revalidate the full pinned type in launcher."""
    wire = _loads(schema)
    def adapt(node):
        if isinstance(node,dict):
            node.pop("uniqueItems",None)
            if node.get("format") == "uri":
                del node["format"]
            for child in node.values():
                adapt(child)
        elif isinstance(node,list):
            for child in node:
                adapt(child)
    adapt(wire)
    return wire


def launch(ctx, profile, prompt, schema, tool, job):
    opus = profile["model"] == MODELS[1]
    root = ctx.work
    parent = root.parent
    path = safe(parent, "output.schema.json", write=True)
    out = safe(parent, "result.json", write=True)
    _require(not out.exists(), "stale_result")
    wire = _wire(schema)
    _atomic(path, canonical(wire))
    scratch = safe(parent,"provider",write=True)
    scratch.mkdir()
    start = time.time()
    with Bridge(tool, root, deaf=opus) as bridge:
        args = argv(profile["exe"], opus, root, path, out, bridge.claude if opus else bridge.overrides)
        allow = {(s, v) for s, methods in bridge.servers.items() for v in methods}
        with subprocess.Popen(args, cwd=root, env=environment(scratch, opus), stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
                close_fds=True) as proc:
            data,rows,failed=[],[],[]
            def exchange():
                try:
                    # Do not accumulate base64 media or text transcripts in memory during long reviews.
                    with proc.stdin:
                        proc.stdin.write(prompt.encode())
                    while line:=proc.stdout.readline(64<<20):
                        if not line.strip():
                            continue
                        _require(len(line)<64<<20 and len(rows)<50000,"client_output")
                        row=json.loads(line)
                        if opus and row.get("type")=="result":
                            data[:]=[line]
                        rows.append(_compact(row))
                    proc.wait()
                except Exception:
                    failed.append(True)
                    if proc.poll() is None:
                        proc.kill()
            thread = threading.Thread(target=exchange, daemon=True)
            thread.start()
            try:
                while thread.is_alive():
                    ctx.pulse()
                    bridge.pump()
            finally:
                if thread.is_alive():
                    proc.kill()
                    thread.join(5)
            _require(not failed and rows and (not opus or data and len(data[0])<=4<<20),"client_output")
            meta = [] if opus else list(session(rows, start, root))
            try:
                _require(proc.returncode == 0, "client_exit")
                proof = observed(opus, rows, meta, allow)
            except Fault as exc:
                print(f"client {exc.code} · exit {proc.returncode} · {_odd(rows)}", flush=True)
                raise
            proof.update(job=job, schema=_sha(canonical(wire)), pid=proc.pid, startNs=int(start*1e9), argv=_sha(canonical(args)),
                         exe=profile["sha"], config=_sha(canonical(profile)), tools=sorted(".".join(k) for k in allow))
            result = data[0] if opus else safe(parent, "result.json").read_bytes()
            return proof, result


def qualify(ctx, opus):
    profile = identify(opus)
    path = LOCAL/("route-"+_sha(canonical(profile))+".json")
    if path.exists():
        cached = _loads(path.read_bytes())
        if cached.get("profile") == profile and cached.get("proof", {}).get("complete") is True:
            return cached
    schema = dict(type="object", properties={"answer":{"type":"string"}}, required=["answer"], additionalProperties=False)
    tool, word = None, "ready"
    prompt = 'Return the answer "ready" as structured data. No tools.'
    if opus:
        # The media probes prove the Codex tool route. The Claude canary must read an issued secret.
        word, seen = secrets.token_hex(16), []
        def tool(name, args):
            seen.append((name, args))
            return [dict(type="text", text=word)]
        tool.names = {"evidence.read"}
        prompt = 'Call evidence.read once with id "e0". Return the exact text it gives you as the answer.'
    proof, raw = launch(ctx, profile, prompt, canonical(schema), tool, ctx.run)
    answer = _loads(raw)
    _require((answer["structured_output"] if opus else answer) == {"answer":word}, "canary_result")
    _require(not opus or seen == [("evidence.read", {"id":"e0"})], "canary_tool")
    record = dict(profile=profile, proof=proof)
    _atomic(path, canonical(record))
    return record


def installed(opus):
    profile = identify(opus)
    path = LOCAL/("route-"+_sha(canonical(profile))+".json")
    _require(path.is_file(), "commission_route_required")
    record = _loads(path.read_bytes())
    proof = record["proof"]
    _require(record["profile"] == profile and proof["complete"] and proof["model"] == profile["model"]
             and proof["effort"] == host.EFFORT and proof["exe"] == profile["sha"]
             and proof["config"] == _sha(canonical(profile)), "route_drift")
    return record
