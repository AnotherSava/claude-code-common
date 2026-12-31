# Integrating with Claude Code

Reference for projects that report Claude Code session state, tail its transcripts, or otherwise observe session lifecycle. Covers the three integration surfaces, hook payload schema, transcript JSONL layout, and common gotchas.

> **Writing a hook rather than consuming one? Use the `hooks` skill** (`~/.claude/skills/hooks/`).
> It owns the authoring guidance — event and matcher choice, the narrowing ladder, measured
> per-invocation costs, the never-raise contract — and its `references/` carry the event catalog
> and payload schema in current form. This file's job is the *consuming* side: classifying session
> state, reading transcripts, and what hooks cannot observe. Its hook-authoring sections predate
> the skill and are slated to move there; where the two disagree, the skill is newer.

## Three integration surfaces

1. **Hooks** (primary) — lifecycle events run in the Claude Code harness. Deterministic, fire-and-forget, no impact on Claude's context window.
2. **MCP tools** (secondary) — for mid-response state that Claude can voluntarily report (e.g. `thinking`, `error`). Spawned per session as stdio children.
3. **Transcript tailing** (tertiary) — for filling gaps between hook events: long tool loops, resumption after permission prompt, intermediate reasoning.

A hook-primary design beats an MCP-primary one for routine cases: hooks don't require Claude to remember to call a tool, don't cost turn context, and fire deterministically.

## Hook events

Configure in `~/.claude/settings.json`:

```json
{
  "hooks": {
    "<EventName>": [
      { "hooks": [ { "type": "command", "async": true,
          "command": "python /path/to/script.py <arg>" } ] }
    ]
  }
}
```

Always pass `async: true` so the hook POST doesn't block Claude's turn.

| Event | When it fires | Naive status mapping |
|---|---|---|
| `SessionStart` | Session begins — source field distinguishes `startup` / `resume` / `clear` / `compact` | `idle` |
| `UserPromptSubmit` | User submits a prompt | `working` |
| `Notification` | Claude requests permission, fires an idle prompt, or sends a desktop notification | `awaiting` |
| `Stop` | Claude finishes the current response (one turn, not one task) | `done` — but see "Done vs awaiting" |
| `SessionEnd` | Session exits (`/exit` or window close) | `clear` (remove row) |
| `PostToolUse` (matcher: `ExitPlanMode`) | User approved a plan | trigger plan-archival side effects |

Also worth knowing about: `PreToolUse` (needed for user-gating tools like `AskUserQuestion` / `ExitPlanMode` — see "User-gating tools in the transcript") and `SubagentStop` (rarely needed).

## Hook stdin payload

Each hook receives a JSON payload on stdin. Common fields:

- `session_id` — UUID string, stable for the lifetime of one Claude Code session. **Not** preserved across `/clear` — that mints a new session_id and a new transcript file (verified: the transcript rotated `83a08d40….jsonl` → `62af8740….jsonl` on `/clear`). `/compact` may preserve it, but don't assume — check `transcript_path`.
- `transcript_path` — absolute path to the session's JSONL transcript.
- `cwd` — the Claude Code process's **live** working directory. It is the project root at launch but **changes mid-session** when the agent `cd`s into a subdirectory (verified: one session's events reported the project root, then `<root>/data`, then `<root>/data/_rt_inspect`). Do NOT derive a stable row/identity from `cwd` alone — a single conversation will fragment across multiple ids. Key identity on `session_id`; if you want a readable name, derive it from cwd only on the first event and lock it for the rest of the session. Note the transcript's folder is the mangled **session-start** cwd and stays put across `cd`, so it is not a source for the live cwd but is a stable session anchor.
- `prompt` — present only on `UserPromptSubmit`.
- `message` — present on `Notification` (the notification text).
- `notification_type` — present on `Notification`: `permission_prompt`, `idle_prompt`, `plan_approval`, or other attention signals. **Critical for state classification** (see next section).
- `source` — present on `SessionStart`: one of `startup`, `resume`, `clear`, `compact`.
- `reason` — present on `SessionEnd`.
- `tool_input`, `tool_response` — present on `PreToolUse` / `PostToolUse` hooks.

**Race to be aware of:** on `SessionStart` the transcript file may not exist yet — Claude Code creates it lazily when the first conversational entry is written. Treat `ENOENT` on `transcript_path` as a benign log-only event. The next hook call (`UserPromptSubmit`) will arrive after the file exists.

**Use `payload.prompt` verbatim for chat-history capture.** If you also derive a cleaned single-line label for a status/dashboard row (newlines→spaces, terminal-chrome stripped), keep that label SEPARATE from the message you persist for a multi-line history view. Using the cleaned label as the history entry text collapses all paragraph structure and code blocks into one run-on line.

### UTF-8 stdin on Windows

Claude Code sends JSON payloads as UTF-8 bytes, but Python on Windows decodes stdin with the system codepage (e.g. cp1251), mangling non-ASCII chars (emoji, `⎿`, CJK) into mojibake *before* your hook's logic runs. Content-layer sanitizers won't catch it because the original character is already gone. Fix at the top of the script:

```python
sys.stdin.reconfigure(encoding='utf-8', errors='replace')
```

Or read raw bytes: `json.loads(sys.stdin.buffer.read().decode('utf-8'))`.

Diagnostic: three Cyrillic chars like `вЋї` in your output are usually the UTF-8 bytes of a single Unicode char (`E2 8E BF` = `⎿` U+23BF) decoded as cp1251. If you see them, suspect stdin encoding — not missing sanitization.

### Python via Bash-tool heredocs on Windows

Two gotchas when running `python <<'EOF' … EOF` through the Bash tool on Windows:

- **UTF-8 stdout.** Printing chars outside the system codepage (box-drawing `│┌┬`, arrows `→`) raises `UnicodeEncodeError: 'charmap' codec can't encode` because stdout encodes as cp1251. Fix at the top of the script: `sys.stdout.reconfigure(encoding="utf-8")`.
- **Backslash stripping.** Even inside a single-quoted heredoc (`<<'EOF'`), a `\\` in the script body reaches Python as a single `\` — valid escapes like `\a`/`\t` then corrupt string literals, and Python emits `SyntaxWarning: invalid escape sequence` for the rest (that warning is the tell). Build literal backslashes via `chr(92)` instead of escaping.

## Classifying session state: done vs awaiting vs idle

The single most common integration mistake is treating `Stop` as "Claude completed the request." It doesn't — `Stop` fires at the end of **every assistant turn**, which includes:

1. Claude finished the whole task.
2. Claude asked the user a clarifying question and is waiting for an answer.
3. Claude reported partial progress ("done with step 3 of 5, continuing...") before the next turn begins automatically via tool results.

Case 3 is rare because `Stop` only fires when the current turn has no pending tool calls — if Claude is mid-tool-chain, the model keeps going and `Stop` is suppressed. But cases 1 and 2 are indistinguishable from the `Stop` payload alone. `stop_reason` in the transcript is `end_turn` for both.

### Three distinct "not working" states

A useful state enum separates:

- **`idle`** — session is present, nothing is happening. Baseline after `SessionStart`, or after a long quiet period with no active request. The user isn't blocked, Claude isn't blocked.
- **`done`** — Claude finished a piece of work and there's no pending user action. Use for "task complete, report delivered."
- **`awaiting`** — Claude is specifically blocked on user input. Asked a question, needs tool approval, waiting for plan approval. The user is the one who needs to act.

The naive single-`idle`-bucket approach conflates "session is dormant" with "user is blocking the session," which hides the signal you most want to see ("something needs me").

### The `?`-heuristic

Since the hook payload doesn't carry a "done vs awaiting" flag, read the last assistant text block from the transcript and classify on whether it ends with `?`:

```python
def last_assistant_ends_with_question(transcript_path: str) -> bool:
    last_text = ""
    with open(transcript_path, "r", encoding="utf-8") as f:
        for line in f:
            msg = json.loads(line).get("message", {})
            if msg.get("role") != "assistant":
                continue
            content = msg.get("content", "")
            if isinstance(content, str) and content.strip():
                last_text = content.strip()
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text" and block.get("text", "").strip():
                        last_text = block["text"].strip()
    return last_text.endswith("?")
```

Reference implementation: the Tauri dashboard classifies in Rust, at `src-tauri/src/adapters/claude.rs` — `classify`, `classify_stop` and `classify_detailed`, with `QuestionRules::from_config` carrying the benign-closers list. Its `integrations/claude_hook.py` is only the hook entry point: it resolves the server URL, walks the process ancestry for the owning console, and POSTs the payload. Nothing in the Python file decides a state, so read the Rust when you want the heuristic as actually shipped — it is several mitigations ahead of the Python sketches in this section.

Accuracy is ~80–90% in practice. Known misses:
- "Anything else?" at the end of a true completion → false `awaiting`.
- "Here's the answer." at the end of a response that implicitly asks for direction → false `done`.

Both misses are symmetric and non-catastrophic — the dashboard row briefly shows the wrong state until the next turn corrects it. For higher stakes (archiving a plan file, sending a notification) either accept the ~10% failure rate or add an explicit marker from Claude.

**Mitigation: configurable benign-closers list.** For the common false-positives ("What's next?", "Anything else?"), let users supply a list of closing questions that should be treated as `done` instead of `awaiting`. Match case-insensitively at the end of the last assistant text. Trades off some recall — actual blocking questions that happen to match a closer slip through — but eliminates the chronic false-positive on Claude's standard conversational ending.

```python
def last_assistant_ends_with_question(transcript_path, benign_closers=()) -> bool:
    # ...walk transcript to get last_text...
    if not last_text.endswith("?"):
        return False
    lower = last_text.lower()
    return not any(lower.endswith(c.lower()) for c in benign_closers)
