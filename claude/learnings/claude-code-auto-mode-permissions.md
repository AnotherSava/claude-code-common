# Auto-mode permission denials — what they mean and what they don't

In auto mode a classifier decides, per Bash call, whether to run it. A denial reads:

```
Permission for this action was denied by the Claude Code auto mode classifier.
```

Three things about it are easy to get wrong, and getting them wrong wastes a lot of turns.

## It judges per COMMAND, not per category

The tempting model — "state-changing calls to production or third parties are blocked" — is false. Observed in
one session, against one box and one set of credentials, all with the user's explicit approval:

| Command | Verdict |
| --- | --- |
| `ssh root@host 'git pull --ff-only'` | allowed |
| `ssh root@host 'ssh-keygen -t ed25519 …'` | allowed |
| `ssh root@host 'cat >> /root/.ssh/config …'` | allowed |
| `gh api repos/OWNER/REPO/keys -X POST …` | allowed |
| `ssh root@host 'bin/host-publish && docker compose up -d --build …'` | denied |
| `curl -X POST https://api.cloudflare.com/…/dns_records` | denied |
| `curl -X PATCH https://api.tailscale.com/…/dns/split-dns` | denied |

Every one of those changes state, four on a production host. Creating a GitHub deploy key went through;
patching a DNS record did not. So **do not generalise from one denial to a class** — and if you already have,
say so when the next command in that "class" succeeds, because a wrong model gets repeated to other people.

A later session (2026-11-12, before the user had approved anything) adds two refusals that run the other way.
A denial states its reason after `Reason:`, as `(it gave no explanation)` or as a category in brackets, and
both of these named a category:

| Command | Verdict |
| --- | --- |
| `ssh root@host 'cat /etc/resolv.conf; docker exec <app> getent hosts <name>; docker network ls; git log -1'` | denied `[Production Reads]` |
| `doppler secrets names … \| grep -i tail; doppler run … -- bash -c 'echo "${KEY:0:12}… len ${#KEY}"'` | denied `[Credential Materialization]` |

The first only reads, and it was still refused, so "it only reads" does not clear a command aimed at a
production host. Read access to the box is a step to put to the user, the same as a write.

Approval in chat does not change a verdict. In another session (2026-09-27),
`git push --force-with-lease=main:<old-sha> origin main` was denied after the user had approved the history
rewrite and then the push itself. The user ran the identical command through `!` and it went through. A
force-push to a published branch is worth planning as the user's own step from the start.

## The same command's verdict is not stable within one session

Measured 2026-11-25, installing a locally built Windows app four times in one session. The command was
`bash scripts/deploy.sh`, run from the repo root; calls 2 to 4 ran it with nothing chained to it:

| Call | Command | Verdict |
| --- | --- | --- |
| 1 | `sed -i 's/…/…/' installer/<app>.iss && bash scripts/deploy.sh` | denied `[Destructive or Unwanted Actions]` |
| 2 | `bash scripts/deploy.sh` | allowed |
| 3 | `bash scripts/deploy.sh` | denied `[Destructive or Unwanted Actions]` |
| 4 | `bash scripts/deploy.sh` | allowed |

Call 1 fits "A push wrapped in other commands is refused where the bare call passes" — the edit
chained ahead of it is what changed its shape. Calls 2, 3
and 4 are byte-identical to each other, about twenty minutes apart, in one session, with no permission
setting, hook or working directory altered in between. The user had approved the deploy before call 2 and
again before call 4; call 3 followed a turn where the approval was older.

Two things follow. A denial of a command that already ran earlier in the same session is not evidence that
something changed, so do not go looking for a revoked grant, a hook or a stale cwd to explain it — "It judges
per COMMAND, not per category" says not to generalise from one denial to a class, and this says not to generalise from one
denial to a *cause*. And re-running the identical string after the user re-authorizes is not working around
the denial: the instruction in the denial text is about reshaping a command to slip past, and an unchanged
string is the opposite of that. Say which call number ran, since the user sees two denials and one success
for what looks like the same request.

## A heredoc wrapper can be the thing that is denied

