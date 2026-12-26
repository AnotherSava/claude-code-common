# Profiling a WoW add-on in game

Offline runs of an add-on's Lua (LuaJIT, stubbed UI) can point at the wrong cause: the game's interpreter, its
native decompression and the player's own settings change where time goes. Measured once on a route planner:
offline said a memory cap caused thrashing, in game the cap made no difference and a user setting was the cause.
Profile in the client before believing an offline profile.

## Timing local functions

Most hot code is `local function X` inside a file, which nothing outside can wrap. Edit the installed copy:

1. Rename the definition to `X_unprofiled`.
2. Right after it, define `local function X(...)` that reads `debugprofilestop()` before and after calling
   `X_unprofiled(...)`, adds the difference and a call count to a table, and returns all results
   (`local r = {X_unprofiled(...)}` with `unpack(r)`, or a helper that passes varargs through).

Recursive or mutually recursive functions double-count; time only one level of the call tree at a time, or
record self time.

## Work done inside coroutines

Add-ons that spread work over frames run it in a coroutine and yield each frame. Wall time from start to finish
then counts every frame the coroutine was suspended. Wrap `coroutine.yield` (in that file, a local alias) to add
up the time spent suspended per coroutine, and subtract it from any timer that spans a yield.

## Getting the numbers out

Write the totals into a SavedVariables table (another add-on you own works if the target has none), at the
moments that matter, such as the first result and the final one, and read its file from disk after the next
`/reload`, with no game window. When the client writes that file and where is in `wow-forever-addons.md`, under
"Testing in the client". Keep a backup of every file you instrument and restore it afterwards; a client update
also overwrites the edits.
