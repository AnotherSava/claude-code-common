# Claude Code cross-session messaging (agent ↔ agent)

Claude Code sessions can message each other natively. Documented at
`code.claude.com/docs/en/cross-session-messaging.md`. Everything in this file was verified on macOS against
2.1.238 and 2.1.251 on 2026-08-30, mostly by probing throwaway sessions rather than from the docs.

Before designing any agent-to-agent messaging scheme, check this first — a whole class of
keystroke-injection workarounds (typing into a terminal pane, reading the pane back to confirm) is
obsoleted by it.

## What it is

- `ListAgents` — lists reachable peers. A normal loaded tool.
- `SendMessage` — delivers plain text to one by name. **Deferred** (`shouldDefer:true`), so the model
  spends one `ToolSearch` before its first send. It is still discoverable: the name appears in the
  deferred list.
- `/list-agents` (alias `/peers`) shows the roster; `/status` shows this session's own inbox as
  `Peer address`; `/rename <name>` and `--name` / `-n` set the name.

The model sends on its own initiative when it judges the need, so a plain-language prompt is enough.
Verified: `Let wtbeta know that the schema migration finished` produced
`ListAgents` → `ToolSearch{select:SendMessage}` → `SendMessage{to:"wtbeta", ...}` with no tool named in
the prompt.

## Enablement — the version cliff that matters

The gate is a statsig flag with a **code default that changed between versions**:

```js
// 2.1.238
function eg(){if(V.CLAUDE_CODE_HARBOR_KITE)return!0;
  if(Wt()==="windows"&&!it("tengu_harbor_kite_win",!1))return!1; return it("tengu_harbor_kite",!1)}
// 2.1.251
function Yo(){let e=a.CLAUDE_CODE_HARBOR_KITE;if(e!==void 0)return Me(e);
  if(D()==="windows"&&!I("tengu_harbor_kite_win",!0))return!1; return I("tengu_harbor_kite",!0)}
```

`!1` → `!0`. Exported as `isCrossSessionMessagingEnabled`.

This interacts with privacy settings in a way that is easy to get backwards. With
`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` (also `DISABLE_TELEMETRY`, `DO_NOT_TRACK`), feature-flag
evaluation is off, so the **code default governs** — which means the feature was off on 2.1.238 and on
by default from 2.1.251, with no settings change either way. Per the docs, same-machine messaging with
flag fetching off needs **2.1.248+**; the general floor is 2.1.224 (macOS/Linux/WSL2) and 2.1.234
(native Windows).

Do not conclude "it's off" from `CLAUDE_CODE_HARBOR_KITE` being unset. The honest tell is
`messagingSocketPath` in the session record. Specifically **not** a tell: the existence of the
`cc-socks` directory — A/B tested, it is created unconditionally, gate or no gate.

## Session registry

Each session writes `<claude-config>/sessions/<pid>.json`:

```json
{"pid":80525,"sessionId":"…","cwd":"…","version":"2.1.251","peerProtocol":1,
 "peerFeatures":["notify_idle","reply_across_default_dirs","artifact_yield"],
 "kind":"interactive","entrypoint":"sdk-cli","pidDomain":"darwin",
 "messagingSocketPath":"/tmp/…/cc-socks/80525.sock",
 "name":"proj-89","nameSource":"derived","status":"idle"}
```

- `nameSource` is `derived` unless `--name`/`/rename` set it (`user`) or Claude Code named the session
  itself from its work (`auto`, seen 2026-10-04 on sessions called `verify-plan-archive-hook` and
  `agwinterm-sidebar-label-ownership`). **Derived names carry a random suffix that changes on every
  restart** (`landlord-4b` → `landlord-29`), so never persist one as an address — re-read the name each
  time.
- **A `user` or `auto` name no longer starts with the directory name**, so finding a project's session by
  `ListAgents` name prefix misses it. Match on the record's `cwd` instead. The dashboard already does
  that match, and `GET /api/agents` returns Claude Code's own `name` on a local row whenever exactly one
  live session backs it. `skills/shared/peer_relay.py session` is the client for it. That `name` is a
  different field from the row's `display_name`, which is the dashboard's own tab label and never a
  `SendMessage` address.
