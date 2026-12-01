# CSS Layout Gotchas

Non-obvious behaviors that bit me when building dashboard-style UIs with mixed grid/flex layouts. All verified in Chromium-based engines (Electron, Chrome). Safari should behave the same but not always verified.

## `grid-row: 1 / -1` doesn't span implicit rows

The `-1` in `grid-row` / `grid-column` counts from the **last line of the EXPLICIT grid** — meaning the lines defined by `grid-template-rows` / `grid-template-columns`. If you don't declare those properties, the explicit grid has 0 tracks in that axis, so `-1` resolves to line 1 and the span collapses to nothing useful.

**Bug case:**

```css
.grid {
  display: grid;
  grid-template-columns: 1fr auto;
  /* no grid-template-rows declared */
}
.spanner {
  grid-column: 2;
  grid-row: 1 / -1;  /* BROKEN — spans row 1 only */
}
```

Items referencing implicit rows (`grid-row: 2` etc.) DO create those rows, but those implicit rows don't count toward `-1` resolution.

**Fix: use `span N` instead.** `span` works in implicit-row grids:

```css
.spanner {
  grid-column: 2;
  grid-row: 1 / span 2;  /* creates an implicit row 2 if needed */
}
```

Combined with `align-self: center`, this gives you the "item centered vertically across two rows" pattern — useful for state clusters on multi-row list items.

## `overflow: hidden` clips at the padding-edge, not the content-edge

The CSS Overflow Module defines the overflow clipping edge as the **padding-box**, not the content-box. This means padding space is *inside* the clip region and content rendered into padding stays visible.

**Use case: descender clearance with tight line-height.**

With `line-height: 1`, the line-box is exactly the font-size tall. Descenders (`g`, `y`, `p`, `j`) extend below the line-box and `overflow: hidden` at the content-edge would clip them. But because clipping happens at the padding-edge, `padding-bottom` gives descenders a visible region:

```css
.chat-name {
  line-height: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  padding-bottom: 3px;   /* descenders live here, visible */
  margin-bottom: -3px;   /* pulls subsequent layout back up */
}
```

The negative margin-bottom compensates so the element's effective layout height stays the content-box size — neighbors aren't shifted by the padding.

This lets you get pixel-tight vertical alignment with `line-height: 1` WITHOUT chopping descenders.

## `canvas.measureText()` is the reliable "natural text width"

`element.scrollWidth` lies in a specific case that bites grid/flex "would this fit?" decisions:

- Content **longer** than the element's inner width → `scrollWidth` returns the content's natural width. ✓
- Content **shorter** than the element's inner width → `scrollWidth` returns `clientWidth` (the element's own width). ✗

A short label rendered in a 300px-wide cell reports `scrollWidth === 300` even if the text itself would only take 25px at natural size. Breaks any "measure this and see if it fits somewhere else" logic.

**Fix: use a canvas context to measure text independent of the DOM.**

```js
const canvas = document.createElement('canvas');
const ctx = canvas.getContext('2d');
ctx.font = "9px 'Segoe UI', system-ui, sans-serif";  // must match the target CSS font
ctx.measureText('hello world').width;  // real natural width in pixels
```

Caveats:

- The `font` string must match the element's computed font (`font-style font-variant font-weight font-size/line-height font-family` — the CSS `font` shorthand order). Any mismatch yields a different width.
- Synchronous and cheap (sub-millisecond for typical labels). Safe to call per-render for a handful of elements.
- **Don't use character count as a proxy.** Proportional fonts vary hugely — "mmmm" vs "iiii" can differ 3×.
- If the decision depends on container width (e.g. "fits inline if label + siblings ≤ container"), re-run on `window.addEventListener('resize', adjust)`.

**Pattern**: computing "does X fit inline alongside Y and Z?":

```js
const available = container.clientWidth
                  - paddingL - paddingR
                  - siblingsTotalWidth
                  - gaps;
const labelWidth = ctx.measureText(text).width;
const fits = labelWidth <= available;
```

## CSS Grid `1fr` + `gap` rounds per track, producing uneven widths

`grid-template-columns: repeat(N, 1fr)` with `gap: 1px` tells the browser to distribute `(W - (N-1)px)` across N equal tracks. If that doesn't divide evenly (most of the time), the browser rounds each track independently — some `floor`, some `ceil`. Visible result: tracks with consistently 1 px gaps but inconsistently-sized colored widths.

Using explicit `calc()` as the track template — `repeat(N, calc((100% - (N-1)px) / N))` — doesn't help. Same per-track rounding, same uneven output. Flex with `flex: 1 1 0` on each child also rounds per-child.

**Fix for segmented bars:** render a single `repeating-linear-gradient` on one element rather than N grid/flex children. The gradient paints at sub-pixel precision from one definition, so all tiles are byte-identical. See `~/.claude/memory/feedback_pixel_precise_css_segments.md` for the formula.

