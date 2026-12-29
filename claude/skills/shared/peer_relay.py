#!/usr/bin/env python3
"""Send a message to the session working on a project on the OTHER machine, via the dashboard relay, and have
this machine's dashboard look up, start, clear or exit a local session, or check who sent a message.

Claude Code's own `SendMessage` reaches sessions on this machine only. Across machines, the local
dashboard relays: `POST /api/message` on this box hops to the peer's dashboard, which resolves the
project in its own session registry and writes the frame into that session's inbox. The peer's
resolution is authoritative, so this helper does not look the session up first — a roster read here
misses a session that has been idle since the peer's dashboard restarted, and the relay can even
start a session the peer's owner has allowed. The roster is read for one fact only: which peer
devices exist, since the relay refuses a bare project and wants `{device}/{project}`.

The `target` is a namespaced PROJECT id (`AIR/claude`), the directory name the peer's dashboard derives, never a
`ListAgents` session name. No sender is sent: the local dashboard names it from the calling process, so a send from
outside a Claude Code session is refused (`caller_not_in_session`).

The local subcommands act on this machine's sessions through its dashboard: `open` starts one, and `clear` and `exit`
have the dashboard type `/clear` or `/exit` into one's composer. The `session` subcommand asks for the `SendMessage`
address of the session working in a project, matched by working directory, because a session renamed away from its
directory name no longer matches a `ListAgents` name prefix. The `sender` subcommand asks whether a message came from
a project's session: a `SendMessage` by its `from` address, a relayed one by this dashboard's record of writing it
(`GET /api/message/received`).

Receipts are reported literally. `written` means the peer's session accepted the bytes, not that the
model read them; `unknown` means the answer was lost and the frame may exist, so it is never retried.

    peer_relay.py send [--project P] [--label L] [TEXT]   # TEXT or stdin; P defaults to this repo
    peer_relay.py peers                                   # the peer devices the dashboard hears
    peer_relay.py session [--project P]                   # the ListAgents name of P's session on THIS machine
    peer_relay.py sender --from F [--project P]           # did a SendMessage with `from` F come from P's session here
    peer_relay.py sender --relayed ID [--project P]       # did relayed message ID come from P's session, to this one
    peer_relay.py open --dir D                            # start a session in D on THIS machine (opens a window)
    peer_relay.py clear [--project P]                     # have the dashboard type /clear into P's session on THIS machine
    peer_relay.py exit [--project P]                      # have the dashboard type /exit into P's session on THIS machine
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_DASHBOARD = "http://127.0.0.1:9077"


class PeerUnmeasured(Exception):
    """The dashboard could not answer the question asked, which is not the same as nobody being there."""


def _dashboard_url() -> str:
    """The local dashboard's base URL."""
    return os.environ.get("TAURI_DASHBOARD_URL", DEFAULT_DASHBOARD).rstrip("/")


def dashboard_open(path: str, body: dict | None, timeout: float) -> http.client.HTTPResponse:
    """Open a request to the local dashboard: a JSON POST when `body` is given, a GET otherwise.

    Public because every helper that talks to the dashboard goes through it (`session_clean.py`, `deploy-dev-server.sh`,
    `remote-session/mac/pick-session.py`), so a change to how the dashboard is reached reaches all of them. Timeout and
    error handling stay with the caller, since they differ on purpose: the relay waits for a receipt, the two notifiers
    are fire-and-forget, and the picker drops its status subtitles when the roster does not answer.
    """
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data else {}
    return urllib.request.urlopen(urllib.request.Request(_dashboard_url() + path, data=data, headers=headers), timeout=timeout)


def _request(path: str, body: dict | None = None) -> dict:
    with dashboard_open(path, body, 120) as response:
        return json.load(response)


def _post_receipt(path: str, body: dict) -> dict:
    """POST to the dashboard and return its receipt, decoding a non-2xx answer's body as the receipt too.

    The dashboard answers a refusal with an error status and a JSON receipt, so an HTTPError is an answer, never a
    transport failure. Transport errors (URLError, OSError, a malformed 2xx body) propagate for the caller to judge.
    """
    try:
        return _request(path, body)
    except urllib.error.HTTPError as exc:
        receipt = _error_receipt(exc)
        return {"outcome": "refused", "reason": f"HTTP {exc.code}"} if receipt is None else receipt