- `pidDomain` (`darwin`, `win32:<hostname>`, `darwin:<machineId>:<pidNs>`) exists to stop pid aliasing
  across machines or pid namespaces; a foreign-domain record is never treated as a local pid. It is
  evidence that this channel is **not** meant to stretch across machines.

## The socket

Path: `$XDG_RUNTIME_DIR || $CLAUDE_CODE_TMPDIR || /tmp` + `/cc-socks/<pid>.sock`, falling back to a
private `/tmp/cc-socks-<uid>` when the directory can't be accepted. Unix socket on macOS/Linux, **named
pipe on native Windows**.

On Windows the pipe is `\\.\pipe\LOCAL\cc-msg-<32 hex>` — verified on a real Windows session
2026-08-30. **Do not derive this format by reading the client's validator regex**, which was tried and
produced `\\.\pipe\cc-msg-<32 hex>`, missing the `LOCAL\` segment; the generator is constant-folded out
of the macOS build, so only the Windows machine can answer it. Read `messagingSocketPath` out of the
session record rather than constructing the path at all. Beside that record sits
`<pid>.<64 hex>.key`, the connection's auth token — which is why the `sessions/` directory must stay
outside any transcript-capture or log-collection scope.

Anything can write to it — one NDJSON frame, connection closed after:

```json
{"type":"user","uuid":"<uuid>","priority":"next",
 "message":{"role":"user","content":"…"}}
```

- `priority:"next"` queues; `"now"` interrupts — prefer `next`.
- Auth frame `{"type":"auth","token":"<CLAUDE_CODE_MESSAGING_TOKEN>"}` as the **first line**: optional
  on macOS/Linux, **required on native Windows** (the connection is dropped otherwise).
- The connection is closed if a complete line doesn't arrive within 30 s — build the payload first,
  then connect.
- An **idle** session starts a new turn on arrival; mid-turn the message is folded in between tool
  calls, so a running tool is never interrupted. A session with a dialog open defers until it closes.

Hooks and Bash commands get `CLAUDE_CODE_MESSAGING_SOCKET` and `CLAUDE_CODE_MESSAGING_TOKEN` exported,
before any hook runs including `SessionStart` — the clean way for a hook to post back into its own
session.

## A raw writer learns almost nothing — so it cannot claim delivery

If you write to the socket yourself (rather than calling `SendMessage`), you can distinguish exactly two
states. Probed on 2.1.251, macOS:

| probe | result |
|---|---|
| connect to a **dead** session's socket | `ECONNREFUSED` |
| connect to a **live** session's socket | succeeds |
| write a well-formed frame, then read | nothing, no EOF, until you time out |
| write unparseable bytes, then read for 12 s | nothing, no EOF |

*Nothing is listening* and *a listener accepted the bytes*. Parse success, auth, the receiver's admission
control (token bucket, identical-repeat window, queue cap) and the delivered / held / refused verdict are
**all invisible** — because drop receipts are sent as a **separate outbound connection back to the frame's
`from` address**, which a writer that binds no inbox of its own never receives.

So an integrator relaying messages must not report "delivered". The honest vocabulary is *written*, with
the caveat stated: the bytes were accepted, and the receiving agent's acceptance is not observable. A
receipt that says "delivered" for something only written is the classic can't-tell-success-from-never-ran
defect, and here it is guaranteed rather than occasional.

Two consequences worth planning around:

- **Windows is weaker still.** The auth line is required there and a connection whose first line is not
  valid auth is closed *silently*, so on Windows even "written" means only that bytes left you. If you
  cannot produce the key, refuse before connecting rather than write and report success.
- **`from` is the rate-limit key.** The receiver keys admission on `from:${from}` and falls back to
  `pid:${verifiedPeerPid}` only when `from` is `unknown`. A relay that omits `from` therefore collapses
  every message it ever forwards into **one** bucket and one dedupe slot, so one chatty sender starves
  the rest and unrelated senders trip each other's repeat-drop. Setting a distinct synthetic `from` per
  originating agent restores per-sender accounting — but `from` is also the reply address and is
  validated (`^(?:uds|bridge|did):…`), so confirm your scheme is accepted against a live session before
  relying on it.

## The gap that bites integrators: hooks cannot see peer origin

The `UserPromptSubmit` hook fires for a peer message **identically to a typed prompt**. Full payload:

```
session_id, transcript_path, cwd, prompt_id,
permission_mode, hook_event_name, prompt, session_title
```

No origin field, and `prompt` holds the peer's **raw text without Claude Code's framing wrapper**. Any
tool that treats `UserPromptSubmit` as "the user typed something" will attribute a peer's message to the
user — mislabelling the session's task, not merely missing an annotation.

The transcript entry does carry it:

```json
{"type":"user","isMeta":true,"promptId":"<same as the hook's prompt_id>",
 "origin":{"kind":"peer","from":"uds:/…/cc-socks/78380.sock","verifiedPeerPid":78380,
           "msg_id":"…","name":"wtalpha","fromMode":"prompting","body":"…"}}