**When to accept the rounding:** if segments are wide (≥ 20 px) and the visual is dense enough that per-track ±1 px is imperceptible, `1fr` is fine. Thin segments (< 10 px) make the unevenness obvious.

## `offsetHeight` rounds per element — summing across rows under-counts

`HTMLElement.offsetHeight` returns an integer (per spec, rounded). Summing the heights of N siblings to compute "what window size do I need to fit all this content" yields up to `N` pixels of under-count, because each child's fraction is rounded down. The OS resize honors what you asked for exactly, so a scrollbar appears even though "the math added up."

**Symptom:** auto-fit window logic that walks `.list.children` and sums `offsetHeight` ends up 3-6 px short on a 4-row list, with a scrollbar always present.

**Fix:** sum `getBoundingClientRect().height` (fractional) and ceil the total before requesting the resize:

```js
let listH = 0
for (const child of list.children) {
  listH += child.getBoundingClientRect().height
}
const desired = Math.ceil(headerEl.getBoundingClientRect().height + listH)
```

`offsetHeight` is fine when you only need approximate "is this big or small" — unsuitable for "exactly fit N items, no scrollbar."

## `min-width` includes padding under `box-sizing: border-box`

With `box-sizing: border-box` (set globally in most modern apps), `min-width` sets the *border-box* floor, not the content-box. If the element has horizontal padding, `min-width: 4ch` gives `4ch` of total border-box width and only `4ch - 2*padding` of content area — not enough to hold 4 monospace characters of text.

**Symptom:** caps/labels with a `min-width` in `ch` units appear to "ignore" their floor whenever their text grows past `min-width - 2*padding`, because content overflows the padded content area and expands the border box past the floor. Two elements with the same `min-width` but different text lengths end up different widths.

**Fix:** include the horizontal padding in the min-width, e.g. `min-width: calc(4ch + 10px)` for an element with `padding: 0 5px`. Or scope `box-sizing: content-box` to just that element if you want `min-width` to mean "content area min".

## Sibling grid-rows don't share column widths — use subgrid

If each "row" in your list is its own `display: grid` container, each row computes its column widths independently. `auto` and `1fr` resolve per row, so a right-flush "$30" cell in one row is a different width than the empty cell below it — the columns won't visually align.

**Bug case:** parent uses `display: table` (or any non-grid container), each row is a 4-column grid. Discount column and date column visually drift between rows.

**Fix:** move the grid template to the parent and have each row inherit via `subgrid`:

```css
.summary-list { display: grid; column-gap: 10px; }
.summary-list.deals { grid-template-columns: minmax(80px, 22%) 1fr auto auto; }
.summary-row {
  display: grid;
  grid-template-columns: subgrid;
  grid-column: 1 / -1;     /* the row spans all parent columns */
}
```

Now all rows participate in the parent's column track sizing — `auto` columns size to the widest content across all rows, and right-aligned cells stack vertically.

Requires Chrome 117+ / Firefox 125+ / Safari 16+.

**Keep the row as a spanning item, not `display: contents`.** Dissolving each row into bare cells also aligns the columns, but the row then generates no box — so per-row background, hover shading and borders have nothing to attach to (see the `display: contents` section below). `grid-column: 1 / -1` + `grid-template-columns: subgrid` gets the alignment *and* keeps one box per row.

**Gaps: inherited by default, but overridable** — per MDN and Grid Level 2, "any `gap`, `column-gap`, or `row-gap` values specified on the parent are passed into the subgrid," and "this default behavior can be overridden by applying `gap-*` properties on the subgrid container." The spec's own example sets `row-gap: 0` on a subgrid inside a `gap: 20px` parent. So a row can space its own columns even when the parent declares no gutters at all — which is the normal case when the parent grid exists purely to own the track template.

**To widen ONE inter-column gap**, padding on a cell is the lever — `column-gap` can only move all of them at once. With an `auto` track the cell's padding grows the track, so `padding-right` on a right-aligned cell reads as extra space before the next column. Uniform padding across rows is safe: a subgrid item's padding insets its first and last tracks relative to the parent's lines, so rows with *differing* padding would misalign, but identical padding shifts every row the same way.

**Gaps that grow only when the row has room** cannot be a `column-gap`, which is one fixed length. Put a spacer track between each pair of content columns, and make it *flexible*: `minmax(1rem, 1fr)`, with the content columns `auto` and an empty trailing `minmax(0, 4fr)` track to cap how much the spacers take. Flexible tracks are expanded only after the "maximize tracks" step has grown every `auto` track to its max-content, so text gets its full width first and the spacers share what is left. A spacer with a *fixed* maximum (`minmax(1rem, 3rem)`) is a non-flexible track, grown in that same maximize step alongside the content: measured 2026-11-10 on a 760px itinerary, the three spacers kept their full 3rem while a `minmax(0, 1fr)` last column was squeezed to one word per line.