def _error_receipt(exc: urllib.error.HTTPError) -> dict | None:
    """The JSON receipt an error status carries, or None when its body is not one."""
    try:
        return json.loads(exc.read().decode("utf-8", "replace"))
    except ValueError:
        return None


def _local(path: str, body: dict | None = None) -> tuple[dict, int | None]:
    """Ask a route on THIS machine's dashboard (POST with `body`, GET without) and return its receipt and error status.

    The status is None on a 2xx answer, so a caller that reads the receipt as data can tell a refusal from an answer.
    An error status without a JSON receipt is the dashboard's router answering, not the route: a dashboard built before
    the route answers it with an empty 404. Reading that as `refused` would claim a session, composer or ledger was
    checked, so it raises PeerUnmeasured, as does a dashboard that does not answer.
    """
    try:
        return _request(path, body), None
    except urllib.error.HTTPError as exc:
        receipt = _error_receipt(exc)
        if receipt is None:
            route = path.partition("?")[0]
            raise PeerUnmeasured(f"the local dashboard answered {route} with HTTP {exc.code} and no receipt, so it likely predates that route; redeploy it") from exc
        return receipt, exc.code
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PeerUnmeasured(f"the local dashboard did not answer ({exc})") from exc


def current_project() -> str:
    """This repo's project id — the directory name, which is what the dashboard derives from a cwd."""
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    return os.path.basename(root or os.getcwd())


def _peer_devices() -> list[str]:
    """Names of the peer devices this dashboard currently hears. Raises PeerUnmeasured when it cannot tell."""
    try:
        roster = _request("/api/agents")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PeerUnmeasured(f"the dashboard at {_dashboard_url()} did not answer ({exc})") from exc
    if not roster.get("sync_listening"):
        raise PeerUnmeasured("this dashboard is not syncing with a peer")
    devices = [p["device"] for p in roster.get("peers", [])]
    if not devices:
        raise PeerUnmeasured("no peer device has been heard from recently (its dashboard may be down)")
    return devices


NO_LOCAL_SESSION = "no live session on this machine works in it; `peer_relay.py open --dir <folder>` starts one"


def local_session(project: str) -> tuple[str | None, str]:
    """The `ListAgents` name of the one live session on this machine working in `project`, or None and why.

    The dashboard owns this match: it reads Claude Code's session registry and derives the project id
    from each session's cwd, so it finds a session renamed away from its directory name, which a
    `ListAgents` name-prefix match misses.

    **PeerUnmeasured is terminal: stop and tell the user, and reach for no other instrument.** All three
    of its causes are infrastructure — the dashboard not answering, the registry unreadable, a dashboard
    too old to carry the session name — so none of them means a session is absent, and the answer stays
    unknown however it is retried. A `ListAgents` name-prefix fallback is worse than no answer, because
    it misses exactly the renamed session this function exists to find: measured 2026-10-06, two sessions
    hit the stale-dashboard raise and one of them fell back that way. `None` is the different thing — a
    measured absence, and safe to act on.
    """
    try:
        roster = _request("/api/agents")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PeerUnmeasured(f"the dashboard at {_dashboard_url()} did not answer ({exc})") from exc
    if (roster.get("device") or "this device") in roster.get("registry_unreadable", []):
        raise PeerUnmeasured("the dashboard could not read this machine's session registry")
    rows = [r for r in roster.get("agents", []) + roster.get("registry_only", []) if r.get("local") and r.get("project") == project]
    if not rows:
        return None, NO_LOCAL_SESSION
    row = rows[0]
    if row.get("name"):
        return row["name"], ""
    sessions = row.get("sessions")
    if sessions is None:
        raise PeerUnmeasured("the running dashboard predates the session name on agents rows; redeploy it")
    if sessions == 0:
        return None, NO_LOCAL_SESSION
    return None, f"{sessions} live sessions share its directory, so neither address is the one"


