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

Moving a Blizzard button beside another one takes two more steps. A button that is a sibling of the frame
drawn behind its new place needs `SetFrameLevel` to the level of the button beside it, or that frame's art can
cover it. Putting the anchors back starts with `ClearAllPoints` on every moved button, since the game refuses
an anchor to a frame that still depends on the one being placed. The move was seen working in the game;
putting the anchors back has not been tried there.

Blizzard's settings checkbox row fixes the checkbox near the middle of the page and ends the label just left
of it, so a long label is cut off. The settings list pools its rows by template and shares them between
add-ons, so changing a standard row changes other add-ons' pages too. A template of the add-on's own that
inherits `SettingsCheckboxControlTemplate` keeps the new layout to its own page. This comes from Blizzard's
source and has not been confirmed in the game.

A key can do something else while an add-on's window is open: `SetOverrideBindingClick` points it at a button
of the add-on's own, and `ClearOverrideBindings` gives it back. Neither is allowed in combat, so the override
is cleared on `PLAYER_REGEN_DISABLED`, which fires just before the lockdown starts. This has not been
confirmed in the game either.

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
- **A new add-on folder loads at `/reload`.** An add-on copied into the AddOns folder while the game runs
  appears after the next `/reload`, with no restart, measured 2026-12-25.
- **Deploying a git clone copies its `.git` folder, and every dev file beside it** (`.claude/`, a
  gitignored `tmp/` of commit drafts), into the AddOns folder unless the copy strips them. The game loads
  only what the TOC lists, so they do no harm in play.

## Linting outside the client

- **`wow_lua_lint` from the hated-wow tools reads only files under the game's AddOns folder**, so it lints
  the deployed copy. It knows the client's API, so it is the check that catches a removed function. It
  knows no third-party add-on's API: pass a global such as `TSM_API` in `knownGlobals`, and check those
  calls against the add-on's own source.
- **The hated-wow UI source is plain files**, in `hated-wow-mcp/Cache/uisource/forever/Interface/AddOns` under
  `%LOCALAPPDATA%` on Windows, so Blizzard's Lua and XML can be grepped without the MCP server.
- **The TOC line decides whether Forever loads a Blizzard file.** Forever's game type is `camelot`, and
  `mainline` covers it together with retail, so `[AllowLoadGameType mainline]` loads on both: the retail
  `QuestMapFrame.lua` is Forever's quest log. `[AllowLoadGameType standard]` is retail alone. In a path,
  `[Family]` is `Mainline/` and `[Game]` is `Camelot/`. A `Camelot/` twin replaces the `Mainline/` file only
  when that file's line also has `[ExcludeLoadGameType camelot]`; otherwise Forever loads both.
- **The hated-wow UI source has no GlobalStrings**, so whether a string such as
  `TRANSMOGRIFY_TOOLTIP_APPEARANCE_KNOWN` exists on Forever is checked in the game with
  `/dump TRANSMOGRIFY_TOOLTIP_APPEARANCE_KNOWN`. A use in Blizzard's source proves nothing for Forever
  when the file's TOC line keeps it from loading there.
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
- **Forever Dungeon Journal** (4.0.2) has no API, but its shared table is the global
  `ForeverDungeonJournal_NS`. `WaypointArrowTarget()` returns the stop its arrow points at and that stop's
  source. For a ghost the stop is the corpse, the source is `"corpse"`, and a third value names the source
  the arrow goes back to. Every stop carries `mapID`, `x` and `y`; `questTitle` and `markerType` can be
  absent. A flight path to learn has `skipQuest = "fp:<name in lower case>"` in place of a quest. No single
  call sees every change of the stop, so read it on a timer. A flight path is placed on the first zone map
  whose list has it, with that map's coordinates unchecked, so it could be on a neighbouring zone's map with
  coordinates outside 0 to 1; this is read from the source and not seen in the game.
  `C_Map.GetWorldPosFromMapPos`, then `C_Map.GetMapPosFromWorldPos` without a map argument, gives the map
  the place is on.

## Editing an item tooltip

The client's `TooltipDataProcessor` runs the add-ons' tooltip post-calls in load order, so a post-call in
an add-on that loads after TradeSkillMaster already finds TSM's lines in the tooltip. A line pre-call that
returns true consumes the line. A recipe item's tooltip embeds the crafted item: the taught spell is the
`ItemSpellTriggerLearn` line (it carries `spellID`), the reagent list is the `None` line right after it,
and the skill and level requirements are `UsageRequirement` lines told apart by `requirementType`.
A call to `C_TradeSkillUI.GetRecipeSchematic(spellID, false)` gives the reagents and the output item with
no profession window open, also for a recipe no character has learned, Forever's own recipes included.
The table `C_TooltipInfo.GetItemByID(recipeItemID).lines` carries the same taught-spell line outside a
tooltip, but only once the client has loaded the item. The function `C_Item.GetItemSpell` cannot name the
taught recipe: it returns "Learning" (402265) for every recipe item.

A `GameTooltip` line is as tall as its left font string's font, which sets every spacing trick:

- A line added with an empty left text has no height, so a row whose text is all in the right column
  needs a space on the left.
- A line emptied with `SetText("")` after the tooltip has laid it out keeps its height. To remove a line,
  copy the lines below it up one and reuse the freed last line.
- An inline texture cannot make a line shorter than its font. A blank line in a 1-point font
  (`CreateFont`, then `SetFontObject` on that line's left text) adds about half again the space between
  two lines. Restore the line's own font in `OnTooltipCleared`, since the tooltip reuses its font strings.
- The game's gaps are often a `"\n"` at the start of a line's text. Dropping it and moving that left font
  string down with `SetPoint` works, and the tooltip grows to fit; restore the anchor on clear.

## TSM's API from another add-on

TSM's `TSM_API.GetCustomPriceValue(priceString, "i:<itemID>")` returns nil for a value of 0, so a figure
such as `DBRegionSoldPerDay` that is often 0 cannot be told from missing data; read it as
`DBRegionSoldPerDay * 1000 + 1` and undo that. Call TSM's functions with a dot, not a colon. TSM's
tooltip settings live in its saved table, `TradeSkillMasterDB["g@ @tooltipOptions@moduleTooltips"]`.

TSM's `MatPrice` price source returns nil for any item outside TSM's table of materials, which holds only
the materials of crafts a character has opened in a profession window. Price the materials of a recipe
nobody knows with TSM's material-cost formula itself, kept under
`"g@ @craftingOptions@defaultMatCostMethod"` (the crafted item's under `defaultCraftPriceMethod`). On
the account measured it read `min(dbmarket, crafting, vendorbuy, convert(dbmarket))`.
