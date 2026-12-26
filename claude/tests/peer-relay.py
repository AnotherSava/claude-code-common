#!/usr/bin/env python3
"""Cases for `peer_relay.py clear` and `exit`, which make the dashboard type into another session, and
`sender --relayed`, which decides whether a relayed brief carries the user's standing approval.

A receipt that reads as success when nothing was typed leaves a peer believing a session was cleared or ended, so each
case pins what the line says and what the exit code is: `typed` exits 0, a refusal with its reason exits 1, and a
dashboard that does not answer prints UNMEASURED and exits 1. For `--relayed`, each condition of the ledger check is
broken on its own, so a check that stopped testing one of them fails here. A stand-in dashboard on a loopback port
answers the way the real routes do, and records the request it was sent, so the request shape is pinned too.
"""

from __future__ import annotations

import http.server
import json
import os
import socket
import subprocess
import sys
import threading

from git_scratch import check, report

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "claude", "skills", "shared", "peer_relay.py")


class Dashboard(http.server.BaseHTTPRequestHandler):
    """Answers POST /api/session/command with the status and receipt the test queued, and keeps what it received.

    A queued receipt of None answers with an empty body, the way a dashboard built before the route does.
    """

    answer: tuple[int, dict | None] = (200, {})
    received: list[tuple[str, dict]] = []

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        Dashboard.received.append((self.path, body))
        self._answer()

    def do_GET(self) -> None:
        Dashboard.received.append((self.path, {}))
        self._answer()

    def _answer(self) -> None:
        status, receipt = Dashboard.answer
        data = b"" if receipt is None else json.dumps(receipt).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_: object) -> None:
        pass


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def clear(url: str, *extra: str, command: str = "clear") -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, TAURI_DASHBOARD_URL=url, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, SCRIPT, command, *extra], capture_output=True, text=True, encoding="utf-8", env=env, cwd=ROOT)


SESSION = "4c1d-this-session"


def relayed(url: str, message_id: str, session: str | None = SESSION) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, TAURI_DASHBOARD_URL=url, PYTHONIOENCODING="utf-8")
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    if session is not None:
        env["CLAUDE_CODE_SESSION_ID"] = session
    return subprocess.run([sys.executable, SCRIPT, "sender", "--relayed", message_id], capture_output=True, text=True, encoding="utf-8", env=env, cwd=ROOT)


def record(**changes: object) -> dict:
    """One ledger record that passes the check, with `changes` applied."""
    base = {
        "message_id": "chrome-1-1",
        "origin_device": "CHROME",
        "device": "bound",
        "target": {"project": "claude", "pid": 1, "session_id": SESSION},
        "sender": {"project": "shepherd", "session_name": "shepherd-4c", "session_id": "9b2e", "resolved_via": "kernel_pid"},
        "sender_resolution": "kernel_pid",
        "text": "Run /wrap-up.",
    }
    return {**base, **changes}


def relayed_cases(url: str) -> None:
    Dashboard.answer = (200, {"outcome": "found", "records": [record()]})
    done = relayed(url, "chrome-1-1")
    check("a bound, resolved shepherd record for this session qualifies", done.stdout.splitlines()[0], "QUALIFIES — shepherd-4c on CHROME, written into this session")
    check("it prints the record's text to act on", done.stdout.splitlines()[-1], "Run /wrap-up.")
    check("it qualifies with exit 0", done.returncode, 0)
    check("the id goes to the ledger route", Dashboard.received[-1][0], "/api/message/received?id=chrome-1-1")

    refusals = [
        ("an attested-only device", [record(device="attested")], "the origin device CHROME is attested"),
        ("an unresolved sender", [record(sender=None, sender_resolution="not_resolved")], "did not resolve the sender from a kernel pid"),
        ("another project's sender", [record(sender={"project": "scheduler", "resolved_via": "kernel_pid"})], "resolved to project scheduler"),
        ("another session's target", [record(target={"session_id": "other"})], "written into session other"),
        ("two records for one id", [record(), record()], "2 records carry that message id"),
    ]
    for name, records, reason in refusals:
        Dashboard.answer = (200, {"outcome": "found", "records": records})
        done = relayed(url, "chrome-1-1")
        check(f"{name} does not qualify", done.stdout.startswith("DOES NOT QUALIFY") and reason in done.stdout, True)
        check(f"{name} prints no text to act on", "Run /wrap-up." in done.stdout, False)
        check(f"{name} exits 1", done.returncode, 1)

    Dashboard.answer = (404, {"outcome": "unknown_message"})
    done = relayed(url, "chrome-9-9")
    check("an unknown id does not qualify", done.stdout.strip(), "DOES NOT QUALIFY — the local dashboard answered HTTP 404: unknown_message")

    Dashboard.answer = (404, None)
    done = relayed(url, "chrome-1-1")
    check("a dashboard without the ledger reads as unmeasured", done.stdout.startswith("UNMEASURED — the local dashboard answered /api/message/received with HTTP 404"), True)
    check("a dashboard without the ledger exits 1", done.returncode, 1)

    Dashboard.answer = (200, {"outcome": "found", "records": [record()]})
    done = relayed(url, "chrome-1-1", session=None)
    check("no session id reads as unmeasured", done.stdout.startswith("UNMEASURED — CLAUDE_CODE_SESSION_ID is not set"), True)


def main() -> None:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dashboard)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        Dashboard.answer = (200, {"outcome": "typed"})
        done = clear(url, "--project", "scheduler")
        check("typed prints the project and outcome", done.stdout.strip(), "scheduler: typed")
        check("typed exits 0", done.returncode, 0)
        check("the request goes to the command route", Dashboard.received[-1], ("/api/session/command", {"project": "scheduler", "command": "/clear"}))

        Dashboard.answer = (409, {"outcome": "refused", "reason": "the composer holds a draft"})
        done = clear(url, "--project", "scheduler")
        check("a refusal carries its reason", done.stdout.strip(), "scheduler: refused — the composer holds a draft")
        check("a refusal exits 1", done.returncode, 1)

        Dashboard.answer = (200, {"outcome": "typed"})
        clear(url)
        check("the project defaults to this repo's", Dashboard.received[-1][1].get("project"), os.path.basename(ROOT))

        Dashboard.answer = (404, None)
        done = clear(url, "--project", "scheduler")
        check("a dashboard without the route reads as unmeasured", done.stdout.startswith("UNMEASURED — the local dashboard answered /api/session/command with HTTP 404"), True)
        check("a dashboard without the route exits 1", done.returncode, 1)

        Dashboard.answer = (200, {"outcome": "typed"})
        done = clear(url, "--project", "scheduler-worker", command="exit")
        check("exit types /exit through the same route", Dashboard.received[-1], ("/api/session/command", {"project": "scheduler-worker", "command": "/exit"}))
        check("a typed exit exits 0", done.returncode, 0)

        Dashboard.answer = (409, {"outcome": "refused", "reason": "busy"})
        done = clear(url, "--project", "scheduler-worker", command="exit")
        check("a refused exit carries its reason", done.stdout.strip(), "scheduler-worker: refused — busy")
        check("a refused exit exits 1", done.returncode, 1)

        relayed_cases(url)
    finally:
        server.shutdown()

    done = clear(f"http://127.0.0.1:{free_port()}", "--project", "scheduler")
    check("no dashboard reads as unmeasured", done.stdout.startswith("UNMEASURED — the local dashboard did not answer"), True)
    check("no dashboard exits 1", done.returncode, 1)

    raise SystemExit(report("peer-relay tests"))


if __name__ == "__main__":
    main()
