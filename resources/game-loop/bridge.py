"""One stdio MCP per namespace. The trusted caller owns the only tool dispatcher."""
from __future__ import annotations

import json
import os
import queue
import secrets
import sys
import threading
from multiprocessing.connection import Client, Listener
from pathlib import Path

LIBRARY = {"browse_sounds": "library contains", "search_sounds": "query library instrument note page page_size",
           "get_sound": "sound_id", "play_sound": "sound_id output seconds start_seconds",
           "download_sound": "sound_id"}
# A refused call tells the agent why, and the job goes on. The refusal itself stands: nothing outside the job's scope
# opens up. Only these end the job, because the job itself is over or its output cannot be kept.
ENDS = {"cancel", "revoked", "policy", "clock_rollback", "installation_drift", "log_drift", "secret", "stale_job",
        "timeout", "tool_closed", "quota", "desktop_off", "desktop_revoked", "desktop_locked", "desktop_session"}
# Studio play is evidence. There, only an input refused before it reached Studio leaves the trial intact.
PLAY = {"tool_args", "tool_keys", "tool_values", "tool_schema", "tool_budget", "control", "early_finish",
        "control_frame", "control_duration", "control_shape", "control_code", "control_phase", "control_held",
        "control_bounds", "control_still", "look_free", "touch_only", "keyboard_only", "choice", "choice_early",
        "choice_sealed", "play_incomplete", "time_up"}
_ACT = ("Send one input to the current frame. frame: the id from the latest reply. kind and code: key with {key}; "
        "button with {button}; touch with {touch} only on a touch screen; move, look, wait or stop with null. phase: pulse for a press, or down "
        "then a later up for a hold; move for move and look; none for wait and stop. ms: 0 to 2000 for pulse and wait, "
        "otherwise 0. A pulse holds about half a second longer than ms. x and y: null for key, wait and stop; 0 to 1 for button, touch and move; -512 to 512 for look, which needs MouseButton2 held or a game that locks the pointer")
HINTS = {"missing": "Nothing exists at that path. To make a file use text.edit with action create and before null",
         "text_scope": "Use only the paths your assignment lists for writing, and only text files",
         "tool_denied": "This job does not have that tool", "unavailable_tool": "This job does not have that tool",
         "path": "Use a relative path with forward slashes and plain names",
         "unissued": "Read only the ids listed in your packet",
         "play_incomplete": "Release every held input first. An exploration also needs play.choice and later actions",
         "choice_early": "Act at least twice, change something and release every held input first",
         "choice": "Act at least twice, then choose continue or quit once", "choice_sealed": "The choice is already made",
         "early_finish": "Call play.choice first", "touch_only": "This player has a touch screen. Use kind touch",
         "keyboard_only": "This player has a keyboard and mouse, no touch screen. Use kind key, button, move or look",
         "look_free": "The pointer is free. Send button MouseButton2 with phase down, then look, then release it with up",
         "control_still": "That input would not move anything. Use a different position or a larger look",
         "control_held": "Use up only on a held input and down or pulse only on a free one",
         "control_frame": "Use the frame id from the latest reply",
         "time_up": "The time is up. Call play.finish now"}


def correctable(name, code):
    return code in PLAY if name.startswith("play.") else code not in ENDS


def guide(name):
    """What a tool accepts, so an agent need not learn it from refusals."""
    if name != "play.act":
        return name
    from studio.play import _CODES
    return _ACT.format(**{k: ", ".join(sorted(_CODES[k])) for k in ("key", "button", "touch")})



def schemas(names):
    from launcher import _NAMES
    from contracts import projection
    servers = {}
    for name in sorted(names):
        prefix, verb = name.split(".")
        server = {"media": "media_review", "blender": "blender_mcp"}.get(prefix, prefix)
        keys = LIBRARY[verb] if prefix == "sound_library" else _NAMES[name]
        props = {k: {"type": "integer" if k in ("page", "page_size") else
                     "number" if k in ("seconds", "start_seconds") else "string"} for k in keys.split()}
        if verb == "play_sound":
            props["output"]["enum"] = ["inline"]
        if "library" in props and prefix == "sound_library":
            props["library"]["enum"] = ["all", "versilian", "orchestra", "kenney"]
        if "page_size" in props:
            props["page_size"].update(minimum=1, maximum=100)
        required = list(props) if prefix != "sound_library" else [k for k in props if k in ("sound_id", "output")]
        schema = dict(type="object", properties=props, required=required, additionalProperties=False)
        if name in ("play.act", "text.edit"):
            schema = projection("Control" if name == "play.act" else "Edit")
        servers.setdefault(server, {})[verb] = (name, dict(name=verb, description=guide(name), inputSchema=schema,
            # Claude Code replaces a longer text result with a 2 KB preview unless the tool declares its own limit.
            _meta={"anthropic/maxResultSizeChars": 200_000}))
    return servers