Spacer tracks must stay empty, so the cells can no longer be auto-placed. Name the lines (`[name-start] … [name-end] minmax(1rem,1fr) [time-start] …`) and place each cell with `grid-column: name`: a subgrid inherits its parent's line names, so a row and a nested band both resolve them. When every row emits its cells in the same order, `:nth-child(4n + 1) { grid-column: name }` and its siblings place them without touching the markup, a second line of cells included.

**A wrapping note under a column's heading widens the column** when the track is content-sized (`auto`, `fit-content()`): its max-content is the whole note on one line. Setting `contain: inline-size` on the note's wrapper makes it contribute nothing, so the column sizes to the headings and the note wraps inside that width.

## Confine scroll to a child region — flex column + `min-height: 0`

To make only an inner region scroll (e.g. a long table) instead of the whole page, the scroll container must be height-bounded **and** the scrollable child must be allowed to shrink below its content size:

- The ancestor fills the viewport: `height: 100vh; overflow: hidden` (add `box-sizing: border-box` if it has padding, or the padding adds to `100vh` and overflows).
- That ancestor (or an intermediate wrapper) is `display: flex; flex-direction: column`.
- Non-scrolling siblings (header, toolbar, chart) keep their natural height.
- The scrollable child: `flex: 1; min-height: 0; overflow-y: auto`.

```css
body:has(.stats-page) { height: 100vh; overflow: hidden; box-sizing: border-box; }
body:has(.stats-page) #content { height: 100%; }
.stats-page { height: 100%; display: flex; flex-direction: column; box-sizing: border-box; }
.stats-table-wrap { flex: 1; min-height: 0; overflow-y: auto; }   /* the only scroller */
```

The crucial, non-obvious part is **`min-height: 0`**. A flex item's default `min-height` is `auto`, which refuses to shrink below the content's intrinsic size — so without it the child grows to fit all its rows and the *page* (or next ancestor) scrolls instead of the child. `min-height: 0` lets it shrink, and its own scrollbar appears.

Scope it to one view inside a shared container with `:has()` (`body:has(.stats-page) { … }`) so sibling views in the same container keep normal document scrolling. `:has()` needs Chrome 105+.

To push the scrollable child (and its scrollbar) out to the container's edge past the ancestor's padding, give it a negative margin equal to that padding: `.stats-table-wrap { margin-right: -20px; }`.

## Sticky `thead th` + `border-collapse` drops the header border on scroll

A sticky table header — `thead th { position: sticky; top: 0 }` — needs an opaque `background` so scrolling rows don't show through it. But with `border-collapse: collapse`, the cell's `border-bottom` belongs to the collapsed **table** border, not the cell, and Chrome paints it at the table's static position — so the divider scrolls away with the rows and the pinned header is left with no bottom line.

**Fix:** draw the divider as an inset box-shadow on the sticky cell instead (painted with the cell, so it stays pinned), and give the cell a background:

```css
.stats-table thead th { position: sticky; top: 0; background: #1e1e1e; box-shadow: inset 0 -1px 0 #444; }
```

## Form controls don't inherit `font-feature-settings`/smoothing; the `font` shorthand resets them

Regular elements (`<span>`) inherit `font-feature-settings` and `-webkit-font-smoothing`, but form controls (`input`, `button`, `textarea`, `select`) often don't pick them up the same way. Symptom: an editable input renders a font's **default** glyph shapes while the static text beside it shows a character variant — same family and size, but it reads as "a different font/style."

Worse, the **`font` shorthand resets non-constituent font longhands to their initial values** — including `font-feature-settings`. So `font: inherit` (common on inline-edit widgets) silently drops `font-feature-settings`, setting it back to `normal`.

**Fix:** set the typographic props explicitly on the control, and re-declare `font-feature-settings` *after* any `font:` / `font: inherit`:

```css
.my-input   { font-family: inherit; font-weight: inherit; font-feature-settings: "cv11"; -webkit-font-smoothing: antialiased; }
.inline-edit { font: inherit; }
.inline-edit { font-feature-settings: "cv11"; }  /* must come AFTER `font: inherit`, else the shorthand wipes it */
```

Real case: Hanken Grotesk `cv11` applied via a `.vpl` wrapper showed on display spans but not on the edit `<input>`s, so typed text looked like a different style of the same font.

## Aligning bordered-input text with borderless text needs sub-pixel margins at fractional DPI

To make text typed in a bordered input line up with static text shown without a box, offset the input by its own inset — a negative margin of `(border + padding)` on the alignment side (e.g. `margin-left: -(1px border + 6px padding)` to left-align, `margin-right` to right-align). The nominal value is often **off by ~0.5px** because at fractional device-pixel ratios (Windows 125%/150% display scaling) the 1px border and px paddings round to a non-integer number of CSS pixels. Tuning landed on `margin-left: -6.5px` — a half-pixel — where `-7px` overshot one way and `-6px` the other.

If half-pixels bother you (they can still leave ≤0.5px error since glyphs snap to device pixels), drop the layout border — draw the box edge with `outline` or `box-shadow`, which take no layout space — and zero the padding on the alignment side, so the input's text origin equals the display text origin with no compensation needed.

