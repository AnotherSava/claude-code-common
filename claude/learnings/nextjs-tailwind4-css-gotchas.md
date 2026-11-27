# Next.js 16 (Turbopack) + Tailwind v4 CSS gotchas

Non-obvious CSS behaviours that cost real iteration in a Next.js 16 (App Router, Turbopack dev) + Tailwind v4 app. They all present as "the class is there but has no effect."

## Turbopack serves stale CSS after adding new utilities / editing globals rules

When you add a Tailwind **arbitrary** utility (`-ml-[11px]`, `px-[18px]`, `bg-[rgba(...)]`), add a new hand-written rule in `globals.css`, **or modify an existing rule/selector**, Turbopack's dev server can keep serving a compiled CSS chunk from an earlier compile. The class is present on the element in the DOM, but the served stylesheet has the old rule (or omits the new one), so it does nothing. Plain HMR and even a normal dev-server restart may not regenerate it (the persistent `.next` cache holds the old compile).

Editing an *existing* rule is affected too, not just additions: e.g. adding a selector to one rule's list can land while a *selector change on a neighbouring rule in the same edit* does not — the served CSS shows the new stroke rule but keeps the old `.wn-gear:hover` transform selector instead of the edited `.wn-gear:not(.wn-gear-on):hover`.

**Symptom:** a computed style is wrong in a way that matches "the rule never applied" — e.g. `opacity: 1` where you wrote `opacity: 0`, or a nav link computing to the body colour. Iterating `document.styleSheets` (recursing into `@layer` blocks) for the selector finds the **old** rule text, or nothing, while *other* hand-written rules from the same file that were added in an *earlier* compile ARE present. That split — old rules present, newest ones missing/unedited — is the tell.

**Fix:** stop the dev server, `rm -rf .next` (the *whole* dir), restart. Forces a clean CSS regen. Partial clears do **not** work — the dev cache lives under `.next/dev/` (`.next/dev/cache/turbopack/`), so removing `.next/cache`, `.next/static`, or `.next/server` leaves the stale compile intact.

**Ask `next build` whether your code is wrong, before clearing anything.** The "Verify from the browser" probe tells you a rule is missing from the *dev* bundle and cannot say whether that is staleness or a class you wrote wrong — and those want opposite responses. A production build compiles from scratch every time, so grepping **its** CSS answers what the dev chunk cannot:

```bash
npm run build
find .next -name '*.css' -not -path '*/cache/*' -exec grep -ho 'grid-template-columns:[^;}]*' {} \; | sort -u
```

Present in the built CSS and absent from the served chunk ⇒ the source is fine and only dev is stale, so restart instead of rewriting. Absent from both ⇒ it never generated, and the "never generate" section below is the one you want. Verified 2026-09-22: `grid-cols-[16rem_minmax(0,1fr)]` collapsed a two-column page into one column in dev while the build emitted `grid-template-columns:16rem minmax(0,1fr)` correctly — the dev chunk still carried the `15rem` and `20rem` from two earlier edits and had never recompiled.

**A compile error in an intermediate edit can wedge the regeneration for the rest of the session.** Turbopack was hot-reloading normally, one broken edit went through (a mangled class name plus a missing import), and after it was fixed every later edit was ignored — the CSS rescan included. The tell is in the dev server's own error log: it keeps quoting **source lines that no longer exist**, from code already deleted. Check that before doubting the fix, because `curl` shows the *new* HTML while the CSS and the error are both from the old compile. `rm -rf .next/dev` and restart.

**Sidestep it for layout-critical values:** use inline `style={{ marginLeft: -11 }}` instead of `-ml-[11px]`. Inline styles are part of the RSC/HTML payload and never depend on the CSS bundle's freshness, so they can't be broken by a stale rebuild. Reserve this for a handful of alignment-critical properties, not everything.

**Verify from the browser, don't eyeball:** compare `getComputedStyle(el)` (and `getBoundingClientRect()` deltas) against intent; to confirm a rule actually made it into the bundle, fetch the served chunk and grep it:

```bash
css=$(curl -s http://localhost:PORT/ | grep -oE '/_next/static/[^"?]+\.css' | head -1)
curl -s "http://localhost:PORT$css" | grep -o 'your-class' | wc -l   # 0 = stale bundle
```

## Unlayered `a { color: inherit }` overrides Tailwind's text-color utilities

A reset written directly in `globals.css` **outside any `@layer`** — e.g.

```css
a { color: inherit; text-decoration: none; }
```