SESSIONS_DIR = os.path.join(os.path.expanduser("~"), ".claude", "sessions")


def _session_records() -> list[dict]:
    """Every readable record in Claude Code's session registry on this machine; an unreadable one is passed over."""
    records = []
    for entry in os.scandir(SESSIONS_DIR):
        if not entry.name.endswith(".json"):
            continue
        try:
            with open(entry.path, encoding="utf-8") as f:
                records.append(json.load(f))
        except (OSError, ValueError):
            continue
    return records


def _own_session_dir() -> str | None:
    """The folder of the Claude Code session this process runs under, or None outside one.

    Read from the session's registry record, since the shell's own folder moves with a `cd`.
    """
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session_id:
        return None
    try:
        folders = [r["cwd"] for r in _session_records() if r.get("sessionId") == session_id and r.get("cwd")]
    except OSError:
        folders = []
    if len(folders) == 1:
        return folders[0]
    print(f"peer_relay: {len(folders)} session records carry this session's id, so the dashboard is not told who asked; "
          "the new session's tab may open on this machine only", file=sys.stderr)
    return None


def _last_component(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def _sender_is(from_attr: str, project: str) -> tuple[bool, str]:
    """Whether a `SendMessage` whose `from` attribute is `from_attr` came from `project`'s live session on this machine.

    The `from` value is `uds:` and the sender's socket or pipe path. The one session record in `SESSIONS_DIR` whose
    `messagingSocketPath` ends in the same name binds it to a working directory, and the record's `name` must be the one
    `local_session` reports for the project, so a stale record left by an ended session does not pass. A `from-name`
    proves nothing, since any session can carry any name. Callers: the sender check in
    `memory/feedback_herd_brief_standing_approval.md`. Raises PeerUnmeasured when the dashboard cannot name the session.
    """
    if not from_attr.startswith("uds:"):
        return False, "not a uds: address, so not a SendMessage from this machine (a message relayed from the other machine is checked with --relayed)"
    # Compared by the last path component, `cc-msg-<id>` on Windows: Git Bash hands a Windows program the argument
    # `uds:\\.\pipe\…` with its leading `\\` folded to one, so the whole path never matches the record's.
    name_part = _last_component(from_attr[len("uds:"):])
    matches = [r for r in _session_records() if _last_component(r.get("messagingSocketPath") or "") == name_part]
    if len(matches) != 1:
        return False, f"{len(matches)} session records carry that socket path, so none binds it"
    record = matches[0]
    cwd = record.get("cwd") or ""
    if os.path.basename(os.path.normpath(cwd)) != project:
        return False, f"the sending session works in {cwd}, not the {project} project"
    name, why = local_session(project)
    if name is None:
        return False, f"the {project} project has no single live session: {why}"
    if record.get("name") != name:
        return False, f"the sending record is named {record.get('name')}, but {project}'s live session is {name}"
    return True, f"{name}, working in {cwd}"


def _relayed_sender_is(message_id: str, project: str) -> tuple[bool, str, str | None]:
    """Whether the relayed message `message_id` came from `project`'s session and was written into this one.

    Asks this machine's dashboard for its record of writing that message (`GET /api/message/received`), since the
    prompt's envelope is text any local process could paste above words of its own. Passes only on exactly one record
    whose origin device is bound by this machine's `sync.peer_identity`, whose sender the sending dashboard resolved
    from a kernel-reported pid to `project`, and whose target is this session (`CLAUDE_CODE_SESSION_ID`, which changes
    on `/clear`). Returns the record's text, which is what a caller acts on, not the prompt's. Callers: the relayed-brief
    check in `memory/feedback_herd_brief_standing_approval.md`. Raises PeerUnmeasured when nothing could be checked.
    """
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session_id:
        raise PeerUnmeasured("CLAUDE_CODE_SESSION_ID is not set, so there is no session to compare the target with")
    answer, status = _local("/api/message/received?" + urllib.parse.urlencode({"id": message_id}))
    if status is not None:
        return False, f"the local dashboard answered HTTP {status}: {answer.get('outcome') or answer.get('reason')}", None
    records = answer.get("records") or []
    if len(records) != 1:
        return False, f"{len(records)} records carry that message id, so none identifies it", None
    record = records[0]
    if record.get("device") != "bound":
        return False, f"the origin device {record.get('origin_device')} is {record.get('device')}, not bound by sync.peer_identity", None
    if record.get("sender_resolution") != "kernel_pid":
        return False, f"the sending dashboard did not resolve the sender from a kernel pid ({record.get('sender_resolution')})", None
    sender = record.get("sender") or {}
    if sender.get("project") != project:
        return False, f"the sender resolved to project {sender.get('project')}, not {project}", None
    target = record.get("target") or {}
    if target.get("session_id") != session_id:
        return False, f"the message was written into session {target.get('session_id')}, not this one ({session_id})", None
    return True, f"{sender.get('session_name') or project} on {record.get('origin_device')}, written into this session", record.get("text")


def _send(target: str, text: str, from_label: str | None = None) -> dict:
    """Relay one message to `target` (`{device}/{project}`) and return the receipt, never raising for a refusal."""
    body = {"target": target, "text": text}
    if from_label:
        body["from_label"] = from_label
    try:
        return _post_receipt("/api/message", body)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"outcome": "unknown", "detail": f"no answer from the local dashboard ({exc}); the frame may or may not have been written"}