## A themed `<select>` adds 4px of internal padding — only `appearance: none` removes it

The input-inset negative-margin trick **does not work on a `<select>`**. With `padding: 4px 8px; border: 1px` its selected-option text should sit 9px from the box's left edge; it actually sits ~13px, so pulling the box left by 9px still leaves it out of line with plain text beside it. The gap is a fixed 4px, not a rounding artifact.

**Cause:** Chromium adds theme padding *inside* the control, on top of the author's. `HTMLSelectElement::ClientPaddingLeft()` calls `LayoutTheme::PopupInternalPaddingStart()`, and `LayoutThemeDefault::MenuListInternalPadding()` returns `4 * zoom` — gated on `if (!style.HasEffectiveAppearance()) return 0`. It is *not* in the UA stylesheet (`html.css` sets `padding-inline: 0` for the auto-appearance case), so computed styles don't reveal it and no amount of author padding/margin math accounts for it.

**Fix:** `appearance: none` makes `HasEffectiveAppearance()` false, so every `PopupInternalPadding*` returns 0 and the text lands at exactly `border-left + padding-left`. That is the whole fix — `text-indent` hacks are unnecessary and fragile. The cost is the native arrow: draw your own (absolutely-positioned SVG in a `position: relative` wrapper, `pointer-events: none` so clicks fall through to the select, plus `padding-right` to clear it).

Caveats: Firefox needs `-moz-appearance: none` or it draws a second arrow; Safari ignores `text-align` on selects (`direction: rtl` is the usual workaround). Set `font`/`line-height` explicitly — the inherited `-webkit-small-control` font shifts text more than the padding does. Chrome 135+ adds opt-in `appearance: base-select`, which swaps the theme padding for real overridable UA padding (`padding-block: .25em; padding-inline: .5em`); Chromium-only, so wrap it in `@supports (appearance: base-select)`.

Sources: Chromium `third_party/blink/renderer/core/layout/layout_theme_default.cc` and `core/html/forms/html_select_element.cc`. Verified August 2026.

## Native `<input type="date">` resists CSS sizing — pin a width, don't fight the shadow DOM

Chrome's date control has a minimum intrinsic box width (calibrated for ~16px text) that **ignores** `width: auto` / `fit-content` / `min-content` and any smaller column — instead it overflows, and the surplus shows as a gap between the date text and the right-pinned calendar icon.

What backfires:
- `width: auto` / `fit-content` / `min-content` → no effect; the box stays at its wide default.
- `::-webkit-datetime-edit { flex-grow: 0 }` → **collapses the date text to zero width**. Its UA default is `flex: 1 1 0%`; turning off grow while leaving the `0%` basis means zero width. Even `flex: 0 1 auto` didn't shrink the outer box.

What works:
- An **explicit pixel `width`** (≥ the content) is the only reliable lever to shrink the box and pull the icon up next to the date.
- The shadow `::-webkit-datetime-edit` does **not** reliably inherit `font-variant-numeric` (tabular figures) or `font-feature-settings` (e.g. `cv11`) from the host — set them on the pseudo-element explicitly if the digits must match adjacent static text.
- `::-webkit-calendar-picker-indicator { padding: 0; margin-inline-start: <n>px }` controls the icon's spacing/padding.
- For pixel-perfect layout (no gap, full control), replace the native field: a styled text input plus a button that calls `input.showPicker()`, or an `opacity: 0` date input overlaying a custom field.

Verified in Chromium, June 2026. Note these `-webkit-` pseudo-elements are Chrome/Edge/Safari only.

## A flex-grow `<input>` won't reliably fill-and-truncate — put it in a grid `1fr` cell

Goal: an `<input>` that fills the leftover width of a row and truncates, beside a fixed-width sibling. The obvious `flex: 1 1 0; min-width: 0` on the input **does not reliably shrink it** — it overflows its flex container to the right, even with `min-width: 0` on the input and every ancestor, even after forcing `flex-basis: 0` / `width: 0`. Form controls keep an intrinsic preferred width that flex-shrink doesn't overcome here.

It gets worse when that flex line is itself a **grid item spanning a flexible (`1fr`) track**: the input's intrinsic width blows the `1fr` track wide, stretching the whole line past where it should end — and `min-width: 0` *and* `overflow: hidden` on the grid item both fail to contain it (a Chromium quirk: a flex-container grid item ignores them for track sizing).

**Fix: don't flex-grow the fill — use a grid `1fr` cell and let the input fill it with plain `width: 100%`.** A `1fr` track is sized from free space (definite, not content), so the input fills a definite cell with the base `width: 100%` and no flex-shrink is involved, so it can't overflow.

```css
/* row: [label][fixed input][label][filling input] */
.row { display: grid; grid-template-columns: auto 170px auto 1fr; align-items: center; column-gap: 8px; }
.row input { min-width: 0; }   /* keeps the 1fr cell from blowing out to the input's intrinsic width */
/* inputs fill their cells via the base `width: 100%`; no flex on them */
```

