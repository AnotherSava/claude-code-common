# `instrumentation.ts` does not share module state with your routes

A process-wide singleton created in Next's startup hook is invisible to the route handlers that need it. The hook runs, the constructor runs, the log line prints — and a route reading the same module-level variable sees `null`. Nothing errors, so the conclusion on offer is that the thing never started, which sends you to debug the wrong half.

Measured 2026-09-23 on Next 16 (App Router, standalone output), on a WebSocket client created at startup and reported by `/api/health`.

## What is actually happening

Next bundles `instrumentation.ts` as its own entry. Route handlers are bundled separately. A module imported by both therefore has **two instances** in one process, each with its own copy of every module-level binding:

```ts
// lib/notify.ts
let subscriber: Subscriber | null = null;          // one of these per bundle, not per process

export function start() { subscriber ??= new Subscriber(); subscriber.start(); return true; }
export function status() { return subscriber?.status() ?? null; }   // always null in the route's copy
```

The startup hook calls `start()` and its copy is populated. `/api/health` calls `status()` on a *different* copy and gets `null`. Both are telling the truth about the module they can see.

**The symptom is the tell:** a startup log that says it worked, next to a reader that says it did not, with the underlying resource demonstrably alive. Do not go looking for a failed connection.

## The fix

Put the instance somewhere the realm shares. `Symbol.for` takes a key from the cross-realm registry, so every copy of the module resolves the same slot:

```ts
const HOLDER = Symbol.for('app.mail.subscriber');
type Holder = { [HOLDER]?: Subscriber };

export function start(): boolean {
  const holder = globalThis as Holder;
  holder[HOLDER] ??= new Subscriber(config);
  holder[HOLDER].start();
  return true;
}

export function status() { return (globalThis as Holder)[HOLDER]?.status() ?? null; }
```

A plain string property on `globalThis` works too; the symbol only keeps it from colliding with a library doing the same thing.

## Where else this bites

Anything long-lived started from the hook and observed from a request: a message-queue consumer, a metrics registry, a cache warmer, a scheduler handle. The same reasoning applies to the well-known `globalThis` database-client pattern — that one is usually explained as surviving dev hot-reload, and this is the second, quieter reason it is written that way.

**Testing will not catch it.** Unit tests import one copy of the module, so a module-level singleton passes everything. The only honest check is the deployed process: read the value back from the route that consumes it, not from the log line that sets it.

## A Node API in the hook warns even behind the runtime check

The build compiles `instrumentation.ts` for the Edge runtime as well as for Node, and it scans the file's own code
without regard to an `if (process.env.NEXT_RUNTIME !== 'nodejs') return` guard above it. A `process.exit(1)` written
in `register` after that guard drew, on Next 16.4 with Turbopack (2026-11-29):

```
Warning: A Node.js API is used (process.exit at line: 30) which is not supported in the Edge Runtime.
```

Move the Node-only work into a module of its own and import it only under the Node runtime, the pattern Next's
instrumentation guide gives under "Importing runtime-specific code":

```ts
// instrumentation.ts
export async function register() {
  if (process.env.NEXT_RUNTIME !== 'nodejs') return;
  const { startNode } = await import('./instrumentation-node');
  await startNode();
}
```

The build then sees no Node API in the file it compiles for Edge, and the warning is gone.

## Hot reload does not reach what the hook started

The `register` hook runs once per process. A timer or cron it starts closes over the modules as they were at boot, and
`next dev`'s hot reload swaps the route bundles without touching those. Edit code the scheduled job calls and the
pages run the new version while the job keeps running the old one, in the same process.

Measured 2026-11-30 on Next 16 in dev: a scheduler started from `register` ran a sync adapter edited after boot. A
manual refresh from a page stored the new adapter's output; the next scheduled tick ran the boot-time adapter and
overwrote it, so a field the edit added read back as null. Nothing logged an error, and the adapter run on its own
returned the right values.

After changing code a hook-started job runs, restart the dev server before trusting anything that job writes.
Production is not exposed, since a deploy starts a new process.

## Related

- `nextjs-tailwind4-css-gotchas.md` — the other class of "it ran but had no effect" in this stack.