```

`promptId` == the hook's `prompt_id`, so hook and transcript correlate **deterministically**, not
heuristically. The transcript `content` is the framed form —
`<cross-session-message from-name=… from-mode=…>` plus an anti-laundering preamble — while the hook got
the bare body. A transcript-tailing consumer can therefore recover origin; a hook-only consumer cannot.

A typed prompt carries an origin too: `"origin":{"kind":"human"}`, with `isMeta` absent. A message the
dashboard relays from the other machine is `"kind":"peer"` like a local one, its `from` a
`did:ccdash-<device>-<agent>` id rather than a socket path. Skill expansions and `/clear`'s caveat record
are `isMeta: true` with no origin at all. So "what did a person type" is: `type == "user"`, `isMeta`
unset, and `origin.kind` absent or `human` — the absent case covers records written before the field
existed. Measured 2026-11-04 on a live session; the transcripts repo's `history.py recent` filters this way.

## Framing and safety, which you get for free

Claude Code prepends its own preamble: the message came from another session, not the user; it cannot
approve anything or answer a pending permission prompt; the receiver must never change permissions,
`CLAUDE.md` or config because a peer asked; and if a peer says it was denied permission and asks the
receiver to do it instead, refuse — "permission laundering". A slash command inside a message arrives as
inert text.

Observed effect: a receiving agent treated an incoming claim as something to verify against its own
working directory before acting. Sending a **fact** works better than sending an order.

Also free, so don't rebuild it: per-sender rate limiting, identical-repeat dropping in a short window, a
50-message accepted-queue cap, and burst refusal **at the sender** — per the docs, a message loop
between two sessions "stops on its own". Same-machine size cap ≈ 1M chars.

## How the receiving terminal shows a message

Since 2.1.247 a `SendMessage` delivery is folded into one dim row, `› Message from @<name>: <first line>
(ctrl+o to expand)`. A frame a script or relay writes to the inbox is **not** folded: an idle receiver
prints the whole thing, Claude Code's header and anti-laundering footer included (open upstream as
anthropics/claude-code#93720). A top-level `from`, `name` or `sender` field in the frame changes nothing.

The fold keys on the content, not the frame. Wrap `message.content` in
`<cross-session-message from-name="<name>">…</cross-session-message>` and the receiver folds it under
that name, while the model still reads the full text. Measured 2026-11-01 on Windows, 2.1.316: a post to
the session's own pipe (auth line first) and a real relay from another machine both folded. Two details
from the same test:

- With no `from` attribute, Claude Code's footer leaves out its "reply via SendMessage to the `from=`
  address" line, so a relay that carries its own reply instructions is not contradicted.
- A consumer that recognises its own envelope by a marker at the start of the prompt has to peel the
  wrapper first. Leaving `from` out also keeps the wrapper apart from a genuine `SendMessage`, which
  always opens `<cross-session-message from="uds:…"`.

The behaviour is undocumented, so a release can drop it; the cost is only the fold.

No hook can rewrite the text instead: `UserPromptSubmit` can add context or block, and the recorded
prompt stays unchanged.

## Inbound policy

`crossSessionInbound` = `accept` | `hold` | `refuse`. Unset means **permission-mode class parity**:
bypass↔bypass and prompting↔prompting deliver; a mismatch is held for approval. `auto`, `acceptEdits`
and `dontAsk` all count as *prompting*. A held message raises an approval dialog in the receiving pane
(expiring per `dialogExpiry`, default 5 min), so a mismatched send costs the user an interruption.

Do not set `accept` casually to "make it work" — it permanently removes the consent gate that protects a
session running with weakened permissions. Under all-prompting sessions the default never holds
anything, so it buys nothing.

## Cross-machine

| Target | Route |
|---|---|
| Same machine | Per-session socket / named pipe, never through Anthropic servers |
| Another of your machines | **Through Anthropic servers**, over that machine's Remote Control connection |
| Claude Code on the web | Through Anthropic servers to the cloud session |

Needs Remote Control connected on both ends and a claude.ai sign-in as active auth (not an API key, not
Bedrock/Vertex/Foundry). `isolatePeerMachines: true` requires explicit approval before any message
leaves the machine. If the sender isn't itself connected, the message still goes but carries no reply
address.

There is **no** peer-to-peer or LAN path: zero `tailscale` strings in the bundle, and the listener is
AF_UNIX / named pipe only. Sessions in different containers, or WSL2 vs native Windows on one box,
cannot reach each other — different home directories, different socket types.

These machines do not use this route: `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` turns Remote Control
messaging off, so cross-machine messages go through the Claude Code Dashboard relay instead, sent with
`skills/shared/peer_relay.py` (see the `peer` skill).

### `no_such_session` does not mean the session is gone

Where a relay routes by **project id**, that id is derived per session and is not stable across a
restart. A session can come back under a different project id, and sends to the old address are
refused:

```json
{"outcome":"refused","reason":"no_such_session",
 "detail":"no live interactive session on this machine derives that project id",
 "observed":"refused before anything was written"}