Rule of thumb: for "fill the rest and truncate," reach for a grid `1fr` cell, not `flex: 1` on the control. Flex-grow on an `<input>`/`<select>` is the unreliable path.

## Browser extensions inject global, unscoped class rules — re-assert default-valued properties to defend

**Symptom:** a thin UI indicator (a spinner dot, badge, pip) is displaced or overlaps adjacent text **only in the user's normal browser profile**, never in Incognito — and never in your headless test browser.

**Cause:** an extension's content script injects page-wide CSS like `.dot { position: absolute; width: 3px; background: #fff }` — a **bare single-class** selector. Your `.wrap .chip .dot` (3 classes) out-specifies it on every property you *both* declare (your `width`/`height`/`background` win) — but a property you **don't** declare is left at the injected value, because there's nothing of yours to beat it. Here `position: absolute` (which you never set on the dot) yanks it out of normal flow; the sibling text slides into its vacated slot and the absolutely-positioned dot paints on top.

**Diagnose:** inspect the element → Styles pane shows a rule whose source is `chrome-extension://<id>/…` or "injected stylesheet". Confirm against Incognito (extensions off). Trace a stray content script to its extension via DevTools → Sources → **Content scripts** tree (grouped by extension name).

**Fix:** on your higher-specificity selector, explicitly re-assert the properties an injected rule might hijack but you'd normally leave to defaults — especially `position: static`, plus `background`, `margin`. **No `!important` needed if the injected rule has none** (specificity decides). Don't rely on flex `gap` alone for clearance — an injected `position`/`display` override removes it.

```css
/* the indicator already wins on width/height/border by specificity; the two
   resets below close the gap an extension's bare `.dot` rule would otherwise open. */
.vpl .chip .dot { flex: none; position: static; background: transparent; }
```

**Principle:** a defensive UI primitive declares not just what it needs, but the defaults an injector could seize.

**Second case, and the cheaper fix — don't use the class name `dot` at all.** A list of names, each with `class="dot"` on its `<li>` to draw a red marker in `::before`, rendered as stacked, overlapping fragments in the user's Chrome only: dotted names wrapped word by word, and a white bar about 3 px wide sat above each marker (measured 2026-11-30). Firefox and headless Chrome, with or without the GPU, rendered it cleanly, so no amount of headless testing would have shown it. The injected `.dot { position: absolute; width: 3px; background: #fff }` landed on the `<li>` itself: absolute, 3 px wide, white. Moving the marker into its own element with a distinct class (`<span class="red-dot">`) fixed it without re-asserting anything. A single generic word as a class name (`dot`, `badge`, `pill`, `chip`) is what these injectors target, so a project-specific name is the first defence and the re-asserted defaults the second.

## `grid-column` (and margins, background) on a `display: contents` element are ignored

A `display: contents` element generates **no box** — it's replaced in the layout by its children, which participate in the parent grid/flex as if they were direct children. So any property that applies to the element's *own box* — `grid-column` / `grid-row`, `margin`, `padding`, `background`, `width`, `align-self` — has **no effect** when set on the `display: contents` element. It must go on the child that actually generates the box.

**Bug case:** a wrapper is `display: contents` so a two-child "label + description" pair drops straight into a `grid-template-columns: auto 1fr` grid. A single-child variant is meant to span both columns:

```css
.item { display: contents; }
.item:not(:has(.label)) { grid-column: 1 / -1; }  /* BROKEN — .item has no box, ignored */
```

The lone child auto-places into ONE column instead of spanning. With `auto 1fr` columns, a long paragraph in the `auto` track makes it wide and squeezes the next label-less item into a 1-word-wide `1fr` sliver — the visible symptom.

**Fix: target the child, which is the real grid item.**

```css
.item:not(:has(.label)) > * { grid-column: 1 / -1; margin-bottom: 8px; }  /* works */
```

The latent version can sit unnoticed for a long time — it only misbehaves once *two or more* single-child items are adjacent (one grabs `auto`, the next gets the squeezed `1fr`); a lone one just looks slightly narrow. Same trap for `<details>`: `grid-column`/`margin` on a `display: contents` wrapper is ignored, and (separately) placement set on a `<details>`/`<summary>` is fine because those DO generate boxes — the rule is specifically about `display: contents`.

**Inheritance passes straight through, though — which is what makes it the right wrapper for a custom property.** "No box" only disables the properties that need one. Inherited properties still flow to the children, custom properties included, so `<div class="contents" style="--x: 0.33px">` publishes `--x` to a whole subtree while changing nothing about the layout: the children stay direct grid/flex items of the real parent. That is the clean way for a client provider to hand a runtime value down to server-rendered children — no wrapper box to break the grid they sit in, and no prop threaded through every component in between. Don't read the `display: contents` box-property rule as "a `style` on a `display: contents` element does nothing"; it is specifically the element's *own box* properties that are ignored.


