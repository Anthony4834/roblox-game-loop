"""Draws pictures with Astra's image tool, in the kit's style.
python draw.py <icon|logo|thumbnail> <folder> "name: what it shows" ["name: what it shows" ...]
It uses the Codex sign-in that is already on this computer. Look at every result at the size it will have in the game."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")

def codex():
    """The newest Codex that the desktop app has installed."""
    base = Path(os.environ["LOCALAPPDATA"])/"OpenAI/Codex/bin"
    return max(base.glob("*/codex.exe"), key=lambda f: f.stat().st_mtime, default=base/"codex.exe")

def recipe(kind, shows):
    text = (HERE/"recipes.md").read_text("utf8")
    body = re.search(r"^## "+re.escape(kind)+r"\n(.*?)(?=^## |\Z)", text, re.M | re.S).group(1).strip()
    return ("Call your built-in image_gen tool exactly once with the request below, with a transparent background unless it is a "
            "thumbnail, a backdrop or a floor. Do nothing else, use no other tool and reply only with done.\n\n"+body.replace("{{object}}", shows))

def one(kind, shows, exe=None, env=None, wait=220, alive=lambda: True):
    """The picture as PNG bytes, or None if there was none in time."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        command = [str(exe or codex()), "exec", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "-C", tmp, "-s", "read-only",
                   "-m", "gpt-6.3-astra", "-c", 'model_reasoning_effort="high"', "-c", 'approval_policy="never"',
                   "--enable", "image_generation", "--json", "-i", str(HERE/"set.png"), "-"]
        log = Path(tmp)/"log"
        with log.open("wb") as out:
            p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.DEVNULL, env=env, cwd=tmp,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                p.stdin.write(recipe(kind, shows).encode())
                p.stdin.close()
                end = time.monotonic()+wait
                while p.poll() is None and time.monotonic() < end and alive():
                    time.sleep(.5)
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
        found = re.search(rb'"thread_id":"([0-9a-f-]+)"', log.read_bytes())
        made = sorted((HOME/"generated_images"/found.group(1).decode()).glob("*.png"), key=lambda f: f.stat().st_mtime) if found else []
        return made[-1].read_bytes() if made else None

def many(kind, wants, **options):
    with ThreadPoolExecutor(4) as pool:
        return dict(zip(wants, pool.map(lambda shows: one(kind, shows, **options), wants.values())))

if __name__ == "__main__":
    kind, folder = sys.argv[1], Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    wants = dict(re.split(r":\s*", row, maxsplit=1) for row in sys.argv[3:])
    for name, data in many(kind, wants).items():
        if data:
            (folder/(name+".png")).write_bytes(data)
        print(name, len(data) if data else "nothing came back")
