"""Read-only pre-tool check for this user's local agents. Never persist input."""
import json
import os
from pathlib import Path
import re
import sys
import threading
import tomllib

HOME = Path.home() / ".codex"
REASON = ("Desktop computer use is OFF for all local agents. Browser automation is "
          "available. Do not enable it yourself or use another desktop driver. "
          "Only the user can request 'cu on' in chat.")


def mode():
    # Read fresh on every check, including in sessions started before a switch.
    try:
        cfg = tomllib.loads((HOME / "config.toml").read_text(encoding="utf-8-sig"))
        flag = cfg["features"]["computer_use"]
        access = cfg["computer_use"]["default_app_access"]
        if flag is True and access == "allow":
            return "on"
        if flag is False and access == "deny":
            return "off"
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return "unknown"


# Native tools and browser tools can share one MCP server. Match desktop entry
# points, not generic browser methods such as tab.cua.click or tab.screenshot.
NATIVE = re.compile(
    r"^(?:computer(?:_?use)?|desktop(?:_?use)?|capture_screen_context)$"
    r"|^(?:mcp__)?(?:computer(?:[-_]?use)?|desktop(?:[-_]?(?:use|control|automation))?|"
    r"windows[-_]?mcp|win32|pyautogui|sky)(?:__|[./:])"
    r"|(?:^|__)codex_app__capture_screen_context$"
    r"|^mcp__.*?(?:computer[-_]use|desktop[-_]control)__", re.I)
DESKTOP_JS = re.compile(
    r"\bcua\s*(?:\??\.\s*|\[\s*['\"])(?:getApps?|getState|listApps|listWindows|computer)\b"
    r"|\{[^{}]*\b(?:getApp|getState|listApps|listWindows|computer)\b[^{}]*\}\s*=\s*cua\b"
    r"|\b(?:getApp|initComputerUse|setupComputerUse|setupSkyRuntime)\s*\("
    r"|@oai/sky\b|computer-use[/\\].*?\.m?js\b"
    r"|\b(?:app|desktop|computer|nativeApp|win(?:dow)?)\s*\.\s*"
    r"(?:cua|click|move|press(?:Key)?|type(?:Text|Characters)?|paste|scroll|drag|"
    r"selectText|setValue|performSecondaryAction|getAXState(?:AndScreenshot)?|getScreenshot|key(?:press)?|getState|"
    r"screenshot|activate|windows|keyboard|mouse|ax|ui|focus)\b", re.I)
DESKTOP_SHELL = re.compile(
    r"\b(?:import\s+|from\s+|(?:py(?:thon[0-9.]*)?|pip)\s+-?m\s+)"
    r"(?:pyautogui|pywinauto|pydirectinput|pynput|win32gui|win32api|autoit|uiautomation)\b"
    r"|\b(?:pyautogui|pywinauto|pydirectinput|pynput|win32gui|win32api|autoit|uiautomation)\s*\."
    r"|\b(?:robotjs|nut-js|autohotkey(?:32|64)?|nircmd|"
    r"xdotool|cliclick|screencapture|get-screenshot)\b"
    r"|\b(?:user32|UIAutomationClient)\.dll\b|(?:windll|ctypes)\.user32\b"
    r"|(?:\.|::)\s*(?:SendKeys|SendWait|AppActivate|SendInput|mouse_event|"
    r"keybd_event|SetCursorPos|SetForegroundWindow|PrintWindow|CopyFromScreen)\s*\("
    r"|\b(?:ImageGrab|mss)\.(?:grab|mss)\s*\(|\bSendKeys\]\s*::"
    r"|\b(?:gdigrab|ddagrab)\b|\.ahk\b|@oai/sky\b", re.I)


def desktop_call(event):
    name = event["tool_name"]
    data = event.get("tool_input") or {}
    if name.lower() == "mcp":
        name = "mcp__" + data.get("server", "") + "__" + data.get("tool_name", data.get("tool", ""))
        data = data.get("arguments") or data
    if NATIVE.search(name):
        return True
    if re.search(r"(?:cua_repl|node_repl)(?:__|[./:])js$|^js$", name, re.I):
        code = data.get("code", "")
        return not code or bool(DESKTOP_JS.search(code) or DESKTOP_SHELL.search(code))
    if name.lower() in {"bash", "shell", "powershell", "exec_command", "shell_command", "run_terminal_cmd"}:
        command = data.get("command", data.get("cmd", ""))
        return bool(DESKTOP_SHELL.search(command))
    return False


def read_event(limit=4.0):
    """The tool call sent on stdin. Wait at most `limit` seconds, under the clients'
    own 5 second hook timeout. A client that closes without sending anything or
    without closing the pipe used to leave this process waiting forever."""
    got = []

    def pump():
        while chunk := os.read(0, 65536):
            got.append(chunk)

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    reader.join(limit)
    # Nothing or half a call raises ValueError here, and main() blocks the call.
    return json.loads(b"".join(got))


def main():
    cursor = False
    try:
        event = read_event()
        cursor = event.get("hook_event_name") in ("preToolUse", "sessionStart") or "conversation_id" in event
        if event.get("hook_event_name") == "sessionStart":
            hint = Path(__file__).with_name("instructions.md").read_text(encoding="utf-8")
            print(json.dumps({"additional_context": hint}))
            return
        blocked = desktop_call(event) and mode() != "on"
    except (ValueError, TypeError, AttributeError, KeyError, OSError):
        blocked = True
    if cursor:
        result = {"permission": "deny", "user_message": REASON, "agent_message": REASON} if blocked else {"permission": "allow"}
    elif blocked:
        result = {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                  "permissionDecision": "deny", "permissionDecisionReason": REASON}}
    else:
        # No decision. Leave the client's own permissions and other hooks intact.
        return
    print(json.dumps(result))


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # the reader may still be blocked on an open pipe
