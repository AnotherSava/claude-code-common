---
name: ports
description: >-
  Allocate and record TCP ports from one committed registry, so none is guessed or shared.
  TRIGGER when: a project needs a port (dev server, sidecar, database, probe server, tailnet front
  port); a collision or EADDRINUSE is diagnosed; a port's owner is in question ("what is on 3942?", "can
  I use 8000?"); a port is retired; or the registry needs checking.
  DO NOT TRIGGER when: the port is inside a Docker network, or publishing on the tailnet
  (`shared/tailnet_publish.py`) beyond picking its front port.
allowed-tools: Bash, Read, Edit, Glob, Grep
---

# Allocating a port

One registry, `registry.json` beside this file, records every port this machine's projects take, keyed by
use case. `scripts/ports.py` is the only writer. Read its module docstring before changing it — it carries
the scope model and why liveness is not an oracle in either direction.

**Never choose a port by reading a config file, grepping for a free-looking number, or defaulting to 3000.**
That is what produced the collisions this registry exists to end, 3000 among them — printlab's dev port, and the fallback of the guess-from-`package.json` rule the deploy script used before it asked the registry.

## Assigning a port to a new use case

Run this and use the number it prints. It is idempotent on the use case, so a script may call it on every
run; it writes only the first time.

```bash
python3 ~/.claude/skills/ports/scripts/ports.py allocate \
  --use-case <slug> --owner <repo-or-app> --notes "<why this number>"
```

- `--owner` is the repo's **GitHub repository name**, which every clone agrees on, whatever its folder is
  called — `python3 ~/.claude/skills/ports/scripts/ports.py repo-name` prints it from inside the repo. Only a
  repo with no GitHub origin is named by its folder, and something that is not a repo by the app or device.

- `--use-case` is the registry's key: lowercase words joined by single hyphens, naming the *thing that
  listens* rather than the project — `tripit-booking-extract`, not `tripit-port-2`. One project with two
  listeners has two use cases.
- `--notes` is what the next reader gets instead of the session this came from. Say what listens, how it is
  started, and anything that makes the number hard to change.
- `--port N` for a number fixed outside this machine. Required for `--scope remote` and `--scope container`,
  which name ports this machine does not allocate.
- `--pinned "<why>"` when the number cannot be changed — an OAuth redirect URI registered with a provider, a
  URL-restricted API key, a protocol default something else assumes. Required for a port in the WHATWG
  blocked set, below 1024, or in the ephemeral range.
- `--front-for N` when the port is a `tailscale serve` front for a local origin port.

`allocate` steps over any pool port that is claimed, unusable, or **live on this machine right now**, and
says on stderr what it stepped over. A live holder nothing claims is a finding: record it before moving on.

**The registry is committed, so an allocation leaves an uncommitted change in the dotfiles repo.** When the
allocation happened while working in another project, report that diff to the session that owns the dotfiles
repo (the `peer` skill) and leave the commit to it.

## Correcting a claim that already exists

```bash
python3 ~/.claude/skills/ports/scripts/ports.py amend \
  --use-case <slug> [--notes "<text>"] [--pinned "<why>"] [--front-for N]
```

It needs at least one of the three, it refuses a use case the registry does not hold, and it re-checks the
whole registry before writing, so a change that would leave a document `check` rejects writes nothing.
Changing nothing is reported rather than passed over in silence.

`amend` never moves a port. A number that has to change is `release` followed by `allocate --port <n>` with
the new number given explicitly: those are two commands with the old number unclaimed between them, and
naming the port makes the second one refuse if something took it rather than quietly pick another.

**Do not reach for `allocate` here.** It is idempotent on the use case because a launch script calls it on
every run, so it never writes to a claim it found: a `--pinned` or `--front-for` disagreeing with the record
exits 1 and names `amend`. A disagreeing `--notes` is dropped without a word, since `dev-port.mjs` sends a
generic note at every launch and a hand-written one differs from it by design.

A field `amend` does not reach — the port, the owner, the scope, `machines` — is still a hand-edit of
`registry.json` followed by `check`.

**Re-read a repo's notes whenever its convention adoption number moves.** A dev-server note restates the
owning repo's dev script, so that repo adopting v15 replaces the script and leaves the note describing a
launch path that is gone. Nothing reports it: `check` reads the registry's structure and this machine's live
ports without comparing a note to the repo it describes, and `ports-from-registry` runs in the owning repo's
gate, where the registry's wording is out of reach.

