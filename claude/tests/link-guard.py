#!/usr/bin/env python3
"""Cases for `claude/hooks/link-guard.py`.

The hook fails two ways. Silent on a bare `localhost` or `file://` link, it lets a reply hand the user
something that opens on one machine only; firing on an address inside code, on a tailnet link, or on a
reply it already sent back, it costs a needless follow-up turn and teaches the model to skim it. Each
case runs the real hook as a subprocess with a Stop payload, its home pointed at a scratch directory so
the hook's log stays out of the real one.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(ROOT, "claude", "hooks", "link-guard.py")

failures: list[str] = []
scratch = tempfile.TemporaryDirectory()
os.makedirs(os.path.join(scratch.name, ".claude"))
ENV = {**os.environ, "HOME": scratch.name, "USERPROFILE": scratch.name}


def run(stdin: str) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, "-S", HOOK], input=stdin, capture_output=True, text=True, encoding="utf-8", env=ENV, timeout=10)
    return proc.returncode, proc.stdout


def fires(payload: dict) -> bool | None:
    code, out = run(json.dumps(payload))
    if code != 0:
        return None
    if not out.strip():
        return False
    output = json.loads(out)["hookSpecificOutput"]
    return output["hookEventName"] == "Stop" and "tailnet_publish.py" in output["additionalContext"]


def expect(name: str, message: str, want: bool, **extra: object) -> None:
    got = fires({"hook_event_name": "Stop", "last_assistant_message": message, **extra})
    if got is not want:
        failures.append(f"{name}: expected {'a follow-up' if want else 'silence'}, got {got!r}")
    print(f"{'ok ' if got is want else 'FAIL'} {name}")


expect("bare localhost", "Open http://localhost:5173/app to see it.", True)
expect("loopback ip over https", "Served at https://127.0.0.1:8443/", True)
expect("wildcard bind address", "Try http://0.0.0.0:3000", True)
expect("ipv6 loopback", "At http://[::1]:8080/x", True)
expect("markdown file link", "Report: [here](file:///D:/x/report.html)", True)
expect("inline code is silent", "Vite binds `http://localhost:5173` by default.", False)
expect("fenced block is silent", "Run:\n```\ncurl http://127.0.0.1:8080/\n```\nDone.", False)
expect("tailnet link is silent", "Open https://host.example.ts.net:8443/", False)
expect("lookalike host is silent", "See http://localhost.example.com/", False)
expect("already continued is silent", "Open http://localhost:3000", False, stop_hook_active=True)
expect("no link is silent", "Plain prose with no links.", False)

for name, stdin in [("garbage stdin", "not json"), ("non-dict payload", "[1, 2]"), ("empty payload", "{}")]:
    code, out = run(stdin)
    if code != 0 or out.strip():
        failures.append(f"{name}: exit {code}, stdout {out!r}")
    print(f"{'ok ' if not any(f.startswith(name) for f in failures) else 'FAIL'} {name}")

scratch.cleanup()
for failure in failures:
    print(f"  {failure}")
print(f"link-guard tests: {len(failures)} failure(s)" if failures else "link-guard tests: all cases behave")
sys.exit(1 if failures else 0)