is *unlayered*, and in the CSS cascade **unlayered rules beat every `@layer` rule regardless of specificity**. Tailwind v4 emits its utilities into `@layer utilities`, so this `a` rule wins over `text-white`, `text-[var(--color-muted)]`, etc. on **every** `<a>`. Result: `<a className="text-[var(--color-muted)]">` renders the *inherited* body colour, not muted — silently, on every link in the app.

**Symptom:** nav/footer links (or any `<a>` with an explicit `text-*` class) all compute to the same body text colour; the `text-*` class appears in `className` but `getComputedStyle(a).color` ignores it.

**Fix:** wrap the reset in the base layer so utilities cascade over it:

```css
@layer base {
  a { color: inherit; text-decoration: none; }
}
```

Links with no colour class still inherit; links with one now honour it. (Same reasoning applies to any element reset you write unlayered — put resets in `@layer base`.)

**The hover half of that reset defeats `hover:no-underline`, and reads as a different bug.** An app that wants "underline on hover, never at rest" writes `a:hover { text-decoration: underline }` beside the `a` rule; unlayered, it beats the utility, so every `hover:no-underline` in the codebase is inert. Measured 2026-09-23: three of them — two on rows meant to react as a whole, one on filled nav pills whose own comment said it opted out — had never once applied, and the code read as correct at every call site. Nothing reports it, because the class is present and the cascade is simply answering a question about layers. Wrapping the pair in `@layer base` fixed all three at once, which is the tell that the call sites were never the problem.

## Some arbitrary utilities never generate — even after `rm -rf .next`

Distinct from the stale-cache case in "Turbopack serves stale CSS after adding new utilities": a small set of arbitrary utilities refuse to appear in the bundle *at all*, no matter how many clean rebuilds you do. Reproduced:

- **A hover-variant of a `[var(--theme-color)]` background:** `hover:bg-[var(--color-border)]` (where `--color-border` is a `@theme` colour) was verified absent from every stylesheet after **two full `.next` clears + restarts** — while `group-hover:text-[var(--color-text)]` on the *same element* generated fine, and plain `bg-[#c4c4cc]` in a quoted className works. So it's specific to certain arbitrary-value + variant combinations (the arbitrary `bg-[var(--color-border)]` likely competing with the theme-generated `bg-border` utility). Clearing `.next` again does nothing.
**Fix when a utility stubbornly won't generate:** stop fighting the scanner — use a **named class in `globals.css`** (`.wn-dl:hover { … }`), the **semantic `@theme` utility** (`bg-border` instead of `bg-[var(--color-border)]`), or an **inline `style`** for the resting bits. Named hand-written rules always emit (subject only to the stale-cache `rm -rf .next` clear); the design reference's own hover affordances (`.wn-icobtn`, `.wn-dllink`) are done exactly this way.

**Confirm it's really missing** (not just stale) before clearing `.next` yet again: iterate `document.styleSheets` for a rule whose `selectorText` matches the element (or contains the escaped class) — an empty result after a clean rebuild means the utility genuinely wasn't emitted, so switch approaches instead.

**Corollary — never size-probe by swapping arbitrary classes at runtime.** Assigning `el.className = 'text-[13px]'` from the console to find the right value looks like a clean experiment and quietly lies: the scanner only ever saw the values written in your source, so any *other* arbitrary value has no rule behind it and the element does not move. Real case: probing `text-[11px] → text-[12px] → text-[13px] → text-[14px]` measured heights `11, 12, 12, 12`, because only the first two exist in the codebase — the last two "results" were the 12px class still in effect, and read as "the glyph stops growing past 12px", which is not something fonts do. Probe with **inline style** (`el.style.fontSize = px + 'px'`), which bypasses the stylesheet entirely, then ship a value from the standard scale (`text-xs`) so the committed class is guaranteed to exist.

## A utility touching `${` emits no rule, and no build step reports it

Keep whitespace on both sides of every interpolation inside a class template literal. The scanner reads raw source text with no idea which literal is a class, so a utility written against `${` is extracted as part of one longer candidate that parses as nothing:

```tsx
className={`px-2 target:bg-highlight${index > 0 ? ' border-t' : ''}`}   // no target:bg-highlight rule
className={`px-2 ${on ? 'bg-highlight' : ''}text-sm`}                   // no text-sm rule
className={`px-2 target:bg-highlight ${index > 0 ? 'border-t' : ''}`}   // both emitted
```

No bracket is involved. A plain variant utility disappears as readily as a `text-[#77777f]`, so a class carrying no arbitrary value is not safe from it, and neither side of the interpolation is safer than the other.