## Answering "what is on port N?"

```bash
python3 ~/.claude/skills/ports/scripts/ports.py list              # every claim
python3 ~/.claude/skills/ports/scripts/ports.py get --use-case <slug>   # one use case's port
python3 ~/.claude/skills/shared/port_probe.py verdict <port>      # what holds it right now
```

The probe is the second half of the answer and it is the half that finds the holder no process listing
shows. A `tailscale serve` mapping's listener lives in a root-owned system extension, so an unprivileged
`lsof` prints nothing about a port that cannot be bound — which is the shape of every "EADDRINUSE but the
port is free" report. `verdict` tries the bind as well as the listing, and names the mapping when that is
what holds it.

## Retiring a port

```bash
python3 ~/.claude/skills/ports/scripts/ports.py release --use-case <slug>
```

Only an `assigned` claim can be released. A `reserved` one records something this machine does not control —
the OS, a vendor default, another host — and releasing it would hand the number to something else.

### Retiring a folder's dev-server claims

A dev server's claim and its tailnet front's are keyed on the project folder's name, so a folder that is
removed or renamed strands both: no other folder derives those use cases, and each holds its port for good.
The `worker` skill's removal and the `move-project` skill's rename both retire them with this section. Read
the two use cases from the folder before it goes, and the port of each one the registry holds:

```bash
python3 ~/.claude/skills/ports/scripts/ports.py dev-use-case --from <folder> --role server
python3 ~/.claude/skills/ports/scripts/ports.py dev-use-case --from <folder> --role tailnet
python3 ~/.claude/skills/ports/scripts/ports.py get --use-case <use case>   # exit 1: never claimed
```

When the tailnet use case holds a port, unpublish that front first. Then release each claim:

```bash
python3 ~/.claude/skills/shared/tailnet_publish.py unpublish-port <front port>
python3 ~/.claude/skills/ports/scripts/ports.py release --use-case <use case>
```

The `tailscale serve` mapping lives in tailscaled, and `release` edits only the registry. A mapping left in
place keeps holding the front port and keeps proxying to the released origin port: once the old server
stops, `allocate` finds nothing on that number and can hand it to another project, whose dev server then
answers at the old front's URL. An `unpublish-port` that exits 1 saying the port fronts nothing found no
mapping there, so that front was never published, and its claim is released all the same.

## Checking the registry

```bash
python3 ~/.claude/skills/ports/scripts/ports.py check                  # the registry as a document
python3 ~/.claude/skills/ports/scripts/ports.py check --live           # ...and what this machine takes that it does not record
python3 ~/.claude/skills/ports/scripts/ports.py check --repo <path>    # ...and whether one repo gets every port it owns from the registry
```

Exit 0 clean, 1 problems found. `--repo` reports two things, and the second is why the first is worth
anything:

- **A port literal in a launch-determining file** — `package.json` scripts, `scripts/`, a compose host
  publish, a Vite config, `src-tauri/src/config.rs`, `build.gradle.kts` — which is a second copy of a
  number the registry owns, and the copy the process reads. Allowed once the registry records it as
  `pinned`: a number fixed by an outside party, a default compiled into a binary, a vendor's own port,
  or a literal in a file no launch path ever runs — a recipe a person follows by hand.
  A literal for a port on another host, such as a test server's loopback, is allowed by a pinned
  `--scope remote` claim the repo owns instead, since the machine map does not hold that number.
- **An unpinned port the registry assigns this repo that no launch-determining file asks for.** The
  resolver is looked for in the same files as the port literal, because a marker counted anywhere in the
  tree is also counted in the sentence a CLAUDE.md writes about this skill. An absent literal
  proves nothing on its own: a dev script with no `-p` and no resolver takes its framework's default and
  drifts upward on a collision, which is worse, because then no file names the port at all. Measured
  2026-10-05, printlab and what-is-next were both in that state while reporting zero literals. A claim
  carrying `front_for` is exempt, since the deploy script allocates a tailnet front port at publish time
  and the repo never names it.

Both halves turn on which repo `<path>` names, and that is its **GitHub repository name**, read from
`origin` — so two clones in differently named folders are one repo, and a linked worktree or a
subdirectory is judged as the checkout containing it. A repo with no GitHub origin falls back to the main
worktree's directory name. An `owner` naming several
repos spells them comma-separated and is matched as whole tokens, so `travel` no longer takes
`travel-map`'s exemption. Getting either wrong failed in two directions at one exit status: every pinned
literal read as another repo's while the genuine finding disappeared. The commands behind this, and what
still falls back to the directory name, are in
`~/.claude/learnings/git-identifying-the-repo-a-check-is-in.md`.

