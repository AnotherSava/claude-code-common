# React 19 resets a form after its action, and an uncontrolled select snaps back

A `<form action={serverAction}>` in React 19 is reset automatically once the action completes (the
`requestFormReset` behaviour that comes with form actions). For uncontrolled fields that reset restores each
field's *default*, and for a `<select defaultValue>` the default React holds is the one from mount, not the
one from the latest render.

## What was measured

React 19.2.8, `react-dom-client`'s update path for `select` (`updateProperties`, case `"select"`): the options'
`defaultSelected` flags are recomputed only when the `multiple` prop changes. A changed `defaultValue` on a
re-render touches no option. So after a server action saves a new value and the page re-renders with it as
`defaultValue`, the post-action `form.reset()` puts the select back on whatever was stored when the page
loaded, in both directions. Reproduced in a jsdom harness against the installed React: mount with
`defaultValue=7`, select 1, re-render with `defaultValue=1`, `form.reset()` shows 7.

The save itself succeeded; only the control lies about it, and reloading the page shows the right value. That
is what makes it easy to misdiagnose as a failed write.

## The fix

Key the select on the stored value, so a changed value remounts it and the mount-time default is the new one:

```tsx
<select key={weekStart} name="weekStart" defaultValue={weekStart}>
```

A controlled select (`value` plus state) also works, but it turns a server-rendered form into a client
component for no other reason.

## A controlled checkbox snaps back too, and keying on the value does not help

Measured 2026-12-14 on React 19.2.8 in headless Chromium: a grid of checkboxes rendered with `checked` from
`useState`, inside a `<form action={…}>` that auto-submits on each toggle. After the action finished, the box
just ticked showed unticked again within 200 ms while React's state, and the saved row, still held it as ticked.
The native `form.reset()` restores each input's `defaultChecked`, which React wrote at mount, and React does not
re-assert `checked` afterwards because its own state never changed. The next click then looks like it did
nothing, which users describe as "it registers several clicks".

Keying the input on its own value does not help here: the value did not change, so nothing remounts. Remount on
the reset itself instead:

```tsx
const [resets, setResets] = useState(0);
const table = useRef<HTMLTableElement>(null);
useEffect(() => {
  const form = table.current?.closest('form');
  if (!form) return;
  const redraw = () => setResets((count) => count + 1);
  form.addEventListener('reset', redraw);
  return () => form.removeEventListener('reset', redraw);
}, []);
// <input key={resets} type="checkbox" checked={checked.has(key)} … />
```

Text inputs in the same form were not affected in that page, since their values were uncontrolled and
re-rendered with the saved value.
