# Anthropic OAuth usage endpoint (`/api/oauth/usage`)

Undocumented beta endpoint that returns rolling 5-hour and 7-day rate-limit utilization for a Claude Code OAuth token. Used by Claude Code's own statusline and by community monitors.

## Request

- **Endpoint:** `GET https://api.anthropic.com/api/oauth/usage`
- **Required headers:**
  - `Authorization: Bearer <accessToken>` — from `~/.claude/.credentials.json` → `claudeAiOauth.accessToken`
  - `anthropic-beta: oauth-2025-04-20`

## Response shape

```json
{
  "five_hour": { "utilization": 37.0, "resets_at": "2026-04-21T03:00:00.000+00:00" },
  "seven_day": { "utilization": 67.0, "resets_at": "2026-04-25T00:00:00Z" }
}
```

- `utilization` is a **0–100 percentage**. Always divide by 100, then clamp to `[0, 1]`. (Older guidance suggested an "if > 1.5 divide, else treat as fraction" heuristic, but that misinterprets real low percentages — `1.0` means 1%, not 100%. Verified across many real responses on a Max account that the API returns percentages exclusively.)
- `resets_at` is ISO-8601 UTC, and can be `null` for a while after a 7-day reset (see "The 7-day window resets mid-window too"). Use `chrono::DateTime<Utc>` in Rust or `new Date(resets_at).toLocaleString(undefined, ...)` in JS — drop the `timeZone: 'UTC'` option if you want local-time display.

## Credentials

`~/.claude/.credentials.json` structure:

```json
{
  "claudeAiOauth": {
    "accessToken": "sk-ant-oat01-...",
    "refreshToken": "...",
    "expiresAt": 1776752345678,
    "subscriptionType": "max",
    "rateLimitTier": "default_claude_max_5x"
  }
}
```

`expiresAt` is ms-epoch. When expired, running any `claude` CLI command (e.g. `claude -p .`) triggers an OAuth refresh and rewrites the file.

### macOS keeps this in the Keychain, not in a file

`~/.claude/.credentials.json` is where Linux and Windows keep it. On macOS there is no such file — the same JSON lives in
the login Keychain under service **`Claude Code-credentials`**:

```sh
security find-generic-password -s "Claude Code-credentials" -a "$USER" -w
```

Verified against CLI 2.1.238, August 2026. Anything that reads the file path directly silently finds nothing
on a Mac. The schema is the same as the file's, and so is the single-use refresh-token race with Claude Code (see "Refreshing the OAuth token directly").

Before writing the entry back, from any language, read "Reading the Keychain from an unsigned Tauri app" in
[tauri-macos-native.md](tauri-macos-native.md): it says how to write this entry without exposing the refresh
token. The same section covers the SecurityAgent prompt and the partition list for native code
that reads it.

### Two different credentials wear the same prefix

Both are `sk-ant-oat01-…`, and telling them apart matters:

| | Interactive login | `claude setup-token` |
|---|---|---|
| Scopes | `user:inference`, `user:profile`, `user:sessions:claude_code`, `user:mcp_servers`, `user:file_upload` | inference only |
| Expiry | hours | long-lived |

So **the scope list is how you identify which one you are holding**, not the prefix. The CLI states the
narrowing itself: *"Long-lived tokens (from `claude setup-token` or CLAUDE_CODE_OAUTH_TOKEN) are limited to
inference-only for security reasons."*

`claude setup-token` on macOS completes the browser flow and **writes to the Keychain without printing
anything** — so there may be no token to copy anywhere, and the credential sitting in the Keychain afterwards
can still be the short-lived interactive one. Check before assuming you have a long-lived token:
`claude auth status` prints JSON (`loggedIn`, `authMethod`, `email`, `subscriptionType`), and the Scopes row of the
two-credentials table settles it.

**But `auth status` answers which credential is CONFIGURED, never whether it works.** Measured 2026-09-03 on
2.1.238:

```
$ CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-bogus-value-for-testing-only claude auth status
{ "loggedIn": true, "authMethod": "oauth_token", "apiProvider": "firstParty" }     # exit 0
```