class Bridge:
    def __init__(self, tool, root, deaf=False):
        self.tool = tool
        self.deaf = deaf  # This client takes no sound
        self.servers = schemas(getattr(tool, "names", ()))
        self.root = root
        self.closed = threading.Event()
        self.inbox = queue.Queue()
        self.listeners = []
        self.overrides = []  # Codex
        self.claude = []

    def __enter__(self):
        try:
            mcp = {}
            for namespace, methods in self.servers.items():
                address = r"\\.\pipe\gl-" + secrets.token_hex(24)
                listener = Listener(address, family="AF_PIPE")
                self.listeners.append(listener)
                threading.Thread(target=self._serve, args=(listener, methods), daemon=True).start()
                fields = dict(command=sys.executable, args=["-I", "-B", str(Path(__file__).resolve()), address],
                              required=True, tool_timeout_sec=240, enabled_tools=list(methods))
                # Only this job's mediated pipe verbs can run unattended. No global approvals.
                for verb in methods:
                    fields[f"tools.{verb}.approval_mode"] = "approve"
                if namespace == "blender_mcp":
                    fields["env.BLENDER_MCP_WORKSPACE"] = str(self.root / "art")
                if namespace == "sound_library":
                    fields["env.SOUND_LIBRARY_DIR"] = str(self.root / "sound")
                mcp[namespace] = dict(type="stdio", command=fields["command"], args=fields["args"])
                for k, v in fields.items():
                    self.overrides.extend(["-c", f"mcp_servers.{namespace}.{k}=" + json.dumps(v)])
            if mcp:
                verbs = [f"mcp__{s}__{v}" for s, methods in self.servers.items() for v in methods]
                self.claude = ["--mcp-config", json.dumps(dict(mcpServers=mcp)), "--allowedTools", ",".join(verbs)]
            return self
        except BaseException:
            self.__exit__()
            raise

    def _serve(self, listener, methods):
        try:
            with listener.accept() as conn:
                conn.send_bytes(json.dumps([x[1] for x in methods.values()]).encode())
                while not self.closed.is_set():
                    if not conn.poll(.2):
                        continue
                    from contracts import _loads
                    try:
                        req = _loads(conn.recv_bytes(64 << 20))
                        name = methods[req["name"]][0]
                    except (ValueError, KeyError, TypeError) as exc:
                        why = getattr(exc, "detail", type(exc).__name__)
                        conn.send_bytes(json.dumps(dict(isError=True, content=[dict(type="text", text=f"tool_args: {why}")])).encode())
                        continue
                    reply = queue.Queue(1)
                    self.inbox.put((name, req.get("arguments", {}), reply))
                    while not self.closed.is_set():
                        try:
                            conn.send_bytes(reply.get(timeout=.2))
                            break
                        except queue.Empty:
                            continue
        except (OSError, EOFError, ValueError, KeyError, TypeError):
            return

    def pump(self):
        # All calls (including Studio and journal writes) run on the dispatch thread.
        from contracts import Fault, canonical
        try:
            name, args, reply = self.inbox.get(timeout=.1)
        except queue.Empty:
            return
        try:
            blocks = self.tool(name, args)
            if self.deaf:
                from sight import shown
                blocks = shown(name, blocks)
            data = dict(content=blocks)
        except Exception as exc:
            err = exc if isinstance(exc, Fault) else Fault("tool_error", f"The tool failed with {type(exc).__name__}. "
                                                           "Check the arguments or work another way")
            if not correctable(name, err.code):
                raise
            print(f"{name} refused: {err.code}", flush=True)
            hint = HINTS.get(err.code) or (guide("play.act") if err.code.startswith("control") else err.detail)
            text = err.code if hint == "Contract violation" else f"{err.code}: {hint}"
            data = dict(isError=True, content=[dict(type="text", text=text)])
        reply.put(canonical(data))

    def __exit__(self, *_):
        self.closed.set()
        for listener in self.listeners:
            listener.close()


def stdio(address):
    # Never unpickle messages. The shim has no game or account API.
    with Client(address, family="AF_PIPE") as conn:
        tools = json.loads(conn.recv_bytes(1 << 20))
        for raw in sys.stdin.buffer:
            req = json.loads(raw)
            if "id" not in req:
                continue
            method = req["method"]
            out = dict(jsonrpc="2.0", id=req["id"])
            if method == "initialize":
                out["result"] = dict(protocolVersion=req["params"]["protocolVersion"],
                                     capabilities={"tools": {}}, serverInfo=dict(name="loop", version="2"))
            elif method == "tools/list":
                out["result"] = dict(tools=tools)
            elif method == "tools/call":
                conn.send_bytes(json.dumps(req["params"]).encode())
                out["result"] = json.loads(conn.recv_bytes(64 << 20))
            elif method == "ping":
                out["result"] = {}
            else:
                out["error"] = dict(code=-32601, message="Unknown method")
            print(json.dumps(out, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    stdio(sys.argv[1])