Write the sequence plainly before concluding that any tool in it is refused. Measured 2026-09-29:
`bash <<'BASH' … BASH` carrying a four-line transcrypt unlock was denied, and the same four commands on
one line, joined by `&&` and `;`, ran. The work was identical; only whether the classifier could read it
changed. A heredoc hands the tool one `bash` invocation whose body is data, so `bash` is what gets judged.

Unwrapping is the opposite of reshaping a command to slip past — it shows the classifier what the wrapper
hid. Say so when it turns out to be the cause, and unwrap before asking for a permission rule, since the
rule is the more expensive answer and one of these obstacles was never there.

**It does not explain every `transcrypt` denial, and `--rekey` is where it breaks down.** Three sessions on
this machine report incompatible results from 2026-09-29. One was refused three times — inside a `set -x`
block, as a plain multi-line sequence, and alone as the only command on the line — then succeeded on a later
invocation. A second was refused with nothing wrapping it. A third ran it unblocked *inside a bash heredoc*,
the shape the heredoc-wrapper section identifies as the problem. So the wrapper is not the discriminator for this
subcommand. `transcrypt --list` and `--version` were refused in none of the three.

**A `Bash(transcrypt:*)` rule is not the remedy, however plausible it reads.** In the session that recovered,
the user was asked for exactly that rule and agreed — and no settings file on this machine grants transcrypt
anything. Verified 2026-09-29 from a second session: `~/.claude/settings.json` carries `defaultMode: auto`
and two `Read(...)` entries, `~/.claude/settings.local.json` does not exist, nor does that project's
`.claude/settings.local.json`, and the dotfiles repo's own local settings hold two `Bash(grep …)` rules and
nothing else. The single `transcrypt` string in the user settings is a PreToolUse hook matcher.

Three routes could have granted it, and each is closed by something measured rather than argued:

- A Bash **"Yes, and don't ask again"** saves to `.claude/settings.local.json` at the git repository root and
  lasts "permanently per repository and command". That file is absent in the session's own repo — and present
  in the dotfiles repo, holding an unrelated `Bash(grep *)`, which is what the route looks like when taken.
- A rule added through **`/permissions`** "follows the row for the settings file you save it to". No settings
  file changed.
- A prompt can offer an option that **allows the action for the rest of the session** and is written to no
  file. A classifier denial arrives with no prompt at all, so nothing was offering it.

So the grant nobody can find is most likely a grant that never happened: the classifier's verdict on one
unchanged command is not stable across invocations. The alternative is an action outside the session that
nobody observed, and neither is something a rule can encode.

**That is an observation, not a licence to retry.** The harness instruction is that a denied call means the
user declined it and the response is to adjust rather than re-issue, and it carves out no exception for the
auto-mode case where no person ever saw the command. Nor is the instability established well enough to build
a step on: the unobserved-action reading fits the same evidence. What it does change is what a denial entitles
you to *say*. It is a verdict on this invocation in this session, so report "refused here" rather than "the
tool is blocked", and never carry a refusal in one clone over to another.

Every surviving explanation is session-local, which is the part that changes what other sessions should do:
nothing that unblocked one session carries to the next, survives a `/clear`, or reaches another project. A
rekey still pending elsewhere gains nothing from a rekey that succeeded here.

A classifier denial arrives with **no permission prompt attached**, so there is nothing to approve into and
waiting for one is a stall. Where a bare, unwrapped single command is still refused, hand it to the user as
their own step — see "What to do with a real denial" — rather than reaching for a permission rule
whose effect on this command nobody has measured.

## A push wrapped in other commands is refused where the bare call passes

Measured 2026-11-09, inside a `/yolo` the user had just approved: `cd … && git log … && push.py --caller yolo >
log 2>&1; echo …; cat log` was denied with no reason given, and the bare `python ~/.claude/skills/shared/push.py
--caller yolo` the skill prescribes went through on the next call. Run a push step exactly as its skill writes it,
backgrounded where it is slow, and read the background task's output file afterwards instead of wrapping the call
in a redirect.

## Appending to a shell rc file is refused as persistence

