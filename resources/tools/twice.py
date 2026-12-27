"""python twice.py <game folder>...   Finds names of a module that are given twice, such as a function that replaces a table.
That mistake passes every unit test and crashes only where the old one is used. Exits with 1 if there is one."""
import re, sys
from collections import defaultdict
from pathlib import Path

found = 0
for folder in sys.argv[1:]:
    for path in sorted((Path(folder)/"src").rglob("*.luau")):
        names = defaultdict(list)
        for i, line in enumerate(path.read_text("utf8").splitlines(), 1):
            m = re.match(r"function (\w+[.:]\w+)\s*\(|(\w+\.\w+)\s*=[^=]", line)
            if m:
                names[(m[1] or m[2]).replace(":", ".")].append((i, "function" if m[1] else "value"))
        for name, places in names.items():
            if len(places) > 1:
                found += 1
                print(f"{path}: {name} is given on " + " and ".join(f"line {i} ({kind})" for i, kind in places))
sys.exit(1 if found else 0)
