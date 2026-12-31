# Reasoning effort and ultracode in Claude Code

How hard Claude thinks per turn is one setting with five ways to set it and two different value sets,
and the docs surface almost none of it. Everything in this file was read out of the shipped binary (see
"Reading the settings schema out of the binary") against Claude Code 2.1.251.

Effort is the right knob for an agent doing work. It is the wrong one for a headless `claude -p` transform,
where `--effort low` still spends thousands of thinking tokens and `MAX_THINKING_TOKENS=0` is what actually
switches thinking off — measured in `claude-cli-headless-inference.md`.

## The two value sets are not the same, and that is the trap

| Where | Accepted values |
| --- | --- |
| Live session — `/effort`, `--effort`, `CLAUDE_CODE_EFFORT_LEVEL` | `low` `medium` `high` `xhigh` `max` |
| Persisted — the `effortLevel` settings key | `low` `medium` `high` `xhigh` |

`max` exists only as a session level. Putting `"effortLevel": "max"` in a settings file is not a valid
value for that key, so a config that looks like it pins the top level does not. Pin `xhigh` and reach
`max` per session, or use `ultracode` (see "`ultracode` is a settings key"), which forces `xhigh` rather than `max`.

## Precedence, strongest first

1. **`CLAUDE_CODE_EFFORT_LEVEL=<level>`** — an env var override. While it is set, `/effort` refuses to
   change the level and tells you to clear it first. Still so in 2.1.322, whose binary answers a pick with
   *"Not applied: CLAUDE_CODE_EFFORT_LEVEL=… overrides effort this session"*. The values `unset` and `auto`
   are not levels: both resolve to no level, and the binary's schema text lists
   `CLAUDE_CODE_EFFORT_LEVEL=unset` among the cases where no effort parameter is sent at all. So this env
   var cannot serve as a default the way `ANTHROPIC_MODEL` does for the model, which `/model` can still
   switch away from mid-session.
2. **`claude --effort <level>`** — that invocation only.
3. **`/effort <level>`** — live, mid-session. Its own help: *"`/effort` controls how long Claude thinks
   before answering. `high` for tricky bugs, `low` when you just need a quick edit."* In its slider,
   `s` applies the level to this session only and writes nothing, while Enter saves it as a default
   and so writes `modelSettings` into user settings — which is a tracked file wherever `~/.claude` is
   a symlinked checkout. `s` needs 2.1.257 or later, past the 2.1.251 this file was read from.
4. **`"ultracode": true`** in settings — forces `xhigh` outright.
5. **`"effortLevel"`** in settings — the standing default, except that in user settings it reaches only
   older models (see "A user-level `effortLevel` skips newer models").
6. **`"modelSettings": { "<canonical-model-name>": { "effortLevel": ... } }`** — per-model, same
   4-value enum. Note `ultracode: true` returns `{default, byModel: {}}`, so it **discards** every
   per-model override rather than layering over them.

The effort resolver reads the *merged* settings across all sources (user → project → local → flag →
policy). A per-model `modelSettings` entry works from `~/.claude/settings.json` like from any other
source; a top-level `effortLevel` there does not, since user settings hold it back from newer models.

**The standing default and the per-model override are not simply ranked.** Within one settings file the
per-model entry wins over that file's own `effortLevel`; the precedence list's order holds across files,
where a stronger file's `effortLevel` beats a weaker file's per-model value. The resolver builds a
`{default, byModel}` table and prefers a model's own entry wherever it has one:

```js
return Object.hasOwn(e.byModel, t) ? e.byModel[t] : e.default
```

Read out of 2.1.251 beside the layer walk that fills `byModel`. How `default` is itself resolved across
cli, env and settings was not traced, so the across-file half rests on the precedence list rather than on
this snippet.

## `CLAUDE_EFFORT` reports the level and does not set it

Claude Code writes `CLAUDE_EFFORT` into the environment of the commands it runs, holding the level the
current turn is using. Finding `CLAUDE_EFFORT=medium` in a Bash call therefore says what the session is
running at and nothing about where that came from; the variable that sets a level is
`CLAUDE_CODE_EFFORT_LEVEL`. Third-party pages describe it as read-only, and a machine where it was set
nowhere (shell profiles, Windows user and machine variables) still showed it inside a session.

## A user-level `effortLevel` skips newer models

In 2.1.333 the resolver reads a top-level `effortLevel` from user settings as a `legacyUserEffort`, and
applies it only to models on a hardcoded list (`claude-opus-4-0` through `claude-opus-5`, the Sonnets,
`claude-fable-5`, `claude-fable-5-1`, `claude-mythos-5`, `claude-mythos-5-1`) or to a model the CLI does
not recognise. Any newer model, `claude-opus-5-5` among them, ignores it and runs at its own default,
which for Opus 5.5 is `medium`. That is why sessions here ran at `medium` with `"effortLevel": "high"`
committed in user settings.