Measured 2026-11-04: a command adding an `export PATH=…` line to `~/.zshrc` was denied as
**Unauthorized Persistence**, even inside an approved task and with the change documented in the repo's
install block, and the whole compound command it was part of was refused with it. Hand the user the exact
idempotent line in a fenced block and let them run it; then verify from a new shell
(`zsh -ic 'command -v <tool>'`) rather than from the session's own shell, which started before the edit.
Earlier in the same session, replacing the file with a `cp` of an edited copy went through, so the
classifier judges the command's shape, not the file it touches.

The Windows twin is refused the same way: the same day, a `powershell -Command` running
`[Environment]::SetEnvironmentVariable("Path", …, "User")` from the README's install block was denied as
Unauthorized Persistence. Reading the variable back with `GetEnvironmentVariable("Path", "User")` is not
refused, so the check that the user's own run worked stays with the agent.

An in-place `sed -i` rewriting one existing line of `~/.bashrc` (a shell function, no PATH) was refused the same
way on Windows, then went through unchanged once the user answered "do yourself" to the question naming that
edit. The classifier reads the conversation: an explicit go-ahead for the specific change is what clears it, so
ask with the exact line rather than handing the work over by default.

A user PATH change also never reaches the running session's environment, and anything the session launches
inherits that stale environment — a dev server detached through `Start-Process` included, so a dev script calling
a command from the new directory fails to start until Claude Code is started by a process that has the new `PATH`.
Restarting it in the same place is not always enough: `shell-environment.md`, under "Commands installed on `PATH`",
says what each kind of session needs. For a one-off run in the meantime, prefix the directory onto `PATH` for that
command alone.

## A bare "y" did not authorize a push

