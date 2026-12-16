# Claude Design handoff bundles → Claude Code implementation

Claude Design (an Anthropic Labs product, launched 2026-04-17, powered by Opus 4.7; an artifact template inside Claude since its standalone site at claude.ai/design closed on 2026-12-14) is a collaborative visual-design tool: a user mocks up a site/app in HTML/CSS/JS, then exports a **handoff bundle** for a coding agent to implement for real. This is the workflow for consuming one.

## Fetching the bundle

Claude Design's **Export** menu still lists **Handoff to Claude Code**, with "Send to local coding agent" and "Send to Claude Code Web" (Help Center, "Get started with Claude Design", read 2026-12-13). The URL shape and tarball below were measured on the standalone site; whether a handoff from a design artifact still delivers them is unmeasured.

The design export URL (e.g. `https://api.anthropic.com/v1/design/h/<id>?open_file=<file>`) returns a **gzip tarball**, not a web page. `WebFetch` can't parse it — it reports the content as binary — but it **saves the raw bytes to a `.bin` file** and prints the path. Extract:

```bash
cp <saved>.bin bundle.bin && tar xzf bundle.bin   # → <project>/ dir
```

On **Windows / Git Bash**, `tar` extracts under the bash `/tmp`, which the Read tool can't open by that path. Convert to a Windows path first:

```bash
cd <project> && cygpath -w "$(pwd)"   # → C:\Users\...\Temp\...  — pass THIS to Read
```

## Bundle structure

- `<project>/README.md` — **"CODING AGENTS: READ THIS FIRST."** Its instructions: read the chat transcripts first; read the user's open file in full and follow its imports; recreate the design **pixel-perfect in the target tech** (don't copy the prototype's internal structure); **do NOT render/screenshot** (read the source directly — everything is in the HTML/CSS); ask if anything is ambiguous.
- `<project>/chats/*.md` — the full design conversation. **Read these.** The *intent and the final decisions* live here, not just in the output files — e.g. a payment-model pivot, a "make it 5 steps not 4" change, a spelling rule, deliberately-abandoned alternates. The transcript explicitly flags decisions that "override the brief."
- `<project>/project/` — the prototype: an HTML entry that loads **React via Babel-in-browser** (plain function components hung on `window`, NOT a build/JSX-compile), **semantic BEM-ish CSS classes (NOT Tailwind)**, often a `CLAUDE.md` with project rules (spelling, tone, business model), plus `screenshots/` and `uploads/`.

## Port strategy that works

The prototype is plain React + semantic CSS. The fastest *and* most faithful port into a Next + Tailwind app:

1. **Bring the design's CSS in largely verbatim** as one or two global stylesheets, scoped under a single wrapper class (e.g. `.vpl`). Adapt only what must change — the font (→ a `next/font` CSS variable) — and prune clearly-dead rules (unused alt themes, candidate fonts, dropped features). Do **NOT** translate hundreds of lines of careful CSS into Tailwind utilities; it's error-prone and lossy.
2. **Recreate the JSX components as TSX** using the **same class names**. The prototype's `window`-global components become normal imports; `React.useState` etc. become hook imports; `Ico`→your `Icon`, hash-router `nav()`→`next/link` + `usePathname`.
3. **Wire live data and preserve existing behaviour.** The prototype's numbers (rates, catalogue) and any client-side "simulation" (e.g. a fake slicer/cost calc) are stand-ins — wire the real backend; never ship the invented figures. Where the design reskins a *working* feature, reskin it (swap presentation onto the existing state/handlers) — don't rewrite the logic.
4. **Keep the scoped wrapper** so the design system never bleeds into other parts of the app (e.g. an existing admin panel in a different style). A Next.js **route group** (`(site)/`) with its own layout is a clean home: it carries the wrapper + shared chrome and leaves sibling routes untouched.

## Gotchas

