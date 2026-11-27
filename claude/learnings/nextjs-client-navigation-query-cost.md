# Measuring what a Next.js client-side navigation costs the database

A question such as "does a `<Link>` click re-run the root layout's queries?" cannot be answered with `curl`. An RSC
request issued by hand carries no `Next-Router-State-Tree`, so the server renders it like a full load and reads
the same documents either way. The faithful measurement is a real click in a real browser, with the database
counting what each phase reads.

## The answer, measured on Next 16 (App Router, production build)

A client-side Link click does **not** re-run the root layout. The server renders only the segments that change
below it. So a `React.cache`'d loader the layout calls is **not** shared with the page on a click: the page's own
call is the one that runs, at full cost. A comment saying "costs no query, the layout already ran it" is true on a
full load and false on a click. `generateMetadata` and the page do share one request cache, on a click as on a
full load.

The evidence was a count the layout alone issued (a badge's `countDocuments`). It appeared on every full load and
was absent from the click's request, while the page's own loader ran once in both.

## The recipe, with no Puppeteer or Playwright installed

1. Serve the production build (`next start -p <scratch port>`) against the local dev database. `next dev`
   behaves differently: it prefetches less and compiles on demand.
2. Launch the installed Chrome headless with its own profile and a debugging port:
   `chrome --headless=new --remote-debugging-port=<port> --user-data-dir=<repo>/tmp/<dir>/profile about:blank`.
3. Drive it over CDP with Node's built-in `WebSocket` (Node 22 and later). Take the page target's
   `webSocketDebuggerUrl` from `http://127.0.0.1:<port>/json/list`, then send JSON `{id, method, params}` messages.
4. **Refuse prefetches, or they swamp the count.** A production `<Link>` prefetches every link in the viewport, and
   the destination page's links prefetch the moment it renders. Unblocked, the click phase counted the
   destination's prefetches too, which doubled the reads. Enable `Fetch` with the pattern `*_rsc=*` at the
   `Request` stage. On `Fetch.requestPaused`, `Fetch.failRequest` (reason `BlockedByClient`) every request whose
   headers carry `Next-Router-Prefetch`, and `Fetch.continueRequest` the rest. Header names can arrive in either
   case, so lowercase them before checking.
5. Count with MongoDB's profiler, reset before each phase:
   `db.setProfilingLevel(0); db.system.profile.drop(); db.setProfilingLevel(2)`. Afterwards, aggregate
   `system.profile` by `ns`, summing `nreturned` over `op` `query`, `getmore` and `command`. A large `find` shows up
   as a `query` plus a `getmore`, so count documents, not operations. Turn the profiler off when done.
6. The phases: `Page.navigate` to the start page (the full load), then `Runtime.evaluate` a `.click()` on an anchor
   (the navigation), then `Page.navigate` to the destination (its full load, as the comparison). Log
   `Network.requestWillBeSent` too, and confirm that the click's single non-prefetch RSC request carried
   `Next-Router-State-Tree`. That header is what makes it a real navigation.

## Traps

- In Git Bash, an argument such as `/past` is rewritten to `C:/Program Files/Git/past` on its way to a native
  program. Run the driver under `MSYS_NO_PATHCONV=1`, and then give the script itself a Windows path
  (`D:/...`): with conversion off, `/d/...` stops resolving (`bash-portability.md`).
- `Page.navigate` to the URL the page is already on with only a different `#fragment` is a fragment navigation. It
  loads nothing and the phase reads zero, so strip the hash from a clicked `href` before reusing it.
- Kill Chrome by matching its `--user-data-dir` on the browser process (the one without `--type=`), with `/T` to
  take its children, and kill the server by its listening port. Then confirm that neither port is still
  listening.