```

The wording reads as "that session has ended" and is equally consistent with "that session is alive
under a different name". **Ask the relay what it can see rather than reasoning about it:** `/api/agents`
names every reachable target with its device, project and status, and the mismatch is then obvious.
Only that path answered — `/api/sessions`, `/api/targets` and `/api/devices` were all 404, so do not
go fishing for others.

**A session name and a project id are different identifiers, and the relay routes by the second.**
A reply posted with `from_agent` set to a `ListAgents` session name (`claude-b8`) has the peer's
answer refused `no_such_session`; the routable id is the project (`CHROME/claude`). The mistake is
invisible at send time, because `from_agent` is only the *reply* address: the outbound message is
written and receipted normally, and the failure surfaces one round trip later in the other agent's
transcript, where you cannot see it. `ListAgents` names are the address for
`SendMessage` on the same machine and are **not** interchangeable with the relay's, so derive the
relay's from the relay (`/api/agents`) rather than from the roster you already have on screen.
`peer_relay.py` builds the target from this clone's directory name and sends no `from_agent`, since
the local dashboard names the sender from the calling process and ignores one. The target holds
only while the peer's clone sits under the same name and derives the same id; on a
`no_such_session`, `/api/agents` is still the check.

Two more traps on the same route:

- **`refused before anything was written` is the useful half of the reply.** It says the failure was
  total, so nothing is half-delivered and a retry cannot duplicate. Read it before re-sending.
- **A transient timeout is not a dead relay.** Two POSTs and a plain `GET /` timed out at 8 s while
  the port was demonstrably listening; a retry seconds later answered in under a second. Do not
  conclude the transport is broken from a timeout — and do not "test" it with a ping, since a message
  costs the receiving session a real turn.

## Dead ends, so they aren't re-investigated

- `RemoteTrigger` — schedules **cloud** routines via the claude.ai CCR API (`/v1/code/triggers`).
  Cannot address a desktop session.
- `CLAUDE_CODE_HARBOR_KITE_CLOUD` — gates *listing* cloud/Remote Control sessions
  (`hasCloudPeerAccess`), not the transport. Needs firstParty provider + org UUID +
  `allow_remote_sessions`.
- "Teammate" — agent-team members inside one session; mailboxes are plain files under
  `<config>/teams/<team>/inboxes/<name>.json`. Not a cross-machine addressee.
- `notify_when_idle` — one-shot "tell me when that session next goes idle", **this machine only**,
  12-hour expiry.
- `claude --resume <id>` of a *live* session — refuses with `No conversation found`.
- MCP `notifications/message`, `resources/updated`, sampling — ignored or `-32601`; a server cannot
  start a turn in an idle session. MCP Channels reported "not currently available".
- Appending to a session's transcript `.jsonl` — no re-reader exists; it does nothing.

## Starting a session so it can be messaged

Measured 2026-08-31 on 2.1.251, macOS, in a scratch directory.

**There is no startup race.** A full interactive `claude` — global CLAUDE.md, 12 hook events, 6 plugins —
publishes its `<pid>.json` *with* `messagingSocketPath` **0.25 s after exec**. A frame written at 0.249 s
was not lost: Claude Code held it and released it at 0.383 s, logging *"Released 1 held cross-session
message to Claude's queue (permissions are prompting again)"*, and answered at 3.42 s. So spawn-then-write
needs no grace period, and MCP/plugin load gates none of it — the socket binds before the record is even
complete.

**The trust prompt is the real blocker, and it is unbounded.** A directory Claude Code has never been
trusted in stops at *"Is this a project you created or one you trust?"* **before** writing any registry
record — 180 s and 90 s of waiting produced no `<pid>.json`, no `messagingSocketPath`, no socket. The
record appeared 0.05 s after the prompt was answered. No timeout rescues this, so an unattended spawner
must *pre-check* rather than wait:

```
~/.claude.json → projects[<absolute path>].hasTrustDialogAccepted
```

**That flag is not read for the directory alone.** Measured on Claude Code 2.1.341 (Windows, 2026-12-23),
each folder with no index entry of its own, by starting `claude` in a detached tmux pane and reading the
screen:

| Folder | Prompted? |
|---|---|
| A git worktree of a trusted main checkout, under untrusted parents | no |
| A fresh `git init` folder under a trusted parent | yes, naming the repository |
| A plain folder under a trusted parent | no, also once its own entry read `false` |
| A plain folder under untrusted parents | yes |
| A worktree of an untrusted main checkout | yes, "This folder is part of the repository at …" |

So inside a git repository only the main checkout's own entry counts (a worktree is found through its
`.git` file's `gitdir:` and that directory's `commondir`), and outside one any trusted ancestor does. A
worktree that opens without a prompt gets **no** index entry written, so a spawner resolving a project name
against the index finds a worktree only through its main checkout's `.git/worktrees/*/gitdir`.

**`~/.claude.json`'s `projects` map is the only index of unlossy absolute paths — and it is not a project
list.** It accumulates every directory a session was ever run in. A real one held `C:\WINDOWS\system32`
(present, untrusted), the user's home, the projects root itself, and three directories that no longer
exist. Excellent as a *suggestion* source when you need to turn a name back into a path; never usable as
an allowlist.

**Two things silently produce no record at all**, both easy to hit from an automated spawner:

- A directory that has never been trusted (the trust prompt stops it first).
- `CLAUDE_CODE_CHILD_SESSION` inherited from a parent Claude Code process. Spawning from inside an agent's
  own process tree suppresses the pid file entirely — so a session launched by a hook, or by a tool call,
  is invisible to every reader in this document.

**Starting a session from an agent's Bash tool on Windows also inherits the agent's environment**, and a
new Windows Terminal tab carries it over. Observed 2026-09-25 staging three sessions with
`wt.exe -w new new-tab … cmd /k <launcher>.cmd` from Git Bash: the sessions started, took their prompts
and went to WORK, but no turn ever completed and their hooks did not report the end. Two relaunches
fixed it, so which variable was responsible was never isolated. What worked: a launcher `.cmd` that sets
`HOME=%USERPROFILE%` (Git Bash exports `/c/Users/<name>`) and clears `CLAUDECODE`, every `CLAUDE_CODE_*`
session variable, `CLAUDE_EFFORT`, `CLAUDE_PID`, `MSYSTEM` and `MSYS_NO_PATHCONV`; and running `wt.exe`
without an `MSYS_NO_PATHCONV=1` prefix, which otherwise rides into the tab. Without that prefix Git Bash
rewrites a bare `/k` into a drive path (`K:/`), so write it `cmd //k`.

A session given a pty but no *visible* terminal still writes `kind: "interactive"`. With Claude Code's
agent view enabled, `claude --bg` publishes an inbox too but under a different `kind`, which any reader
filtering on `interactive` will drop; this dotfiles repo's `settings.json` disables agent view ([claude-code-agent-view-settings.md](claude-code-agent-view-settings.md)).

## Related

- `claude-code-integration.md` — hook payloads, transcript entry types, state classification.
- `agterm.md` — the keystroke-typing approach this supersedes for Claude ↔ Claude.
- The `peer` skill — how to find, message and route work to a session on either machine, and
  `skills/shared/peer_relay.py`, the one client for the dashboard relay. [[peer_messaging]] — when a
  message is worth sending.