Measured 2026-11-05: Claude ended a reply with "Commit and push?", the user answered `y`, and the push was denied;
once the user replied `push`, it went through on the first try. The commit itself went through. Two pushes were
denied, and only the standalone `git push` tests authorization: the other was chained after the commit, and a
wrapped push is refused for its shape alone (see "A push wrapped in other commands is refused where the bare call
passes"). The push had also first been requested by a peer session, and a peer's message is not a user turn.

The classifier gave no reason, and the rule text does not explain the denial. The push rule in
`~/.claude/settings.json`'s `autoMode.soft_deny` defines the missing authorization as the user not having asked
"in their own words or by affirming a proposal to push", so by its wording a "y" to "Commit and push?" is asking.
Its "Clears when" sentence tests the same thing, "the user asked for this push", and the phrases quoted after it
are examples. The denial shows the classifier did not apply the affirmation clause here; why is open. The
question may not have been visible to it, though that is not established either: in the rc-file case under
"Appending to a shell rc file is refused as persistence", "do yourself" answering a question cleared a denial,
which needs the question to have been read. Whether a rewording would help is untested and depends on that
cause: the affirmation appears only inside the rule's must-name clause, and adding it to the "Clears when"
examples has not been tried.

So for a push, ask the user to reply with the act itself, such as "push", or hand over `! git push`. That reply
was measured clearing a bare, non-force `git push` run on its own. A force-push stayed denied after explicit
approval (see "It judges per COMMAND, not per category"), so plan that one as the user's `!` step.

An app relaunch went the same way. Measured 2026-11-22 in a .NET tray-app repo: Claude asked whether it could
delete a deploy wrapper and relaunch the app once, and the user answered `y`. The wrapper deletion went through. The
next call, `bash ~/.claude/skills/deploy/scripts/run.sh` with its output redirected to a file, was denied as
"Destructive or Unwanted Actions". The user then ran `! deploy`, and the app relaunched cleanly. Re-measured the
same day with `sure` answering a plain "May I relaunch it?": the same call was denied for the same reason. Then
the reply ended with "Reply `deploy` to go ahead", the user typed `deploy`, and the same call ran with no denial
and the app relaunched; measured that way in two sessions that day. So when a reply ends by asking to relaunch an
app, ask for the act by name ("reply `deploy`"), or hand over `! deploy` straight away.

A commit asked for only by a peer was refused too. Measured 2026-11-23: a peer session handed over three files it
had edited in this repo and asked for them to be committed. No user turn followed that message. After the gate
passed, the `shared/commit.py` call was denied as "Destructive or Unwanted Actions". That call was chained between
a `printf` writing the message file and an `rm` of two scratch files, so its shape may have caused the denial as
much as the missing user turn. Under auto mode, end the reply after a commit handoff by asking the user to reply
`commit`, and run the commit as its own call.

Killing a process joins that list. Measured 2026-11-25: a reply asked, in one question, whether an orphaned
helper process holding a locked file could be killed and the install re-run, naming the process and its pid.
The user answered `y`, and `Stop-Process -Id <pid> -Force` was denied as "Destructive or Unwanted Actions".
So the acts a bare `y` has been measured not to authorize are now a push, an app relaunch and a process kill
(the peer-requested commit had no user turn at all, so it is not one of them) — treat the pattern as general and
ask for the act by name.

## A denial means the command did NOT run

The check happens before execution. Nothing partial, nothing queued, no side effects.

This matters when reconciling state afterwards. If the thing you were denied appears to have happened, it
happened by another route — the user ran it, or a colleague did — and saying "my denied command must have
slipped through" plants a belief that denials are porous. They are not. Check who actually did it.

## A skill's `allowed-tools` grant lasts one turn

A skill's `allowed-tools` pre-approves the tools it lists only during the turn that invoked the skill. The skills
docs (`code.claude.com/docs/en/skills`) say the user's next message clears the grant. An answer given through
`AskUserQuestion` does not clear it, since the answer comes back as that tool's result inside the running turn.
Measured on Claude Code 2.1.322 in a `/wrap-up` on 2026-11-15 UTC: the skill asked through `AskUserQuestion`, the
user answered with no message typed since `/wrap-up` was invoked, and the `Workflow` call after the answer, which
the skill lists, was decided by `reasonType: "rule"` with `ruleSource: "command"`. A background task's notification
clears the grant when the notification opens a turn of its own, which is how one reaches a session that is waiting;
one that arrives while the model is still working is queued into the running turn, and the grant survives it.
Measured on Claude Code 2.1.322 in a `/wrap-up` on 2026-11-16: a forked skill's notification arrived mid-turn as a
`queued_command` attachment, and the Read, Write and Edit calls after it in the same turn were still decided by
`reasonType: "rule"` with `ruleSource: "command"`.

So a step that runs after the user types a reply, or after the skill has stopped to wait for a background run, gets
no pre-approval from the list, and adding to the list a tool the skill calls only at that point changes nothing. A
step that runs after an `AskUserQuestion` answer in the invoking turn keeps the pre-approval.

Inside that turn, too, the list cannot admit a call that no allow rule admits. The permission-modes docs
(`code.claude.com/docs/en/permission-modes`, under "How auto mode evaluates actions" and "Protected paths") list such
calls, including these:

- **A write to a protected path** gets a prompt in default mode and goes to the classifier in auto mode, whatever allow
  rule matches. The protected directories include `.claude`, `.git`, `.idea` and `.vscode`, and the exceptions under
  `.claude`, such as auto memory in `~/.claude/projects/`, do not cover a repo's own `.claude/memory/`. The protected
  files include shell rc files such as `.bashrc` and `.zshrc`, and the file a symlinked settings file points to, which
  for `~/.claude/settings.json` is the dotfiles repo's `claude/settings.json`. A write to that file prompts in auto
  mode as well, whatever allow rule matches, and so does a write to an unprotected path that the symlink check
  resolves to a protected one.
- **A call under a bare `Bash` entry** is decided in auto mode as if the skill had not listed it, since entering auto
  mode drops the broad allow rules that grant arbitrary code execution. The same goes for a bare `PowerShell` entry, a
  wildcarded interpreter such as `Bash(python:*)`, a package-manager run command, and `Agent` and `Monitor` entries; a
  narrow entry such as `Bash(npm test)` stays in effect.
- **An `rm` of a critical path** gets a prompt or a denial whatever rule matches (see "The removal check is a separate
  gate, and no rule lifts it").

The protected-path and bare-`Bash` cases are measured inside a skill's turn. On Claude Code 2.1.295 in auto mode on
2026-10-30 UTC, after an `AskUserQuestion` answer in the turn that invoked a project skill listing `Read, Write, Bash,
Edit`, the skill's Write and Edit calls under `src/` were decided by `reasonType: "rule"`, while its Edits of a file
under `.claude/skills/` and of `.idea/workspace.xml`, and every Bash call, were decided by `reasonType: "classifier"`.
On 2.1.322 on 2026-11-17 UTC, all 39 Bash calls `/auth` made after an answer in its invoking turn went to the
classifier although it lists `Bash`, while its Write and Edit calls in the same stretch recorded `ruleSource:
"command"`. So a classifier verdict on one of these calls does not show that the grant has ended; judge that from a
call the list can admit, such as an Edit outside the protected paths.

## A call a hook rewrote gets no verdict when the classifier decides it, and one exact resend can pass

"The server-side auto mode classifier gave no verdict for Workflow: a hook changed this call's input after auto
mode reviewed it" judges nothing about the action, and says so. Issue the call once more with exactly the input it
quotes, and nothing else in that response, sending any object it quotes, such as a Workflow call's `args`, as an
object and not as a JSON string (see "A resend that passes can still start a broken run"). A second refusal is final, and the user decides from there. The resend
passes only when the hook leaves its own rewrite unchanged. The refusal comes only where the classifier is what
decides the call; one an allow rule admits runs rewritten with no refusal. A skill's `allowed-tools` is such a rule
for as long as its grant lasts (see "A skill's `allowed-tools` grant lasts one turn"), so a Workflow call a skill
makes in a later turn, such as a relaunch after its run has reported back to a waiting session, goes to the
classifier, and is refused once when a hook rewrites it. The mechanics, measured on Claude Code 2.1.322 from
2026-11-13 to 2026-11-16, are in the findings log of `~/.claude/skills/hooks/SKILL.md`, which also records 2.1.318
and earlier running such calls rewritten with no refusal.

A resend that passes can still start a broken run. Measured 2026-11-26: a `review-auto` launch by name was refused
this way, the exact resend was admitted, and the run died in its `requireArgs` check with zero agents, because the
script received `args` as a JSON string; the failed run's `<recovery>` line printed it quoted. Resuming by name with
`resumeFromRunId` and the original `args` as an object, without the hook's additions, let the hook rewrite them
again, and that run started its agents.
The hook in `review-scope.py` rewrites `args` sent as a string back into an object, so a stringified resend of its
output is refused a second time instead of starting a run that dies.

## `dangerouslyDisableSandbox: true` is not a skeleton key

The Bash tool's `dangerouslyDisableSandbox` runs the command unsandboxed, and it does change the outcome for
*some* denied commands — the `git pull` in the per-command table was denied, then allowed with the flag. It is still evaluated:
the `host-publish` and Tailscale calls were denied **with** the flag set.

So it is worth one retry on a command you are confident about, and it is not a way to force anything through.
Setting it does not make a risky command safe; it removes an isolation layer, and the classifier still gets a
vote.

## What to do with a real denial

The denial text says it: stop and explain, and let the user decide. Concretely:

- **Do not reshape the command to slip past.** Splitting a compound command to find *which half* is refused is
  legitimate diagnosis; rewording it to look benign is not, and the difference is whether you would describe
  what you did in the same words to the user.
- **Do ask whether the *goal* has a read-only form.** Reaching the same answer with strictly less privilege is
  not evasion — it is a smaller action that is often also the better test. A denied plan to render a secrets
  file to a scratch path on a production box (to diff against the live one) was replaced by hashing the render
  locally and asking the host for `sha256sum` of the file it already had: no secret transmitted, no write to
  production, nothing to clean up, and a byte-identical verdict rather than an eyeballed diff. The line is
  intent — narrowing what you *do* is fine, disguising it is not. See `secrets-render-to-remote-host.md`.
- **Hand over the exact command.** Safe to run via the `!` prefix as long as no plaintext secret is in the
  text — `"$(doppler secrets get KEY -p proj -c cfg --plain)"` *fetches* the value rather than embedding it,
  so the transcript records the fetch, not the secret. A literal token in the command text is not safe there;
  that needs a terminal outside the session.
- **Give it absolute paths.** A `!` command runs in the session's current Bash working directory, which any
  earlier `cd` in a tool call has moved, not at the repo root the command was written against. A
  `bash web/tmp/<script>.sh` handed over from a session last `cd`'d into `web/` failed with
  `No such file or directory`, and the user had to `cd ..` and run it again.
- **Mention the permission rule.** `Bash(ssh root@host:*)` in settings lifts it for future runs — while noting
  what else that rule would cover, which for a shared host is every destructive command on it.

## The removal check is a separate gate, and no rule lifts it

A denial that opens `Permission for this command was denied by a built-in Claude Code safety check, not by
the user` comes from a check on `rm`, not from the classifier. No permission rule can allow it; only a person
running the command can. Three triggers, the first two measured 2026-09-26 in Git Bash on Windows:

- **A target computed at run time.** `rm -f "$S"`, with `S` set from `git rev-parse --git-path ...`, was
  refused because the variable could resolve to the repository root. A `${S:?}` guard does not help, since the
  value is not empty. `rm -f /tmp/adopt-snapshot`, a literal absolute path, went through. A procedure written
  for agents to follow therefore has to name what it deletes literally, or every agent following it is refused
  at the cleanup step.
- **A directory the session has adopted as its working directory.** A Bash call that `cd`s into a scratch
  directory without a subshell moves the session there, and the harness reports a new primary working
  directory. Removing that directory then failed with `Device or resource busy`, and the retry was refused as
  removing a workspace directory. Set up probes inside `( cd ... )` so the scratch directory never becomes
  the working directory and stays deletable. Where one already has, `cd` back out in a call of its own
  first: once the harness reported the old working directory again, `rm -rf` of a second such probe went
  through on 2026-09-27.

- **A command the check cannot parse.** Measured 2026-12-19 on macOS: a call with no `rm` of its own, a
  Python helper fed a heredoc of Makefile text holding `rm -rf "$(INSTALL_DIR)/agterm.app"` and `$$(...)`,
  was refused with `This command could not be checked for dangerous rm operations: the shell may read it
  differently than it was parsed`. Writing the same text to a file with the Write tool and redirecting the
  file into the helper went through. Text that quotes shell, a Makefile or a script goes into a file first,
  never into a heredoc.

When the user has to run the removal, the `!` prefix runs Git Bash, not PowerShell, so hand it over in bash
form: `rm -rf <literal path>`.

## Where `autoMode` is read, and what the setup dialog writes

The classifier reads the `autoMode` block from `~/.claude/settings.json`, from managed settings, and from
`--settings` or the Agent SDK. It ignores `autoMode` in a repo's `.claude/settings.json` and
`.claude/settings.local.json`, because a checked-in repo could otherwise grant itself allow rules. A block
placed there to scope an environment to one project has no effect. Context about a single project goes in
that project's CLAUDE.md, which the classifier also reads.

The "Teach auto mode about your environment?" dialog runs `/auto-mode-setup`. It always scans the current
project, the commands from its recent sessions, and your own `autoMode` and `permissions.allow` settings. It
offers two more scans, both opt-in: the first word of each shell-history command, and the remotes of the repos
under your home directory. Then it writes the draft to the global `~/.claude/settings.json`. It writes
`environment` without `"$defaults"` and spells out the built-in entries itself. On 2026-11-02 this left a
global block naming one repo as the only trusted repo and source control, which was wrong for every other
repo. Choose **Don't show again**, or turn it off with `"skillOverrides": { "auto-mode-setup": "off" }`.

Without any entry, the built-in Trusted repo slot already covers the repo the session started in and its
remotes. So an entry is worth adding only for a destination outside that repo, and only after a block has
named it. The classifier sees your messages and the commands the agent runs, but not their output, so it
can't learn repo ownership or visibility from `gh repo view`. Entries live in the public dotfiles repo, so
keep them to facts that are already public. Leave out tailnet hosts, IPs and internal domains.

Reference: the Claude Code docs page "Configure auto mode" (`code.claude.com/docs/en/auto-mode-config`).
