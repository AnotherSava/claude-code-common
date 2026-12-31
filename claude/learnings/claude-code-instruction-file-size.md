# Claude Code's instruction-file size warning

Claude Code warns at session start when instruction files are large, in one of two forms:

- `‼ N instruction files add up to X chars, over the Y-char total limit · largest: … · /memory to free up context`
- `‼ <file> is over the Z-char limit (N chars) · /memory to free up context`

Both come from its `large-memory-files` check, and both are warnings only: nothing is truncated or dropped. `/doctor` words the same condition as "Instruction files will impact performance". The cost is context spent on every turn, not missing instructions. Verified 2026-09-28 on Claude Code 2.1.283: a session with a 146.8k-char project `CLAUDE.md` and a 77.1k-char global one got the total-limit warning and still received both files whole, their closing sections included.

## The limits

Both limits scale with the model's context window:

- **Per file:** `max(40_000, round(context_tokens × 0.05 × chars_per_token))`.
- **Total:** `max(120_000, per-file limit)`. A file already over the per-file limit gets its own warning and is left out of the total.

On a 1M-context model both came to 150,000 chars, which implies 3 chars per token. The same formula gives 40,000 per file and 120,000 total on a 200k-context model — derived from the code, not observed. The auto-memory index and managed settings are excluded by path; in the verified case the two `CLAUDE.md` files were the only ones counted.

## The header keeps the old warning after `/clear`

After shrinking an instruction file, start a new Claude Code process before judging the result by the header: `/clear` does not re-measure the file. Measured 2026-12-30 on Claude Code 2.1.358, in a session whose project `CLAUDE.md` had been cut from 281,491 to 21,341 characters: after two `/clear`s in the same process the header still read `CLAUDE.md is over the 150.0k-char limit (281.3k chars)`. The two old figures belong to different revisions: the last commit before the process started holds 281,343 characters, and one made while it ran holds 281,491. The user reported the header looked right once a new process was started in the folder.

The stale header says nothing about which text the conversation holds, which was not checked in that session. Use `/context` for that, as the next section describes. For the size on disk, count characters in Python with `len(open('CLAUDE.md', encoding='utf-8').read())`: `wc -m` in Git Bash returned the byte count.

## Checking which CLAUDE.md a session holds

The "Memory files" row of `/context` shows the CLAUDE.md the session read at startup. Opening `/memory` makes the session re-read it from disk: measured on Claude Code 2.1.322 in November 2026, the row dropped from 32.8k to 9.8k tokens after a CLAUDE.md rewrite, while "Messages" grew by about the difference, which reads as the old text staying in the conversation. A restart or `/clear` is what actually sheds it.

## Reading the source

The limit functions cannot be read out of the Windows 2.1.358 binary; the 2.1.358 note under "Subagent permission prompts" in [claude-code-integration.md](claude-code-integration.md) says what a search of that build can and cannot show. For this warning, checked 2026-12-30:

- The warning is stored in fragments (` chars, over the`, `-char total limit · largest:`, `/memory to free up context`, `-char limit (`) among unrelated user-facing strings, with no code around them. The `large-memory-files` id and the `/doctor` wording sit among strings in the same way.
- Searches for the limit formulas as code, such as `Math.max(40000,` with its `4e4` spelling and a multiplication by `.05`, match nothing.

The formulas in the limits section were therefore not re-derived on this version. The header quoted above confirms only a per-file limit of 150.0k, in a session running Opus 5.6. To check a limit on a newer version, read the figure the warning prints.

A string's neighbours can be read by byte offset, with Python's `mmap` and `find`. A `grep -o` pattern with a wide window on both sides can match nothing even when the string is there, because the window cannot cross a line break.
