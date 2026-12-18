# Cardboard Connect API

Cardboard Connect (`cardboardconnect.com`) hosts board game convention schedules — Dice Tower West among them —
and its site is a Vue single-page app with no server-rendered content: `curl` on a schedule page returns an empty
`<div id="app">`. The app talks to an undocumented JSON API at `https://api.cardboardconnect.com/my/`, which is
readable directly and is the only practical way to import a schedule. Everything below was measured against it in
December 2026.

## Finding the calls

A headless browser's network capture is faster than reading the 1.9 MB minified bundle: Firecrawl's scrape with
`formats: ["network"]` and `networkOptions.urls: ["https://api.cardboardconnect.com/*"]` returns each request and
its body. The bundle still answers what the capture cannot, such as the login form's field names: its lazy chunks
load as `/js/<chunk-name>.<hash>.js`, and the name-to-hash map is a string table in the main `app.<hash>.js`.

## Requests

Every path takes `.json` appended; every response is an envelope `{status, data, session, ...}`.

| Need | Request |
|---|---|
| Convention, venue zone, dates, caller's context | `GET context.json?id=public&owner=&property=<slug>&instance=<slug>` |
| Game list (100 a page) | `GET instance/convention/public/schedule/events.json?perpage=100&page=N&showpast=1` |
| One game: description, cancelled flag, seats | `GET instance/convention/public/schedule/event/<id>.json` |
| Sign in | `POST login.json` with JSON `{"model": {"email": …, "password": …}}` |

The convention is named by headers, not the path: `cbc-instance: <instance id>` (from `context.json`'s
`data.instance.id`) is required, and `cbc-context: <context id>` selects who the caller is. A signed-in call adds
`Authorization: <token>` with the raw token, no `Bearer`. The public site URL `/conventions/<property>/<instance>`
carries the two slugs `context.json` takes.

Under a badge, replace `public` with `badge` in the schedule paths and send the badge's context id, which a signed-in
`context.json` returns as `data.context` (type 1; a guest is `{id: "public", type: 7}`).

## Behaviour that is not obvious

- **Timestamps are the venue's wall clock written as UTC.** A game at 09:00 local is `09:00 UTC` in the epoch value,
  and the site shows 09:00 to every viewer. Read the epoch in UTC and reinterpret the wall time in the venue zone.
  The instance's `offset` field is one number per convention and is wrong across a DST change.
- **The convention end is midnight opening the last day.** Dice Tower West 2027's `date.end` is Sunday 00:00 and it
  lists games that Sunday, so take the date of the end as the last day without stepping back.
- **The zone is an old alias** (`US/Pacific`); `Intl.DateTimeFormat(…, {timeZone}).resolvedOptions().timeZone`
  canonicalises it to `America/Los_Angeles`.
- **The list hides finished games by default** (`showpast: 0`, "Hide past events" in the app). An importer that omits
  `showpast=1` withdraws every game once it is over.
- **Seat names are visible to badge holders only.** A guest gets the seat rows with every `name` reading `User`.
  Seat `type` 1 is the host's own seat, 3 a player's; seats the host holds back have no row and are counted in
  `event.seats.blocked`, so named rows plus `blocked` equals `taken`.
- **The list and the detail disagree on the host's name**: the list has the full name, the detail an abbreviation.
- **The catalogue image names the BGG id.** A game the host picked from the catalogue carries
  `https://img.geekgroup.app/api/games/avatar/<bgg id>`; uploads point at `api.cardboardconnect.com/files/uploads/`.
- **A refused token is silent on `context.json`.** It answers `status: 1` with a guest context and `session: false`;
  check `session` before treating "no badge" as an answer. Badge routes answer HTTP 401, `status: 3`.
- **Errors are envelopes with HTTP codes**: a wrong login or a missing event is HTTP 404 with `status: 2` and
  `data.reason` (`unrecognised`, `unauthorised`); a request missing its context is HTTP 401 with `status: 3`.
- **There is no sign-out call.** The web app forgets the token and keeps one for a year (`VUE_APP_SESSION_DAYS`
  defaults to 365), so an importer should reuse its token rather than sign in on every run.
- **No published rate limit.** A list page plus one detail request per game at two requests a second read 78 games
  in 50 seconds without a refusal.

## Per-user state

A badge-context list row carries `session.is` flags for the caller: `sitting`, `hosting`, `shortlisting`,
`planned`, `full`, `clashing` and others. One list sweep under a badge therefore answers which games the account has
joined. As of December 2026 the `sitting` flag had not been observed true, since the measuring account had joined
nothing.