```

**Mitigation: trailing option lists.** Claude often appends a parenthetical option list like `"Save these? (all / numbers / none)"`. The `?` is mid-string, so `endswith("?")` returns false and the turn is mis-classified as `done`. A parenthetical is the common instance of a wider fault: **anything at all after the question mark defeats the check**, and a session configured to append a fixed marker to every reply defeats it on every turn rather than occasionally. The dashboard already handles its own case — `classify_stop` takes a `marker_template`, runs `strip_response_marker` before any heuristic, and is covered by `classify_stop_strips_trailing_marker_before_question_detection` over a question, a statement and a marker-only message. That strip is template-bound, so it clears the canary the dashboard injects and nothing else: a marker of a different shape still terminates the text and the turn still reads as `done`. Match the trailing string where you know it; where you do not, treat a classifier built on this heuristic as advisory and never hang an irreversible action off it. Strip one trailing `(...)` group when (a) the trimmed text ends with `)` and (b) the substring before the matching `(` ends with `?`, then re-check. Round brackets only — don't peel `[...]` / `{...}` since they may carry unrelated content. The benign-closers comparison should run on the stripped text too, so `"What's next? (continue / stop)"` is still recognized as a benign closer.

```python
def strip_trailing_options(text: str) -> str:
    trimmed = text.rstrip()
    if trimmed.endswith(")"):
        open_idx = trimmed.rfind("(")
        if open_idx >= 0:
            before = trimmed[:open_idx].rstrip()
            if before.endswith("?"):
                return before
    return trimmed
```

### Recommended classification by hook

| Hook (arg to script) | Payload signal | Emitted state | Label (if any) |
|---|---|---|---|
| `SessionStart` | — | `idle` | (preserve) |
| `UserPromptSubmit` | `prompt` | `working` | prompt with whitespace flattened; the renderer ellipsizes via CSS |
| `Stop` | last assistant ends with `?` | `awaiting` | "has a question" |
| `Stop` | last assistant does not end with `?` | `done` | (preserve) |
| `Notification` | `notification_type == "permission_prompt"` | `awaiting` | `"needs approval: <tool>"` (parse tool name from message) |
| `Notification` | `notification_type == "plan_approval"` | `awaiting` | "plan approval" |
| `Notification` | `notification_type == "idle_prompt"` + `?` | `awaiting` | "has a question" |
| `Notification` | `notification_type == "idle_prompt"` + no `?` | `done` | (preserve) |
| `Notification` | any other `notification_type` | `awaiting` | `message` |
| `SessionEnd` | — | `clear` | — |
| `PreToolUse` (matcher: `AskUserQuestion`) | `tool_name == "AskUserQuestion"` | `awaiting` | "has a question" |
| `PreToolUse` (matcher: `ExitPlanMode`) | `tool_name == "ExitPlanMode"` | `awaiting` | "plan approval" |

### Notification debouncing

`idle_prompt` fires after Claude Code's internal idle timeout (typically ~60s). If you want to suppress transient idle states (user alt-tabbed, came back seconds later), either (a) sleep for a grace period and check whether the session transcript mtime changed in the meantime — if it did, the user re-engaged and you skip the notification; or (b) have the host app already track a per-session `state_entered_at` timestamp and gate notifications on `now - state_entered_at >= threshold`, which sidesteps the mtime race entirely. The tauri-dashboard takes approach (b) — see `src-tauri/src/notifications.rs` and `src-tauri/src/state.rs`.

This matters for loud channels (Telegram, SMS, desktop push). For silent UI state updates (a dashboard row color change) the debounce is optional.

## What hooks don't observe

Some session states produce no hook events at all — plan your integration around these gaps rather than expecting reliable signals:

- **User pressed ESC mid-response** (before Claude Code 2.1.335, which added the `Interrupt` event described under the hook event set below). Claude Code aborts the turn but fires no `Stop`, no `Notification`, no `SessionEnd`. A row that was `working` when the user cancelled stays `working` until the next deliberate input. The transcript signal depends on *how far the turn got* (verified across 38 transcripts, CC 2.1.167):
  - **Cancel of active work** (a tool was running, or text was generating) **does** leave a direct signal: a `user`-role text entry `[Request interrupted by user]` (variant `[Request interrupted by user for tool use]`). No hook, but a watcher tailing the transcript detects it immediately and can demote the row. Caveat: it's a normal `user` text entry, so a classifier that reads "newest user text = working" will *re-promote* it — special-case the marker to mean "turn ended", not "working".
  - **Instant cancel** (Esc before the model emits anything) leaves **nothing** — no marker, no assistant entry, no hook. Genuinely signal-less; recover via the next-`UserPromptSubmit` boundary (recovery path 3), or by reading the terminal screen (Windows — see `windows-console-screen-read.md`). To tell working from idle on screen, the busy anchor is the footer `esc to interrupt`; the *idle* anchor must be the input-box `─` border, **not** `? for shortcuts` — that hint is absent in auto-accept mode, whose idle footer is `⏵⏵ auto mode on · … · ↓ to manage`.
- **Extended thinking (silent pondering).** During long thinking blocks (the "✢ Pondering… 3m 37s" UI state), Claude Code does not write incremental thinking content to the transcript — the file is quiet for the entire duration. Transcript mtime is useless as a liveness signal here, and a naive "no activity for N seconds → stuck" timer will false-positive on legitimately thinking sessions.
- **A `!` shell command typed in the composer.** It fires no hook at all, yet Claude Code sets the session's registry record (`<claude-config>/sessions/<pid>.json`) to `status: busy`, stamping `statusUpdatedAt`, for as long as the command runs. The transcript gets the `<bash-input>` user entry *timestamped at the start* but written only together with its `<bash-stdout>`/`<bash-stderr>` entry once the command finishes, whereas a typed prompt is written immediately (measured ~86ms after the busy stamp, 2026-11-11). So "registry busy, and no user or assistant entry in the transcript since the busy stamp" identifies a running `!` command; an observer restarted mid-command (a `!deploy` of the observer itself) otherwise sees busy with nothing to explain it.
- **Window resize / focus changes / tab switches.** None of these touch the hook pipeline. Observe from outside Claude Code if you care.

Recovery paths, in order of reliability:

1. **Watch the transcript for the `[Request interrupted by user]` marker.** Fires immediately on a cancel of *active* work (covers the common case), cross-platform, no waiting. Misses only the instant-cancel-of-nothing case.
2. **Wait for the next deliberate hook event** (`UserPromptSubmit`, `Notification: idle_prompt` after Claude Code's ~60s idle timeout, or `SessionEnd`). Simplest, and the only event-driven recovery for an instant cancel.
3. **Treat any `UserPromptSubmit` arriving while the row is still `working` as a task boundary.** A second UPS without an intervening `Stop`/`Notification` is essentially always a cancellation: a normal turn always emits `Stop` before user input can land, and the input box is locked otherwise. So the second UPS *itself* is the missing cancellation signal — re-capture the original prompt, reset the working timer, treat as a fresh task. Approval cycles are unaffected because they go `working → awaiting → working` (the `Notification` / `Stop` fires before the user types), so `awaiting → working` remains the only "into working" transition that's NOT a task boundary.
4. **Expose a manual dismiss in the UI** for stuck rows.
5. **Ask Claude to emit via MCP** at key moments. Expensive in context tokens; rarely worth it for state reporting.

Avoid:

- **Staleness timeouts** (revert to idle after N seconds of no activity). False-triggers during silent thinking and long tool runs that happen not to write intermediate tool_results. Tried and reverted.
- **Polling the Claude Code process**. Racy and OS-specific.

## Hook event set (v2.1.169) and slash-command timing

~30 configurable hook events exist — far beyond the lifecycle basics (verified against the v2.1.169 binary string table + the official reference, https://code.claude.com/docs/en/hooks). Beyond `SessionStart/End, UserPromptSubmit, PreToolUse, PostToolUse, Notification, Stop, SubagentStop, PreCompact`: also `UserPromptExpansion, PermissionRequest, PermissionDenied, PostToolUseFailure, PostToolBatch, MessageDisplay, SubagentStart, TaskCreated, TaskCompleted, StopFailure, PostCompact, Elicitation, ElicitationResult, Setup, InstructionsLoaded, ConfigChange, CwdChanged, FileChanged, WorktreeCreate, WorktreeRemove` (+ `TeammateIdle`). Claude Code 2.1.335 added `Interrupt`, per the Tauri dashboard's `integrations/claude_hook.py`.

**Slash-command launch ordering** (empirically measured by logging hooks during a heavy `/commit`):

1. `UserPromptExpansion` fires the **instant** the command is invoked — *before* the command's `!` context-gathering. Payload: `expansion_type: "slash_command"`, `command_name`, `command_args`, `command_source`, `prompt: "/commit"`, plus the usual `session_id`/`cwd`/`transcript_path`. Matchable by command name.
2. ~15–20 s of `!` context-gathering (heavy skills), during which the terminal shows `esc to interrupt` but **no hook fires**.
3. `UserPromptSubmit` (its `prompt` is the literal `/commit`, **not** the expanded body).
4. `PreToolUse(Bash)` for the first tool *inside* the skill body.

So `UserPromptExpansion` is the early "work started" signal; `UserPromptSubmit` lags it badly for slash commands. The `!` gathering commands do **not** fire `PreToolUse`.

**`Interrupt`** (Claude Code 2.1.335 and later) fires on a turn stopped by Esc, a permission denial or a rewind, none of which fires a `Stop`, `Notification` or `StopFailure`. The source is the Tauri dashboard's `integrations/claude_hook.py`, which this repo's `claude/settings.json` wires to the event; it was not read from the binary here. Whether it also fires on an instant cancel, before the model emits anything, is not recorded. Before 2.1.335 (confirmed v2.1.169) an Esc-cancel fired no hook at all, and only the transcript `[Request interrupted by user]` marker or terminal-screen reading detected it.

**`StopFailure`** fires when a turn ends on an API error (a normal `Stop` does **not** fire then, so a Stop-keyed tracker sits stuck until the next prompt). Matcher values: `rate_limit, overloaded, authentication_failed, oauth_org_not_allowed, billing_error, invalid_request, model_not_found, server_error, max_output_tokens, unknown`.

**`StopFailure` cannot block, so it cannot drive an auto-retry.** It sits in the group whose output only reaches the user as stderr (with `InstructionsLoaded`, `MessageDisplay`, `PermissionDenied`) — the turn has already ended, so there is nothing left to block. It is also command-only: unsupported for the `http`, `prompt` and `agent` hook types. Good for logging, notification and alerting; useless for control flow. The event is still undocumented (anthropics/claude-code#35620), so capture the real payload with a throwaway stdin-dumping hook rather than building against a guess.

This matters most for `API Error: Connection closed mid-response. The response above may be incomplete.` **Claude Code already retries that itself — but only when the drop lands before any block completes.** Once a text block or tool call has finished it deliberately keeps the output and stops, so a completed tool call is never re-run. The retry logic arrived in v2.1.198 (backoff on transient errors like `ECONNRESET`) and v2.1.214 (drop connection pooling after a stale-connection error); before v2.1.198 the turn just died. Documented recovery for the non-retried half is to reply **`continue`**, which resumes from the last completed block — better than `retry`, which reads as a fresh instruction and can redo finished work.

Consequence for instruction files: a CLAUDE.md rule telling *Claude* to retry its own dropped turn can never fire, because by then the turn is over and the model is not running. The transcript does record it (`type: "assistant"`, `isApiErrorMessage: true`, `error: "server_error"`), so a watcher can detect and report it — it just cannot resume it. Only the subagent/workflow-agent case is retryable by the model, since those deaths come back as tool results.

**Other useful events:** `PreCompact`/`PostCompact` (matcher `manual`/`auto`) for compaction boundaries; `PermissionRequest` (carries `tool_name`) for permission dialogs and `PermissionDenied` for auto-mode classifier denials only (see Subagent permission prompts below); `Elicitation`/`ElicitationResult` for MCP user-input prompts; `SubagentStart`/`SubagentStop` (carry `agent_type`) for subagent activity; `SessionStart.source ∈ {startup, resume, clear, compact}`.

## User-gating tools in the transcript

Two built-in tools pause the turn on the user:

- `AskUserQuestion` — interactive UI prompt with selectable options.
- `ExitPlanMode` — plan acceptance gate.

The call's `tool_use` line reaches the JSONL transcript while the prompt is still on screen, and its `tool_result` follows only when the user answers; gaps of tens of minutes are ordinary. Across 160 `AskUserQuestion` calls on 2.1.235–2.1.283 every one wrote its `tool_result`, and nothing conversational was written between the call and its result. An Esc on the prompt writes the `tool_result` with `is_error` and, 1–7 ms later, `[Request interrupted by user for tool use]`, and fires no hook.

Implications:
- Nothing in the transcript marks the call as waiting on the user, so `PreToolUse`, which runs before Claude Code renders the prompt, is the only timely signal that one is on screen.
- A watcher that reads a trailing `tool_use` as "the agent is working" must exclude these tools until their `tool_result` lands; counting one as activity flips a row showing the question back to working within about a second of `PreToolUse`.
- The Esc pair is the only record that a prompt was dismissed, so a watcher reverting cancelled turns has to accept a row blocked on the prompt, not only a working one.

The naive install — `PreToolUse` without a matcher — fires for every tool call and forks the hook script per call. Use a regex matcher to scope it:

```json
"PreToolUse": [
  { "matcher": "^(AskUserQuestion|ExitPlanMode)$",
    "hooks": [ { "type": "command", "async": true,
        "command": "python /path/to/your-hook.py awaiting" } ] }
]
```

`PostToolUse` for the same tools usually doesn't need to be wired — once the user answers, the watcher sees the now-flushed `tool_result` and reverts to `working`; a later `Stop` carries the row to `done`.

## Subagent permission prompts

A subagent — a Task agent or a workflow's agent — raises tool-permission dialogs of its own, and they reach the **main** session's hooks. Treating one like the main agent's leaves a stale "blocked" state: the dialog closes, often by timing out, and no hook says so. Verified against the 2.1.281 binary and live transcripts, 2026-09-25.

**Which events say a subagent sent them.** One builder assembles every hook's input and sets `agent_id` from the calling tool's context, so the field is present only where a tool context exists:

- **`PermissionRequest` and `PreToolUse`** carry the subagent's `agent_id` (and `agent_type`); the main agent's carry none.
- **`Notification`, `Elicitation`/`ElicitationResult` and `PreCompact`** never carry it. A subagent's instance of these is indistinguishable from the main agent's, so an absent `agent_id` identifies the main agent only on the first two events.
- **`SubagentStop`** carries `agent_id` and `agent_transcript_path`, and fires for workflow agents too.

**Nothing in the hook stream reports the dialog closing.** Pick the release signal from this list, not by assumption:

- `PostToolUse` fires only after an *approved* call finishes; a denied, rejected or timed-out call never reaches it or `PostToolUseFailure`.
- `PermissionDenied` fires only when the auto-mode classifier denies a call — a denial that never showed a dialog.
- `Notification[permission_prompt]` follows the `PermissionRequest` 5–30s later while the dialog is still up (547 of 547 in one log), names no tool reliably, and sends nothing when the dialog closes.
- The authoritative record is the gated call's `tool_result` in the subagent's own transcript, written for approval-then-run, user rejection, timeout and abort alike: `<main transcript minus .jsonl>/subagents/agent-<agent_id>.jsonl`, or `.../subagents/workflows/<run>/agent-<agent_id>.jsonl` for a workflow's agents. The main transcript stays quiet throughout, so a watcher tailing only it never sees the outcome.

`PermissionRequest` input is `{tool_name, tool_input, permission_suggestions?, mcp_server?}` with **no `tool_use_id`**, so match the gated call in that transcript by tool name and input and by when it was issued. Once a turn has ended, a background agent's dialog usually has nobody to answer it: Claude Code's built-in dangerous-`rm` check, for one, denies it after 120s with an `is_error` result.

Reference implementation: the Tauri dashboard's `subagent_gate.rs`, which overlays the block on the row's own state and releases it on that `tool_result`, on `SubagentStop`, or on a main `Stop` with no background work from the same session.

To settle a hook schema question yourself, read it out of the binary: `grep -a -o 'hook_event_name:A("PermissionRequest").\{0,300\}' claude.exe` prints the event's input schema, and grepping for the event name with `hook_event_name:"` shows which call sites build it. The same works for any behaviour, but search for the code's shape, not a bare message: the first hits for a log string such as `Restarting sleep inhibitor` sit in the binary's string table, surrounded by other constants and no code, which is easy to misread as a binary with no readable source. Matching the call, `("Restarting sleep inhibitor` with the paren, or a method call such as `this.spawnInhibitor()`, lands in the class itself (measured 2026-09-26 on the Windows npm build, 2.1.283).

**On 2.1.358 these code-shape searches match nothing.** Checked 2026-12-30 on the Windows npm build: `hook_event_name:A("PermissionRequest")`, `hook_event_name:"`, `("Restarting sleep inhibitor` and `this.spawnInhibitor()` each return zero matches, while the bare string `Restarting sleep inhibitor` is still there once. On that build an empty result is no evidence that a behaviour is absent. The description strings of hook fields are still readable, such as the one saying `MessageDisplay` output replaces the delta on screen, but not the code or schema around them. Settle the question by observing it, such as with a hook that logs its input.

Three things make a reading from one binary a claim about only that binary, and each is silent:

- **Count the call sites; do not stop at the first.** A `find`-style search returns one offset, and a schema is routinely built in more than one place. `UserPromptSubmit` has exactly two builders that differ only in their bindings — `prompt:r` with the session's own id, `prompt:e` with `r.session.id` — so a fix or a defect found at one says nothing about the other. Loop the search to exhaustion and report the count.
- **A minified binding is not portable between builds.** Quoting `prompt:M.prompt,source:M.source` as evidence reads like a stable literal and is not: the same construct is `prompt:B.prompt,source:B.source` one release later, so the quote returns zero matches on the newer binary and the claim looks refuted. Match the shape with a pattern over the identifier, and if a literal must be quoted, say which build it came from.
- **The two machines are usually on different versions**, and the newer one is not necessarily the one you are typing on. The install shapes differ too: a native Mach-O under `~/.local/share/claude/versions/<ver>` here, an npm `bin/claude.exe` under `%APPDATA%/npm/node_modules/@anthropic-ai/claude-code/` on the Windows box. Measured 2026-09-30: 2.1.251 against 2.1.285, a 34-release gap, and a finding written up from the older one alone had to be amended after publication.

## Hook matchers scope by tool name; `if` scopes by argument

The `matcher` is tested against the **tool name** (`Bash`, `Edit`, a regex over names). Argument-level
scoping is the separate per-hook `if` field, in permission-rule syntax — and it **is** honoured, which
corrects an earlier note here that called it silently ignored:

```json
{ "matcher": "^Write$",
  "hooks": [ { "type": "command",
      "if": "Write(//**/SKILL.md)",
      "command": "python \"$HOME/.claude/hooks/skill-tracked.py\"" } ] }
```

Verified 2026-08-17 in both directions, using a sentinel file appended to by the hook command: writing
a `SKILL.md` fired it; writing any other file left the sentinel untouched — so `if` stops the process
from spawning at all, rather than merely suppressing its output.

**The pattern must be root-anchored, and a wrong one fails silently.** `Write(**/SKILL.md)` matched
*nothing*, so the hook never ran even for `SKILL.md` — it looked configured and was dead. Absolute
patterns anchor with `//`, the same form `permissions.allow` uses (`Read(//c/Users/<user>/**)`).
Always test the **positive** case after adding an `if`: a hook that never fires passes any negative
test, so "it didn't run on an unrelated file" proves nothing on its own.

This is worth getting right because the per-call cost is real. On Windows a `python3` hook is ~200ms
of interpreter startup **before** the script can read its stdin and bail — paid on every matched call.
Measured on a `^(Write|Edit)$` matcher: ~198ms per non-matching call with an in-script early-out,
versus 0 with `if`. An early-out inside the script cannot recover that, because the process has
already started; only `if` can.

The 2026-08-06 observation behind the old claim — a `Bash` hook with `"if": "Bash(doppler *)"` firing
on a command beginning `cd <repo> && …` — is more likely Claude Code splitting the compound command
and matching its `doppler` sub-command than the key being ignored. Not re-tested; treat Bash-rule
semantics over `&&` as unverified.

A hook needing finer discrimination than `if` offers still reads `tool_input` from its stdin payload
and decides for itself, exiting 0 silently otherwise. Consequences worth designing around:

- Without `if`, the hook process is forked for **every** call to the matched tool, so put the cheap early-out at the top.
- Self-filtering matches the whole argument blob, not the command verb — a script grepping for `doppler` also fires on `cd repo && ls doppler-guard.py`. Anchor the pattern (e.g. to the start of the command) when incidental mentions would be noise.
- **A `SessionStart` hook's `additionalContext` waits for the user's first prompt.** It is added to the context and nothing acts on it until a turn starts, so a freshly opened session told to ask its user something sits idle until the user types. Measured 2026-11-29 with the dashboard's leftover-process question. To make a session act as soon as it starts, write a message into its inbox (`messagingSocketPath` in its `~/.claude/sessions/<pid>.json`) once that record exists; a delivered message starts a turn by itself.
- **An injected `additionalContext` is written into the transcript**, so the hook's own reminder text becomes a permanent false positive for any later search on its keywords. Grepping `~/.claude/projects/**/*.jsonl` for `doppler` matched 915 files once the guard hook was live — nearly all of them the injected reminder, not a real Doppler session. Frequency counts over transcripts are meaningless for any term a hook injects; search for a distinctive phrase the *hook* never emits (an error string, a flag) instead.

## `/clear` fires SessionEnd → SessionStart with a new transcript

Typing `/clear` in Claude Code is two sequential hook invocations, ~30ms apart:

1. `SessionEnd` with the **old** `transcript_path` and `session_id`.
2. `SessionStart` (`source: "clear"`) with a **new** `transcript_path` and a **new** `session_id`. The old JSONL is left intact; a new one is created.

`cwd` is unchanged across the pair, so any row identity derived from `cwd` (rather than `session_id`) is stable. But anything keyed off `session_id` or `transcript_path` — file watchers, in-memory dialog buffers, accumulated counters — is wiped between the two events.

**Implication:** if you need to carry state across `/clear` (visual separator in a history view, accumulated stats, "session N of M"), do the work in the **`SessionEnd`** hook handler. By the time `SessionStart` arrives, the cleanup has already run — there's no opportunity to look back at the previous session's state from inside `SessionStart`. Persist what you need to disk during `SessionEnd` so `SessionStart`'s restore path can pick it up.

`/compact` follows the same shape (`SessionEnd` → `SessionStart` with `source: "compact"`), but the transcript filename may or may not rotate depending on Claude Code version — don't assume, check `transcript_path`.

## Mid-turn user interrupts

When a user sends a message while Claude is still working (mid-turn), **no hook fires**. There is no `UserInterrupt` hook ([feature request #9516](https://github.com/anthropics/claude-code/issues/9516)). The message appears in the JSONL transcript only. Verified shape (Claude Code 2.1.152, across 53 transcripts):

```
{"type": "queue-operation", "operation": "enqueue", "content": "update commit skill", ...}
{"type": "queue-operation", "operation": "remove", ...}
{"type": "attachment", "attachment": {"type": "queued_command", "prompt": "update commit skill", "commandMode": "prompt"}, ...}
```

The text lives in **two** places, **neither of which is a top-level `prompt` field**. (An earlier version of this note claimed top-level `prompt` on both entry types and a `subtype` key on `queue-operation` — both wrong. Code written against that shape silently captured nothing, because `prompt` and `subtype` are never present.) The real layout:
- `queue-operation` with `operation: "enqueue"` → queued text in **`content`** (the `remove` entry has no text).
- `attachment` with `attachment.type == "queued_command"` → text in **`attachment.prompt`** (nested under `attachment`, not top-level).

The interrupt is NOT a `type: "user"` entry with text content. A watcher that only processes `user` and `assistant` entries misses it. To capture it: on `attachment` entries, gate on `attachment.type == "queued_command"` and read `attachment.prompt`.

**Filter system-injected prompts.** `queued_command` is also used for non-user input: a background-task completion notice arrives as `commandMode: "task-notification"` with the prompt wrapped in `<task-notification>…</task-notification>`. Skip any prompt starting with `<task-notification>` so it doesn't become a dialog entry. Real user prompts have `commandMode: "prompt"`.

Timing: the `queue-operation` "enqueue" arrives first (message queued), then after the current tool call completes the `queue-operation` "remove" and `attachment` entries appear together. Claude sees the interrupt as an attachment on the next tool result and incorporates it into the ongoing turn.

Since both the pre-interrupt and post-interrupt assistant responses are in the same turn (no `user` entry separates them), a simple "replace last assistant text" approach loses the earlier response. To preserve both, treat the captured `attachment` prompt as a user-role dialog boundary so subsequent assistant text appends after it instead of overwriting. Note the boundary lands where the attachment materializes (the dequeue point), so any task wrap-up Claude emits *after* that point belongs to the post-interrupt segment — even when it conceptually finishes the pre-interrupt task.

## Transcript JSONL location and filename mangling

Path: `~/.claude/projects/<mangled-cwd>/<session-id>.jsonl`.

CWD mangling replaces **every non-alphanumeric character** with `-` — separators, dots, and underscores all collapse (`/projects/example/ai.answers.daily` → `-projects-example-ai-answers-daily`, and on Windows a drive colon collapses too, so a `D:` prefix becomes `D--`); existing `-` maps to itself. The mangling is **lossy** — `/projects/foo-bar`, `/projects/foo/bar`, and `/projects/foo.bar` all mangle to `-projects-foo-bar`. Reverse lookup from mangled path back to cwd is unreliable. **Always use the `transcript_path` passed by the hook, never reconstruct it from cwd.**

**A skill or script has no hook payload, so that instruction leaves it with nothing.** The answer is that Claude Code exports `CLAUDE_CODE_SESSION_ID` into the environment of every Bash command it runs, which lets anything running inside a session name its own transcript:

```bash
ls ~/.claude/projects/*/"$CLAUDE_CODE_SESSION_ID".jsonl
```

Globbing every project directory instead of computing the mangled one sidesteps the lossy mapping completely, since the session id is unique and exactly one file matches. Fall back to the newest `*.jsonl` under the mangled cwd only when the variable is missing, and report which method was used: the fallback can silently pick a different session, and that is worth saying out loud rather than presenting as the same answer.

## Transcript entry types

Each line is a JSON object with a top-level `type`. Entries that carry conversation content:

- `type: "user"`, `message.role: "user"` — a user message (text block) or a tool result coming back to Claude (tool_result block).
- `type: "assistant"`, `message.role: "assistant"` — Claude's output; may contain `text` and/or `tool_use` blocks.

Metadata entries — skip when inferring state, but some carry data:
- `attachment` — many subtypes (`task_reminder`, `command_permissions`, `edited_text_file`, …); only `attachment.type == "queued_command"` **carries a user interrupt** (see "Mid-turn user interrupts" above)
- `file-history-snapshot`
- `system`
- `permission-mode`
- `last-prompt`
- `queue-operation` — enqueue/remove tracking for queued user messages; the `enqueue` entry carries the queued text in `content`

## Telling conversation from injected text

Reading "what both sides actually said" is not the same as reading every `type: "user"` text block. Four kinds of entry wear the user's role without the user having typed anything:

- **Tool results** are `type: "user"` records whose content blocks are `tool_result`. That is output, not speech.
- **Injected skill and system text** carries `isMeta: true`. A `SKILL.md` body loaded by the Skill tool arrives as a user message the size of the whole skill.
- **Slash-command markers** appear as `<command-name>...</command-name>`, with the arguments in `<command-args>`. Built-ins keep their leading slash in the name (`/clear`) while skills do not (`workflow-authoring`), so strip it before comparing.
- **Local command output** is wrapped in `<local-command-stdout>` or `<local-command-caveat>`, and `<system-reminder>` blocks sit embedded inside otherwise-real user text, so they need stripping from it rather than skipping.

**`AskUserQuestion` is the exception that matters, because its result is conversation.** The `tool_result` is a plain string holding both the questions and the chosen answers (`The user answered: "<question>"="<answer>", ...`), including any free text typed under "Other". Discard tool results wholesale and that direction is gone, because an answer given through the prompt is never repeated as a message anywhere in the file. Rescue it by recording the `tool_use` ids of `AskUserQuestion` calls and keeping the `tool_result` whose `tool_use_id` matches. Verified 2026-09-03: a design instruction that changed how a skill was built existed only inside one such result.

**Prose is a rounding error in a transcript**, which is what makes keeping all of it cheap. Measured across seven sessions on 2026-09-03: assistant and user text totalled 11-82 KB inside files running 0.8-3.5 MB, the remainder being tool input, tool output and injected content. Anything reviewing what was said can therefore keep every word and drop the tool traffic, with no keyword filtering deciding what survives.

Thinking arrives as `thinking` content blocks whose text is empty (same seven sessions), so reasoning that was never said out loud is not recoverable from a transcript.

### An automatic reminder reads like a user request

Claude Code adds its own instructions to a turn, worded in the imperative and addressed to the session. One opens "One
of your commands was slow. From now on, make slow commands finish sooner." and follows a slow Bash call. It is recorded
as an `attachment` entry whose `attachment.type` is `critical_system_reminder`, with `slowTurn: true`; the model
receives it as a system message. Version 2.1.358 had written it 309 times across the 17 projects searched on
2026-12-30.

A session that summarizes itself, or drafts what to remember, can credit such a line to the user. That happened on
2026-12-29: a memory recorded the slow-command wording as something the user had asked for. Before writing "the user
asked", find the words in a `user` entry that a person typed.

## Sidechain and synthetic assistant entries

Not every `type: "assistant"` entry represents the main session's model. Two flavors are dangerous because they look real at a glance but will clobber any "find the most recent assistant and read its model/usage" lookup:

- **`isSidechain: true`** — sub-agent invocations (Task / Explore / custom agents). Sidechains run with their own system prompt, tool set, and often a different model. Their `message.usage` reflects the sub-agent's context window, not the parent session's. If you're reporting "how full is this session's context?", picking up a sidechain's numbers will be wrong and whiplash as sub-agents spin up and finish.
- **`message.model: "<synthetic>"`** (usually paired with top-level `isApiErrorMessage: true`) — placeholder entries that Claude Code inserts for API errors, rate-limit notices, and similar system events. They carry a `usage` block but all counts are zero. They have `isSidechain: false`, so the sidechain filter alone misses them.

Both bit the dashboard in April 2026: the per-row context color flashed red after every first response because the newest assistant entry in the freshly-appended transcript chunk was either a sub-agent or a `<synthetic>` error, with a model string that didn't match the configured `claude-opus-4-7 → 1M` window mapping.

Fix pattern — require both checks when extracting model or usage:

```js
if (type === "assistant" && !obj.isSidechain) {
  if (typeof msg.model === "string" && msg.model.startsWith("claude-")) {
    // real main-session entry — safe to read msg.model and msg.usage
  }
}
```

The `startsWith("claude-")` guard is the cheapest robust discriminator against `<synthetic>` and any future non-model placeholder strings. Don't trust `isApiErrorMessage` alone — it's not set on every synthetic entry and new placeholder shapes may not carry it.

State inference (the `working`/`done` decision) can still use sidechain and synthetic entries — they represent real activity within the session from the user's perspective. Only the model/usage extraction needs the filter.

## Inferring state from the last conversational entry

Walk entries backwards; use the last one whose type is `user` or `assistant` and whose `message.content` is a valid array:

| Last conversational entry | Inferred state |
|---|---|
| `assistant` with a `tool_use` block | `working` (Claude called a tool, waiting for result) |
| `user` with a `tool_result` block | `working` (result arrived, Claude will process it) |
| `user` with a `text` block | `working` (user sent a message, Claude is about to respond) |
| `assistant` with only `text` (no pending tool) | `done` (turn complete) |

Empty text blocks (whitespace-only) don't count as `text`.

## Stop hook fires before final assistant text is flushed

The `Stop` hook can fire **before** the model's final assistant text is
visible in the transcript file. If you read `transcript_path`
synchronously in the Stop handler, you may get only entries up to the
previous tool_use turn — missing the assistant's final response (often
a question awaiting the user).

Concrete evidence from one session: assistant entry timestamp
`00:23:24.207Z`, Stop hook fires `00:23:24.557Z` (350 ms later). The
JSONL line's `timestamp` field is EARLIER than the hook fire time, but
the on-disk file at hook time doesn't yet contain that line —
verifiable by truncating the file to N lines and re-running the read
function.

This affects both dialog text capture and the `?`-heuristic question
detection. Mitigation: use the file watcher (`notify` /
`FileSystemWatcher`) as the authoritative source for assistant text.
The watcher's file-change event fires after the OS flushes the final
line, so the read happens with complete content. Have Stop set status
only; let the watcher push the dialog text via an upsert that replaces
the latest Assistant entry within the current turn (i.e. the latest
Assistant entry that sits after the most recent User entry — append if
none exists yet).

## Chat ID derivation from cwd

Readable names beat session UUIDs for UI. Common scheme:

1. If cwd is under a configured `projects_root`, use the relative path with `/`, `-`, `_` translated to spaces: `<projects_root>/bga/assistant` → `bga assistant`.
2. Otherwise, use the cwd basename unchanged.
3. Fallback when cwd is absent: `claude-<session_id[:8]>`.

Note that rule 1 changes `-` → space but rule 2 does not. A folder literally named `watcher-error` under `projects_root` becomes chat_id `watcher error`; outside `projects_root` it stays `watcher-error`.

**cwd is not unique per session.** Two Claude Code instances can run in the same directory — most easily a terminal session plus a desktop-app session started from it — and a cwd-derived id merges them into one row, where whichever instance fired the last hook owns any per-session registration (terminal pid list, transcript path). The id has to stay cwd-derived to survive a mid-session `cd` into a subdirectory, so resolving who drives the row on top of it beats switching to session UUIDs.

Before treating the merge as corruption, check *how* the second instance started. Claude Code's own migration path is `--session-id <new> --fork-session --resume <the first session's transcript>`, so the forked instance inherits the original transcript wholesale — a shared row is then showing **one continuous thread, correctly**, and splitting it per instance would tear in half a conversation the user deliberately migrated. Read the argv (`ps -o command=`) and compare message ids across the two transcripts before designing anything: the real hazard in the merged case is not display but destruction, since a `SessionEnd` from the abandoned instance names the same row the live one is writing. Gate removal on ownership; leave identity alone.

**The commonest second instance is a probe the first one started, and last-writer-wins hands it the row.** An agent testing terminal behaviour runs a bare `claude` under `pty.fork()`, or a headless `claude -p`, in its own working directory. Either loads the user's global hooks, so to a hook consumer it is a full session: a `SessionStart` (`startup`) with its own `session_id`, same cwd, a different pid. A pty probe killed with SIGKILL sends no `SessionEnd` and, with nothing typed into it, writes no transcript. Measured 2026-10-10 on 2.1.296: a 13-second probe reset a working row to idle, became the row's recorded pid, and its death got the row reaped while the real session kept working. A headless `claude -p` delivered `SessionStart` and `UserPromptSubmit`, while its `Stop` and `SessionEnd` never arrived (observed once). So a per-directory consumer has to keep the *set* of processes on a row and let only one of them, the first, drive it; dropping a member when its pid dies and removing the row only when the set is empty. Promoting a member on its first prompt (the obvious way to follow a fork) hands the row to a `-p` probe, since a probe prompts too.

Two Claude Code facts that design leans on, both from 2.1.296. `claude --continue` keeps the session id: a process started that day carried a `sessionId` whose transcript was six days old. And `/resume` of another directory's conversation does not resume in place: the binary's strings carry "This conversation is from a different directory. To resume, run:" followed by a `cd … && claude --resume …` command, so a conversation from another folder arrives in a new process (read from the strings, not traced).

## Measuring real work from transcripts (token accounting)

The usage-limits API returns only *percentages of the current plan's quota*, so any series built from it becomes incomparable the moment the plan changes and cannot be repaired afterwards. Transcripts carry absolute token counts and are the only plan-independent measure available locally. Four things to know before counting them — all measured across a real 660-file tree (47,696 usage-bearing lines, 21,421 distinct responses):

**One response is written as many lines.** Claude Code emits a transcript line per *content block*, each repeating the whole `usage` object, so `message.id` recurs — a **54.98%** duplicate rate. Summing lines inflates totals **2.03x**. Reduce by `message.id` taking the **max of each field**: `output_tokens` grows across a response's blocks and the last line carries the final value (`last == max` in all 21,382 fan-out groups checked). Max-per-field is idempotent, commutative and associative, which is what makes re-scans, late-arriving blocks, out-of-order sync and overlapping range pulls harmless *by construction* rather than by discipline.

**Subagent transcripts live in a nested directory and dominate.** `<session>/subagents/**.jsonl` held **616 of 660** files and **55.5%** of all output tokens. Anything that tails only the hook-supplied `transcript_path` misses them entirely — walk the tree instead.

**`cache_read` is not work.** It was **97.1%** of the raw token sum and tracks how long a conversation has grown, not how much was done. Against the account's own 5h counter over 621 shared 10-minute buckets:

| numerator | Spearman ρ |
|---|---|
| input + cache_creation + output | **0.799** |
| output alone | 0.668 |
| cost-weighted (in×1, cc×1.25, cr×0.1, out×5) | 0.660 |
| all four summed | 0.473 |
| cache_read alone | 0.444 |

So `input + cache_creation + output` is the numerator to chart. Store the components separately regardless — which ones count is a display decision that changes, and the source self-deletes in ~30 days.

**Transcripts are pruned (~30 days) and are per-machine.** Treat any store built from them as the durable record, never recompute from the tree on demand, and expect the series to start where retention starts rather than where the account did.

## Reaching the terminal a session runs in

An external process that wants to write to the terminal a Claude Code session occupies — to set the tab title, say — cannot ask the hook where it is:

**Claude Code detaches every child it spawns from the controlling terminal.** On macOS a hook process (and a Bash-tool shell) reads `ps -o tty= -p $$` as `??` even when Claude Code itself is sitting in a real terminal tab. So `$$`'s own tty is useless, and so is any rule of the form "stop at the first ancestor without a tty" — the hook's *immediate* parent is already tty-less:

```
hook(??) → /bin/zsh(??) → claude 56202(ttys007) → zsh(ttys007) → login(ttys007) → terminal app(??)
```

The tty must therefore come from the **ancestor chain**, and the walk must be **bounded at the session's own Claude Code process** — the nearest ancestor whose image basename (sans `.exe`) is `claude`. Unbounded, a session whose whole subtree is tty-less climbs *out* of itself and finds a tty belonging to somebody else:

```
hook(??) → 72349(??) → 72194 claude(??) → daemon claude(??) → claude 93331(ttys005)
                                                              └── a DIFFERENT session's tab
```

Bounded, the chain is all-`??` and the correct action is to write **nothing** — a session with no terminal has no tab to title. Treat "no reachable candidate" as a legitimate outcome, not a failure to retry around.

Caveats: the versioned binary (`~/.local/share/claude/versions/<ver>`) does **not** match the `claude` image test, but its parent — the app or launcher — does, so the bound still lands inside the session. A node-based install matches nothing and stays unbounded. Both this bound and an `agent_pid` resolve assume the launcher `exec`s rather than forks.

### The bound is not enough, because a background agent has no tab of its own

This section's daemon, `parkedJobId`, `kind:"bg"`, `bg-pty-host` and `continued-in` material applies only with Claude Code's agent view enabled. This dotfiles repo's `settings.json` sets `"disableAgentView": true`; what that turns off is in [claude-code-agent-view-settings.md](claude-code-agent-view-settings.md). The `~/.claude/sessions/<pid>.json` record and its `status`/`statusUpdatedAt` fields hold either way.

Bounding stops the walk writing to a stranger's tab; it does not let you *find* the right tab, and for one whole class of session nothing can. **A conversation moved into the background** — `claude --bg`, or parking a live session from its window — stops executing in its terminal and starts executing inside a detached daemon: `claude daemon run --origin transient --spawned-by {…}`, with `claude bg-pty-host` / `claude bg-spare` children, every one of them `??`. Hooks fire from *there*, so the whole bounded chain is tty-less even though the user is looking at a real, live tab.

The trap is that this daemon is **shared**. One daemon hosted three sessions at once in the observed case, so the chain of *every* one of them exits through whichever client happened to spawn it. Measured result before this was understood: 558 title writes putting one agent's status on another agent's tab over 21h, while that agent's own tab stayed blank. So this is not "widen the walk by one hop" — no walk of any shape recovers the tab, and `--spawned-by` is one answer shared by every job in the daemon, not per-session.

**The move can happen with nobody asking, and it changes the session id.** Seen once on 2.1.296: an interactive `claude --continue` that had run for two days moved its conversation into a daemon-hosted session on its own, with no command typed. The old transcript's last line records it:

```json
{"type":"continued-in","sessionId":"<old>","continuedInSessionId":"<new>"}
```

The new transcript opens with a full copy of the old conversation, and every later prompt, `Stop` and `/clear` in that tab belongs to the new session id and arrives from the daemon's process. The interactive process does **not** exit: its registry record stays `kind:"interactive"`, `status:"idle"`, frozen at the moment of the move. So anything that tracks a session by its process liveness, or keeps the first session it saw in a directory until that one leaves, keeps following a process that will never speak again. `continued-in` is the one record that names the successor; read it rather than inferring the move from activity.

**What works: match the row's cwd against `~/.claude/sessions/<pid>.json`.** Claude Code keeps one file per live session:

```json
{"pid":93331,"sessionId":"…","cwd":"…/printlab","kind":"interactive","name":"printlab-ab","parkedJobId":"e80ec97f"}
```

The record also carries `status` and `statusUpdatedAt`. `status` is not only `idle`/`busy`: on 2.1.283 a session parked on an `AskUserQuestion` read `"status":"waiting","waitingFor":"input needed"`, stamped the same second the question appeared. So a reader mapping only `idle`/`busy` misfiles the one state that means "blocked on the user".

`statusUpdatedAt` moves only when `status` changes; the record's own `updatedAt` moves on any rewrite. A `/clear` takes a session from idle to idle, so it rewrites the record and moves `updatedAt` alone — measured on 2026-10-15, a record read `statusUpdatedAt` at the previous turn's end and `updatedAt` at the `/clear` two minutes later. Dating "when did this session become clean" from `statusUpdatedAt` therefore dates it from the turn before the clear; the later of the two is the honest stamp.

`kind` is `"interactive"` (owns a terminal) or `"bg"` (does not). Take the interactive record whose cwd matches, and `ps -o tty=` its pid — no ancestor walk, and it is immune to the daemon because it never looks at parents. Two guards: resolve only when exactly **one** interactive session claims that cwd (a `--fork-session --resume` migration leaves two, with two tabs and no way to choose), and confirm the pid is still a live `claude` image, which defeats pid reuse off one process-table snapshot. Same data, documented and read-only but ~20s per call because it spawns a process: `claude agents --json`.

**What does not exist anywhere — stop looking for it.** Nothing records which tab is *viewing* a background job. Verified against the binary's own registry writer (the record has no tty/tab/pane field), `claude agents --json` (key union `cwd,id,kind,name,pid,sessionId,startedAt,state,status`), the daemon control socket's `leases` op (`{label, cwd, pid}`, daemon-wide not per-job), and `~/.claude/daemon/attach-journal/*.json` (an attaching client pid, but no job or session id to join it to). `parkedJobId` links a job back to the session that parked it, which is right until someone re-attaches from a different tab.

Two traps worth naming:

- **Do not resolve the tty with `lsof` when `ps -o tty=` says `??`.** A `bg-pty-host` holds a real private pty (`/dev/ttysNNN`, under `/tmp/cc-daemon-<uid>/`) that no login process owns. Writing an OSC escape to it succeeds and is never visible — a silent failure where `??` was the honest answer.
- **`sessionKind:"bg"` in the transcript and `CLAUDE_JOB_DIR` in the child environment both identify a bg session**, and neither tells you a terminal. `CLAUDE_JOB_DIR` is the cheap in-hook test (set only by the daemon's bg env builder and exempt from the hook env strip list); `CLAUDE_CODE_SESSION_KIND` is *not* — it is stripped from children. `CLAUDE_AGENTS_SELECT` is inherited once at daemon spawn and is identical across unrelated jobs, so testing on it misfires.

## Background shells are reaped under memory pressure

Run a process that must stay up through idle time — a test agent another session is waiting on, a server
that stays up for someone else to use — outside Claude Code, not as a `run_in_background` Bash call. Claude Code kills
its own background shells when the machine runs critically low on memory while the session is idle, and
reports it as a task notification with status `killed`, saying nothing about the process's own memory
use. It happened twice within an hour on 2026-10-04 at about 4 GB free of 32 GB, each time taking down a
headless agent a peer session was testing against. Only starting Claude Code with
`CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP=1` in its environment turns this off; setting the variable from
a shell command inside the session has no effect.

Run a bounded job that would otherwise go to the background, such as a test gate, in the foreground with
the 600000 ms timeout. A foreground call keeps the session busy, so the reap never reaches it. Measured
2026-12-18: a project's 6-minute gate was killed twice in the background in one afternoon, then passed in
the foreground at the same free memory, about 4 GB of 32 GB.

## A session with background work running asks before it exits

After typing `/exit` into a session from outside, check that its process is gone before relying on it, for example
before removing its folder. With background work running, Claude Code opens a prompt and the process stays alive until
someone answers. Measured 2026-12-30 on Windows with Claude Code 2.1.358: a session with four background shells was
sent `/exit` through `peer_relay.py exit`, which answered `typed and submitted`. The process stayed alive, and the
session registry showed it waiting with a dialog open. It ended once the user confirmed the dialog in the tab.

The relay's answer covers the keystrokes only. Read the outcome from the process, or from
`~/.claude/sessions/<pid>.json`, where a session stopped at a dialog has `"status":"waiting"`. Do not
expect a second `exit` to answer it: an attempt made while a different dialog was open in that session was refused with
`typing_refused — no Claude Code composer is on screen` and typed nothing.

The dialog's text was not read in that measurement. The report in
[anthropics/claude-code issue 58852](https://github.com/anthropics/claude-code/issues/58852) quotes it for a session
with an active plugin monitor: "Background work is running", "The following will stop when you exit:", then
"1. Exit anyway" and "2. Stay". Whether `/clear` opens a prompt like it was not measured.

## MCP server conventions

For projects that also register an MCP server:

- **Lifetime**: spawned per Claude Code session; one process lives for the whole session.
- **Chat ID locking**: lock the first `chat_id` passed to `set_status` and reuse it for the rest of the process — don't let Claude accidentally spawn multiple dashboard entries.
- **Error surfacing**: the MCP `tool` response must not surface errors about downstream failures (a missing widget, network blip, etc.) — that creates noise in Claude's reasoning. Log to a disk file instead. Return success on any fire-and-forget outcome.
- **Session ID from env**: Claude Code may expose `session_id` to the MCP server via env var; check `process.env` before falling back to the locked-chat-id approach.

## Plugin mechanics (patching third-party plugins)

Claude Code plugins have a separate `.claude-plugin/plugin.json` manifest that is distinct from the repo's `package.json`. Two gotchas when diagnosing or patching a plugin:

### Plugin version ≠ npm package version

The plugin's cache dir under `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/` uses the version from `.claude-plugin/plugin.json`, not from `package.json`. A plugin like `claude-mermaid` may have `plugin.json.version = "1.2.0"` while its `package.json.version = "1.6.2"` — the cache dir is correctly named `1.2.0` and `installed_plugins.json` records `1.2.0`. They're two parallel release streams. Don't assume a `package.json` bump ahead of the plugin dir name indicates drift.

### `mcpServers` in plugin.json usually don't run from the cache copy

A plugin that declares its MCP server as

```json
"mcpServers": { "mermaid": { "command": "npx", "args": ["-y", "claude-mermaid"] } }
```

launches via `npx -y <pkg>`, which fetches the **npm-published** package into npm's `_npx` cache (on Windows: `%LOCALAPPDATA%\npm-cache\_npx\<hash>\node_modules\<pkg>\`) and runs from there. Claude Code never executes the source in `~/.claude/plugins/cache/...` for these plugins. To patch a bug, edit the file in `_npx/<hash>/node_modules/<pkg>/build/*.js`, not the Claude plugin cache. The `<hash>` is stable across re-runs of the same version but rotates on any version bump — so local patches survive re-runs but not upgrades.

A plugin whose `command` points at a bundled script (e.g. `"command": "node", "args": ["build/index.js"]` with a relative path) *does* run from the Claude plugin cache. Inspect `plugin.json` first to know which regime applies.

### Windows `execFile("npx", ...)` failure chain

On Windows, three ways to spawn `npx` from Node fail — in different ways:

1. `execFile("npx", args)` — fails with `spawn npx ENOENT`. Node's `execFile` (unlike `exec`) does not resolve `.cmd` shims, and `npx` is installed as `npx.cmd` on Windows.
2. `execFile("npx.cmd", args)` — fails with `spawn npx.cmd EINVAL` on recent Node versions. CVE-2024-27980 hardening refuses direct `.cmd` spawn.
3. `execFile("npx", args, { shell: true })` — works, but emits [DEP0190](https://nodejs.org/api/deprecations.html) on Node 24+ because arguments are concatenated without escaping (shell-injection risk).

The Node-documented canonical pattern is to spawn `cmd.exe` explicitly with `/c` — see [Spawning .bat and .cmd files on Windows](https://nodejs.org/api/child_process.html#spawning-bat-and-cmd-files-on-windows):

```js
const isWin = process.platform === "win32";
const cmd = isWin ? "cmd.exe" : "npx";
const finalArgs = isWin ? ["/c", "npx", ...args] : args;
const { stdout } = await execFileAsync(cmd, finalArgs);
```

Seen in `claude-mermaid` 1.6.2 — fix submitted upstream at [veelenga/claude-mermaid#117](https://github.com/veelenga/claude-mermaid/pull/117).

**Where the target is itself a Node CLI, skip the shell and spawn its JS.** Both working patterns of the `execFile("npx", ...)` failure chain
hand the argument list to `cmd.exe`, which parses it a second time after Node has built the command
line, so every argument's quoting has to survive two parsers. An npm `.bin` shim almost always wraps a
JS entry point named in its own package's `bin` field, and that entry runs under the current interpreter
on every platform with no shim and no shell:

```js
const dir = join(repoRoot, "node_modules", "<name>");
const bin = JSON.parse(readFileSync(join(dir, "package.json"), "utf8")).bin;
const entry = typeof bin === "string" ? bin : bin["<command>"];
spawnSync(process.execPath, [join(dir, entry), ...args], { stdio: "inherit" });
```

Measured 2026-10-06 against `@tauri-apps/cli`, whose `.bin/tauri` is a symlink to its `tauri.js`: the
spawn needs no `shell` option on either platform, the `.cmd` shim having been the only reason for the
flag. What the flag costs, in its POSIX analogue — `spawnSync("/tmp/a b/bin/cli", ["--config", "/tmp/a
b/cfg.json"])` exits 0, while the identical call under `shell: true` exits 127 with `/bin/sh: /tmp/a: No
such file or directory`, so a clone under `C:\Users\First Last\…` breaks and the error names a path
fragment. No help for a shim wrapping a native binary or a batch file, where `cmd.exe /c` is still the
answer.

**Where a shell is unavoidable, pass one pre-quoted command line and no args array.** Measured on
Windows 11 with Node v24.19.0 against a `.cmd` shim sitting under `C:\Users\Public\ccd space probe`:
`spawnSync(shim, args, { shell: true })` exits 1 with `'C:\Users\Public\ccd' is not recognized`, while
the same command with every whitespace-bearing token double-quoted into a single string exits 0 and the
shim reads all three arguments whole, the one holding a space included. DEP0190 fires on the array form
only. Node wraps a shell command as `cmd /d /s /c "<line>"` and `/s` strips just that outer pair, so the
inner quotes reach cmd.exe standing. Quote on whitespace and on `& | < > ^ ( )`; an argument containing a
`"` has no escape that survives, so refuse it by name instead of mangling it, as
`~/.claude/skills/ports/scripts/dev-port.mjs` does.

## Renderer-facing gotchas

- Hooks load at session start; existing sessions don't pick up `settings.json` changes until `/exit` + relaunch.
- `fs.watch` on transcript files can fire multiple times per write on Windows; debounce with a `pending` flag and a `dirty` re-entry flag.
- Position tracking when tailing: the file can be truncated in rare edge cases; reset position to 0 if current `stat.size` is less than the last known position.
- Partial JSON lines: read up to the last `\n` in the chunk, keep the leftover for the next read. Never `JSON.parse` a partial line — skip and retry on the next event.

## Plan-mode lifecycle hooks

Plan mode writes its approved plan to `~/.claude/plans/<auto-slug>.md`. Two hook events bracket the implementation phase:

- **Plan approval**: `PostToolUse` hook with `matcher: "ExitPlanMode"`. Fires once when the user accepts the plan. The `tool_response` payload contains `plan` (the markdown) and `filePath` (the session's file under `~/.claude/plans/`); `tool_input` carries `plan` and `planFilePath`. This is the right place to file the plan into a project-tracked location — from the payload's text, never by picking the newest file in `~/.claude/plans/`, which every session shares and where a plan copied rather than moved stays fresh long enough to be filed into the next session's repo. Leave that file unedited too: Claude Code reuses it for the session's next plan, so anything written into it carries over.
- **Plan completion**: there is no direct hook for "implementation finished." Options in decreasing order of reliability:
  1. **Manual slash command** — user-triggered, always right.
  2. **On next `ExitPlanMode`** — archive the previously active plan when a new one is approved.
  3. **Notification + `?`-heuristic** — on `idle_prompt` without a trailing `?`, treat as "truly done" and archive. Two independent failures compound here. The heuristic carries the same ~10% miss rate as the state classifier, and on top of it any text appended after the question mark makes `endswith("?")` false, so the guard stops guarding without ever saying so. The deeper problem is what a between-turns hook can see: it has only the directory, and a glob over `docs/plans/*.md` cannot distinguish a plan the hook filed from a document the repo tracks upstream. Measured 2026-09-21 in a third-party clone — it moved a tracked plan doc seconds after a `git reset --hard`, then moved it again at the next idle prompt after the revert, presenting both times as a tracked file vanishing with nothing in the transcript to explain it.
  4. **`SessionEnd`** — archive whatever's active when the session closes. Conflates "done" with "abandoned."

Archiving at commit time is the manual route in practice, and it is what this machine uses: `plan-archive.py start` files a copy of the plan on approval — into the repo root's `docs/plans/`, and only in a repo that is the user's own, since a fork's or a third-party clone's `docs/plans/` can hold the upstream author's design docs and its commits travel upstream — and `/wrap-up` proposes the move into `docs/plans/completed/` in the commit that holds the work, following `shared/commit-grouping.md`; `/yolo` never moves one. The asymmetry is forced — approval has a hook and completion does not — and commit time is the first moment where both the change set and a reviewer are present, which is exactly what the between-turns options lack.

The `PostToolUse`/`ExitPlanMode` matcher is narrow enough that the hook doesn't need additional filtering:

```json
"PostToolUse": [
  { "matcher": "ExitPlanMode",
    "hooks": [ { "type": "command", "async": true,
        "command": "python /path/to/archive-plan.py start" } ] }
]
```

## Hook diagnostic technique

Claude Code doesn't surface hook script errors to the user by default (especially with `async: true`). If a hook isn't firing as expected, log to a disk file from the script itself — not stdout — and inspect after a test prompt. Bash/Python scripts can write a single JSON-line log.

**To test a hook or a settings write against the interactive TUI, run a scratch `claude` in its own
`CLAUDE_CONFIG_DIR` under `pty.fork()`.** Measured 2026-11-19 on 2.1.322, macOS, with no tmux installed. The scratch
directory gets its own `settings.json` holding only the hook under test, so the user's global hooks never load: no
dashboard row, and none of the pid confusion described under "Chat ID derivation from cwd". A `/model` save lands in the scratch
file, not in the real settings or any open session. Two seeded files are enough:

- `<dir>/.claude.json` with `hasCompletedOnboarding: true`, a `theme`, and
  `projects["<workdir>"].hasTrustDialogAccepted: true`. That skips the theme picker, the login method screen and the
  trust prompt, and the session starts at an empty prompt with no sign-in.
- `<dir>/settings.json` with the hook entry, plus any `env` keys under test.

Without a sign-in no prompt can be sent, but local slash commands work: `/model` and `/effort` open, save and fire
their hooks. Render the output with `pyte` (see `terminal-in-place-status-redraw.md`), send keys as raw bytes (`\r`,
`\x1b[B`, `\x1b[C`, `\x1b`), and give each keystroke about 0.3 s. A small loop that reads key names from a FIFO and
writes `screen.display` to a file every half second lets a session be stepped through from separate Bash calls. With
no window and no keystrokes reaching the real terminal, the machine-takeover ask does not apply.

## PostToolUse enforcement hooks (lint-on-edit)

Pattern for running a linter/checker on every file Claude edits, with auto-fix and feedback (proven with ruff on Windows, 2026-06):

- **Use a committed script, not a jq one-liner** — jq is frequently absent from Git Bash on Windows. A small Python script in `<repo>/.claude/hooks/` reads the stdin JSON, guards, runs the tool. Reference: `build123d-models/.claude/hooks/ruff_check.py`.
- **Anchor every path to the script's own location** (`PROJECT_ROOT = Path(__file__).resolve().parents[2]`): Windows `CreateProcess` does not reliably resolve relative executable paths like `venv/Scripts/ruff.exe`, and the inside-project guard shouldn't depend on CWD either.
- **Guards**: skip non-target extensions; skip files outside the project (`Path(file).resolve().relative_to(PROJECT_ROOT)` in try/except) — otherwise edits to other repos get linted under the wrong config.
- **Feedback contract**: run with auto-fix (`ruff check --fix <file>`); exit 0 when clean (silent), else print the report to **stderr** and **exit 2** — Claude receives it as blocking feedback and corrects the code in the same turn.
- **Pipe-test before wiring**: `echo '<payload>' | python .claude/hooks/script.py` — but hand-written payloads must be valid JSON; raw Windows paths (`"...\project\path"`) are invalid escapes that crash `json.load` and look like script bugs. Use forward slashes in test payloads.
- **Settings watcher caveat**: a newly created `.claude/settings.json` hot-loads only if the directory already contained some settings file at session start (e.g. `settings.local.json`); otherwise the user must open `/hooks` or restart.
- Verified-live check: Edit a probe file to introduce an auto-fixable violation; if the hook is live, the harness reports "PostToolUse hook modified <file> after your edit" and re-reading shows the fix.

## Cross-language config access

When a hook script needs to read the same config file as a desktop app built on Tauri / Electron / any other framework that writes to an OS-standard app-data directory, resolve the path the same way the host app does. Tauri's `app_data_dir()` on each platform:

| OS | Path |
|---|---|
| Windows | `%APPDATA%\<bundle-identifier>\` (e.g. `%USERPROFILE%\AppData\Roaming\com.example.myapp\`) |
| macOS | `~/Library/Application Support/<bundle-identifier>/` |
| Linux | `$XDG_CONFIG_HOME/<bundle-identifier>/` — falls back to `~/.config/<bundle-identifier>/` when `XDG_CONFIG_HOME` is unset |

Key point: the directory name is the **bundle identifier**, not the product name. `com.example.myapp` stays as-is — no spaces, no dots collapsed.

Python equivalent that matches Tauri's resolution:

```python
import os, sys
from pathlib import Path

BUNDLE_IDENTIFIER = "com.example.myapp"

def app_data_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else Path.home() / ".config"
    return base / BUNDLE_IDENTIFIER
```

If the host app watches `config.json` for external edits (via `notify` / `chokidar` / etc.) and hot-reloads on change, the watcher can self-trigger when your own code writes to the file. Mitigation: compare the freshly-read config serialization byte-for-byte against the in-memory copy and skip the reload when they match. Watch the parent directory rather than the file itself so the watcher survives atomic rewrites (editors commonly rename-into-place rather than truncating).

## Transcripts don't reveal session liveness

Two facts that block any "discover which sessions are currently alive by reading the transcript dir" feature:

- **No session-end marker.** A cleanly-closed session's `*.jsonl` ends with the same ordinary records as a live one (`system/turn_duration`, `mode`, `file-history-snapshot`, …). Nothing in the file content distinguishes "closed" from "still open". Verified across transcripts closed 20h+ ago vs. two currently-running sessions.
- **Claude doesn't hold the transcript open between writes.** It opens-appends-closes per write. Checked the two live sessions with the Win32 RestartManager API ("who has this file open") — **neither** transcript had a holding process, despite both being active minutes earlier. So "is a process holding the file open" can't be used as a liveness probe: when a session is idle (exactly when you'd need to detect it), there's no open handle.

- **mtime moves without new records.** A transcript abandoned at `2026-08-26T21:27Z` showed an mtime of the *following* afternoon with zero entries added in between — Claude rewrites or touches the file for reasons unrelated to conversation content. So mtime overstates activity in a way that misleads a human reading a directory listing, not just a program: it read as "this session was active an hour ago" when it had been idle 19 hours. Parse the last record's `timestamp` instead, and count user turns after the point you care about; an `ls -l` is not evidence about a session.

Net: file mtime gives only "recently touched" (includes just-closed and content-free rewrites, misses idle-open), and there is no cheap cross-platform way to tell a running session from a closed one from disk. Process→cwd mapping works on macOS (`lsof`) but is unreliable on Windows. Treat "session is alive" as knowable only from live signals (hooks firing, or a peer still pushing in a sync setup), not from the transcript files.

## Cross-session messaging

Sessions can message each other natively (`ListAgents` / `SendMessage`, delivered over a per-session socket). The part that matters to anything consuming hooks: **`UserPromptSubmit` fires for a peer-delivered message with no origin marker at all**, and its `prompt` carries the peer's raw text without Claude Code's framing — so a hook-only consumer attributes a peer's message to the user, mislabelling the session's task rather than merely missing an annotation. The transcript entry carries `isMeta:true` + `origin:{kind:"peer",…}` and a `promptId` equal to the hook's `prompt_id`, so hook and transcript correlate deterministically. Full protocol, version gates and dead ends: `claude-code-cross-session-messaging.md`.

## Reference implementations

- **Dashboard with transcript tailing + state classifier**: the Tauri dashboard's `integrations/claude_hook.py` (hook arg dispatcher, chat_id derivation, `?`-heuristic with benign_closers, per-OS `app_data_dir` resolution) and `src-tauri/src/log_watcher.rs` (Rust JSONL tail + `infer_state` + token usage extraction + `apply_watcher_update` upgrade-only policy). Its earlier Electron predecessor — retired — used `src/log-watcher.cjs`.
- **Telegram idle notifier with per-state thresholds**: the same dashboard's `src-tauri/src/notifications.rs` (1s reconcile loop, per-notifier `Outstanding` map keyed by session id, dismiss-on-state-change) + `src-tauri/src/telegram.rs` (`sendMessage` / `deleteMessage`, credential-change detection). Folds into the dashboard's existing state machine so there's no duplicate activity tracking.