Prose is deliberately out of scope. A README telling a human which URL to open, an `.env.example` default,
a test asserting a URL, a compose healthcheck on a container-internal port — none can be resolved at launch
and all are correct to leave. Measured 2026-10-05: ten launch-path literals across the fleet against
134 in prose, examples and tests, so a scan that read everything would bury its own findings.

A `--live` notice never changes the exit status, and nor does the one about a port still pinned in a
`config/deploy.env` — in `DEV_PORT`, which the deploy script no longer reads, or in a `-p` left inside
`DEV_CMD`, which overrides the `PORT` the script exports and is therefore the copy that wins. That file
is gitignored and per-machine, so no commit here can fix it and the rule must not fail a repo for one
machine's leftovers.

`check` runs in this repo's commit gate. In a project repo the same scan runs as the convention rule
`ports-from-registry`, which version 015 introduces — so a repo that has adopted it is checked at every
commit without wiring anything, and one that has not is unchecked rather than clean.

## How a project gets its port at launch

The port is resolved when the server starts, so no file in the project carries the number. Two callers ask
the registry for the same use case and arrive at the same answer:

- `deploy-dev-server.sh` resolves the use case `ports.py dev-use-case --from <repo>` prints, exports `PORT`, kills whatever holds that port, and
  health-checks it. Nothing in `config/deploy.env` names a port any more.
- The `dev-port` command resolves it for a hand-run `npm run dev`, which is the entry point a
  launcher-only design leaves broken: a bare `next dev` with no flag and no `PORT` starts on 3000 and
  drifts upward on a collision. The dev script reads `"dev": "dev-port next dev"`; the command lives in this
  skill's `bin/`, which the dotfiles install puts on `PATH`, and asks `ports.py dev-use-case` for the use
  case just as `deploy-dev-server.sh` does, so the project carries no file for it. A repo below convention
  018 may still carry a `scripts/dev.mjs` shim that imports `scripts/dev-port.mjs` with the two names
  spelled out; version 018 replaces it. `~/.claude/learnings/shell-environment.md` explains a
  `dev-port: command not found`.

Next reads `PORT` and classifies an env-supplied port as source `env` rather than `default`, which keeps its
retry path off — so the server binds the registry's number or exits, rather than drifting. Vite reads no
`PORT` at all: `server.port` comes from its config, so a Vite project's `vite.config.ts` has to read the
variable itself and refuse to serve without it, which version 015's step 3 spells out.

A Tauri dev run needs the same number in a second place — `build.devUrl`, in a `tauri.conf.json` that is
static — so that project keeps a `scripts/dev.mjs` of its own, which writes a per-run override file and passes
`tauri dev -c <file>`. That is project logic rather than a copy of the shim, and version 018 leaves it.
Leaving the field empty selects the CLI's own dev server on 1430, which serves the last build with no error;
`~/.claude/learnings/tauri-dev-server-port.md` has the measurements.

Before changing an *assigned* port, still grep the owning repo for it: prose, `.env.example` files and
tests quote the number even when no launch path does, and they go stale silently.

## The tailnet front port

A dev server reached over the tailnet needs **two** numbers: the port it binds, and the port
`tailscale serve` fronts it on. They cannot be the same number for a server that binds the wildcard address
— the mapping takes the wildcard and tailnet addresses and leaves only loopback free, so the server starts
once and then cannot rebind its own port, while every process listing shows that port free.

`deploy-dev-server.sh` does this for a `dev-server` deploy already: on every run it allocates the use case
`ports.py dev-use-case --from <repo> --role tailnet` prints, and publishes `publish-port <front> --target
<DEV_PORT>`. For a server started any other way, allocate the front port under the use case that same
command prints rather than passing one number to `publish-port`, which refuses a same-number publish
over a wildcard-bound origin and tells you so.

A project whose origin is pinned to `localhost` — a URL-restricted API key, an OAuth redirect, a CORS
allowlist — wants no front port at all. It sets `DEV_TAILNET=no` in `config/deploy.env` and keeps the
`localhost` URL.

The measured mechanics are in `~/.claude/learnings/tailscale-serve-port-ownership.md`.