Nothing reports it. The class reaches the DOM, so ESLint sees a valid string, the tests see the rendered class, and `next build` type-checks markup that is correct. An edit that wraps a working literal to append a conditional therefore un-styles the element silently, from a commit about something else — in the `trips` project a booking page's `#segment-N` highlight died inside a commit that added an address row, and was found by a user following a link that no longer highlighted anything.

**Whether a glued class actually breaks depends on who else writes the same utility**, which makes the pattern the thing to check rather than the missing rule. A second glued class in the same codebase — `hover:text-foreground${running ? ' invisible' : ''}` — cost nothing, because three other components wrote both utilities unglued and the bundle carried them. Deleting an unrelated component would have broken it.

Grep the built bundle for the escaped selector to confirm a rule exists:

```bash
grep -o 'target\\:bg-highlight[^}]*}' .next/static/chunks/*.css
```

For a commit gate, walk each `.tsx`, take the template literals the file shows to be class strings — passed to `className` directly, or assigned to a local the same file passes to it — and fail on any interpolation without whitespace on both sides. Keyed on the attribute rather than on the content, so a hyphen-rich URL or React key is never examined. A class string imported from another module is outside its reach, which belongs in the check's own output rather than left as an assumed pass.

## Preflight resets `button, input, select, optgroup, textarea` — but NOT `fieldset`

Tailwind v4's preflight does not touch `fieldset`, so a `<fieldset>` used purely as a grouping wrapper arrives with the browser's UA defaults intact: a `2px groove` border, `~0.35em 0.75em 0.625em` padding, `2px` inline margin, and `min-inline-size: min-content`. The last one is the nastiest — it can stop the element shrinking inside a flex/grid parent.

