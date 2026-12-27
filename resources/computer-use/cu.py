"""Set both native desktop controls together using Codex's config writer."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
from guard import HOME, mode


def write(enabled):
    """The same two settings on a PC without the Codex launcher, where nothing else edits this file."""
    path = HOME / "config.toml"
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    for table, line in (("features", f"computer_use = {str(enabled).lower()}"),
                        ("computer_use", f'default_app_access = "{"allow" if enabled else "deny"}"')):
        if f"[{table}]" not in lines:
            lines += ["", f"[{table}]"]
        start = lines.index(f"[{table}]") + 1
        end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
        key = line.split(" = ")[0]
        lines[start:end] = [line] + [x for x in lines[start:end] if x.split("=")[0].strip() != key]
    HOME.mkdir(exist_ok=True)
    temp = path.with_suffix(".cu-tmp")
    temp.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    os.replace(temp, path)
    if mode() != ("on" if enabled else "off"):
        raise RuntimeError("The settings file did not take the change")


def update(target):
    enabled = target == "on"
    edits = [
        {"keyPath": "features.computer_use", "value": enabled, "mergeStrategy": "replace"},
        {"keyPath": "computer_use.default_app_access", "value": "allow" if enabled else "deny",
         "mergeStrategy": "replace"},
    ]
    # Resolve the user's version-independent Codex launcher, never a project executable.
    launcher = Path.home() / ".local/bin/codex.cmd"
    if not launcher.is_file():
        write(enabled)
        return
    messages = [
        {"method": "initialize", "id": 1, "params": {
            "clientInfo": {"name": "computer_use_switch", "title": "Computer Use switch", "version": "1.0"}}},
        {"method": "initialized"},
        {"method": "config/batchWrite", "id": 2, "params": {"edits": edits, "reloadUserConfig": True}},
    ]
    with subprocess.Popen(
        [str(launcher), "app-server", "--stdio"], cwd=HOME, env=dict(os.environ, CODEX_HOME=str(HOME)),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW,
    ) as server:
        for request in messages:
            server.stdin.write(json.dumps(request) + "\n")
            server.stdin.flush()
            if "id" not in request:
                continue
            for line in server.stdout:
                msg = json.loads(line)
                if msg.get("id") == request["id"]:
                    if "error" in msg:
                        raise RuntimeError("Codex rejected the request")
                    break
            else:
                raise RuntimeError("Codex disconnected")
        server.stdin.close()
        if msg["result"]["status"] != "ok" or mode() != target:
            raise RuntimeError("Codex did not confirm the change")


def main():
    parser = argparse.ArgumentParser(description="Global desktop control for local agents")
    parser.add_argument("action", nargs="?", default="status", choices=["on", "off", "status"])
    action = parser.parse_args().action
    if action != "status" and mode() != action:
        try:
            update(action)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            sys.exit(f"Could not confirm the change ({type(exc).__name__}). Current switch: {mode()}.")
    state = mode()
    if state == "unknown":
        sys.exit("Desktop settings missing, unreadable or inconsistent. The guard blocks desktop calls.")
    print(f"Desktop control is {state.upper()} for local agents. Browser permissions unchanged.")


if __name__ == "__main__":
    main()
