---
created: 2026-11-28 23:34:14
platform: windows
---

# Port reclaim-disk.sh to Windows so it clears Claude Code task logs under Temp\claude

reclaim-disk.sh (claude/scripts) refuses to run anywhere but macOS, and its guards (realpath in both spellings, git check-ignore, an lsof positive control before trusting an unheld answer) have no Windows equivalent yet. On 2026-11-28 two Claude Code background-task output files under AppData/Local/Temp/claude/<hash>/<session id>/tasks/<task id>.output held 135 GB and left C: at 7.5 MB free (learnings/windows-disk-space-survey.md). Next step: write the Windows half - a held-file check (open for exclusive access, as that learning describes) with a known-held positive control, then a rule reporting the largest task .output files and clearing those nothing holds, classed FREE. The broom skill's SKILL.md says the Windows half is unwritten; update it with the script.
