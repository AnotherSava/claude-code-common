# A page updated several times a second: selection and flicker

A status page fed by an event stream re-renders on every event. Two effects follow that the code does not show
when read, both measured on 2026-12-01 in Chrome on Windows on a page receiving two to five events a second.

## Rewriting unchanged text clears the selection

Assigning `element.textContent` replaces the element's text node even when the new string equals the old one. A
selection inside it is lost, so the user cannot copy anything from the page. The same goes for `replaceChildren`
with freshly built nodes that render identically.

Guard every write the stream drives:

```js
function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function replaceIfChanged(element, nodes) {
  const next = document.createElement(element.tagName);
  next.append(...nodes);
  if (next.innerHTML !== element.innerHTML) element.replaceChildren(...next.childNodes);
}
```

Comparing `innerHTML` ignores event listeners, so a kept row keeps its old listeners. That is right only when they
close over the same values the new row would have.

To find the writes, count mutations per element. A `MutationObserver` on `document.body` with `childList`,
`characterData` and `subtree`, keyed by the nearest ancestor with an `id`, ran for five seconds on the live page.
It showed 38 elements rewritten 12 to 27 times with unchanged text. After the guards, only the two elements whose
content really changes each tick were left.

The observer can be installed on the live page with no driver library. Start Chrome headless with
`--remote-debugging-port`, open a tab with `PUT /json/new?<url>`, connect to its `webSocketDebuggerUrl` with Node's
built-in `WebSocket` (Node 22 and later), and send `Runtime.evaluate` twice: once to install the observer, then to
read the counts back. This works on a page holding an `EventSource` open, where `--dump-dom` does not exit
(`headless-chrome-page-js-probe.md`).

## Swapping an image's `src` flickers

A live feed that assigns each new frame to an `<img>` as a blob URL, even with `await image.decode()` after the
assignment, showed a visible blink between frames. Assigning `src` starts the swap before the decode is awaited.
Drawing on a canvas instead removed it, as the user observed:

```js
const bitmap = await createImageBitmap(blob);
if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
  canvas.width = bitmap.width;   // resizing clears the canvas, so only on a real change
  canvas.height = bitmap.height;
}
canvas.getContext("2d").drawImage(bitmap, 0, 0);
bitmap.close();
```

The previous frame stays painted until `drawImage` replaces it. A canvas needs `role="img"` and an `aria-label` for
the alt text an `<img>` had.
