"""What differs from one PC to the next: where the programs are and which exact files are accepted.

The values below are those of the PC this loop was proven on. Setup.ps1 runs this file on another PC, or after an
update of Windows or Blender. It writes what is different there to host.json next to the loop's other local
files. No job and no agent reads or writes that file.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import sys
from ctypes import wintypes
from datetime import UTC, datetime
from functools import cache
from pathlib import Path


@cache
def profile() -> Path:
    """The signed-in user's folder. Asked of Windows, because the publisher's process gets no such variables."""
    api, shell = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("userenv", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    api.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    shell.GetUserProfileDirectoryW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not api.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        text = ctypes.create_unicode_buffer(1024)
        if not shell.GetUserProfileDirectoryW(token, text, ctypes.byref(wintypes.DWORD(1024))):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(token)
    return Path(text.value)


HOME = Path(__file__).resolve().parent
APPDATA = Path(os.environ.get("LOCALAPPDATA") or profile()/"AppData/Local")
LOCAL = APPDATA/"RobloxGameLoop"
FILE = LOCAL/"host.json"
PYTHON = LOCAL/"venv/Scripts/python.exe"
SWITCH = profile()/".agents/computer-use/cu.py"
BLENDER_MCP = APPDATA/"BlenderMCP/venv-1.17.0/Scripts/blender-mcp.exe"
_BLENDER = Path("C:/Program Files/Blender Foundation/Blender 5.2/blender.exe")
_PROVEN = dict(
    python="d70fced7f461f38f9f224d8673fb74e96e4facb4283ff4e8697543b457fea8a0",
    pythonDll="bf68cf819a1e865170430c10e91c18b427aef88db1da1742020443864aa2b749",
    win32file="2273f01d0b168b6b73b124e8c5509b79499d661b9fdfc2d84de40ebfdb566170",
    powershell="9785001b0dcf755eddb8af294a373c0b87b2498660f724e76c4d53f9c217c7a3",
    graph="12375e6a39a31f003d776e54ef487640f9f59db7dbeee96973a9ee9eb18bc7bb",
    blender="284f4041f98e113f3dc10654a7193ffaaa9bfdfec8b87fa116620a48b5f6d4cb",
    matcap="a712cfa9d728ff7fea5e8c43cb84f080b941b68f229aacfd6c869b08047928ac")


# use: which client does the work. "both" means every one that is signed in here. effort: high or xhigh.
# owner and grant: the Roblox user the games belong to, and the exact bytes of what that person allowed.
_DEFAULT = dict(use="both", effort="xhigh", owner="12180623231",
                grant="bf70cbc944a6fa1dc60e99f09e07cb971d84f6b285d6fcc6d7652fb02e9061a9")
_FORMS = dict(use="both|chatgpt|claude", effort="high|xhigh", owner="[1-9][0-9]{0,19}", grant="[0-9a-f]{64}")


def _read() -> dict:
    if not FILE.is_file():
        return {}
    data = json.loads(FILE.read_bytes())
    pins = data.get("pins", {})
    if not (set(data) <= {"pins", *_DEFAULT} and ("owner" in data) == ("grant" in data) and set(pins) <= set(_PROVEN)
            and all(re.fullmatch(_FORMS[k], v) for k, v in data.items() if k != "pins")
            and all(re.fullmatch("[0-9a-f]{64}", v) for v in pins.values())):
        raise ValueError("host.json is damaged. Run Setup.ps1 again")
    return data


HERE = _read()
PINS = {**_PROVEN, **HERE.get("pins", {})}
USE, EFFORT, OWNER, GRANT = ({**_DEFAULT, **HERE}[k] for k in ("use", "effort", "owner", "grant"))
GRANT_FILE = LOCAL/"grants.json" if "grant" in HERE else HOME/"policy/grants.json"


def _save(**change) -> None:
    data = {k: v for k, v in {**HERE, **change}.items() if v and v != _DEFAULT.get(k)}
    LOCAL.mkdir(parents=True, exist_ok=True)
    if data:
        temp = FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf8")
        os.replace(temp, FILE)
    else:
        FILE.unlink(missing_ok=True)


def paths() -> dict[str, Path]:
    import win32file
    return dict(python=Path(sys.executable), pythonDll=Path(sys.base_prefix)/"python313.dll",
                win32file=Path(win32file.__file__),
                powershell=Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
                graph=APPDATA/"Programs/codebase-memory-mcp/codebase-memory-mcp.exe", blender=_BLENDER,
                matcap=_BLENDER.parent/"5.2/datafiles/studiolights/matcap/metal_carpaint.exr")


def _hash(path: Path) -> str | None:
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# What a file that is missing or not the proven one means, and what to do about it.
_HELP = dict(python="Run Setup.ps1", pythonDll="Install Python 3.13.2", win32file="Run Setup.ps1",
             powershell="Part of Windows", graph="Run Setup.ps1", blender="Install Blender 5.2.1",
             matcap="Install Blender 5.2.1")


def survey() -> tuple[list[tuple[str, str, str]], dict[str, str]]:
    """What is ready on this PC, and the hashes here that are not the proven ones."""
    rows, other = [], {}
    if sys.version_info[:2] != (3, 13):
        rows.append(("python version", "differs", f"{sys.version.split()[0]} here, proven with 3.13.2"))
    for name, path in paths().items():
        found = _hash(path)
        if not found:
            rows.append((name, "missing", _HELP[name]))
            continue
        if found != _PROVEN[name]:
            other[name] = found
        rows.append((name, "ok" if found == _PROVEN[name] else "recorded" if PINS[name] == found else "differs",
                     "" if found == _PROVEN[name] else "Another build than the proven one. Setup.ps1 records it"))
    import runtime
    user = profile()
    here = [opus for opus in (False, True) if runtime.ready(opus)]
    for opus, name, note in ((False, "chatgpt", "Install the Codex desktop app, then sign in with: codex login"),
                             (True, "claude", "Install Claude Code, then sign in with: claude")):
        wanted = USE == name or USE == "both" and not here
        rows.append((name, "ok" if opus in here else "missing" if wanted else "optional", "" if opus in here else note))
    from contracts import Fault
    from studio import play
    try:
        studio = play._installation()[0].is_file()
    except (Fault, OSError):
        studio = False
    for name, ok, note in (
            ("studio", studio, "Install Roblox Studio, sign in and turn on its MCP server"),
            ("desktop switch", SWITCH.is_file(), "Run Setup.ps1"),
            ("sound recorder", (HOME/"studio/listen.exe").is_file(), "Restore studio/listen.exe from git"),
            ("publisher key", (APPDATA/"RobloxPersonalPublishing/full-access.dpapi").is_file()
             or (user/"Documents/code/pw-manager/dist/cli.js").is_file(), "Run Setup.ps1 -PublisherKey"),
            ("blender inspector", BLENDER_MCP.is_file(), "Optional")):
        rows.append((name, "ok" if ok else "optional" if note == "Optional" else "missing", "" if ok else note))
    return rows, other


def own(user: str) -> int:
    """Another person's grant. Only that person can give it, by typing yes here."""
    if not re.fullmatch(_FORMS["owner"], user):
        raise SystemExit("Give the number in your Roblox profile address")
    if user == _DEFAULT["owner"]:
        _save(owner=None, grant=None)
        return 0
    print(f"""This lets the loop act for Roblox user {user}, without asking each time, to:
- create one new private game per run, and upload its models, pictures and sounds
- publish private versions of that game and test them
It never spends Robux, never touches your other games, and never makes a game public or sells anything until you approve
that exact version.""")
    try:
        yes = sys.stdin.isatty() and input("Type yes to allow this: ").strip().lower() == "yes"
    except EOFError:
        yes = False
    if not yes:
        raise SystemExit("Nothing changed. Run this yourself in a terminal and type yes")
    from contracts import canonical, validate
    grant = json.loads((HOME/"policy/grants.json").read_bytes())
    grant.update(owner=user, ownerEvidence=None)
    grant["authority"].update(recordedOn=datetime.now(UTC).date().isoformat(),
        statement="The owner typed yes in Setup.ps1 to private development on new games, with public release and sales "
                  "only after approving each exact version.")
    data = canonical(validate("Policy", grant))
    LOCAL.mkdir(parents=True, exist_ok=True)
    (LOCAL/"grants.json").write_bytes(data)
    _save(owner=user, grant=hashlib.sha256(data).hexdigest())
    print("Recorded")
    return 0


