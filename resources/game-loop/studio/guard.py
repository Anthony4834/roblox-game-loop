"""The only desktop admission point. A revoked job cannot reacquire access."""
from __future__ import annotations

import ctypes as ct
import os
import queue
import subprocess
import sys
import threading
import weakref
from contextlib import closing, contextmanager
from ctypes import wintypes as wt
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import host
from contracts import Ctx, Fault

_SWITCH = host.SWITCH
_ON = b"Desktop control is ON for local agents. Browser permissions unchanged."
_LOCK = threading.RLock()


class _Fence(threading.Event):
    """One-way. Keeps the first fault, so later refusals report the cause, not the fence."""
    cause: Fault | None = None

    def set(self) -> None:
        with _LOCK:
            if not self.is_set():
                exc = sys.exc_info()[1]
                self.cause = exc if isinstance(exc, Fault) else None
                super().set()

    def check(self) -> None:
        if self.is_set():
            code, detail = ((self.cause.code, self.cause.detail) if self.cause
                            else ("desktop_revoked", "Desktop job already fenced"))
            raise Fault(code, detail)


_FENCES: dict[int, tuple[weakref.ReferenceType[Ctx], _Fence]] = {}


def _environment(home: Path) -> dict[str, str]:
    root = os.environ["SystemRoot"]
    return dict(SystemRoot=root, WINDIR=root, SystemDrive=Path(root).drive,
                PATH=str(Path(root) / "System32"), TEMP=str(home), TMP=str(home),
                USERPROFILE=str(home), APPDATA=str(home / "Roaming"),
                LOCALAPPDATA=str(home / "Local"))


# Reuse the interpreter, never the result. Each request executes the installed
# cu.py status from disk, including its fresh configuration read. No action or
# path can be supplied over this pipe. Unexpected output fails the entire job.
_READER = """
import contextlib, io, runpy, sys
from pathlib import Path
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
print('ready', flush=True)
for request in sys.stdin.buffer:
    if request != b'check\\n': break
    output = io.StringIO()
    sys.modules.pop('guard', None)
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        runpy.run_path(sys.argv[0], run_name='__main__')
    print(output.getvalue().encode().hex(), flush=True)
"""
_reader = None


