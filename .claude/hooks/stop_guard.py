#!/usr/bin/env python3
"""Hook Stop: prima di chiudere il turno segnala commit senza push, file lasciati nella radice del repo
principale e file di testo con fine riga CRLF. Blocca una sola volta: con `stop_hook_active` passa.

Adattato da SearchJob/.claude/hooks/stop_guard.py (progetto dello stesso autore).
Vale solo in Claude Code: con un altro assistente le stesse cose si controllano a mano.
"""

import json
import re
import subprocess
import sys
from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    return done.stdout.strip() if done.returncode == 0 else ""


def problems(cwd: Path) -> list[str]:
    top = _git(cwd, "rev-parse", "--show-toplevel")
    if not top:
        return []
    found = []
    branch = _git(cwd, "branch", "--show-current")
    if branch:
        base = (
            "@{upstream}"
            if _git(cwd, "rev-parse", "--abbrev-ref", "@{upstream}")
            else "origin/main"
        )
        ahead = _git(cwd, "rev-list", "--count", f"{base}..HEAD")
        if ahead.isdigit() and int(ahead):
            found.append(f"{ahead} commit senza push sul branch {branch}")
    common = _git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    main = Path(common).parent if common else Path(top)
    left = [
        f
        for f in _git(main, "ls-files", "--others", "--exclude-standard").splitlines()
        if "/" not in f and not re.fullmatch(r"pr-[\w.-]+\.md", f)
    ]
    if left:
        found.append(f"file non tracciati nella radice del repo principale: {', '.join(left[:8])}")
    crlf = []
    for line in _git(Path(top), "ls-files", "--eol", "-m", "-o", "--exclude-standard").splitlines():
        info, _, name = line.partition("\t")
        if re.search(r"w/(crlf|mixed)", info) and "eol=crlf" not in info:
            crlf.append(name)
    if crlf:
        found.append(
            f"file con fine riga CRLF: {', '.join(sorted(set(crlf))[:8])} (si correggono con "
            "`sed -i 's/\\r$//' <file>`)"
        )
    return found


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if payload.get("stop_hook_active"):
            return 0
        found = problems(Path(payload.get("cwd") or "."))
    except Exception:  # un guasto del hook non ferma il lavoro
        return 0
    if not found:
        return 0
    sys.stderr.write(
        "Prima di chiudere (sistema, o di' perché resta così):\n- " + "\n- ".join(found) + "\n"
    )
    return 2


if __name__ == "__main__":
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