def open_session(directory: str) -> dict:
    """Start a Claude Code session in `directory` on THIS machine, or learn that one is already running there.

    The dashboard's `/api/session/open` does the start: it re-checks for a live session under a claim, so two agents
    never land in one folder, and places the new one where the project's terminal last lived. Answers `outcome`
    `started`, `running` or `refused` with a `reason`; a `started` whose session had not registered within the
    dashboard's start window carries reason `start_not_ready`. It opens a terminal window, so the caller asks the user
    first, unless their own message asked for the session.

    `requester_dir`, the asking session's folder, lets the dashboard open the tab on the machine that session is
    watched from (`place_started_tab` in the tauri-dashboard repo's `http_server.rs`). It is left out outside a session.
    """
    body = {"dir": os.path.abspath(directory)}
    requester = _own_session_dir()
    if requester:
        body["requester_dir"] = requester
    return _local("/api/session/open", body)[0]


def _type_command(project: str, command: str) -> dict:
    """Ask the dashboard to type `command`, `/clear` or `/exit`, into the composer of `project`'s session on THIS machine.

    A peer message cannot make a session run a built-in command, so `/api/session/command` types it the way the
    dashboard's idle close types `/exit`: it reads the composer first, refuses over a draft or a turn in progress, and
    confirms the read-back before Enter. An `/exit` is also refused, as `leftovers_unruled`, while the session has
    started processes its project has no rule for. Answers `outcome` `typed` or `refused` with a `reason`.
    """
    return _local("/api/session/command", {"project": project, "command": command})[0]


def send_to_project(project: str, text: str, from_label: str | None = None) -> list[tuple[str, dict]]:
    """Send to `project` on every peer device; the local dashboard names the sender from the calling process."""
    return [(f"{device}/{project}", _send(f"{device}/{project}", text, from_label)) for device in _peer_devices()]


# What the refusal cannot say, because only this side knows how the address was built: the project id is
# this clone's folder name, handed over as the peer's, so nothing over there derives it — which the
# relay's own wording, correct that this is an address rather than an ended session, leaves a reader to
# guess at. Three pushes' notices failed in both directions on 2026-10-06 because the two clones sat
# under different folder names, and were read as nobody being there. A folder name is not the only way
# to get here, though: a repo that was never cloned on that machine derives nothing there either, and
# on 2026-10-07 that one was reported to the user as a clone three commits behind.
UNKNOWN_PROJECT_HINT = ("two causes share this receipt: no live session for that project there, AND no "
                        "directory its dashboard knows derives that id. Retry once — a session started "
                        "over there turns this into `written` with nothing renamed. Only if it refuses "
                        "again is the id worth reading: list that machine's projects root before hunting "
                        "for a folder name in /api/agents, since a repo not cloned there refuses alike.")


