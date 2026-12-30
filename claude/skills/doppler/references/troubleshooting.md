# Doppler failure modes

Every row here was observed in a real session. The symptom usually points somewhere other than the
cause, which is why guessing at a fix wastes more time than reading this.

## The command fails

| Symptom | Cause | Fix |
|---|---|---|
| `You must specify a project` / `The fallback file does not exist` | The directory was never bound; a committed `doppler.yaml` is not enough | Run `doppler setup --no-interactive` in the repo |
| `Unable to fetch secrets from the Doppler API` | Not logged in on this machine, or the project/config pair doesn't exist | Check `doppler projects` and `doppler configs -p <proj>`; if unauthenticated, the user runs `doppler login --scope "<folder>"` in a real terminal (the scope rule is in `SKILL.md` section 1) |
| `Incorrect function` on `doppler login` | It was run through Claude Code's `!` prefix, which gives it no TTY | The user runs it in a real terminal — this step is never Claude's |
| `doppler: command not found` | CLI not installed on this machine | See the install section in `project-setup.md` |
| `doppler: command not found` on Windows where it used to work, and `winget list` still shows `Doppler.doppler` | A CLI update (the CLI prompts for one and runs `winget upgrade`) deletes the `doppler.exe` link in `%LOCALAPPDATA%\Microsoft\WinGet\Links` first, then cannot replace the exe because another `doppler.exe` holds it, typically a long-running `doppler run -- <dev server>`. winget logs `0x8a150057` and "Access is denied", and its logs are in `%LOCALAPPDATA%\Packages\Microsoft.DesktopAppInstaller_8wekyb3d8bbwe\LocalState\DiagOutputDir` | Find the holder with `Get-CimInstance Win32_Process -Filter "Name='doppler.exe'"`, stop it (it belongs to a project's session: ask first), then `winget upgrade --id Doppler.doppler --exact --silent`. Observed 2026-12-17 |
| `you must provide a token` in one folder while other folders work | The CLI login is scoped to a directory, and on Windows `doppler login`'s default scope `/` is saved as the root of the drive it ran from, so a login made on `D:` does not cover `C:` | `doppler configure --all` lists the scopes. The user runs `doppler login --scope "<folder>"` in a real terminal for the one folder that needs it, never a drive root (`SKILL.md` section 1) |
| `Invalid Auth token` right after a successful `doppler login` | Not identified. Observed 2026-12-17 on a freshly scoped login whose token differed from the working one | `doppler configure unset token --scope "<folder>" --silent`, then log in again. The second login worked |
| `cat: /dev/clipboard: No such file or directory` | That device is MSYS/Git Bash on Windows only; the Windows clipboard command was reused on another OS | Use `pbpaste` (macOS) or `wl-paste -n` / `xclip -selection clipboard -o` (Linux) |
| Auto-mode denies `doppler secrets get … --plain` as "Credential Materialization" | The classifier blocks echoing a secret to stdout | Derive a boolean via `doppler run -- …` instead of printing the value; don't route around it |

## The command succeeds and the value is wrong

These are the expensive ones — nothing errors, so the damage surfaces much later.

| Symptom | Cause | Fix |
|---|---|---|
| The secret is empty, truncated, or was never set | An unquoted value: `&` backgrounded the command, `!` hit history expansion, a space split the argument | Quote it — `"value"` for `& % ( )` and spaces, `'value'` when it may contain `$`, a backtick, `!`, or `"`. Better: pipe via stdin |
| A path value comes back as `C:/Program Files/Git/...` | Git Bash on Windows rewrites any argument that *starts* like a POSIX path. A value with a non-slash prefix (`file:/data/db.sqlite`) is left alone | Pipe via stdin, or prefix with `MSYS_NO_PATHCONV=1`. Details in `~/.claude/learnings/docker-windows-git-bash.md` |
| The value has a trailing newline | It was fed in with `< file`, which keeps the file's final newline | Use `printf '%s' "$(cat <file>)" \|` and confirm with the digest check in `project-setup.md` |
| The value carries an invisible trailing `\r` | A clipboard read on Windows without `tr -d '\r'`. Anything copied from a Windows app is CRLF-terminated, and `$( )` strips a trailing `\n` only | Re-store it through `cat /dev/clipboard \| tr -d '\r'` — SKILL.md § 2 |
| A non-ASCII character came back transliterated (`é` → `e`), plus a trailing CRLF | The clipboard was read through PowerShell, whose stdout goes out via the console codepage | Read `/dev/clipboard` from Git Bash instead — byte-exact UTF-8. Never pipe `Get-Clipboard` |
| The secret is an empty string and nothing errored | The clipboard was empty when the pipe ran. Confirmed behavior: empty stdin makes `doppler secrets set` create the key with an empty value and exit 0 | Keep the `case "$V" in "")` guard from SKILL.md § 2 |
| A secret pasted from the clipboard is rejected by a web form | It got there via `doppler secrets get --plain` without stripping that command's own trailing newline, and the paste submitted the form | Wrap it: `printf '%s' "$(doppler secrets get … --plain)" > /dev/clipboard` |
| The plaintext still printed despite `--visibility masked` | Masked is a dashboard access attribute, not output redaction. The set-time confirmation table prints the value, and later reads return it in the clear | Use `--silent`. Combine `--silent --visibility masked` for both effects |
| A secret leaked into the transcript even with `--silent` | The command ran through the `!` prefix, which records the *input* — `--silent` only suppresses output | Have the user run it in a separate terminal, or use the dashboard |
| The app reads a stale value | A leftover `.env` plus a `dotenv` import wins over, or races with, `doppler run` | Delete the `.env`, drop the `dotenv` import and devDependency, and route every secret-reading script through `doppler run` |

## The wrong coordinates

| Symptom | Cause | Fix |
|---|---|---|
| `-p sava` is rejected or behaves oddly | `sava` is the workplace, not a project | Use the project from `doppler projects` — the repo's own if it predates the shard rule, otherwise the shard holding its config |
| `Could not find requested project '<name>'`, on a repo whose committed `doppler.yaml` names it | That project was folded into a shard and deleted; the repo still names the old coordinate | Find the new home — `doppler configs -p <shard>` then `doppler secrets --only-names -p <shard> -c <cfg>` to confirm the keys — then fix `doppler.yaml` and re-run `doppler setup --no-interactive`. Observed 2026-09-14: `toolbox` had become `local` / `dev_toolbox` |
| Long after a shard migration, one command fails on a project that no longer exists | `doppler.yaml` is not the only consumer. A hardcoded `DOPPLER_PROJECT` / `DOPPLER_CONFIG` pair in *source* keeps naming the dead project, and unlike `doppler.yaml` it breaks silently — only when that one code path runs | After migrating a project, grep the consuming repos for the **old project name**, not just for `doppler.yaml`. In the 2026-09-14 `toolbox` case, nine files still named it and one was executable |
| A secret is set but the app can't see it | It went into the wrong config — a root (`dev`/`stg`/`prd`), or the other environment's branch | Name the app's full config: `dev_<app>` / `prd_<app>` in a shard, `dev` / `prd` in a pre-shard project. A *shard's* roots are empty by rule; a pre-shard project's root is where its values live, so read `doppler configs -p <proj>` rather than assuming either |
| A production credential turns up in a local build | One command reached both a local and an outward-facing config | Keep `deploy` and `publish` as separate verbs with separate configs — see the `feedback_deploy_publish_separate_verbs` memory |
| `Your workplace has reached its limit of 10 projects` on `doppler projects create` | The free plan caps projects at 10 and all ten hold live secrets | Don't create a project — add `dev_<app>` / `prd_<app>` to a shard. See `project-setup.md` |
| `doppler configs create <name>` is rejected | A branch config name must begin with its environment slug and an underscore | Prefix it: `prd_<name>`, `dev_<name>` |
| A script that runs `doppler run` in its own bound folder works by hand, and finds none of its secrets when a program started under another `doppler run` launches it | `doppler run` exports `DOPPLER_PROJECT`, `DOPPLER_CONFIG` and `DOPPLER_ENVIRONMENT` to its child, and an inherited pair wins over the folder's `doppler.yaml` binding, so the inner run reads the outer app's config. Measured 2026-12-29: the inner run succeeded with the wrong config and the tool reported a missing credentials file | Drop those three variables from the environment the program gives the script |
| A secret the app never set turns up in its config | It was written to the environment's root config, and every branch config inherits the root's values | Delete it from the root, re-set it on the branch config, and treat the value as having been readable by every app in the shard |
