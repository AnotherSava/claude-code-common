# gh CLI

## `gh issue list` / `gh pr list` / `gh run list` resolve a fork to its upstream parent

Run inside a fork that has an `upstream` remote, `gh issue list` (and `pr list`, `issue view`, etc.) auto-resolves to the **parent** repo, not your fork — so it reports the upstream's issues. This is silent and easy to miss.

**Fix:** pin the repo explicitly to your origin: `gh issue list --repo OWNER/REPO …`. Derive `OWNER/REPO` from the origin URL rather than relying on cwd resolution:

```bash
slug=$(git remote get-url origin | sed -E 's#^.*github\.com[:/]##; s#\.git$##; s#/$##')
gh issue list --repo "$slug" --state open --json number
```

A fork with issues disabled returns the message *"the 'OWNER/REPO' repository has disabled issues"* — handle that as "no issues" (blank/zero), not an error.

Discovered building the `github-status` skill's open-issue count: `InverseCSG` (fork of `yijiangh/InverseCSG`) showed the upstream's issue count until the query was pinned to `AnotherSava/InverseCSG`.

`gh run list` and `gh run watch` resolve the same way: after a push to a fork's origin, a bare `gh run list --commit <sha>` asks upstream for a commit only origin has, and answers with a 401 or an empty list. Measured 2026-11-03 in the agterm fork.

`--repo` takes a full remote URL as well as `OWNER/REPO`, but not every URL form. Measured 2026-11-03:

| `--repo` value | Result |
|---|---|
| `git@github.com:Owner/repo.git` | works |
| `ssh://github.com/Owner/repo.git` | works |
| `https://github.com/Owner/repo.git` | works |
| `github.com:Owner/repo.git` | HTTP 404: gh asks for `/repos/github.com:Owner/...` |

The last form is what git's own `git push --porcelain` prints on its `To` line for an scp-style remote, since git strips the user part. So a URL read from that line has to be rewritten to the `ssh://` form before it goes to `--repo`; `shared/push.py` does this in `_pushed_to`.

## Pushing a workflow file needs the `workflow` scope

`gh auth login` grants `repo`, `read:org`, `gist` — **not** `workflow`. Since gh installs itself
as git's credential helper, an HTTPS `git push` carrying any commit that creates or edits
`.github/workflows/*` is rejected:

```
! [remote rejected] main -> main (refusing to allow an OAuth App to create or
  update workflow `.github/workflows/publish.yml` without `workflow` scope)
```

The commits are fine — only the push is blocked. Check with `gh auth status` ("Token scopes"),
and grant it once:

```bash
gh auth refresh -s workflow
```