## An undefined custom property inside `calc()` voids the whole declaration

`var(--x)` with `--x` unset makes the *entire* property invalid at computed-value time. It does not degrade to zero or to some neutral number — the rest of the expression is discarded with it, and the property falls back to its inherited or initial value. So `height: calc(840 * var(--ppm))` with no `--ppm` in scope computes to `height: auto`.

Quiet in isolation, loud in effect when the element's children are all absolutely positioned: nothing contributes intrinsic height, so a grid that should stand 900px tall collapses to a couple of pixels and every block inside it lands on one line. The tell is actively misleading — the `style` attribute is present in the DOM and reads exactly as intended, so the markup looks correct while the layout is gone.

**Fix: give `var()` the fallback you would have used anyway.**

```js
`calc(${minutes} * var(--calendar-ppm, 1.1px))`
```

A subtree rendered outside whatever sets the property is then merely un-scalable rather than destroyed. This matters most when a *provider* component owns the property: any consumer rendered outside it — a new page, a stray preview, a test harness — hits the unset case, and without the fallback the failure mode is "the component vanished" instead of "one feature is inert". It is the layout equivalent of defaulting a React context to something inert rather than to `null`.

**Verify by deleting the property at runtime**, which is the only way to see the un-provided case without building one:

```js
const w = document.querySelector('[style*="--calendar-ppm"]');
const saved = w.getAttribute('style'); w.removeAttribute('style');
grid.getBoundingClientRect().height;      // want the un-scaled height, not ~0
w.setAttribute('style', saved);
```

## A keypress makes an already-focused element show its ring — it reads as "focus moved"

`:focus-visible` matches on the document's current *keyboard modality*, not on how focus arrived. Per spec, any keystroke flips the document into keyboard modality, so an element focused earlier by mouse suddenly paints its focus ring the first time the user presses a key — for a shortcut that has nothing to do with focus. It looks like the key moved focus somewhere; it didn't, the ring was always owed and just wasn't drawn.

It bites hardest on surfaces that fill the viewport, where the ring outlines the whole screen:

- A modal `<dialog>` — `showModal()` focuses the dialog element itself when nothing inside is an autofocus candidate, and `<video controls>` is not one.
- A fullscreened `<video controls>` — it holds focus for as long as it is the fullscreen element.

**Fix — drop the ring on the surfaces that are content rather than controls, and only those:**

```css
dialog.player:focus,
dialog.player video:focus { outline: none; }
```

Plain `:focus` rather than `:focus-visible`, since the latter is a subset — one selector covers both. Real controls keep their rings: other buttons in the dialog, and the video's native controls, which live in its shadow tree and are untouched by a rule on the host element. The cost to weigh is that a keyboard user tabbing onto the `<video>` loses the cue that arrows and space will act on it; scoping the rule to `:fullscreen` keeps that cue in the windowed case.


## A grid child is blockified — `inline-flex` becomes `flex` and fills its whole column

A direct child of a grid (or flex) container has its `display` **blockified**: `inline-flex` computes to
`flex`, `inline-block` to `block`. Combined with `justify-self` defaulting to `stretch`, an element you wrote
as inline spans its entire track.

For a link, that is not cosmetic — the whole cell becomes the click target, including the empty space after the
text:

```jsx
// The anchor is a direct grid child, so `inline-flex` is a lie: it fills the 1.15fr column.
<li className="grid grid-cols-[14rem_10.5rem_0.85fr_1.15fr]">
  <a className="inline-flex items-baseline gap-1.5">Pacific Central Station</a>
</li>
```

**Fix — `justify-self: start`** (Tailwind `justify-self-start`), which sizes the item to its content instead of
stretching. Do NOT reach for a wrapper element; the wrapper just becomes the stretched grid child instead.

Two things make this hard to spot. The element still *looks* right — text on one line, correct spacing — because
a stretched flex container with `justify-content: start` renders its content identically; only the hit area
differs. And a `<span>` in the same position has the identical bug with no visible symptom at all, so the
pattern gets copied around until something clickable lands in it.

Worth auditing every interactive direct child of a grid at once: the same layout usually has several.


## Tabular numerals align digits, not letters — a date column needs the mono face

