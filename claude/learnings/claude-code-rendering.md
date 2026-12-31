# Claude Code rendering: ANSI escapes & code blocks

ANSI escape sequences (`\x1b[48;5;236m`, `\x1b[0m`, etc.) embedded inside
a code block in a response message are NOT interpreted by Claude Code's
markdown renderer — they appear as literal text (`[48;5;236m ...`).

Practical consequence: terminal-coloring techniques applied to a script's
output don't survive the round-trip when the script's stdout is captured
via the Bash tool and re-pasted in a response. Zebra-striping, syntax
highlighting, ANSI-color logs — all stripped at the render layer.

For scripts that are sometimes invoked via Claude Code and sometimes from
a real terminal, guard ANSI emission with `sys.stdout.isatty()` (Python)
or `[ -t 1 ]` (bash) so the output stays clean when captured and colored
when not.

The user's view of a `/skill` invocation comes from the model's response
markdown, not the script's raw stdout, so colors emitted by the script
don't reach the user even if `isatty()` is forced on. Only a directly-
attached terminal (e.g. `python3 script.py` from your own shell prompt)
will render the colors.

## Quick probe

To verify in any session:

    printf '\x1b[48;5;236m test \x1b[0m\n'

If the output shows `[48;5;236m test [0m` literally instead of a colored
"test" string, ANSI is being stripped or not interpreted along the path
your output is taking.

# Comments render as literal text — nothing hides them

Claude Code's terminal markdown renderer shows both HTML comments
(`<!-- x -->`) AND markdown link-reference "comments" (`[//]: # (x)`) as
literal text. Neither is hidden the way GitHub's HTML renderer hides them —
a common wrong assumption is that an HTML comment is invisible in the
terminal; it is not (verified empirically). There is no settings.json key,
env var, or output style that changes markdown rendering to suppress a
pattern. So any marker/sentinel a hook asks the model to emit WILL be
visible in the agent's terminal. Only zero-width Unicode renders invisibly,
at the cost of the model reliably reproducing exact invisible bytes.

# Rewriting displayed output: the MessageDisplay hook is per-DELTA

`MessageDisplay` is the only hook that can rewrite what the user sees. It
returns `hookSpecificOutput.displayContent`, which replaces the on-screen
text **display-only** — "the transcript and what Claude sees keep the
original", so `Stop.last_assistant_message` (read from the transcript) is
unaffected. That sounds perfect for stripping a marker from the display
while keeping it machine-readable — but it isn't usable for a trailing
marker: the compiled binary's Zod schema (the public docs are too thin;
`grep -a displayContent claude.exe`) describes `displayContent` as
replacing **"the delta"**. MessageDisplay fires per STREAMING CHUNK, not
once per whole message. A trailing marker spans token-boundary deltas, a
stateless per-delta hook can't tell which delta is last, and it forks
synchronously per chunk with a ~10s timeout that blocks TUI rendering.

Hooks that can mutate what the user sees: `MessageDisplay` (`displayContent`,
per-delta, display-only), `PreToolUse` (`updatedInput`), `PostToolUse`
(`updatedToolOutput`), `PermissionRequest` (`updatedInput`). None can
rewrite a whole assistant message after the fact. When the docs are thin on
a hook's payload/behavior, grep the installed `claude.exe` for the field
name to find its Zod schema. The Windows 2.1.358 build shows only
description strings, so there log the hook's input instead (see the
2.1.358 note under "Subagent permission prompts" in
[claude-code-integration.md](claude-code-integration.md)).

# Copying a long line out of the terminal breaks it

A code-block line wider than the terminal is drawn wrapped, and copying it from the screen keeps
the wrap as real line breaks, each continuation carrying the block's indentation. Measured
2026-10-15 on Windows: a one-line `mv … && cp <src> "<dst>" && mkdir … && printf … > file` command
handed over for `!` arrived as four lines; bash ran the first line, so `mv` succeeded and `cp` failed
with "missing destination file operand", leaving the target with neither file. A ~260-character
retry broke the same way, mid-path, and the user then tried pasting it into PowerShell.

So a command meant to be copied out of a reply:

- keeps every line shorter than the terminal is wide — split it into several short commands, one per
  fence, or one per line with every line ending in `;`, each complete on its own, rather than chaining
  with `&&`. A copy can also join the lines into one (the opposite failure below), and only the `;`
  keeps joined commands apart;
- orders the steps so a partial run is harmless — copy the new file in before renaming the old one
  away, never the reverse;
- is not handed over at all when what remains is a plain file write: the Write tool can do that part
  without the user's keyboard.
- for a script run with its output teed to a log, takes the shape `memory/feedback_route_output_not_paste.md`
  prescribes. The pipe and the log path of `bash <script> 2>&1 | tee <log>` are what push such a command
  past the terminal's width, and the break lands exactly there: measured 2026-10-30 on macOS, three such
  commands arrived as `bash <script> 2>&1 | tee` plus a second line holding the log path, so the script
  ran with no log and zsh tried to execute the path. The same command had also been put on the
  clipboard as one line, and which of the two the user pasted was not established, so whether a
  clipboard copy keeps a wide command whole is still unmeasured.

The opposite failure happens too: a copy can lose line breaks the block does have. Measured
2026-12-01 on Windows: a multi-line PowerShell block (a `foreach` loop over two registry keys)
arrived with most of its line breaks replaced by runs of spaces. Each line had been padded out to the
terminal's width, so the copy came out as one long line. Pasted into WSL bash, it failed on `(`.
Pasted into an elevated PowerShell, it failed with `Unexpected token 'foreach'`, because a statement
that ended at a line break now ran straight into the next one. A block survives both outcomes when
every line ends with `;` and no construct spans lines, so it parses whether it arrives joined or line
by line. The version written that way ran first time.

# A long `!` command's ending is the part that drops out of view

A command run with the `!` prefix streams its output while it runs (the interactive-mode docs say
"Shows real-time progress and output"). The tools reference's "Output limits" describes what the Bash
tool returns: a successful command past roughly 30,000 characters becomes a saved file plus a preview
of its first 2,000, while a failed one gets a head-and-tail excerpt of about 10,000. The `!` view
behaved like the successful case. Measured 2026-11-20: a `! deploy` of an Xcode Release build printed
55 KB, and the user saw the xcodebuild preamble with no sign of whether it had finished or succeeded.
So the verdict a build prints last is the part nobody sees.

A script meant for `!` keeps its own output short: the tool's log goes to a file under the repo's
`tmp/`, the terminal gets a heartbeat while it runs and a one-line verdict at the end, and on failure
the log's tail. The deploy skill's `deploy-make.sh` is that shape. The docs do not describe what the
live view shows mid-run (how many lines, whether a timer), so check that on the build before relying
on it.

# Edit diffs: focus view is the only way to hide them

When the user wants the inline diff after an Edit or Write gone, offer focus view. No setting, env
var, keybinding or output style removes the diff by itself: output styles change the system prompt,
not tool rendering, and `CLAUDE_CODE_BASH_EDIT_DIFF` covers only files a Bash command changed.

Focus view shows the last prompt, one summary line per tool call (an edit gets its added and removed
line counts) and the final response. `/focus` toggles it for the session. The settings key
`viewMode` takes `default`, `verbose` or `focus` and sets the view a session starts in; the schema in
the 2.1.333 binary describes it as "Default transcript view mode on startup", and `viewMode` beats
`verbose` when both are set. Outside the fullscreen renderer, `/focus` refuses to turn off a view set
by `"viewMode": "focus"` and says to remove the key and restart instead. `Ctrl+O` opens the full
transcript when a collapsed call needs reading.
