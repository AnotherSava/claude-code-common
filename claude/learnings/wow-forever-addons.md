# WoW Forever add-ons: taint, testing in the client, and Questie's internals

The WoW Forever client hides Lua errors, blocks tainted Blizzard code without saying why, and the add-ons
worth building on expose most of what matters only through internals. These facts were measured in the game
while building on Questie, Pawn and Shortest Path Forever (Interface 16001, retail-style API, Lua 5.1).

## What an add-on may touch

Forever blocks Blizzard code that runs with an add-on's taint, so a change to a Blizzard window stays inside
three tools:

- **Widget methods on the frame**: `SetScale`, `ClearAllPoints`, `SetPoint`, `Show`, `Hide`.
- **`hooksecurefunc`** after a Blizzard function, never a replacement of it.
- **`EventRegistry` callbacks**, such as `WorldMapOnShow` and `WorldMapMaximized`, which run isolated.

Calling a window's own methods or writing its fields from add-on code is what taints it. The world map shows
the cost: resizing its frame leaves the canvas at the old size, because the canvas refits only when
`WorldMapMixin.OnFrameSizeChanged` runs, and calling that from an add-on taints the map. Scaling the frame
needs no Blizzard code. Blizzard's panel manager re-anchors the map at the top left each time it lays the
open panels out, so a moved map has to be anchored again after `ShowUIPanel`, `HideUIPanel`,
`UpdateUIPanelPositions`, `RestoreUIPanelArea` and `UpdateScaleForFitForOpenPanels`.

To check that a frame's data stayed untouched, `issecurevariable(table, key)` returns `true`, or `false` plus
the name of the add-on that wrote the key.

## Testing in the client

- **Lua errors are hidden by default.** `/console scriptErrors 1` shows them, and the setting is saved per
  account.
- **SavedVariables reach the disk only at `/reload` or logout.** A diagnostic that records into a saved
  variable can be read from `WTF/Account/<account>/SavedVariables/<AddOn>.lua` after the user types
  `/reload`.
- **A `/run` command is one chat line of at most 255 characters.** A command wrapped by the terminal it was
  copied from pastes as a run of spaces, and the chat box cuts it short with `'}' expected near '<eof>'`.
  Put the command on the user's clipboard instead of in a reply. The first `/run` of a session opens a
  confirmation dialog that warns about scams.
- **Deploying a git clone copies its `.git` folder** into the AddOns folder unless the copy strips it.

## Linting outside the client

- **`wow_lua_lint` from the hated-wow tools reads only files under the game's AddOns folder**, so it lints
  the deployed copy. It knows the client's API, so it is the check that catches a removed function.
- **luacheck catches syntax errors and unknown globals before a deploy.** Its GitHub release ships a
  standalone `luacheck.exe` for Windows, signed by the lunarmodules maintainer; macOS has
  `brew install luacheck`. Set `std = "lua51"`, list every global the add-on reads under `read_globals` and
  its SavedVariables under `globals`, and a misspelt API name then fails the check.
- **`max_string_line_length` covers only lines inside a multi-line string.** A locale file of
  `KEY = "a long sentence",` lines counts as code, so exempting it takes
  `files["Locales/"] = { max_code_line_length = false }`.

## Questie's Journey window

None of these are Questie's public API, so an add-on that uses them checks that each function exists and
reports the missing one in chat.

- **The Journey sits above the world map**: Questie gives it strata `FULLSCREEN_DIALOG` so that it shows
  over the maximized map. Show on Map therefore opens the map behind it.
- **Every map Questie opens goes through `QuestieCompat.OpenWorldMap`.** It calls `C_Map.OpenWorldMap`,
  which opens the map through the `WORLD_MAP_OPEN` event, so whether the map is shown is known only on the
  next frame.
- **`JourneyWindow.OpenLink` does not open the window**; it only changes what an open one shows. Call
  `QuestieJourney.OpenTab()` first, which refuses in combat.
- **Questie binds `;` to the Journey** the first time it loads, if no other action uses that key.
  `/q journey` opens it too.
- **The details pane starts about 410 px wide**, half the Journey window. Draw a mock-up at that width, or
  the layout falls into whatever fallback it has for a narrow pane.
- **Dragging the pane divider lays the existing rows out again** at each new width without rebuilding the
  page. A scroll list inside a row that measures itself during that pass gets a height of 0.
- **Rows come from one initializer.** `JourneyDetails.Create(parent)` returns a table holding `scrollBox`.
  Each row frame keeps its parts in `row.parts[type]`, and `JourneyLinks.Link(row, kind, id)` marks which
  NPC, object or quest a row's data stands for. The table of row types is local, so a new part is added to
  an existing row frame from a scroll-box callback.
- **An entity row keeps room for exactly one button.** Its action button is 28×24 at the top right, and the
  text width is the row width less the picture and `ACTION_SIZE + 14`. A second button beside it overlaps
  the name unless the add-on measures the text first; `FontString:GetUnboundedStringWidth()` does that.

## Shared UI helpers

`ScrollUtil.AddInitializedFrameCallback(scrollBox, callback, owner)` calls `callback(owner, frame, data)`,
but its `iterateExisting` argument calls `callback(frame, data)` for the rows already shown, without the
owner. One callback cannot take both forms, so leave that argument off.

## Other add-ons' public APIs

- **Pawn**: `PawnIsReady()` is the check other add-ons can make. Pawn's own settings table is not visible
  from outside, so reading it always reports Pawn as not started. `PawnIsItemAnUpgrade` and
  `PawnShouldItemLinkHaveUpgradeArrow` judge an item without Pawn's level check.
- **Shortest Path Forever**: `ShortestPathForever.API.Navigate(owner, uiMapId, x, y, title, kind)` plans a
  journey and returns `false` plus a reason in combat, for an invalid stop, or with journeys turned off. It
  takes coordinates from 0 to 1. Questie's spawns are 0 to 100 and keyed by zone:
  `DistanceUtils.GetNearestSpawn(spawns)` returns the spawn and its zone, and
  `ZoneDB:GetUiMapIdByAreaId(zoneId)` converts the zone to a map. The API carries a `version` field; accept
  the versions a caller was written against and treat any other as absent.
