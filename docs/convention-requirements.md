# What the conventions require

The set as it stands. Each row is one **version** — a change a repo takes on by running `/adopt` once. A ✓ under *Re-checked* means the version also handed a **rule** to the checker, so the property keeps being asserted at every commit rather than only on the day it was adopted. *Asks you* says whether adopting the version can stop to ask you something: never, always, or sometimes, in the repo states its README's `asks:` line names. A ✓ under *A fork may decline* means a fork — a repo whose `origin` is yours and whose `upstream` remote is someone else's — may leave the version out, because it shapes the project rather than the Claude tooling around it.

[Conventions](convention-versions.md) explains how versions, rules and the record work. This page is only what they ask for.

| | Requires | Applies when | Asks you | A fork may decline | Re-checked |
|---|---|---|---|---|---|
| **v1** | the memo backlog is a directory of one file per memo, addressed ones in `done/` carrying the date they were closed | the repo has a backlog | sometimes | | |
| **v2** | a project `.gitignore` hides nothing the repo must commit, and repeats no rule that belongs to the machine's global excludes file | the repo commits a `.gitignore`, or git hides a required path | sometimes | | ✓ |
| **v3** | each memory file opens with frontmatter, and `MEMORY.md` links them by bare name | `.claude/memory/` holds a memory file | sometimes | | ✓ |
| **v4** | a transcrypt-encrypted path normalizes its line endings, so the same file does not re-encrypt differently on each machine | `.gitattributes` marks something `filter=crypt` | sometimes | | ✓ |
| **v5** | a Node project declares its `engines.node` range, enforces it rather than leaving it advisory, and pins the npm version | the repo holds a `package.json` a person maintains | sometimes | ✓ | ✓ |
| **v6** | a LICENSE sits at the root, because a repo carrying none grants nothing to anyone who obtains a copy | always | always | ✓ | |
| **v7** | a Jekyll `remote_theme` names a tag, so the published site cannot change because someone else pushed to their default branch | the repo has a `docs/_config.yml` | sometimes | ✓ | ✓ |
| **v8** | a compose service is named after its project, because the service key becomes a DNS alias on every network it joins and a generic one collides with a neighbour's | the repo deploys to the shared host | always | ✓ | ✓ |
| **v9** | the commit gate runs whatever actually gates the deploy, and calls the conventions checker | always | sometimes | | |
| **v10** | every memo v1's split produced sits on the side its checklist marker asked for, since v1 asserted only that each line reached *some* file | the repo's backlog was once a `memos.md` checklist | sometimes | | |
| **v11** | a Cloudflare Worker's script name is its project's own, and every hostname it claims opens with that name, because a DNS zone is a namespace every project taking hostnames in it shares | the repo holds a `wrangler.toml` | always | ✓ | ✓ |
| **v12** | each screenshot's raw capture is committed beside it in `docs/screenshots/raw/`, so it can be re-framed on either machine without a re-shoot, and the docs site excludes that directory | the repo captures screenshots by script | sometimes | ✓ | ✓ |
| **v13** | a project `.gitignore` drops its own `/tmp/` line, because the global excludes file now ignores the agent's scratch folder at every repo's root | the root `.gitignore` carries `/tmp/` | never | | |
| **v14** | a locked `tray-icon` is 0.25.1 or newer, because an older one keeps its menu attached to the status item and macOS 27 takes the tray's left click for that menu, leaving the app's own handler unreached | a `Cargo.lock` a person maintains holds a `tray-icon` package | never | ✓ | ✓ |
| **v15** | a server's port is resolved from the ports registry at launch rather than written into a dev script, so the one literal that stays is the one the registry records as `pinned` and unmovable — and a port the registry assigns the repo is asked for by a launch-determining file there, since a repo that resolves nothing holds no literal either | the registry assigns the repo a port, or a launch-determining file the repo would commit holds a port literal | never | ✓ | ✓ |
| **v16** | a capture script calls the shared screenshot tools from the `screenshot` skill's directory, calls the contact-sheet builder from the `docs-screenshot` skill's directory, and lists windows through DocShot, because the tools moved with the procedure and nothing reports a caller left on the old path | the repo's tracked files name `docs-relevance`'s scripts or `window_list.swift`, or a CLAUDE.md screenshot opt-out names `docs-relevance` | never | | |
| **v17** | `config/deploy.env` is committed and names a `DEPLOY_TYPE`, and no per-machine `scripts/deploy.sh` stands in front of it, because a setting typed in again on each clone drifts and a wrapper's hand-written step is dropped the next time the deploy skill runs | the repo has a deploy configured on either machine | sometimes | ✓ | ✓ |
| **v18** | a dev script resolves its port through the `dev-port` command rather than a copied `scripts/dev.mjs`, because every copy differed only in two names the command derives, and a fix to the shim reached none of them | the repo tracks a `scripts/dev.mjs` that only loads the shared resolver | sometimes | | |
| **v19** | whether the docs carry screenshots is `SCREENSHOTS=yes` or `no` in a committed `.claude/repo-flags`, not prose in `CLAUDE.md`, because `/wrap-up` decides whether to start `/screenshot-relevance` before any agent reads that prose | the project `CLAUDE.md` bans screenshots from the docs, or asks for the missing-shot pass in a private repo | never | | |
| **v20** | a project's `.claude/settings.json` pins no model, neither a `model` key nor `env.ANTHROPIC_MODEL`, because the user picks the model per session and the user settings' `ANTHROPIC_MODEL` outranks a project `model` key anyway | the repo has a `.claude/settings.json` that pins a model | sometimes | | ✓ |
| **v21** | an elapsed time, age or short duration reads as one rounded unit from seconds to years, with the same cutoffs in every project, because the projects' own copies rounded down and disagreed on which units they had | the repo has a function that turns a duration into one-unit text | sometimes | ✓ | |

Each version is gated on one prerequisite, and versions that shared one were merged rather than kept apart: v1 covers every transformation a backlog needs, v2 both halves of what a `.gitignore` may hold, v5 the three Node properties in the order they depend on each other, v9 both halves of the gate.

## Rules that need no adoption

Two rules are gated by no version and run in every repo from the moment its gate calls the checker, whatever its number. Both assert something about *this machine's* relationship to the repo, which no version could ever settle — the same repo arrives on a second machine with the work genuinely not done.

| | Requires |
|---|---|
| **`memory-cache-linked`** | this machine's memory cache for the repo points into the repo's committed `.claude/memory/` |
| **`install-links-present`** | every symlink and git setting the install blocks create is in place on this machine |

## Reading the live set

The table above is written by hand and can fall behind the folders. What the machine actually holds:

```
python ~/.claude/conventions/engine.py versions
```
