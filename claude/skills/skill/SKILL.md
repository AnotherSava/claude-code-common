---
name: skill
description: >-
  Guidelines for creating and updating Claude Code skills.
  TRIGGER when: writing a new SKILL.md, modifying an existing skill, or the user asks about skill conventions.
---

# Skill Authoring Guidelines

Read this before creating or modifying any skill. These conventions ensure skills are consistent, minimal, and fast to invoke.

## Skill structure

```
skills/<skill-name>/
├── SKILL.md          # Entry point (required)
├── scripts/          # Helper scripts (optional)
└── references/       # Reference docs cited from SKILL.md (optional)
```

- Entry point is always `SKILL.md`
- Place in `~/.claude/skills/` for global skills, `.claude/skills/` for project-local
- Shared resources go in `~/.claude/skills/shared/`
- **Creating the directory is not enough to keep the skill.** A skills directory is normally
  ignore-everything-then-allowlist, so a new skill is untracked and invisible until you add its
  un-ignore line — see [Gitignore](#gitignore) for the exact check. Do it when you create the
  directory, not at the end; the `skill-tracked.py` hook flags a miss when the SKILL.md is
  written, but the hook is a net, not the plan.

### One skill per user-facing task, one implementation underneath

A distinct thing the user asks for gets its own skill, even when it is a thin wrapper over a
skill that already exists. Skills are the user's interface — `/repo-status` is typed,
`repos-status.py --repo .` is not — so folding a second task into an existing skill as a flag
hides it behind prose nobody reads at the moment they want it.

Single Source of Logic still applies, one layer down: the new skill gets its own `SKILL.md` and
**no `scripts/` of its own**, invoking the existing script with the argument that scopes it. Real
case: `/repo-status` is one `SKILL.md` calling `github-status/scripts/repos-status.py --repo`,
sharing its scanner, its `config/config.env` and its description cache. Duplicating the script
would have been the error that rule names; duplicating the *entry point* is what the user wanted.

The reflex to guard against is proposing a flag to avoid "a second surface" — the surface the
user counts is the skill list, not the file tree. Which surface a given tool is actually reached
through is a fact to check rather than assume: `~/.claude/memory/user_memo_access_paths.md`
records it for the memo backlog, and `feedback_deploy_script_not_skill.md` reaches the opposite
conclusion for deploy and publish, where the script is the daily path.

## Addressing Claude project data (per-project memory, sessions, etc.)

If your skill needs to read or write anything under `~/.claude/projects/<project-id>/` — most commonly a project's memory directory — see `~/.claude/skills/skill/references/claude-project-memory-paths.md`. It documents the path mangling rule, the cross-platform CWD recipe, and the common gotchas. Cite that file from your skill rather than re-deriving the algorithm.

## Frontmatter

Every SKILL.md starts with YAML frontmatter:

```yaml
---
name: <skill-name>           # kebab-case, matches directory name
description: >-              # one-line summary for the skill list + trigger rules
  What the skill does.
  TRIGGER when: <conditions>.
allowed-tools: <tool-list>   # optional — pre-approves these tools; see the allowed-tools section
---
```

### Description

The `description` field serves double duty: it appears in the skill list shown to the model, and it controls when the model auto-invokes the skill. Write it so that:

1. The **first sentence** summarizes what the skill does (shown in the skill list)
2. A **TRIGGER when:** clause lists the conditions for auto-invocation (if applicable)
3. Optionally, a **DO NOT TRIGGER when:** clause prevents false positives

**Name a skill for its scope.** A generic name over a narrow procedure hides its generic part: the `DO NOT TRIGGER` clause that keeps the narrow procedure out of the general case also keeps out the knowledge both need. When a skill carries both, split it — the generic one keeps the generic name. Measured 2026-11-03: `screenshot` held the docs-filing process and, inside it, the only route to DocShot; a debugging capture matched its exclusion and fell back to a `screencapture` that cannot work.

### allowed-tools

List the tools the skill's own steps call, and no more, since the list pre-approves them. It never restricts: every other tool stays callable through the normal permission check, and `disallowed-tools` is the field that removes one. The grant lasts only the turn that invokes the skill; what ends that turn, and which calls the list cannot pre-approve even inside it, are in `~/.claude/learnings/claude-code-auto-mode-permissions.md`, under "A skill's `allowed-tools` grant lasts one turn". Use glob patterns for Bash:
```yaml
allowed-tools: Bash(git diff:*), Bash(git add:*), Read, Glob
```

### Where and how the skill runs

Those three fields describe what a skill *is*. A further set decides where it executes, on which model, and who may call it — and reaching for hand-built machinery before reading them is expensive. On 2026-09-30 three rounds of design went into a `claude/agents/` directory, read-only probe scripts and a patch-passing convention, to get behaviour these fields already provide.

| Field | What it decides |
|---|---|
| `context: fork` | Runs the skill in a forked subagent. **Not** a fork of the conversation: it starts fresh with this file and CLAUDE.md, so a skill whose input is the conversation cannot use it |
| `agent` | Which subagent type serves the fork — the route to a definition carrying `isolation: worktree`, which SKILL.md has no field for |
| `model` | The skill's model, inline or forked, even where `ANTHROPIC_MODEL` is set (`~/.claude/learnings/claude-code-model-default-persistence.md`), so a mechanical pass need not run on the session's model. It applies only when the skill is run as `/<name>`: one invoked through the Skill tool, by another skill included, runs on the invoking turn's model |
| `effort` | The fork's reasoning level, so a mechanical pass need not run at the session's level |
| `background` | Defaults to `true`, so a fork runs concurrently and reports when it finishes |
| `user-invocable: false` | Hides it from the `/` menu while leaving Claude able to invoke it — the honest setting for a skill only another skill calls |
| `disable-model-invocation: true` | The mirror: keeps it in the `/` menu and stops Claude choosing it |
| `disallowed-tools` | Removes tools from the pool while the skill is active, which is how a skill is made read-only |
| `paths` | Globs limiting when the skill activates at all |

Read the official field reference before designing anything around a skill's execution, rather than inferring the list from what other skills in this repo happen to use. Two traps measured the same day: a backgrounded fork runs with a narrower tool set that excludes `Grep` and `Glob`, so a step written around them loses itself silently; and a fork's edits land outside the session's checkpoints, so `/rewind` cannot undo them. `~/.claude/learnings/claude-code-skill-profiling.md` carries both, with what each costs.

## Writing the skill body

### Be prescriptive, not conversational

Skills are instructions, not documentation. Write them as numbered steps with exact commands. The model follows them literally — vague guidance produces inconsistent results.

### Reference shared rules

Don't duplicate conventions that exist in shared files. Reference them:
```
Read `~/.claude/skills/shared/bash-rules.md` for bash command constraints.
Read `~/.claude/skills/shared/commit-message-rules.md` for commit message formatting.
```

### Don't leave the detail in two places

When a new skill covers ground an existing memory or learning already documents, the skill takes the operational detail and the older file slims to a pointer — never both in full. Two full copies drift the moment one is updated, and which one gets read depends on whichever trigger fired first.

Update the pointer sites in the same change: the `CLAUDE.md` index line, and any hook whose injected reminder cites the old file. Keep in the memory only what the skill can't carry — the preference itself and the *why* — since a memory is always loaded while a skill is invoked on demand.

**A skill that fronts another skill's script states neither its preconditions nor its refusals.** The memory-and-learning case resolves the other way — the skill takes the detail and the older file becomes a pointer — while a fronted skill still owns and enforces its own guard, so the detail stays with it. Offer, run it, and report what it said. Measured 2026-10-09: `/wrap-up`'s ship step asserted that the publish script refuses an unpushed tree, which a project setting `ALLOW_DIRTY_PUBLISH=1` waives, so the copy contradicted the `publish` skill's own page and would have withheld the offer for good on exactly the projects carrying that waiver.

### Extract optional depth into `references/`

SKILL.md should carry only what every invocation needs. Deep, situational, or rarely-touched knowledge belongs in `references/<topic>.md` with a short pointer from SKILL.md describing *when* to consult it. The model reads the reference on demand, so the entry point stays lean and the detail loads only when relevant.

Good candidates for extraction:
- Recipes used by only a minority of invocations (e.g. a complex error-recovery flow, an uncommon platform variation)
- Long tables, example matrices, or edge-case catalogs
- Background rationale that helps when something goes wrong but isn't needed on the happy path
- Cross-skill knowledge where SKILL.md-level duplication would drift (the "Addressing Claude project data" section below is an example — most skills don't need path mangling, so it lives in `references/claude-project-memory-paths.md`)

Pointer style — cite with enough context that the model knows when to follow the link:
```
If <condition>, see `references/<topic>.md` for <what it covers>.
```

Keep it a one-liner in SKILL.md; the reference carries the depth.

### One recipe per case when the subject varies by project

A skill that has to work across projects of different stacks or shapes is a recipe book, not one procedure stretched over all of them. An early step settles which case the project in hand presents and names the recipe to read. Each recipe is one file under `references/`, and the steps every case shares stay in SKILL.md.

- Enumerate the cases by reading the projects the skill will serve, before writing any recipe.
- Write a recipe only for a case one of those projects presents. For a case none of them has yet, the early step says to stop, settle the design with the user, and route what was built back to the skill as a new recipe.
- Where the per-stack work is mostly a script, make the same choice with probes in the Context section, each exposed as a named field (`test -f Cargo.toml`, `ls src/*.csproj`), and one script per target under `scripts/`. The `deploy` skill is that form.
- Where the per-stack work is instructions, the recipe file holds them. A difference that fits inside a step every case shares stays in that step, as the `auth` skill's gated and open shapes do in its wiring step; a case that changes what the steps do gets its own recipe.

The preference behind this, and where it came from, is in `~/.claude/memory/feedback_recipes_over_universal_procedure.md`; why a skill is generalized in place rather than forked into a project under the same name is in `~/.claude/memory/feedback_generalize_global_skills.md`.

### Always confirm before destructive actions

If the skill performs irreversible operations (commits, pushes, deletes, moves), require explicit user confirmation before executing. Show the plan first, then ask.

### Scope guard

State explicitly what the skill does NOT do. An "Out of scope" section prevents scope creep:
```
## Out of scope
- Do NOT amend existing commits
- Do NOT create or switch branches
```

## Injecting dynamic context with `!` commands

The `!`\`command\`` syntax in SKILL.md runs shell commands **automatically as preprocessing** before the skill content reaches the model. The command output replaces the placeholder inline — the model never sees the command, only the results. This eliminates the reconnaissance phase entirely.

See `~/.claude/learnings/skill-context-evaluator.md` for known limitations, workarounds, and which commands work reliably in context.

### How to write a Context section

When creating or updating a skill, identify every piece of data the skill needs before it can start its real work. For each one, add a labeled `!` line. Place the **Context** section at the top of the skill body (before the first process step).

Format — each line is a labeled command (backticks are escaped in these examples so invoking THIS skill doesn't execute them — preprocessing runs `!` lines even inside fenced code blocks; write them unescaped in your skill):
```markdown
## Context
- Uncommitted changes: !\`git status --short\`
- Diff summary: !\`git diff HEAD --stat\`
- Recent history: !\`git log --oneline -10\`
- Build errors: !\`npm run build 2>&1 | tail -n 50\`
```

For commands too complex for a single line, use a script:
```markdown
- Precondition checks: !\`bash ~/.claude/skills/<skill-name>/scripts/preflight.sh\`
```

### What qualifies as a context command

- **Read-only** — avoid mutations. Exception: idempotent setup commands (e.g. `git reset HEAD` to unstage) are allowed if they must run before the data-collection commands that follow.
- **No command substitution** — `$()` inside `!` commands is blocked by the permission checker. Use simple commands or fallback chains with `||` (e.g. `git rev-parse --abbrev-ref @{upstream} 2>/dev/null || echo NO-UPSTREAM`).
- **No revision range against `@{upstream}`** — `HEAD..@{upstream}` or `@{upstream}..HEAD` in a `!` line is refused before the skill loads in manual permission mode (the checker reads the unquoted `{` beside `..` as brace expansion), and handed back to be run as a numbered command in auto mode. The bare ref is fine. A range goes in a process step, as `pull` step 1 does; `~/.claude/learnings/skill-context-evaluator.md` has the measurements.
- **Deterministic** — runs the same way on every invocation, not conditional on prior results. Commands that can legitimately fail (e.g. `gh pr view` when no PR exists) must go in the skill body, not in context — the context evaluator treats any non-zero exit as a fatal error.
- **Labeled** — the label describes what data the command provides
- **Output-scoped** — limit output to what the skill actually needs. Use flags (`--short`, `--oneline`, `--stat`, `--format`), line limits (`-n`, `--limit`, `head -n`), field selectors (`--json ... --jq`), or filters (`grep`, `tail`) to trim noise. Unbounded output wastes context.
- **Complete** — if a process step needs data on every invocation, that data must be in the Context section. Process steps should never need to re-run a command that Context could have provided. When reviewing a skill, scan every command in the process steps — if it runs unconditionally, it belongs in Context. Since `!` commands are replaced by their output during preprocessing, the model never sees the command text — only the label and the output. Process steps must reference context data by its **label** (e.g. "use **Diff summary**"), never by the command that produced it (e.g. not "run `git diff --stat`").
- **CWD-portable** — global skills can be invoked from any project's working directory. Context commands that read files OUTSIDE that CWD (e.g. the skill's own config at `~/.claude/skills/<name>/...`) can be denied by Claude Code's auto-mode classifier as "scope escalation". The credential-heuristic is especially trigger-happy on `.env` filenames. See "Cross-CWD safety" below.

### Process steps should use context output directly

Since `!` commands are preprocessed, the data is always present when the model reads the skill. Process steps should reference the context output directly — no need to re-run commands or check whether data is available. When referring to context data in process steps, use the **same label** from the Context section (e.g. "**Ignore rules** from Context above"), not the underlying filename or command — the model sees labels, not filenames.

### Prune unused context items

Every context item must be referenced by at least one process step (by its label). When reviewing or updating a skill, scan the Context section and remove any items that no process step uses — unused context wastes the preprocessing budget and pollutes the model's input with irrelevant data.

### Cross-CWD safety

A user can invoke any global skill from any project. The skill's own config / reference files live in `~/.claude/skills/<name>/`, which is *outside* the user's CWD whenever the CWD isn't `~/.claude/`. Claude Code's auto-mode classifier runs heuristics on every Bash command — when a `!` Context command reads outside the CWD, especially from `.env`-suffixed files, it may deny with: `"scope escalation beyond the <repo> repo and may expose credentials"`.

Mitigations, in order of preference:

1. **Existence-check, not content-read.** Use `!` + `test -f ~/.claude/skills/<name>/config/<file> && echo PRESENT || echo MISSING` and branch on the literal `PRESENT`/`MISSING` in process steps. No file content is read; the credential heuristic doesn't fire.
2. **Avoid `.env` filenames** for skill-local config. Use `.conf`, `.ini`, `.txt`, or no extension. The classifier treats `.env` as credential-bearing regardless of actual contents.
3. **Whitelist with `:*` wildcard** in `allowed-tools` when the compound form `cmd && X || Y` is needed:
   `Bash(test -f ~/.claude/skills/<name>/config/<file>:*)`. The `:*` allows arguments and shell continuations after the prefix.
4. **Read content via the `Read` tool**, not Bash, when content really is required. `Read(~/.claude/skills/<name>/config/<file>)` declared in `allowed-tools` doesn't go through the Bash classifier.

If the skill's own script (`Bash(python ~/.claude/skills/<name>/scripts/<script>)`) is also denied when invoked from outside CWD, the user can add a project-local or global permission rule in `settings.json` allowing scripts under `~/.claude/skills/`.

## Full-width terminal output

When a skill renders output meant to fill the terminal — a table, an aligned/wrapped listing — its helper gets the width from `skills/shared/terminal_width.py`. Import it; do not write a second detector. The failure it prevents is invisible, so a drifting copy reports a wrong width exactly as confidently as a right one.

```python
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shared"))

from terminal_width import terminal_columns  # noqa: E402 — needs the sys.path line above

width = terminal_columns(100)  # the argument is the fallback when nothing can be detected
```

**Why the obvious probes don't work.** A helper's stdout is **piped** (the `!` context capture, or the Bash tool), so `shutil.get_terminal_size()`, `tput cols` and `$COLUMNS` all report their own defaults rather than the window, and /dev/tty is `device not configured`. None of them fail loudly — measured 2026-09-19, `tput cols` answered 80 in a 147-column pane. The shared module walks up the process chain to the harness, which does own the pane's pty, and reads its winsize; it also takes the ≈2-column gutter off, since Claude Code's TUI indents tool output and content exactly as wide as the window loses its right edge.

Two things the module cannot do, which stay the skill's job:

- **Windows.** A console is not a pty, so detection returns nothing there. The skill asks the **PowerShell tool** to evaluate `$Host.UI.RawUI.WindowSize.Width` — that tool specifically; `powershell.exe` from Bash gets its own console and reports the wrong value — subtracts the gutter itself, and passes `--width <N>`. Keep `--width` honored ahead of detection for exactly this. Add `PowerShell` to `allowed-tools`.
- **Context `!` lines.** Width-dependent rendering must not live in one. Those capture with no ancestor tty in reach, so they always render at the fallback; put the render in a process step.

Working examples: `~/.claude/skills/github-status` (a bordered table) and `~/.claude/skills/memo` (a wrapped, aligned listing).

## Is the destination published?

Ask this **before writing the skill's content**, not before committing it. The Gitignore section answers "will this be tracked?"; it does not answer "will this be *public*?", and a skill can be correctly tracked straight into a public repo.

```bash
gh repo view --json isPrivate,nameWithOwner,visibility
```

Most skills are pure method and publish fine. What does not: per-host inventories, which systems are unprotected, where sensitive or personal data sits, account identifiers, internal hostnames and schedules. None of it looks like a credential, which is exactly why it reads as safe to write.

When a skill needs both, **split by sensitivity rather than trimming**: the procedure stays in the public skill, the inventory moves to the private repo that owns the thing it describes, and the skill points at it via a sibling checkout — refusing to proceed when that checkout is absent rather than guessing. See `~/.claude/learnings/cross-repo-rule-delegation.md` for the delegation mechanics and `~/.claude/memory/feedback_check_destination_visibility.md` for why storing it once where it belongs beats keeping a redacted copy.

Doing this first matters because it is cheap first and expensive later: by the time the content exists it has been *shaped* around the wrong assumption, so the fix is a restructure rather than a decision.

## Gitignore

A skills directory is usually covered by an ignore-everything-then-allowlist rule, so a new skill can end up untracked with no signal at all: it never appears in `git status`, and the only copy lives on the machine that created it. Add the un-ignore line **when you create the directory** — don't defer it to a final check, and don't skip it because the skill obviously sits inside a tracked repo.

Do not "simplify" this by inverting the rule to commit-everything-except. The allowlist is
deliberate: the skills directory also holds third-party skills the user installed (plugins,
`~/.agents/skills`), and an inverted rule would start tracking those into the dotfiles repo.
Deny-by-default with a per-skill opt-in is the correct posture; its one cost is the missed line,
which the audit and the write hook below exist to catch.

The `skill-tracked.py` PostToolUse hook runs this check automatically when a `SKILL.md` is written, and reports the ignoring file, line and pattern. Treat it as a backstop for the case you forgot, not as the mechanism — it fires only on `Write`, only for a file named exactly `SKILL.md`, and only after the fact. A skill added any other way still slips through, which is what the audit below is for.

Ask git instead of reading an ignore file by hand:

1. Resolve the symlink — `readlink ~/.claude/skills` gives the real directory inside the dotfiles repo.
2. From that repo, check the new skill by its **repo-relative** path, with the trailing slash: `git check-ignore claude/skills/<skill-name>/`

Interpret the result:

| Result | Meaning | Action |
|---|---|---|
| exit 1, no output | not ignored | tracked — done |
| exit 0, the path echoed back | ignored | run `git check-ignore -v claude/skills/<skill-name>/` for the `<file>:<line>:<pattern>` that hides it, add `!claude/skills/<skill-name>/` to that file beside its siblings, and re-run the bare form until it exits 1 |
| exit 128, `is outside repository` | the `~/.claude/...` symlink path was passed | retry with the resolved path from step 1 |

Three traps this avoids:

- **Checking a file that can't hold the pattern.** The allowlist normally lives in the dotfiles repo's own `.gitignore`, not the global one (`git config --global core.excludesfile`). Inspecting only the global file reports "nothing excludes it" while the skill stays untracked. Only `check-ignore` names the file and line that actually decides.
- **Reading exit 128 as success.** It is non-zero, so a bare `if git check-ignore …; then` classifies the skill as tracked when the path was merely unresolvable.
- **Deciding on `-v`'s exit status.** It exits 0 on any matching pattern, the `!` line the allowlist is made of included, so the verbose form answers "ignored" for a skill that is correctly re-included and the check never clears. A trailing-slash directory argument happens to suppress that, so a `-v` check of `claude/skills/<name>/` gets the right answer while the same check written without the slash does not — `~/.claude/learnings/gitignore-anchoring-and-scope.md` has the measurement. Relying on the slash is what makes the bug hard to find. The bare form decides; `-v` only names the rule.

To catch skills that are already missing an entry, audit them all from the repo root:

```bash
bash ~/.claude/scripts/audit-skill-tracking.sh
```

It prints one line per skill that a wildcard rule is swallowing, and nothing when all are
accounted for. It covers both layouts (`claude/skills/` and a project's `.claude/skills/`).

An entry is cleared one of two ways, and both are durable:

- **Keep the skill** — add `!claude/skills/<name>/` to `.gitignore` beside its siblings.
- **Keep it local on purpose** — add its directory name to `claude/untracked-skills.local.txt`
  (next to `skills/`, so the blanket `skills/*` rule cannot swallow the file recording the
  decision). That file is itself gitignored and per-machine: which skills are deliberately unshared
  differs between machines, so committing it would push one machine's decisions onto the other. A
  fresh clone has no file and decides each skill again there.

Two further cases are filtered without needing an entry: symlinked skills, whose content is
installed elsewhere and was never this repo's to commit, and skills matched by an *exact*,
wildcard-free path in `.gitignore`, which already reads as a deliberate exclusion.

Never leave such a decision in conversation alone — it dies at the next `/clear`, and the skill is
raised again on every commit thereafter.

`/wrap-up` runs the same script, so a forgotten skill also surfaces at the moment it would
otherwise be left out of a commit — the case the write hook cannot see, because it only fires
when a `SKILL.md` goes through the Write tool. A directory that was copied, moved, renamed, or
unpacked by a plugin reaches the repo without one.

Don't hand-roll this with `ls`. A shell that classifies (`ls -F`, or an `ls` alias) appends `/` to
directories and `@` to symlinks, so piping `ls` through `sed 's|$|/|'` yields `annotate//` and
`firecrawl@/` — paths that do not exist. `check-ignore` still matches those against a broad
pattern like `claude/skills/*`, so the audit looks correct while silently mis-reporting under a
narrower one.

Every line of output is an untracked skill; no output means all are tracked. A skill that should also be *published* needs its `### <Title>` section in the repo README — being tracked is necessary, not sufficient.

## Shell environment

Skills that add a shell command, as a bash function (like `build` and `deploy`) or as a script in a `bin` directory on `PATH` (like `dev-port` and `worker`), should reference `~/.claude/learnings/shell-environment.md` for the canonical list of expected commands and the verification checklist. When adding a command of either kind to a skill, update that file too.

## Cross-platform scripts (Windows + macOS)

Skills run on both Windows (Git Bash) and macOS (zsh/bash), so every script and `!` context command a skill emits must work on both — never assume one OS.

- **Shell rc file** — don't hardcode `~/.bashrc`. Detect the target per-OS (zsh on macOS, bash on Windows Git Bash / Linux) and grep across all candidates when checking whether a function is installed. Reuse the probe the `deploy` / `build` skills already use:
  ```bash
  case "$(uname -s)" in Darwin) echo "~/.zshrc" ;; MINGW*|MSYS*|CYGWIN*) echo "~/.bashrc" ;; *) [ -n "$ZSH_VERSION" ] || [ "${SHELL##*/}" = "zsh" ] && echo "~/.zshrc" || echo "~/.bashrc" ;; esac
  ```
- **OS-specific commands** — branch on `uname -s` and give both arms (as the Full-width terminal section does: the shared detector on macOS/Linux vs the PowerShell tool on Windows). Never emit a command that exists on only one OS without a fallback.
- **Stay POSIX** — a snippet appended to the rc may run under bash *or* zsh. Use constructs both accept (`[ … ]`, `case`, `$( )`); avoid bash-only `[[ … ]]`/arrays where a POSIX form works, and avoid zsh-only syntax.
- **Beware tool flag drift** — macOS ships BSD `sed`/`grep`/`date` whose flags differ from GNU (e.g. `sed -i` needs an arg on BSD). Prefer portable invocations, or cross-platform tools the skill can already rely on (`git`, `node`, `python`).
- **Paths** — forward slashes everywhere (see Conventions); `~`/`$HOME` resolve on both; never assume drive letters.
- **Verify on the OS you're on, and reason explicitly about the other** before shipping — a Windows-only `!` command silently breaks a macOS user's skill run, and vice versa.

## Conventions

- **One command per Bash call** in skills that use `allowed-tools` with Bash patterns (see `~/.claude/skills/shared/bash-rules.md`)
- **Imperative mood** in instructions ("Run", "Check", "Ask the user")
- **No `cd`** — the working directory is the project root
- **Forward slashes** in all paths (Windows bash compatibility)
- **Heredocs** for multi-line content passed to commands