The same key set in project, local, `--settings` or managed settings becomes the table's `default`,
which every model without a per-model entry uses. From user settings, the only way to reach a newer model
is a `modelSettings` entry for it, which `model-default-guard.py` strips on the next model switch. Read out
of the 2.1.333 binary (the `POn` and `vUt` functions); the choice to keep each model's own default was
made on 2026-12-06.

## `ultracode` is a settings key, despite what its description says

```json
{ "effortLevel": "xhigh", "ultracode": true }
```

Its schema description reads *"Enable ultracode for the session: xhigh effort plus standing
dynamic-workflow orchestration. Session-scoped — typically provided via `--settings` or the
`apply_flag_settings` control request; interactive toggles never persist it. Requires workflows to be
enabled and an xhigh-capable model."*

"Session-scoped" describes what it *means*, not where it may be written — and "interactive toggles
never persist it" is the point worth reading twice: toggling ultracode in the UI never writes the key
back, so the only way to make it standing is to put it in a settings file by hand. It is then read on
every session start.

What it actually turns on is two things, and the second is the expensive one: xhigh effort, **plus** a
standing instruction to author and run a multi-agent workflow for every substantive task, with token
cost explicitly not a constraint. That is a large multiplier on ordinary turns, not only big ones.

Prerequisites, both of which fail silently if unmet: workflows enabled (`enableWorkflows`, not
`disableWorkflows`) and a model that supports `xhigh`. On a model with no reasoning-effort parameter
the CLI reports `Effort not supported` and sends none.

## Related keys worth knowing

- **`workflowKeywordTriggerEnabled`** (default `true`) — the literal word "ultracode" anywhere in a
  prompt opts that turn into the Workflow tool. This fires on a prompt *about* the setting
  ("make it ultracode by default") just as readily as on a request to use it; the opt-in reminder is a
  keyword match, not an intent read. Set `false` to disable.
- **`workflowSizeGuideline`** — `small` (<5 agents), `medium` (default, <15), `large` (<50),
  `unrestricted`. A value in any settings file overrides the `/config` row and hides it.
- **`alwaysThinkingEnabled`** — `false` disables thinking outright; effort is then moot.
- **`fastMode`** — orthogonal. Same model, faster output; `/fast` toggles it.
- **`maxEffortLevel`** (2.1.322; absent from the 2.1.251 read) — a ceiling rather than a default. Its schema
  text: anything above it, whether an `/effort` or `/model` pick, `--effort`, `CLAUDE_CODE_EFFORT_LEVEL` or a
  model default, is clamped to it on every provider. It also exists per model under `modelSettings`, where
  within one file it replaces the top-level value for that model.

## Reading the settings schema out of the binary

The CLI ships as a compiled single file, so its Zod settings schema — every key, description and enum,
including ones absent from the public docs — is recoverable but not greppable the usual way. `grep`
treats the file as binary and prints nothing useful; `strings -a` is what works:

```bash
CLI=$(readlink -f "$(command which claude)")     # ~/.local/share/claude/versions/<version>
strings -a "$CLI" | grep -oE '<key>:q\(\).{0,320}'          # a boolean key's .describe() text
strings -a "$CLI" | grep -oE '"(low|medium|high)"(,"[a-z]+")+'   # enum arrays
strings -a "$CLI" | grep -oE '.{120}<term>.{120}'           # surrounding minified code
```

Two cautions. A `which claude` that resolves to a **shell function** returns the function body, not a
path — use `command which` / `command -v -p` and `readlink -f` the result. And an enum found this way
may be one of several similar arrays; confirm which key uses it by finding that key's own schema entry
rather than assuming the widest match applies. That is exactly how the `max` asymmetry of "The two value sets are not the same" hides: the
five-value array is present in the binary, just not on `effortLevel`.

On the Windows machine neither half of that holds. Git Bash ships no `strings`, and Claude Code is an npm
install whose binary is `node_modules/@anthropic-ai/claude-code/bin/claude.exe` under the npm global
prefix (`npm root -g`), which no `which claude` resolves to. Read it with a Python heredoc instead:
`open(path, "rb").read()`, then `re.finditer` over the bytes and print a window decoded as `latin1`
around each match. Searching for `function <name>\(` then follows a minified call to its definition.

On the Windows 2.1.358 build these searches find no settings schema, so an empty result does not mean a key
or value is absent: see the 2.1.358 note under "Subagent permission prompts" in
[claude-code-integration.md](claude-code-integration.md).

The same schema is also printed in full by the `update-config` skill, which is the cheaper first stop
when the key is a documented one.
