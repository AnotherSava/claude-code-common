---
name: refine
description: >-
  Interview the user about a memo until a fresh session could implement it without asking, then mark it ready.
  TRIGGER when: /refine, the memo page returns a `refine:` block, or the user asks to detail, spec out or
  flesh out a memo. DO NOT TRIGGER when: capturing an idea to park it (/memo), or implementing a memo (/memo).
model: opus
allowed-tools: Read, Glob, Grep, Edit, Agent, AskUserQuestion, Bash(git rev-parse:*), Bash(python ~/.claude/skills/memo/memos.py:*)
---

# Refine

A memo is captured as an idea: a reminder, not enough to act on. This skill turns one into a spec by interviewing the user, so a later session can implement it from the file alone and run its verification. The user reviews no written plan; the interview is the review, and a cold read by a fresh subagent stands in for the plan check.

The backlog, its file format and the `memos.py` helper belong to the `memo` skill (`~/.claude/skills/memo/SKILL.md`, its Storage section). Every refusal that skill describes for a repo that has not adopted the layout applies here too.

## Context
- Repo root: !`git rev-parse --show-toplevel 2>/dev/null || pwd`

## Arguments

`$ARGUMENTS` names an existing memo by number or slug, or is the text of a new one, optionally followed by a note from the memo page.

An existing memo is named only by a number or an exact slug. `memos.py path` also accepts part of a slug, so check what it resolved: run `python ~/.claude/skills/memo/memos.py path <first token>`, and the token names that memo only when it is a number or equals the file name `path` printed without its `.md`. Anything else is new memo text, however closely a word of it matches a slug.

1. **A number or an exact slug alone** is that memo.
2. **A number or an exact slug followed by more text**, as the `memo` skill passes a page's `refine:` block, is that memo plus the user's note on it. Treat the note as the user's first answer.
3. **Anything else is a new memo.** Capture it exactly as the `memo` skill's "record a memo" steps do (your own title, the text verbatim as the body, `--platform` only where the text says so), then take its slug from the path `add` prints and interview on it at once.
4. **Empty**: ask which memo, through AskUserQuestion, offering the four newest from `python ~/.claude/skills/memo/memos.py list`.

For an existing memo, say the title `python ~/.claude/skills/memo/memos.py show <slug>` prints before the first question, so the user can see the right memo was reached; a number counts the listing as it stands now.

## The memo file as the interview builds it

The original text stays verbatim at the top: the `# H1` title and whatever body it had. Below it the interview writes these sections, in this order, each a `## ` heading:

- **Goal**: what the change is for and how the user will know it worked, in a few sentences.
- **Decisions**: one line per answer, `- <question> — <answer>`. A later answer that contradicts an earlier one replaces that line.
- **Implementation**: the files and symbols to change, in the order to change them. Name functions, headings, config keys and tests; never a line number.
- **Verification**: the commands to run and what each must show, or the check to make in the running product. A memo with no way to prove it done cannot be marked ready, and `memos.py ready` refuses it.
- **Out of scope**: what the change deliberately leaves alone.
- **Open questions**: present only while the memo is not ready.

Write each answer into the file the moment it is given, through Edit on the path `memos.py path <slug>` printed, replacing any text it contradicts. An interrupted interview then loses nothing, and a later `/refine` on the same memo picks up from the file: read the existing sections first and ask only what they leave open. Never add `detail:` or `needs:` to the frontmatter by hand.

## Process

1. **Read the code before asking anything.** Read the memo, then the code and docs it touches, and the repo's `CLAUDE.md` and memory, silently. Draft the Goal and Implementation sections from what you find and write them into the file. A question the code or the user's written rules can answer is never asked.
2. **Scan for gaps.** Check the draft against each of these and list what is missing or uncertain:
   - goal and success criteria
   - scope, and what is out of it
   - behaviour and edge cases
   - where the change lives
   - how done is proven
   - what needs the user present when it is carried out
3. **Keep only the questions whose answer would change the implementation or its verification**, ordered by impact times uncertainty, highest first. Where the memo is really several pieces of work, make the split one of the questions.
4. **Ask through AskUserQuestion**, up to four questions a call. Each question stands alone, naming the memo and what it is about, since the dialog may be all the user sees. Offer multiple choice with your recommended option first, labelled `(Recommended)`, and put what is at stake in each option's description.
5. **Write the answers into the file** at once, under Decisions, and update Goal, Implementation, Verification and Out of scope to match. An answer that raises a new question adds it to the list.
6. **Repeat steps 3 to 5** until no remaining question would change the implementation or its verification. There is no cap on the number of questions; a small memo may need none.
7. **Cold read.** Spawn a fresh `Plan` subagent through the Agent tool, whose tool set has no Edit or Write, with only the memo's path and the repo root, and this brief: read the memo and the repo, change nothing (it still has Bash), and list every question you would still have to ask before implementing the memo as written, or reply `none`. Do not widen its permissions or tell it to skip approvals. Each question it lists that the user must answer goes back to step 4; one the code answers, you write in yourself. Run the cold read again after any round it sent back.
8. **Mark it ready.** Remove the Open questions section, then run `python ~/.claude/skills/memo/memos.py ready <slug>`, or `python ~/.claude/skills/memo/memos.py ready --needs user <slug>` where carrying it out needs the user present (a screenshot, a credential, a window that must open). Ask about that in step 4 when the answers so far do not settle it. A refusal names the missing section: fix the file and run it again.
9. **Report** in two lines: the memo's title and that it is ready, with the `[needs user]` tag when set. Do not start implementing it; picking it up is the `memo` skill's step for a picked memo.

## When the user says enough

At any point, "enough", "stop" or the like ends the interview. Write every answer given so far, list each question still open under `## Open questions`, leave the memo an idea (no `ready` call), and say how many questions remain.

## Splitting a memo

When the user accepts a split, the memo keeps the first piece and is narrowed to it under Goal and Out of scope. Capture each other piece as its own memo through `memos.py add`, its body opening with the original memo's title so the two can be found together. Then ask whether to refine each new one now or leave it an idea.

## Out of scope
- Don't implement the memo, even when the interview makes the work look small.
- Don't rate or refine memos the user did not name: the existing backlog stays as it is.
- Don't mark a memo ready without the cold read in step 7.