A string that could not possibly authenticate reports `loggedIn: true`. So it is a presence check, exactly like
reading the environment variable, and **nothing available locally distinguishes a live token from a dead one** —
only a real request does, which returns `Failed to authenticate. API Error: 401 OAuth access token is invalid`.
Anything built on `auth status` to answer "can inference run" inherits that blindness: a container ran for days
on an expired token while its own health endpoint reported it authenticated, and the first document sent came
back as a generic parse failure rather than as an auth problem.

**Where `setup-token` does print the token — Linux, and Windows — it then erases the scrollback.** The CLI
emits `ESC[3J` (erase saved lines) once the flow completes, so the value flashes up and is gone, and scrolling
back does not recover it. Capture it rather than reading it: on Windows wrap the run in
`Start-Transcript`/`Stop-Transcript`, or read it out of `.credentials.json` afterwards
(`$env:USERPROFILE\.claude\.credentials.json`) — and delete the transcript once the value is stored, since it
holds the token in plaintext.

**On a Mac, mint it inside a Linux container and record the session with `script`** — verified 2026-11-01.
Any image with the Claude CLI in it will do (a project's own `claude -p` sidecar is the obvious one):

```sh
LOG="$(mktemp /tmp/tok.XXXXXX)"; trap 'rm -f "$LOG"' EXIT
script -q "$LOG" docker exec -it <container> sh -c 'stty cols 400; claude setup-token'
TOK="$(grep -ao 'sk-ant-oat01-[A-Za-z0-9_-]*' "$LOG" | awk '{ print length, $0 }' | sort -rn | head -1 | cut -d' ' -f2)"
# check ${#TOK} is 108, then pipe "$TOK" into the store; never echo it
```

The recording holds the token in plaintext. Run as a script, the trap deletes it whichever step fails; pasted
into an interactive shell, an `EXIT` trap fires only when that shell exits (and replaces any it already had), so
there run `rm -f "$LOG"` by hand once the token is stored. `script` passes the child's output through as it
records, so the token is still drawn on the terminal: run it in a plain terminal, never through Claude Code's `!`
(which puts the output in the session transcript), and clear the screen afterwards. The same goes for any line
that prints the grep's match: a bare `grep -ao … "$LOG"` puts the token on stdout, so keep the match in a
variable as the `TOK=` line does. Three things broke the hand-run version, so put it in a script that reads the recording and
writes the secret store itself, ending with `STORED` or `NOT STORED`:

- **The flow waits for a pasted code.** The sign-in page shows a code to paste back at `Paste code here if
  prompted >`; ending the run before that leaves no token, only the authorize URL in the recording.
- **The terminal wraps the token.** At normal width it prints across two lines with an indent, so a copy picks
  up a newline and a space and a grep matches only the first half. `stty cols 400` inside the container keeps it
  on one line; still check the length (108 characters) before storing it.
- **The clipboard is not a transfer channel.** Copying the store command to paste it overwrites the token on
  the clipboard, and `pbpaste | <store>` then stores the command text. The doppler skill's clipboard route and
  the hand-over-on-the-clipboard rule in `memory/feedback_route_output_not_paste.md` collide here when the
  pipe has to be handed to the user instead of run by Claude. A long command pasted into a terminal
  also wraps and splits, and `doppler`'s update prompt (`Install Doppler CLI … (Y/n)`) reads a piped value as
  its answer unless `--no-check-version` is passed. Each of these stored nothing or the wrong thing silently.

Do not lift the interactive credential onto a server. Its access token expires the same day, and copying its
*refresh* token puts a full-scope credential on a shared machine — refresh tokens typically rotate on use, so
the server refreshing can invalidate the copy the laptop is using.

### Running `claude -p` headless, in a container

Authenticate **in place** rather than transporting a token:

- `ENV CLAUDE_CONFIG_DIR=/home/<user>/.claude` in the image, mounted as a named volume, so the credential
  survives a rebuild. If the mount path and the env var ever disagree the container starts happily and has
  simply forgotten it was signed in.
- Sign in once: `docker exec -it <container> claude setup-token`.
- `CLAUDE_CODE_OAUTH_TOKEN` is honoured when set, so a long-lived token or an API key can be dropped in later
  without changing anything else. Clear `ANTHROPIC_API_KEY` explicitly if an ambient one might bill the wrong
  account.
- For pure inference, pass `--disallowed-tools Bash Read Write Edit Glob Grep WebFetch WebSearch Task` so a
  document containing instruction-shaped text cannot reach a filesystem.
- Treat a rate limit as its own outcome, not a failure: the token shares the subscription's limit with every
  other session on the account, so a 429 means "retry this unchanged later", and an unauthenticated CLI means
  "nobody has run setup-token yet". Collapsing either into a generic error hides a one-off setup step behind a
  per-item failure.
- **There is a third state, and it is the one that bites: a credential that is present and rejected.** A
  pre-flight check cannot see it (see "But `auth status` answers which credential is CONFIGURED" — nothing local validates), so the request that fails IS the check.
  Classify a 401 from the CLI as its own outcome alongside the rate limit, or an expired token arrives as N
  identical parse failures with nothing pointing at the one fix. Gate that classification on a **non-zero
  exit**: the text being matched includes the model's own answer, so a document mentioning "unauthorized"
  would otherwise turn a good parse into an auth error. And extract the reason by phrase rather than by the
  bare `401` — stderr is empty, the readable sentence sits inside the JSON envelope on stdout, and a window
  around the first `401` lands on `"status":401,` instead of the explanation.

Per-call speed, model choice and the prompt-size cliff are in `~/.claude/learnings/claude-cli-headless-inference.md`.

## Refreshing the OAuth token directly

You don't have to spawn the Claude Code CLI to refresh an expired access token — the same OAuth endpoint Claude Code uses is callable directly with the stored `refreshToken`.

- **Endpoint:** `POST https://console.anthropic.com/v1/oauth/token`
- **Headers:** `Content-Type: application/json`
- **Body:**
  ```json
  {
    "grant_type": "refresh_token",
    "refresh_token": "<refreshToken from .credentials.json>",
    "client_id": "9d1c250a-e61b-44d9-88ed-5944d1962f5e"
  }
  ```
  The `client_id` is Claude Code's public OAuth client (hardcoded in the CLI, also visible in the `claude.ai/login` redirect URL).
- **Response:**
  ```json
  { "access_token": "...", "refresh_token": "...", "expires_in": 3600 }
  ```
  Both tokens rotate — the new `refresh_token` replaces the old one. Compute `expiresAt = now_ms + expires_in * 1000` and write `accessToken` / `refreshToken` / `expiresAt` back to `.credentials.json` atomically (temp file + rename) while preserving unrelated fields like `scopes`/`subscriptionType`/`rateLimitTier`.

**Race with Claude Code's own refresh:** refresh tokens are single-use. If both your tool and Claude Code attempt a refresh with the same token simultaneously, whichever calls second gets a 4xx and the new token written by the first caller. Mitigation: defer the first expired sighting one poll cycle to give Claude Code a chance to refresh on its own; only refresh yourself if the token is still expired on the next poll. The losing-side 4xx is recoverable — next poll re-reads `.credentials.json`, picks up the rotated token, proceeds normally.

## Rate limiting (important)

Tracked in [claude-code#31637](https://github.com/anthropics/claude-code/issues/31637) and [claude-code#31021](https://github.com/anthropics/claude-code/issues/31021).

- Short-interval polling triggers `HTTP 429 rate_limit_error`. Rapid dev-loop restarts are a common trigger.
- **There IS a `Retry-After` header, and this file said there wasn't for months.** Corrected 2026-09-11
  against live 429s from this route, which carried `retry-after: 832` and `retry-after: 2449`. The old
  claim came from a client that never looked: `reqwest`'s `resp.text()` **consumes the response and
  takes the header map with it**, so reading the body first and the headers second yields an empty map
  on every failure — which reads exactly like a server that sends no headers. Read headers before the
  body. (General form: a negative result from one probe is a reason to check how you probed.)
  - Values in the wild also include `retry-after: 0` and the header genuinely absent, so treat a
    non-positive or missing value as *"told you nothing"* rather than as *"retry now"*.
  - The value is in delta-seconds here, not the RFC-2822 date form the spec also permits. Parse both.
  - Cap whatever you parse before acting on it — a garbage value turns into an indefinite self-ban,
    and the user has no way to see why the figures stopped moving.
- **Honour the deadline across restarts, or you never learn its length.** The window it names outlives
  any single process, so an in-memory deadline is reset by the very event that most often causes the
  429 in the first place (a dev-loop restart). Persist it to disk, skip the poll while it is live, and
  replay the last good sample so the UI keeps showing a real figure instead of blanks.
- **Count your requests per launch, not per interval.** A ten-minute poll looks harmless and is not the
  thing that trips this: an app that fires one request at startup makes one request per *deploy*, and a
  working session produces a dozen of those in the time one interval covers. Skip the opening request
  when a stored sample is younger than the interval.
- Rate-limit quota is **pooled per organizationUuid**, not per-account ([claude-code#41886](https://github.com/anthropics/claude-code/issues/41886)).
- **Polling every 10 minutes is stable in practice** (verified on a Max subscription). Still retain last-good values on 429 since community reports indicate recovery isn't always immediate.
  - Not a guarantee: on 2026-11-15 a 10-minute poller that had run clean all day got a 429 with
    `retry-after: 3600`, while a second machine on the same account had sent one request in 24h. Its
    only extra traffic that hour was one token refresh. The quota is pooled, and the Claude Code sessions
    running on both machines call the same route unlogged, so the refusal cannot be pinned on the poller.
    Plan for an hour-long block at any cadence.

## Messages-API fallback

The same utilization/reset data is exposed on every `POST /v1/messages` response as headers — useful when the OAuth endpoint is 429'd:

| Header | Meaning |
|---|---|
| `anthropic-ratelimit-unified-5h-utilization` | 0.0–1.0 fraction |
| `anthropic-ratelimit-unified-5h-reset` | unix seconds |
| `anthropic-ratelimit-unified-7d-utilization` | 0.0–1.0 |
| `anthropic-ratelimit-unified-7d-reset` | unix seconds |
| `anthropic-ratelimit-unified-status` | `rejected` → force 100% |
| `anthropic-ratelimit-unified-reset` | overall, used when per-bucket reset missing |

Upstream monitor sends a 1-token ping to `claude-haiku-4-5-*` and reads the headers off the response when the primary endpoint fails.

## 5h window can reset between polls

Polling every 10 minutes and caching the snapshot for display: the 5h window can close and reopen inside that interval. The cached `resets_at` is now in the past relative to `Date.now()` — the "time remaining" UI renders as `--:--` or negative until the next scheduled poll picks up the new window's `resets_at`.

**Mitigation:** when the displayed remaining goes ≤ 0, trigger an out-of-band refresh from the UI. The server should keep a rate-limit floor (e.g. 60 s) so the trigger can't spam Anthropic during the brief expired window. Without that floor, every re-render during the stale period would fire a refresh.

## The 7-day window resets mid-window too

The `seven_day.utilization` figure is not monotonic inside a window. Over June–October 2026 one account saw ten drops to 0% between scheduled weekly resets (about one every two weeks), each with `seven_day.resets_at` left exactly where it was, and in every case the figure stayed low afterwards — a real reset, not a glitch. Most followed no 5-hour cap. Consequences for anything reading this endpoint:

- **A reset detector keyed only on `resets_at` moving forward misses these.** Count a reading that drops to near zero (≤5%, at least 10 points under the previous one) as a reset too; requiring both halves rejects small dips, such as one 34% → 23% reading seen in the same data.
- **"The percentage only rises inside a window" is false**, so a running max or a carried value spans the reset and reports the spent window's figure.
- **`resets_at` has at times come back `null`** for the 7-day bucket (often the 5-hour one too) after a 7-day reset, for anywhere from seconds to most of a day, with utilization at 0. Every such stretch began at a 7-day reset; none followed a 5-hour event alone, and none occurred after early September 2026.
- **The 7-day `resets_at` jitters by under 3 s** between polls of one window (the 5-hour one by about a minute), and the scheduled weekly reset falls at the same weekday and time each week.
- **A poll landing within a second after a scheduled reset can still report the old window**: one read 100% with the old `resets_at` 53 ms after the reset. Judge a sample against its own `resets_at`, with a little slack, rather than against when it was taken.

## Reference implementations

- [CodeZeno/Claude-Code-Usage-Monitor](https://github.com/CodeZeno/Claude-Code-Usage-Monitor) — Rust, `ureq`, native-tls, hand-rolled ISO-8601 parser, WSL multi-distro credential-hunt, auto-refresh via `claude -p .`. Minimal deps, ~200 LOC core.
- The claude-code-dashboard repo's `src-tauri/src/usage_limits.rs` — reqwest+chrono, refreshes the OAuth token itself, no Messages-API fallback, configurable poll interval via config.json.