- Honour the bundle's `CLAUDE.md` rules across **all** ported copy (e.g. Canadian English spelling — `colour`, `analysing`), even where the user's own messages used other spellings.
- Run the design's accent through a **WCAG-AA contrast check**. Design tools happily ship muted-text tokens and "medium-fill" selected states below 4.5:1; fix interactive-text contrast, and flag pervasive muted-body-text contrast to the user rather than unilaterally restyling their approved palette.
- The design may introduce UI for features the backend lacks (a notes field, advanced options). Add the small real backing where it's the documented path; **omit non-functional controls** rather than ship fake UI.
- A multi-agent flow fits well: one **understand** pass (map the design source *and* the existing code's must-preserve contract in parallel), parallel **content-page builds** on a shared kit, then an **adversarial review** (behaviour-preservation, fidelity, backend correctness, a11y) before committing.

## Post-adoption consistency audit

A bulk port lands as one big commit and *always* leaves drift behind — the "prune dead rules" and "`nav()`→`Link`" steps are never applied exhaustively. After the dust settles, sweep these categories (a read-only fan-out finds them; fix in one pass, then `tsc`/lint/test/build):

- **Orphan CSS** — selectors in the ported stylesheet that no `className` references. The inverse also bites: a class used in markup with no rule, i.e. a silently-unstyled element.
- **Duplicated literal constants** — a fallback colour / magic value declared in several files (and inlined raw in others); hoist to one shared export.
- **Internal-link mechanism split** — the hash-router→`next/link` conversion gets applied to nav but missed on in-prose body links, leaving a mix of `<a href="/…">` (full reload) and `<Link>`. Standardize; keep `<a>` only for external / `mailto:` / `tel:`.
- **Inline SVGs duplicating the icon kit** — copy-pasted glyph paths (e.g. the same chevron in two files) instead of the shared `Icon`. Add the glyph once and reuse; preserve any class the CSS animates (e.g. a rotation hook), and note the icon component's `viewBox` may differ from the inline SVG's (rewrite the path to its grid).
- **Hand-styled elements bypassing the kit** — a raw `<button className="btn btn--…">` instead of `<Button>`; the generated class is identical, so the swap is safe.
- **Inline styles bypassing tokens** — repeated magic font-sizes/colours in `style={{}}`; promote shared ones to a design-system class (a BEM modifier like `card--msg`, or a text utility like `fineprint`) and keep only genuinely positional one-offs inline.
- **Missing aria on custom controls** — `aria-current="page"` on active nav, `aria-expanded` on disclosure toggles; the port styles the active/open *state* (a class) but forgets the semantics.

Deliberate non-drift — verify before "fixing": an unused-but-typed component variant (e.g. `btn--quiet` backing `variant="quiet"`) is API surface, not dead code; a stylistically-distinct bespoke SVG (a filled map-marker vs the stroked icon) is intentional, not a duplicate.

## Reconciling against the prototype later (when a user flags a mismatch)

When a user comes back with "this differs from the design," the **handoff bundle's CSS/code is the source of truth — not a screenshot**, even one the user provides:

- A **screenshot captures only the resting state.** Interaction-dependent states are invisible in it: a field's *dimmed-while-default* look, a *reset-to-default* affordance that appears only once detached, a *paler active-fill* on inheriting controls. Inferring "what the design does" from a static image will miss these and cost extra correction rounds — open the bundle and read the rules.
- **Orphaned CSS classes are positive fingerprints of dropped details.** A selector the port never references (e.g. a `.seg--dim` opacity rule with no `className` using it) usually means a real design state got pruned during the bulk port. Grep the ported stylesheet for unused classes and ask whether each was intentional.
- **Your own "I changed X" code comments are the other fingerprint.** A note like `/* darkened from the design's medium blue to the accent token for WCAG AA */` records exactly where the port diverged from the prototype — when the user later wants prototype parity, those comments point straight at what to revert (and why it was changed, so you can restore fidelity *and* keep AA, e.g. a paler-but-still-≥4.5:1 token rather than reusing the primary accent).
- **Distinguish "displays differently" from "behaves differently."** A divergence can be visual (a missing badge), behavioural (explicit apply-to-all vs silent per-field inheritance), or both — name which, and confirm the direction with the user before rewriting interaction, since the original divergence may have been a documented deliberate adaptation.

## Working with Claude Design from Claude Code

Claude Design lives inside Claude: every new design, design system or slide deck is an artifact, and claude.ai/design now opens Claude (Help Center, "Move from standalone Claude Design to Claude", read 2026-12-16). The routes a coding session has:

- **Draw a design with `/design <brief>`** (Claude Code 2.1.265+). It draws artboards on one canvas and publishes the canvas as a Claude Design artifact, which the user opens in a desktop browser to edit; each artboard exports as PNG or PDF. Other templates (Docs, Sheets and the rest) have no command: ask for them by name. Source: the Claude Code artifacts docs, "Draft a design canvas" and "Start an artifact from a template", read 2026-12-13 and unchanged on 2026-12-16.
- **Import a design into the codebase with `/design`.** The Help Center says that from Claude Code, `/design` can "create, edit, and sync designs" and "import a design into your codebase" ("Get started with Claude Design", read 2026-12-13). Unmeasured: no session here has run the import, and the Claude Code artifacts docs describe `/design` only as drawing a canvas.
- **Read a design the user shares** by giving its artifact link to the Artifact tool, which can save the page's full source to a local file (the same docs, "Read an artifact shared with you"). Unmeasured on a Design canvas.
- **Sync a React component library with `/design-sync`**, which publishes it to Claude as a Design System artifact. It needs Claude Code 2.1.329+ on your own computer; the docs' troubleshooting table asks for 2.1.334, or 2.1.329 with feature-flag fetching on (artifacts docs, read 2026-12-16). A repository that synced to the standalone site gives `/design-sync` the link of the artifact its design system moved to, found under **Design systems** in claude.ai settings (the same docs, "Sync to a design system that moved from standalone Claude Design"). A `DesignSync` tool appeared beside the Artifact tool in a 2.1.296 session, for syncing a component library into a design-system project only, never for making a design; unmeasured on later versions.

**Re-read a design before every implement request.** The user keeps editing it between requests, so a copy read earlier goes stale with nothing reporting it. One standalone file changed three times in a single session (framed hero, then poster-hover actions, then Video/Audio/Subtitles spec rows, then frameless), and each build from the earlier copy would have shipped the wrong version. A request like "remove the frame (check design)" usually means the user has already changed it.

**Artifacts are off when `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` is set**, and off by default under `-p`, in the Agent SDK, the GitHub Action and MCP-server contexts. They need a claude.ai login on a Pro, Max, Ultra, Team or Enterprise plan, and Claude Code 2.1.281+ for a remote-control session (the docs' "Availability" table). On a machine that keeps the flag set, one session started with it cleared reaches them; measured on 2.1.296 for `/design-login` and `/design`, whose `isEnabled` check returned false in `essential-traffic` mode:

```bash
claude --settings '{"env":{"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC":""}}'
```

## Leftovers from the standalone site

The standalone site closed on 2026-12-14, and its projects can no longer be opened there, nor their files fixed or their chats and comments read (Help Center, "Move from standalone Claude Design to Claude", read 2026-12-16). A user or an old config may still hold one of these:

- **A project that was never moved** is moved or downloaded from the **Artifacts** page in Claude ("Your library" on Free, Pro, Max and Ultra plans): the "…" menu on the project's row offers "Move to Claude" and "Download project". The article says moving and downloading "won't be available forever", with no date. A moved project's `CLAUDE.md` comes along, but Claude does not follow it unless told to read it.
- **A `claude.ai/design/p/<uuid>` link.** The article no longer says what such a link opens, and no session here has tried one since the close. Ask the user for the artifact link instead. Chats and comments did not move and are deleted some time after the close, so a handoff bundle exported before it is the only copy of a design's chat transcripts. Pages published with "Publish as artifact" are artifacts, and their links still work.
- **A user-added design MCP server** (`https://api.anthropic.com/v1/design/mcp`) can no longer read or change standalone projects, and neither can a `/design-login` sign-in or `/design-sync` (Help Center article). It did not work before the close either: it answered `FIRST_PARTY_AUTH_REJECTED` (HTTP 403) on every call, still on Claude Code 2.1.341 on 2026-12-13. The `/design-login` command stores a separate `designOauth` grant (scopes `user:design:read user:design:write`) that only the CLI's own design tool reads, while the generic MCP transport sends the claude.ai login, whose scopes carry no `user:design:*`. The error text says to run `/design-login`, which does not help. Upstream issue anthropics/claude-code#92215 was closed as not planned on 2026-12-05. Remove any such entry, which otherwise fails at every startup: `claude mcp remove {{server-name}} -s user`.