def is_unknown_project(receipt: dict) -> bool:
    """Whether the peer answered that no directory it knows derives the project id."""
    return receipt.get("reason") == "unknown_project"


def describe(target: str, receipt: dict) -> str:
    extra = " — ".join(str(receipt[k]) for k in ("reason", "detail") if receipt.get(k))
    line = f"{target}: {receipt.get('outcome', '?')}{' — ' + extra if extra else ''}"
    return f"{line}\n  {UNKNOWN_PROJECT_HINT}" if is_unknown_project(receipt) else line


def main() -> int:
    parser = argparse.ArgumentParser(description="Message the session on the other machine through the dashboard relay, or look up, start, clear or exit a session on this one.")
    sub = parser.add_subparsers(dest="command", required=True)
    send_parser = sub.add_parser("send", help="message a project's session on the other machine")
    send_parser.add_argument("--project", default=None, help="target project id (default: this repo's)")
    send_parser.add_argument("--label", default=None, help="free description of the sender")
    send_parser.add_argument("text", nargs="?", help="message text (default: read stdin)")
    sub.add_parser("peers", help="list the peer devices the dashboard hears")
    session_parser = sub.add_parser("session", help="the ListAgents name of a project's session on this machine")
    session_parser.add_argument("--project", default=None, help="project id (default: this repo's)")
    sender_parser = sub.add_parser("sender", help="whether a message came from a project's live session")
    sender_source = sender_parser.add_mutually_exclusive_group(required=True)
    sender_source.add_argument("--from", dest="from_attr", help="a SendMessage's from attribute, uds: and the pipe or socket path")
    sender_source.add_argument("--relayed", dest="message_id", help="a relayed message's id, the in_reply_to its reply block names")
    sender_parser.add_argument("--project", default="shepherd", help="project id (default: shepherd)")
    open_parser = sub.add_parser("open", help="start a session in a folder on this machine (opens a window)")
    open_parser.add_argument("--dir", required=True, help="the project folder to start a session in")
    clear_parser = sub.add_parser("clear", help="have the dashboard type /clear into a project's session on this machine")
    clear_parser.add_argument("--project", default=None, help="project id (default: this repo's)")
    exit_parser = sub.add_parser("exit", help="have the dashboard type /exit into a project's session on this machine")
    exit_parser.add_argument("--project", default=None, help="project id (default: this repo's)")
    args = parser.parse_args()
    try:
        if args.command == "peers":
            print("\n".join(_peer_devices()))
            return 0
        if args.command == "session":
            name, why = local_session(args.project or current_project())
            print(name or f"none — {why}")
            return 0
        if args.command == "sender":
            if args.message_id is not None:
                ok, why, text = _relayed_sender_is(args.message_id, args.project)
            else:
                (ok, why), text = _sender_is(args.from_attr, args.project), None
            print(f"{'QUALIFIES' if ok else 'DOES NOT QUALIFY'} — {why}")
            if text is not None:
                print("----- the text the dashboard wrote, which is the brief to act on -----")
                print(text)
            return 0 if ok else 1
        if args.command == "open":
            answer = open_session(args.dir)
            outcome = answer.get("outcome", "?")
            print(describe(answer.get("project") or args.dir, answer))
            return 0 if outcome in ("started", "running") else 1
        if args.command in ("clear", "exit"):
            project = args.project or current_project()
            answer = _type_command(project, f"/{args.command}")
            outcome = answer.get("outcome", "?")
            print(describe(project, answer))
            return 0 if outcome == "typed" else 1
        text = args.text if args.text is not None else sys.stdin.read()
        receipts = send_to_project(args.project or current_project(), text, args.label)
        for target, receipt in receipts:
            print(describe(target, receipt))
    except PeerUnmeasured as exc:
        if args.command in ("session", "sender", "open", "clear", "exit"):
            print(f"UNMEASURED — {exc}")
            return 1
        print(f"NOT SENT — {exc}, so the other machine is unmeasured")
        return 1
    return 0 if all(r.get("outcome") in ("written", "duplicate") for _, r in receipts) else 1


if __name__ == "__main__":
    sys.exit(main())