def packages() -> bool:
    """Whether the loop's Python packages are installed at the locked versions."""
    from importlib.metadata import PackageNotFoundError, version
    wanted = re.findall(r"^([\w.-]+)==(\S+)", (HOME/"requirements.lock").read_text(encoding="utf8"), re.M)
    try:
        return bool(wanted) and all(version(name) == number for name, number in wanted)
    except PackageNotFoundError:
        return False


def main(argv: list[str]) -> int:
    if argv == ["packages"]:
        return not packages()
    if argv[:1] == ["own"] and len(argv) == 2:
        return own(argv[1])
    if argv[:1] == ["set"] and len(argv) == 3 and argv[1] in ("use", "effort") and re.fullmatch(_FORMS[argv[1]], argv[2]):
        _save(**{argv[1]: argv[2]})
        return 0
    if argv not in (["check"], ["record"]):
        raise SystemExit("Use check, record, set use both|chatgpt|claude, set effort high|xhigh, or own <Roblox user id>")
    rows, other = survey()
    if argv == ["record"]:
        if other != HERE.get("pins", {}):
            _save(pins=other)
        rows = [(n, "recorded" if n in other else s, "" if n in other else t) for n, s, t in rows]
    for name, state, note in rows:
        print(f"{name:18} {state:9} {note}")
    print(f"clients: {USE}, effort: {EFFORT}, owner: {OWNER}")
    return any(state in ("missing", "differs") for _, state, _ in rows)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