@contextmanager
def streaming():
    global _reader
    import win32process
    replies = queue.Queue(2)
    me = win32process.GetCurrentProcess()
    usual = win32process.GetPriorityClass(me)
    with _LOCK:
        if _reader is not None:
            raise Fault("desktop_busy", "Desktop reader already in use")
        proc = subprocess.Popen([sys._base_executable, "-I", "-B", "-u", "-c", _READER,
                                 str(_SWITCH), "status"], cwd=_SWITCH.parent,
                                env=_environment(_SWITCH.parents[2]), stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        def read():
            for line in proc.stdout:
                replies.put_nowait(line.rstrip(b"\r\n"))
        thread = threading.Thread(target=read, daemon=True)
        thread.start()
        _reader = proc, replies
    try:
        # A busy PC can take seconds to start Python. This grants nothing: each
        # check still reads the switch and must answer ON within its own limit.
        with _LOCK:
            try:
                ready = replies.get(timeout=20) == b"ready"
            except queue.Empty:
                ready = False
        if not ready:
            raise Fault("desktop_off", "Desktop status reader did not start")
        # The recorder runs in this process. Keep it level with the Studio it launches.
        win32process.SetPriorityClass(me, subprocess.ABOVE_NORMAL_PRIORITY_CLASS)
        yield
    finally:
        win32process.SetPriorityClass(me, usual)
        with _LOCK:
            _reader = None
            proc.stdin.close()
            try:
                proc.wait(2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(2)
            thread.join(1)
            proc.stdout.close()


def require_on() -> None:
    """Only the fixed status reader sees the real profile. Never invoke a shell."""
    try:
        with _LOCK:
            if _reader is not None:
                proc, replies = _reader
                proc.stdin.write(b"check\n")
                proc.stdin.flush()
                if replies.get(timeout=2) == (_ON+b"\n").hex().encode():
                    return
                raise Fault("desktop_off", "Desktop status unverified")
        result = subprocess.run(
            [sys._base_executable, str(_SWITCH), "status"], cwd=_SWITCH.parent,
            env=_environment(_SWITCH.parents[2]), timeout=2, stdin=subprocess.DEVNULL,
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode == 0 and not result.stderr and result.stdout.splitlines() == [_ON]:
            return
    except (OSError, subprocess.SubprocessError, queue.Empty):
        pass
    raise Fault("desktop_off", "Desktop switch is off or could not be verified")


def _fence(ctx: Ctx) -> _Fence:
    key = id(ctx)
    with _LOCK:
        if key not in _FENCES:
            _FENCES[key] = weakref.ref(ctx, lambda _: _FENCES.pop(key, None)), _Fence()
        return _FENCES[key][1]


def _check(ctx: Ctx) -> None:
    revoked = _fence(ctx)
    revoked.check()
    try:
        ctx.pulse()
        require_on()
    except BaseException:
        revoked.set()
        raise
    revoked.check()


def _session() -> int:
    """Require the active console on the unlocked input desktop. No window sweep."""
    import win32ts as ts

    session = ts.ProcessIdToSessionId(os.getpid())
    if session != ts.WTSGetActiveConsoleSessionId():
        raise Fault("desktop_session", "Inactive Windows session")
    user = ct.WinDLL("user32", use_last_error=True)
    user.OpenInputDesktop.restype = wt.HANDLE
    handle = user.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS
    if not handle:
        raise Fault("desktop_locked", "No access to input desktop")
    try:
        name = ct.create_unicode_buffer(128)
        needed = wt.DWORD()
        if not user.GetUserObjectInformationW(wt.HANDLE(handle), 2, name, ct.sizeof(name),
                                              ct.byref(needed)) or name.value.lower() != "default":
            raise Fault("desktop_locked", "Secure or unknown input desktop")
    finally:
        user.CloseDesktop(wt.HANDLE(handle))
    return session


def guarded(ctx: Ctx, action: Callable[[], Any]) -> Any:
    """Bracket one bounded operation. Cancellation permits local pipe closure only."""
    revoked = _fence(ctx)
    done = threading.Event()

    def watch() -> None:
        while not done.wait(.15):
            try:
                require_on()
            except BaseException:
                revoked.set()
                break

    monitor = threading.Thread(target=watch, daemon=True)
    try:
        _check(ctx)
        session = _session()
        monitor.start()
        _check(ctx)
        result = action()
        _check(ctx)
        if _session() != session:
            raise Fault("desktop_session", "Windows session changed")
        done.set()
        monitor.join(2.5)
        revoked.check()
        if monitor.is_alive():
            raise Fault("desktop_revoked", "Watchdog lost desktop permission")
        return result
    except BaseException as exc:
        revoked.set()
        if isinstance(exc, (Fault, KeyboardInterrupt, SystemExit)):
            raise
        raise Fault("desktop_operation", "Guarded Studio operation failed") from None
    finally:
        done.set()


@dataclass(frozen=True)
class _Binding:
    trial: str
    nonce: str
    studio: str
    client: str
    pid: int
    start: int  # exact FILETIME, never float or rounded datetime
    hwnd: int
    size: tuple[int, int]
    play: bool
    marker_x: int = 0


def _process(pid: int, exe: Path) -> int:
    """One guarded identity inspection. Check path and FILETIME against a real handle."""
    import win32api
    import win32ts

    if pid <= 0 or win32ts.ProcessIdToSessionId(pid) != win32ts.WTSGetActiveConsoleSessionId():
        raise Fault("studio_pid", "Wrong Studio session")
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    with closing(win32api.OpenProcess(0x1000 | 0x100000, False, pid)) as process:
        handle = wt.HANDLE(int(process))
        name = ct.create_unicode_buffer(32768)
        n = wt.DWORD(len(name))
        times = (ct.c_uint64 * 4)()
        if (not kernel.QueryFullProcessImageNameW(handle, 0, name, ct.byref(n))
                or Path(name.value) != exe or exe.name != "RobloxStudioBeta.exe"
                or kernel.WaitForSingleObject(handle, 0) != 258
                or not kernel.GetProcessTimes(handle, *[ct.byref(times, 8 * i) for i in range(4)])):
            raise Fault("studio_pid", "Unrecognized Studio process")
        return int(times[0])


def _window(target: _Binding, exe: Path, foreground: bool = False) -> None:
    """Check a previously selected child viewport, including the entire visible region."""
    import win32gui as gui
    import win32process

    h = target.hwnd
    if (not h or not gui.IsWindow(h) or not gui.IsWindowVisible(h)
            or win32process.GetWindowThreadProcessId(h)[1] != target.pid
            or _process(target.pid, exe) != target.start
            or gui.GetClientRect(h) != (0, 0, *target.size)):
        raise Fault("studio_window", "Studio process, creation time or viewport changed")
    root = gui.GetAncestor(h, 2)
    if root == h or gui.IsIconic(root) or (foreground and gui.GetForegroundWindow() != root):
        raise Fault("studio_focus", "Missing or background Studio viewport")
    # Check clipping by ancestors and siblings, then occlusion by top-level windows.
    x, y = gui.ClientToScreen(h, (0, 0))
    w, height = target.size
    rect = (x, y, x + w, y + height)
    current = h
    while current:
        other = gui.GetWindow(current, 3)  # GW_HWNDPREV
        while other:
            if gui.IsWindowVisible(other) and not gui.IsIconic(other):
                l, t, r, b = gui.GetWindowRect(other)
                if l < rect[2] and x < r and t < rect[3] and y < b:
                    raise Fault("studio_occluded", "Viewport is obscured")
            other = gui.GetWindow(other, 3)
        if current == root:
            break
        current = gui.GetParent(current)
        l, t, r, b = gui.GetWindowRect(current)
        if l > x or t > y or r < rect[2] or b < rect[3]:
            raise Fault("studio_clipped", "Viewport clipped by parent")


def _match(target: _Binding, live: _Binding) -> None:
    for field in _Binding.__dataclass_fields__:
        if getattr(target, field) != getattr(live, field):
            raise Fault("studio_" + field, "Studio binding mismatch")
    if not target.play or not all((target.nonce, target.studio, target.client, target.hwnd,
                                   target.pid, target.start, target.trial)):
        raise Fault("studio_play", "Missing live Studio identity")
