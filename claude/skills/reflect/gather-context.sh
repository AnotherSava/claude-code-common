#!/usr/bin/env bash
# Gathers outside-the-project context for the /reflect skill.
# Invoked from the reflect SKILL.md's Context section as a single
# permission-checked command so the user is prompted once instead of
# once per source.
set -u

section() { printf '\n=== %s ===\n' "$1"; }

section global-claude-md
cat "$HOME/.claude/CLAUDE.md" 2>/dev/null || echo "(none)"

section global-memory-index
cat "$HOME/.claude/memory/MEMORY.md" 2>/dev/null || echo "(none)"

# The project's memory cache is named after the repo root, or the main checkout's
# for a linked worktree, since every worktree shares it (not cwd: /reflect can be
# invoked from a subdirectory like src-tauri/). link-project-memory.sh is the one
# shell derivation of it; see
# ~/.claude/skills/skill/references/claude-project-memory-paths.md.
link_script="$(dirname "${BASH_SOURCE[0]}")/../../scripts/link-project-memory.sh"
section project-id
if cache_mem="$(bash "$link_script" --cache-path 2>/dev/null)"; then
  basename "$(dirname "$cache_mem")"
  section project-memory-index
  cat "$cache_mem/MEMORY.md" 2>/dev/null || echo "(none)"
else
  # The reflect skill's Context discards stderr, so the reason goes to stdout.
  echo "(unknown: $(bash "$link_script" --cache-path 2>&1 >/dev/null | tr '\n' ' '))"
  section project-memory-index
  echo "(unknown)"
fi

section global-learnings
ls "$HOME/.claude/learnings/" 2>/dev/null || echo "(none)"

section global-skills
ls "$HOME/.claude/skills/" 2>/dev/null || echo "(none)"
