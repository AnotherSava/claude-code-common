# Testing a static page's script with headless Chrome and no driver

When a generated HTML page carries behaviour (a form, a picker, a Copy answer button) and nothing on the machine
drives a browser (no Playwright, no Puppeteer), the installed Chrome can still run the page's script and report what
it did. `--dump-dom` prints the DOM after the script has run, so the probe writes its result into the DOM.

## The recipe

1. Copy the rendered page and insert a probe `<script>` just before `</body>`, so it runs after the page's own
   script has wired its handlers.
2. In the probe, drive the page with real events: set a value and `dispatchEvent(new Event('input'))`, set a radio's
   `checked` and dispatch `change` with `{bubbles: true}` (a listener on the row or table only sees bubbling
   events), and call `.click()` on buttons.
3. Stub what headless cannot do. `navigator.clipboard` is replaced with
   `Object.defineProperty(navigator, 'clipboard', {value: {writeText: (v) => { copied = v; return Promise.resolve(); }}})`.
   Plain assignment does not work, since the property is a getter.
4. Write the result into an attribute after a short `setTimeout`, so promise callbacks have run:
   `document.body.setAttribute('data-result', JSON.stringify({...}))`.
5. Run and grep:

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
  --user-data-dir="$PWD/tmp/probe-profile" --virtual-time-budget=2000 \
  --dump-dom "file://$PWD/tmp/page-probe.html" 2>/dev/null \
  | grep -o 'data-result="[^"]*"' | sed 's/&quot;/"/g'
```

`--virtual-time-budget` lets timers fire before the dump. The attribute comes back HTML-escaped, so `&quot;` has to
be turned back into quotes before the JSON parses. A dedicated `--user-data-dir` keeps the run off the user's
profile; the process exits on its own after the dump, so check with `pgrep -f <that dir>` that nothing is left and
then delete the directory.

## What it cannot do

It reads the DOM only. A URL changed with `history.pushState`, or anything that arrives after the time budget, is
invisible to it (`google-maps-link-coordinates.md` has a case). For that, use CDP through `puppeteer-core` against
the installed Chrome.

## A page fed by a server

A status page that fills itself from an event stream can be probed from a `file://` copy, without its server. The `EventSource` fails at once there, so nothing holds the page open, and the probe calls the page's own render function with a made-up payload: a function declared at the top level of a classic script is a global. Clicking the page's controls and reading back `localStorage` worked from `file://` too.

Against the live page the recipe's flags did not finish. Measured 2026-11-29 with Chrome 158 on Windows: `--dump-dom --virtual-time-budget=9000 --timeout=30000` on a page holding an `EventSource` open had not exited after 90 seconds and was killed, while `--screenshot --timeout=12000` on the same URL exited and captured the page as it stood when its first image had loaded. The cause of the hang was not identified.

A `--window-size=400,900` screenshot of that page came out 400 px wide with the page laid out wider than that and clipped on the right, so it does not show a phone's layout.

## What CDP adds: real keys, a drop, and a clipboard of its own

Driven through `puppeteer-core`, the installed Chrome takes trusted input, which a probe script's own events are
not. Measured 2026-11-14 with Chrome 157 on Windows and puppeteer-core 25, launched headless with a profile
directory of its own, on a page served from loopback with focus emulation switched on
(`Emulation.setFocusEmulationEnabled`); neither condition was tried without.

- **Keys:** pressing Enter in a text field with `page.keyboard.press` submitted the form around it, and Tab moved
  focus to the next control.
- **Replacing a field's text:** `page.click(selector, { clickCount: 3 })` did not select the whole value of an
  input styled `field-sizing: content` (measured 2026-11-20, same setup), so the text typed next went in at the
  caret and left the old value around it, which then saved. Click the field, then press Ctrl+A
  (`keyboard.down('Control')`, `press('a')`, `up('Control')`) before typing; that replaced it every time.
- **A drop:** three `Input.dispatchDragEvent` calls (`dragEnter`, `dragOver`, `drop`) at the field's coordinates,
  each carrying a `text/plain` item in `data.items`, put the text into an input.
- **The clipboard:** headless Chrome keeps one of its own. Once `browserContext.overridePermissions` had granted
  the clipboard permissions, `navigator.clipboard.readText()` gave an empty string while the system clipboard
  held text. After a `writeText()`, Ctrl+V key presses pasted that text into a field, and the system clipboard's
  sequence number (`GetClipboardSequenceNumber`) had not moved. A paste can be tested without touching what the
  user has copied.
- **Accessibility:** a node's entry from `Accessibility.getPartialAXTree` says whether it is ignored and why. The
  call takes an object id from the CDP session it is sent on: an id taken from the page's element handle was
  refused by a session made with `createCDPSession()`, and resolving the node with `Runtime.evaluate` on that
  session worked.

## CDP with no package at all

Where no `puppeteer-core` is installed either, Node's own `WebSocket` (global from Node 22) and `fetch` are enough to
drive a live dev server's page. Measured 2026-12-14 on Windows with Node 24, against a Next.js dev page:

1. Launch Chrome with `--headless=new --remote-debugging-port=0 --user-data-dir=<a fresh dir under the repo's tmp/>`.
   Port 0 lets Chrome pick a free port, so none is taken from the ports registry; Chrome writes the port it chose as
   the first line of `DevToolsActivePort` inside that profile directory, which the script polls for.
2. `fetch('http://127.0.0.1:<port>/json')` lists the targets; open a `WebSocket` on the `page` target's
   `webSocketDebuggerUrl` and send `{id, method, params}` messages, matching each reply by `id`.
3. `Page.navigate`, wait for hydration (a fixed few seconds was enough), then `Runtime.evaluate` with
   `returnByValue: true` reads or drives the page, and `Page.captureScreenshot` returns base64 PNG.

React's value tracker makes a controlled input ignore `el.value = x` followed by an `input` event (React behaviour
known from its source and GitHub issues, not its docs; the plain assignment was not tried here). Set it through
the prototype's setter instead, then dispatch:
`Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, x)` and
`el.dispatchEvent(new Event('input', { bubbles: true }))`. That ran the component's `onChange` on a `type="date"`
input and re-rendered the label that depended on it. The same setter recipe, its `<textarea>` variant and the
optional `change` dispatch are in `playwright-mui-react.md`.

Kill the spawned Chrome and delete the profile directory in a `finally`, so a failed probe leaves neither behind.