**It needs a real TTY.** Run it non-interactively (Claude Code's `!` prefix, a script, CI) and
it fails with `--hostname required when not running interactively`; supplying `-h github.com`
gets past that message but the device flow still wants a terminal. Run it in Terminal/iTerm.

**There is no "app" to install.** The flow prints a one-time code in the terminal and opens
github.com/login/device, whose prompt — *"Enter the code displayed in the app or on the device
you're signing in to"* — means gh itself. If gh errored before printing a code, that page has
nothing valid to accept; don't go hunting for an authenticator app.

**SSH sidesteps it entirely**, since OAuth scopes don't apply to SSH keys. A one-off
`git push git@github.com:OWNER/REPO.git main` works with no config change and no re-auth —
useful when the interactive refresh isn't practical, though granting the scope is the durable
fix since it recurs the first time any project gains a workflow.

## Test `gh` auth in the session type that will actually run it, not over SSH

Observed on 2026-08-26/27, driving a Windows machine over SSH from a Mac: `gh` reported the session as
completely unauthenticated — `gh api user` returned `401`, `gh auth status` said not logged in — while
the *same machine, same user* was perfectly authenticated in its own interactive shell. Nothing was
broken; the token simply was not reachable from that session.

`gh` stores its token in the OS credential store when one is available (Windows Credential Manager,
macOS Keychain, libsecret), falling back to `hosts.yml` only when it is not. A non-interactive SSH login
does not carry the interactive session's unlocked vault, so the lookup finds nothing and gh reports the
honest-but-misleading "not logged in".

**The trap is the conclusion, not the error.** The natural reading is "this machine's `gh` is broken /
its token has lapsed", which is a claim about the machine, and it propagates: it was stated to the user,
relayed onward, and had to be retracted after checking interactively. A negative result from a session
that cannot see the credential store is not evidence about the credential.

So when the question is *"can this machine run `gh` when it publishes?"*, the check has to run the way
the publish runs — an interactive shell on that machine, or the exact non-interactive context the real
job uses. Verifying from a convenient SSH session answers a different question. Related: the same
one-machine-away reflex produced a claim that a file on the Windows box could not be reached at all,
when it could.

If a non-interactive context genuinely must authenticate, give it its own credential rather than
borrowing the interactive one — `GH_TOKEN` in the environment, or a deploy key for git operations, which
sidesteps `gh` entirely. Note a deploy key is scoped to exactly **one** repository, and a private repo
answers an unauthorised caller with **404, not 401** — so "not found" there is as likely to mean "not
permitted" as "does not exist".

## `gh api` endpoints must not start with a slash on Git Bash

MSYS path translation rewrites a leading-slash argument into a filesystem path before gh ever sees it:

```
$ gh api /licenses/mit
invalid API endpoint: "C:/Program Files/Git/licenses/mit". Your shell might be
rewriting URL paths as filesystem paths. To avoid this, omit the leading slash
from the endpoint argument
```

Write `gh api licenses/mit`. The error names the fix, but the symptom reads like a wrong endpoint rather than a shell problem, and the same command works unchanged on macOS — so it only breaks on one of two machines. Applies to every `gh api` call; drop the leading slash unconditionally and it's portable.

## An error body goes to stdout, and `--jq` is not applied to it

On a 4xx, `gh api` prints the error JSON to **stdout**, not stderr, and skips the `--jq` filter entirely. So the two obvious ways to test a response both misfire:

```bash
resp=$(gh api "repos/$r/subscription" --jq '.subscribed' 2>/dev/null)
[ -z "$resp" ]        # expected: true on 404. Actually false —
                      # resp holds {"message":"Not Found",...,"status":"404"}
[ "$resp" = "true" ]  # also false, so every repo falls to the else branch
```

A loop written that way reports every item as the *unexpected* case, which reads as "the change didn't apply" rather than "the check is broken" — the failure is uniform and confident-looking. Match on the body, or branch on the exit status:

```bash
case $(gh api "repos/$r/subscription" 2>/dev/null) in
  *'"status":"404"'*)     ... ;;
  *'"subscribed":true'*)  ... ;;
esac
```

Redirecting stderr does not help, because the payload was never on stderr. `--silent` suppresses the body but not the exit code, so `gh api ... --silent; [ $? -eq 0 ]` is the terse form when only success matters.

## `gh config get git_protocol` returns the wrong value without `--host`

The bare form reports the **global** default; git actually uses the per-host setting:

```
$ gh config get git_protocol                      # https
$ gh config get git_protocol --host github.com    # ssh
```

`gh auth status` prints the host-scoped one ("Git operations protocol: ssh"), which is why the two can disagree unnoticed. Reading the global value when constructing a remote URL yields an HTTPS remote in an account where every existing repo is SSH — it works, so nothing fails loudly, it just drifts.

## `gh repo create --license` can leave the repo empty

GitHub's `POST /user/repos` applies `license_template` only while auto-initialising, and gh sets the `auto_init` field solely from `--add-readme` (`pkg/cmd/repo/create/http.go`, where `InitReadme bool` carries the `auto_init` JSON tag). So `--license mit` on its own can produce a repo with no commit and no LICENSE.

Adding `--add-readme` does force the initial commit, but puts `README.md` in it — which collides with the README an existing project already has. `--source` is no escape either: gh rejects it with *"the `--source` option is not supported with `--clone`, `--template`, `--license`, or `--gitignore`"*.

For an initial commit containing **only** a license, create the repo bare and commit the file through the Contents API:

```bash
gh repo create OWNER/NAME --public
gh api -X PUT repos/OWNER/NAME/contents/LICENSE -f message="Initial commit" -f content="<base64>"
```

`PUT /contents/{path}` is GitHub's documented way to bootstrap an empty repo. The Git Database endpoints (blob → tree → commit → ref) can't do it — they return 409 with no parent commit to build on. Cost: Contents-API commits aren't signed, so that root commit shows unverified.

`--license` also cannot express **all rights reserved**, and no flag can. `gh api licenses` returns 13 keys — `agpl-3.0 apache-2.0 bsd-2-clause bsd-3-clause bsl-1.0 cc0-1.0 epl-2.0 gpl-2.0 gpl-3.0 lgpl-2.1 mit mpl-2.0 unlicense` (checked 2026-08-26) — every one of them open-source or a public-domain dedication. A reservation notice is not a template you can name; it has to be supplied as content through the same Contents API call. `github-create`'s `scripts/seed-license.sh` therefore carries that text itself and takes the license kind as a fourth argument.

One more trap in that skill's flow: if the local project already has a LICENSE and you choose to keep it, the seeding step is skipped and the remote stays at **zero** commits, not one. `git fetch` then creates no `origin/<default>` ref, `git branch --set-upstream-to` fails, and the branch has no upstream until the first push — at which point nothing that compares against `@{upstream}`, `/yolo`'s sync step included, can tell what is unpushed. Nothing to repair, but it has to be said, or the run reports the normal one-commit end state.

The `github-create` skill implements this; its `references/repo-init-flags.md` carries the full failure matrix for rebasing an existing local project onto such a commit.

## Forks and stars say nothing about who copied a repo — `traffic/clones` does, for 14 days

Before concluding that a repo nobody starred was never taken, check the traffic API. Forks and stars measure
*social* engagement; a mirror, an archiver or a crawler clones without touching either.

```bash
gh api repos/{owner}/{repo}/traffic/clones     # needs push access
```

Returns `count` (total clones) and `uniques` (distinct cloners), plus a per-day breakdown. Real case: a personal
repo with **0 stars, 0 watchers, 0 forks** had been cloned **115 times by 58 unique cloners** in a fortnight.

Three properties that decide how you use it:

- **The window is the last 14 days**, updated hourly. There is no way to ask for more. If the period you care
  about is about to roll out of it, snapshot the JSON — the data is simply gone afterwards.
- **Making a repo private erases the star and watcher counts** (GitHub's own doc for
  `setting-repository-visibility` says so). So a private repo's zeros are an artefact of the transition and carry
  no information at all. `forks_count` / `network_count` survive and stay meaningful.
- **Fetches and pulls are not counted** — only full clones. Identity and IP are never exposed, so you learn that
  copies were taken and nothing about by whom.

Cross-check for a durable public copy with Software Heritage, the main systematic archiver of public GitHub:
`https://archive.softwareheritage.org/api/1/origin/https://github.com/{owner}/{repo}/get/` — `NotFoundExc` means
no archived snapshot.

## `gh run list --commit` needs the full 40-char sha, and answers `[]` for a short one

`--commit` matches the run's `head_sha` literally rather than resolving an abbreviation, so a
7-character sha — what `git rev-parse --short HEAD` and `git log --oneline` hand you — comes back
as an empty array, exit 0, no error. Measured on gh 2.86.0: `gh run list --commit 68c3525` printed
`[]` twice within 40s of a push and still printed `[]` two days later, when the same query with the
full sha, `gh run list --commit 68c3525c2e90965feaf031566bb3ee04968644f3`, returned all three runs.

The failure mode is the dangerous one for a post-push CI check: an empty list is exactly what "no
workflows ran" looks like, so a check that filters on a short sha reports a green push as an
unwatched one, and a red one as nothing at all. The first time this happened it was written off as
the flag being unreliable, and the fallback — `--limit <n>` plus matching `headSha` by hand — has
its own hole, since a guessed `n` truncates the very run that failed.

Pass `git rev-parse HEAD`, never `--short`.

**Even the full sha answers late.** The `head_sha` filter lags the unfiltered listing by a minute or
more after a push. Measured 2026-09-24 on a push starting Build, Docs and `pages-build-deployment`:
`gh run list --commit <full sha>` returned `[]` 8 s after the push, then only
`pages-build-deployment` about 30 s later, and adding `--workflow Build` still returned nothing a
minute after that. All the while, `gh run list --limit 10` already showed all three runs for that
sha. A few minutes later the same filtered query returned all three. So a partial answer shortly
after a push reads as "only these workflows ran". Compare it against the workflows the repo's
`on: push` triggers, and re-query until each one appears.

## `gh run watch --exit-status` is only as good as what reads its exit code

The flag works: the watch exits non-zero when the run it watched failed. What breaks is the shell
around it, because the obvious way to keep the output readable throws the status away:

```bash
gh run watch "$ID" --exit-status --compact 2>&1 | tail -5; echo "exit: $?"   # tail's status, always 0
gh run watch "$ID" --exit-status --compact > /tmp/watch.log 2>&1; echo "exit: $?"   # the watch's
```

Measured 2026-10-04: a Build that failed on its windows-latest job was reported as `exit: 0` by the
first form, so a red push was announced as still running and then as fine. The failure was found only
because a later `gh run list` printed `conclusion: failure`. `$?` after a pipeline is the *last*
command's; `${PIPESTATUS[0]}` in bash or `$pipestatus[1]` in zsh reads the first, but redirecting to
a file and reading the exit code directly removes the question. The second form is right only in a
foreground call whose output is read. As a background task it fails the same way as the first: the
task's exit code, the one its completion notice reports, is the `echo`'s. Measured 2026-12-01: such a
task finished as `exited with code 0` while its own output said `exit: 1`, and a failed Build was
reported as passed. In the background, run the watch bare and read the conclusion. The derivation, including that
`${PIPESTATUS[0]}` under zsh expands to an empty string rather than erroring, is in
`bash-portability.md`.

**Two oracles disagree here, and the conclusion is the one to trust.** A watch's exit code is a
process status that anything in the pipeline can mask, while `gh run list --json conclusion` is the
server's own verdict. After a watch returns, re-read the conclusion and assert on it:

```bash
gh run list --commit "$SHA" --json workflowName,conclusion > /tmp/runs.json; echo "gh exit: $?"
python3 <<'EOF'
import json, sys

# The failures are named rather than inverted, because not everything short of success is red: a
# skipped run is a path filter doing its job, and a cancelled one was somebody's decision. Inverting
# the test reports both as a failing build.
RED = {"failure", "timed_out", "startup_failure", "action_required"}
rows = json.load(open("/tmp/runs.json"))
red = [r["workflowName"] for r in rows if r["conclusion"] in RED]
# A run with no conclusion yet has not passed; printed on its own so an unfinished one cannot be
# read as a clean sweep.
running = [r["workflowName"] for r in rows if not r["conclusion"]]
print("FAILURES:", red or "none", "| still running:", running or "none")
sys.exit(1 if red else 0)
EOF
```

The redirect is the same move as with `gh run watch`, for the same reason: piping `gh` into the reader would hide
whether `gh` itself failed, and an API error returning no rows prints the same `FAILURES: none` a
green build does.

The general rule this is an instance of: a check whose "pass" is silence must not be read through
anything that can produce the same silence for its own reasons. See
`verify-the-detector-before-the-negative.md`.

## Dependabot alerts: `vulnerability-alerts` answers in status codes, not a body

Whether a repo has Dependabot alerts on is read with `gh api -i repos/<owner>/<repo>/vulnerability-alerts`
and judged by the status line alone: `204` is on, `404` is off. A 404 here does not mean the token lacks
access, so confirm the token on one repo known to be on before reading a fleet of 404s as "off" —
measured 2026-11-10, 40 of 41 owned repos answered 404 and the one that answered 204 proved the probe.

`gh api -X PUT repos/<owner>/<repo>/vulnerability-alerts` turns them on, forks included, and re-reading
gives 204. An archived repo refuses every write, so filter on `isArchived` from `gh repo list --json`
first. A new repo starts with alerts off, so a fleet enabled once drifts as repos are created.

A loop of these PUTs across every owned repo was refused by the auto-mode classifier with no reason
given; the same loop ran in `manual` mode on approval (`memory/feedback_offer_the_mode_switch.md`).