`font-variant-numeric: tabular-nums` (Tailwind's `tnum`) equalises the advance width of **digits only**. A
formatted date is mostly letters, and in a proportional face `Fri` and `Wed` are different widths, as are `Jul`
and `Aug`. So a column of `Fri 21 Aug 05:30` / `Wed 29 Jul 00:16` still starts its clock time at a different x
on every row, and `tnum` looks like it did nothing.

Two fixes, and both are needed:

- **Set the whole value in the mono face**, not just the digits. Pairing a mono with its sans sibling (Geist
  Mono under Geist Sans, IBM Plex Mono under IBM Plex Sans) reads as alignment rather than as code.
- **Pad a single-digit day to two columns** with **U+2007 FIGURE SPACE**, not an ordinary space. U+2007 is
  defined to be exactly one digit wide, and — unlike a leading ordinary space — HTML will not collapse it.
  Without the pad, `Mon 3 Aug 12:12` sits one character left of `Tue 28 Jul 14:45` no matter which face is used.

Assert on the codepoint in tests (`'Mon \u20073 Aug'`); U+2007 and U+0020 are indistinguishable in a diff.

Mono advances wider than sans at the same size, so a fixed-width column sized for the sans version will overflow
— widen it, and note that `white-space: nowrap` makes that overflow silently overlap the next column rather
than wrap.

## A space next to a `display: none` inline element is removed, not preserved

An element set to `display: none` generates no box, so a collapsible space sitting immediately before or after
it is a **leading space on the line** — and CSS text processing removes leading spaces for `normal`, `nowrap`
*and* `pre-line`. It does not leave a one-character indent behind.

This kills a plausible-sounding refactor. Given a row whose timestamp is hidden by a class:

```html
<div class="turn-action"><span class="th-time">Sep 08, 17:55</span> <span class="th-name">you:</span> …</div>
```

the instinct is that hiding `.th-time` strands the space after `</span>`, so the space should be moved *inside*
the span to go with it. Measured in headless Chromium, both forms are identical:

| markup | white-space | `.th-name` offset |
| --- | --- | --- |
| space outside the span | `nowrap` | 0px |
| space inside the span | `nowrap` | 0px |
| space outside the span | `normal` (wrapping) | 0px |
| space inside the span | `normal` (wrapping) | 0px |

With the stamp shown, the two measure 92.39px vs 92.38px — the sub-pixel difference is rounding, not layout.
`innerText` is `"you: …"` either way too, so it does not leak into copied text as a leading space either.

**`nowrap` is the trap in the reasoning.** It sounds like "preserve whitespace" because it stops *wrapping*,
but it collapses and trims exactly as `normal` does; only `pre`/`pre-wrap` preserve a leading space. Reach for
`white-space: pre-wrap` if you actually need one.

Corollary for reviews: a comment justifying a change by a rendering effect is worth one measurement before it
is believed. This one shipped into a code comment, a test and a committed doc before anyone checked, and all
three had to be reverted — the change was inert, so the only thing it did was assert something false.

## Reserving a stable width without a magic number — stack the ghosts in one grid cell

A value that changes length moves everything after it. The usual fix is a `min-width` in px, which is a number
nothing checks against the string it is meant to hold, and which is wrong on the other platform because the
same CSS resolves a different font there.

Stack the candidates in a single grid cell instead and hide all but one. The cell sizes to the widest child,
so the reservation *is* the string:

```css
.measured { display: inline-grid; }
.measured > * { grid-area: 1 / 1; }   /* every child in the same cell */
.ghost { visibility: hidden; }        /* reserves width, takes no clicks, out of the a11y tree */
```

```html
<span class="measured">
  <span class="ghost">Week average:</span>
  <span class="ghost">This week:</span>
  <span>This week:</span>
</span>
```

Two uses, and the second is the one worth knowing:

- **A closed set of strings** — a label with two or three variants. Ghost *all* of them and nothing has to know
  which is longest, a judgement that silently rots when a fourth is added or the font changes.
- **An open set** — a formatted number. Ghost the widest string the formatter can produce (`168h`, `999M`), and
  pair it with `font-variant-numeric: tabular-nums`, or the ghost is only accidentally representative: in Segoe
  UI a `1` is 6px against 9px for a `4`, so a hidden `168h` is *narrower* than a real `144h` and the reservation
  fails on exactly the data it was meant to hold. A value that outgrows its ghost still renders in full — the
  cell grows — so the failure mode is the un-reserved behaviour, not clipping.

`visibility: hidden` rather than `opacity: 0`, which still paints, or `position: absolute`, which removes the
child from the sizing it exists to do.

Measured against the alternative on one header: pinning three values by px needed four numbers derived from a
font-metrics pass, and every one of them was a Windows number with no macOS equivalent.

## A stretched link takes the whole row's clicks — and its tooltips with them

Making a whole list row clickable without JavaScript is one declaration: give the row `position: relative` and
one link inside it a pseudo-element covering the row.

```css
li { position: relative; }
li a.row::after { content: ""; position: absolute; inset: 0; }
```

Two consequences follow, and neither announces itself.

**Every `title` inside the row stops resolving.** A tooltip comes from the element under the pointer, which is
now the overlay, so a subject line and a sender line that each carried their own `title` both go silent — while
the same markup on a row *without* an overlay keeps working. Measured 2026-09-23: the tooltips were reported as
"only the selected row shows them", which is exactly what a pattern applied to every *other* row looks like.
Put the text on the link that owns the overlay instead, joining what the covered elements would each have said
with a newline; `title` renders it on separate lines.

**Anything you lift above the overlay stops being clickable.** The instinct on discovering the silent tooltips is to give
the covered element `position: relative` so its tooltip works again — which pulls it out of the click target
while the row's `cursor: pointer` still promises otherwise. That produces a dead band across a whole line,
reported twice in one session as "the pointer is a hand but the click does nothing". Lift only elements that are
themselves links, and prefer ones that navigate where the overlay does, so the two cannot disagree.

Text selection inside the row also goes, since the drag lands on the overlay. That is the standing cost of the
pattern rather than a bug to fix, and worth saying out loud before adopting it.

## Buttons of one class at different heights — an inline link, and a button inside a block `<form>`

A row of small controls sharing the same padding and font size still drew at three heights, and two of them sat
about 1 CSS px higher than the others. Two separate causes, measured 2026-11-04 on a calendar hover tray in Chrome:

- **An inline `<a>` ignores its vertical padding for layout.** Padding on a non-replaced inline element paints but
  does not grow the line box, and its border box is the font's content area plus padding, not the line height. A
  `<button>` is inline-block and uses the full line height. Same classes, different heights: the link came out about
  19px against the buttons' 22.5px.
- **A `<button>` that is `inline-flex` inside a block `<form>` sits on a line box.** The form's height is that line
  box's, strut included, so it comes out taller than the button. A flex parent that centres the form then centres
  the taller box, and the button inside lands lower than a sibling that is a flex item itself. A `display: grid`
  button in the same kind of form did not move, because a block-level child creates no line box.

Fix both by giving every control in the set an explicit box: `display: inline-flex; align-items: center; height: …`
(Tailwind `inline-flex h-6 items-center`) on links and buttons alike, and `display: flex` on any wrapping `<form>`,
so the button is a flex item rather than inline content. Equal padding is not equal height while the elements'
display types differ.

A stacked-label button (the `inline-grid` toggle or busy-state button `~/.claude/memory/feedback_no_underline_links.md`
prescribes) stays `inline-grid`, because as `inline-flex` the stacked labels sit side by side and the button grows to
the width of all of them. Give it the same explicit `height` and centre the cell vertically with `align-content: center` (Tailwind
`inline-grid h-6 content-center`). An `inline-grid` button is inline-level like an `inline-flex` one, so the
`display: flex` on its wrapping `<form>` applies to it too; only a block-level `display: grid` button escapes the
line box.

## Controls revealed by `focus-within` stay up after a mouse click on one of them

**Give hover-revealed controls their keyboard path with `:has(:focus-visible)`, not with `:focus-within`.** In
Tailwind v4 that is the `has-focus-visible:` variant. Chrome focuses a link or a button when it is clicked, and a
link with `target="_blank"` keeps that focus while its tab opens. A row that reveals its controls on `:focus-within`
therefore goes on showing them after the user comes back and moves the pointer away, until something else takes
focus, and the controls look stuck.

A clicked control matches `:focus` and not `:focus-visible`, so under `:has(:focus-visible)` the controls fade when
the pointer leaves, while tabbing onto one still shows them. A key pressed while the clicked control still holds
focus turns it `:focus-visible` and brings the controls back, as the section "A keypress makes an already-focused
element show its ring" describes. Shift on its own was enough.

Measured 2026-11-14 in headless Chrome 157 with Tailwind 4.3.3, on a row holding a link with `target="_blank"` and
a button. The controls were hidden by `pointer-fine:opacity-0`, revealed on hover by the group-hover class
(`pointer-fine:group-hover/row:opacity-100`), and given one keyboard path or the other:

| What happened | `focus-within:opacity-100` | `has-focus-visible:opacity-100` |
|---|---|---|
| the link clicked, the user back on the page, the pointer moved away | shown | hidden |
| the same, then Shift or a letter pressed | shown | shown |
| the same, then a click on an empty part of the page | hidden | hidden |
| the button clicked, the pointer moved away | shown | hidden |
| Tab onto the link, the pointer away | shown | shown |

The switch to `:has(:focus-visible)` holds for controls hidden with `opacity`, which stay focusable while hidden.
Content hidden with `visibility` or `display` and reached by tabbing from a trigger outside it keeps `:focus-within`.
Under `:has(:focus-visible)`, Tab takes focus off the trigger before the content's first link has it, so for that
moment nothing inside matches, the content hides, and focus drops to the body. The next Tab passes the content by, so
no keyboard user reaches its links. `maplibre-popup-layout.md` builds a credits panel on this rule.

Measured 2026-11-15 in headless Chrome 157.0.8103.50, on a credits button and a panel holding two links inside one
wrapper, with a button after the wrapper. With the panel hidden by `visibility: hidden` or by `display: none` and
shown on the wrapper's `:focus-within`, Tab from the credits button reached both links and then the button after.
Shown on `:has(:focus-visible)` instead, the first Tab hid the panel and left focus on the body, and the next went
to the button after. Hidden by `opacity: 0`, the panel kept both links in reach under `:has(:focus-visible)`.
