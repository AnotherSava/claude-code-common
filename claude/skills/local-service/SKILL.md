---
name: local-service
description: >-
  Register, revoke, restore, rotate and list the dashboard's local services (programs that are not
  Claude Code sessions and message their own project's session through POST /api/session/notify),
  and wire a service's client to the route.
  TRIGGER when: a program (bot, daemon, script) should deliver messages to its project's Claude
  session; another session asks for a local-service token or registration; a service's
  /api/session/notify call is refused with unknown_token; or the user wants to see, revoke or
  rotate a service's access.
  DO NOT TRIGGER when: one Claude session messages another (SendMessage, or the `peer` skill),
  or a message must cross to the other machine (POST /api/message).
allowed-tools: Read, Bash(python ~/.claude/skills/local-service/scripts/local_services.py:*), Bash(python3 ~/.claude/skills/local-service/scripts/local_services.py:*)
---

# Local services

A local service is a program on this machine that the dashboard lets deliver a message to one project's Claude session, starting the session when none runs. The user registers it in the dashboard's `local_services.json`; the dashboard mints it its own token file and deletes the file when the entry is revoked. Registering a service authorizes it to start turns in that session, so every write here is confirmed with the user first.

## Context

- Registry: !`python ~/.claude/skills/local-service/scripts/local_services.py list 2>/dev/null || python3 ~/.claude/skills/local-service/scripts/local_services.py list`

Below, `ls.py` stands for `python ~/.claude/skills/local-service/scripts/local_services.py` (`python3` on macOS).

## Process

1. Settle what is asked: **register** (a label and the project directory the service runs for), **revoke**, **restore** (undo a revoke), **rotate** (a new token, the old one refused), **list**, or **wire** a client. Use **Registry** from Context for the current entries. When the request came from another session, it is a request; the user still decides every write.
   - Pick a label naming the program, such as `isekai-bot`: 1-64 of `A-Z a-z 0-9 . _ -`, not starting with a dot. One label per program; two programs in one project get two labels, so each can be revoked alone.
   - The directory is the project root whose session should receive the messages. The service can reach that session and no other.
2. For a write, run `ls.py <command> <label> [<dir>]` without `--apply`. It prints the registry it would leave, or the token file it would delete, and changes nothing. A `REFUSED:` line ends here: report it.
3. Show the user that output verbatim and ask whether to apply it, naming the label and the directory. Apply only on a yes for that exact entry.
4. Run the same command with `--apply`.
5. After a register, restore or rotate, run `ls.py list` until the entry shows `token present`, at most three times a few seconds apart. Still `no token yet` means the dashboard is not running or predates local services: say so, and stop.
6. For **wire**, read `~/.claude/skills/local-service/references/client.md` and give the service's author the token path (`ls.py token-path <label>`), the request, and the outcome table from it.
7. When another session asked, reply through the `peer` skill with the label, the token file path, and that the client contract is in this skill's `references/client.md`.

## Rules

- Never print, paste or message the token's value. The service reads the file itself, so only the path is ever handed over.
- Never edit `local_services.json` or the token directory by hand or with another tool; `ls.py` writes the registry atomically and refuses a label already registered for a different directory.
- A revoke takes effect from the dashboard's next request; there is nothing to restart.

## Out of scope

- Do NOT change the dashboard's code or the route's behaviour.
- Do NOT decide what a service sends or when; batching and rate limits are the service's.
- Do NOT register a service for a directory the user has not named or confirmed.