This is worth knowing because `<fieldset disabled>` is the *right* tool for "disable this whole block of controls" (it disables every descendant natively, including buttons, so a control added later can't be forgotten), and reaching for it is where you meet the missing reset.

**Verify rather than assume** — grep the served bundle for the element name:

```bash
css=$(curl -s http://localhost:PORT/ | grep -oE '/_next/static/[^"?]+\.css' | head -1)
curl -s "http://localhost:PORT$css" | grep -c 'fieldset'      # 0 = preflight doesn't reset it
curl -s "http://localhost:PORT$css" | grep -o 'button, input[^{]*{'   # what it DOES reset
```

**Fix:** clear the defaults explicitly on the element:

```tsx
<fieldset disabled={!enabled} className="mx-0 grid min-w-0 grid-cols-1 gap-3 border-0 p-0 disabled:opacity-45">
```

`disabled:opacity-45` works on the fieldset itself — a disabled fieldset matches `:disabled`, so the variant applies to the container, not just its children.

## Preflight leaves `<button>` on the arrow cursor

Tailwind v4 resets buttons to `cursor: default`, matching the UA default rather than the hand most people expect. Links are untouched and keep `cursor: pointer` from the UA stylesheet, so a row of controls mixing the two disagrees with itself: measured 2026-09-23 on a cluster of `✓ ✕ ?` where the first two were `<button>` inside a form and the third an `<a>`, and only the `<a>` showed a hand.

Fix it once in the base layer rather than per control, which is also what stops the two halves of such a cluster drifting apart:

```css
@layer base {
  button { cursor: pointer; }
}
```

**Check the served bundle, not the source**, since this is a default you are overriding rather than a rule you can see: `curl` the stylesheet and grep for `cursor:pointer` inside a `button` selector. A `disabled:cursor-default` at the call site is the right place for the exception, once one exists.

## Container queries are core in v4 (no plugin)

`@container` + `@sm:`/`@2xl:`… ship in Tailwind v4 itself. Reach for them when a component renders at more than one width — e.g. a form that appears both full-width and in a half-width column: viewport breakpoints (`sm:grid-cols-2`) can't tell those apart and will pair fields up inside a narrow column.

```tsx
<div className="@container">
  <fieldset className="grid grid-cols-1 gap-3 @2xl:grid-cols-2">…</fieldset>
</div>
```

Generated as `.@container { container-type: inline-size }` and `@container (min-width: 42rem) { .\@2xl\:grid-cols-2 { … } }`. Both are subject to the stale-bundle problem at the top of this file — a first check showed `container-type` present while the `@2xl:` rule was missing entirely, and `rm -rf .next` + restart emitted it.

`@max-[…]:` is the other half and is what you want for *dropping* content that no longer fits — `@max-[5.5rem]:hidden` on a secondary label, so a component squeezed into a narrow slot sheds the least useful thing instead of clipping it mid-word. Reach for it whenever the available width is decided by something the server cannot see: a calendar block's width depends on the viewport **and** on how many events collided in that slot, so no server-side branch can pick the breakpoint.

**Two measurement traps when choosing the threshold:**

- **`container-type: inline-size` measures the element's own content box.** Put `@container` on a padded element and its queried width is `clientWidth − padding`, not the box you see. A `px-1.5` container that looks 85px wide queries at 73px, so a threshold picked off the visible width fires one step early.
- **Measure the real values before picking a number, then re-measure after.** Lane widths are not the round numbers you'd guess: one-per-column came out at 236px content, two at 109, three at 67, four at 46 — so `7rem` (112px) looked safely between "two" and "three" and actually cut just above the two-lane case. Read them out of the live page (`el.clientWidth − padding` per instance), put the threshold in the *gap*, and confirm which side each instance landed on afterwards.

## Height queries need `container-type: size` — and both halves have arbitrary syntax

`@container` is inline-size only, so it cannot answer a `min-height` query at all. Tailwind v4 has an arbitrary form for the container *and* accepts a plain arbitrary variant for the query itself (verified emitting on 4.3.3):

| Written | Emitted |
| --- | --- |
| `@container-[size]` | `container-type: size` |
| `[@container(min-height:38px)]:flex` | `@container (min-height:38px) { … }` |
| `@max-[5.5rem]:hidden` | `@container (width < 5.5rem) { … }` |

Reach for it when *how tall a box turned out* decides what goes inside it and the server cannot know the height — e.g. a calendar block placed in minutes and multiplied into pixels by a user-set scale. The block then reveals a line at a time as it grows, entirely in CSS, and the query sees the height the element **actually got**, clamping and min-height floors included. That is strictly better than re-deriving it in JS, which can only compute the height it *asked* for.

**`hidden` plus a container variant works, because variants sort last.** Both set `display` and both are a single class, so specificity ties and source order decides. Tailwind emits every container-query variant after the plain utilities, so `class="hidden [@container(min-height:38px)]:flex"` is hidden by default and flex once it fits. The order you write them in the `class` string is irrelevant, as always — check the emitted order instead (see "Ask the compiler whether a class exists").

**Size queries measure the content box in BOTH axes.** The inline-axis trap under "Container queries are core in v4" applies to height too, and it compounds down the tree: the queried box is the element's height less *its own* padding and border, after its ancestors have taken theirs. A block styled `height: H` whose text div sits inside a 1px border and `py-1`, under a wrapper contributing `pb-0.5`, queries at `H − 12`. Translate existing pixel thresholds by that constant rather than re-guessing them, then confirm by sweeping the height and reading off the flip point:

```js
const el = block.querySelector('[title]').children[1];
for (let h = 20; h <= 110; h++) { block.style.height = h + 'px'; if (getComputedStyle(el).display !== 'none') { console.log('flips at', h); break; } }
```

**It does not clip.** `container-type: size` applies layout, style and size containment — **not paint** — so a child that deliberately overflows (a hover tray wider than its own block, reaching over the neighbour) still escapes the box. Worth confirming rather than assuming, since `contain: size` sounds like it ought to crop.

## Ask the compiler whether a class exists — offline, in about a second

Before building around an unfamiliar utility or variant, compile a throwaway stylesheet containing only the candidates. `@source inline(...)` feeds the scanner directly, so nothing has to exist in real source first:

```js
// probe.cjs — run from a dir where postcss + @tailwindcss/postcss resolve (the app's own), then delete it
const postcss = require('postcss');
const tw = require('@tailwindcss/postcss');
const input = `@import "tailwindcss" source(none);
@source inline("{hidden,@container-[size],[@container(min-height:38px)]:flex}");
`;
postcss([tw()]).process(input, { from: __dirname + '/probe.css' })
  .then((r) => console.log(r.css.slice(r.css.indexOf('@layer utilities'))))
  .catch((e) => console.error('ERR', e.message));
```

`source(none)` stops it scanning the project, so the output is only what you asked about. It answers three questions in one run: whether the candidate compiles at all, what it emits, and **in what order relative to other utilities** — the last being what settles `display` conflicts. Cheaper than a dev-server round trip, and unlike swapping classes at runtime it cannot lie to you: you are reading the compiler's output rather than inferring it from a rendered box. Write it as a file in the app directory rather than piping to `node` — a bare `require` from a heredoc resolves against cwd and fails.
