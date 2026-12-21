#!/usr/bin/env python3
"""A session's open memos, as a page over its right split pane. macOS only.

The page is a convenience over `memos.py page`, which works on both machines; agwinterm has no HTML overlays.

  memos_panel.py toggle     on the session the cmd+shift+m custom command in ~/.config/agterm/keymap.conf fired in:
                            close the memos page over its right pane, or split it where needed and open the page there
  memos_panel.py backlog D  print, as JSON, the view of the backlog of the repo holding directory D

A remote-session tab's project lives on the other machine, so for one the toggle asks that machine for the view
through `backlog`, run by remote-session/wsl/cc-session.sh's `memos` word, and renders it here.

The command reads AGT_SESSION_ID, AGT_WINDOW_ID and AGT_SOCKET, which agterm exports to a custom command. The page
lists the backlog of the session's git root as it stood when the page opened, and toggling it twice reads it again.
Its rows are written into the page file here, one per session under STATE_DIR, so the page reads no files; its
Refine or Start icon types into its own session through `agterm.request`, which is why it opens with `--js`.

A split the toggle had to create or show is put back when the page closes, through the toggle or by itself after a
Start or Refine click has typed its prompt: closed, or hidden again, as `_restore` decides for both. That is recorded
per session in STATE_DIR as `<session>.split`, holding `created` or `shown`, because by the time the toggle closes
the page the tree no longer says whether the split was there before it. A page closed any other way than the toggle
leaves its record behind, so an open onto a split already showing deletes it.
"""
from __future__ import annotations

import datetime
import html
import importlib.util
import json
import os
import subprocess
import sys
import traceback

STATE_DIR = os.path.expanduser("~/.local/state/agterm/memo-panel")
LOG = os.path.join(STATE_DIR, "panel.log")

_here = os.path.dirname(os.path.realpath(__file__))
_spec = importlib.util.spec_from_file_location("memos", os.path.join(_here, "memos.py"))
memos = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(memos)
sys.path.insert(0, os.path.join(os.path.dirname(_here), "shared"))
from agterm_ctl import agtermctl_argv  # noqa: E402 — needs the sys.path line above
from remote_tab import remote_project  # noqa: E402 — needs the sys.path line above

FAR_SESSION = os.path.join(os.path.dirname(os.path.dirname(_here)), "remote-session", "mac", "far-session.sh")
# The status glyphs of an agent at its prompt, which a remote tab's title carries after its badge. The same set
# remote-session/wsl/cc-session.sh's `paste` word accepts, for the same reason: typing into a working agent or one
# waiting on a question is refused, and so is a title with no glyph, which is what a tab whose connection is down shows.
PROMPT_GLYPHS = ["⚫", "🟢", "⚪", "🔴", "⏳"]


class AgtermError(Exception):
    pass


def _agtermctl(*args: str) -> str:
    proc = subprocess.run(agtermctl_argv(*args), capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise AgtermError(f"agtermctl {' '.join(args[:3])} failed: {(proc.stderr or proc.stdout).strip()}")
    return proc.stdout


def _env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise AgtermError(f"{name} is not set: run this from an agterm custom command")
    return value


def _sessions(window: str) -> dict[str, dict]:
    tree = json.loads(_agtermctl("tree", "--json", "--window", window))["result"]["tree"]
    return {s["id"]: s for ws in tree.get("workspaces", []) for s in ws.get("sessions", [])}


def _parent(session: dict, sessions: dict[str, dict]) -> dict:
    return sessions.get(session.get("parent") or "") or {}


def _directory(session: dict, sessions: dict[str, dict]) -> str:
    """The session's directory, or its parent's for a companion that reports none, such as a page companion."""
    return session.get("cwd") or _parent(session, sessions).get("cwd") or ""


def _far_project(session: dict, sessions: dict[str, dict]) -> str | None:
    """The far project of a remote tab, or of the remote tab a companion sits under."""
    return remote_project(session.get("foreground")) or remote_project(_parent(session, sessions).get("foreground"))


def _far_backlog(project: str) -> dict:
    """The view of `project`'s backlog on the other machine, or the one line saying why it could not be read."""
    title = f"Memos · {project}"
    try:
        proc = subprocess.run([FAR_SESSION, project, "memos"], capture_output=True, text=True, encoding="utf-8",
                              timeout=30)
    except subprocess.TimeoutExpired:
        return {"title": title, "message": "The other machine did not answer within 30 seconds."}
    if proc.returncode == 0:
        return json.loads(proc.stdout)
    why = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
    if "usage: cc-session.sh" in why:
        why = "The other machine's checkout of this repo has no `memos` word yet: pull it there."
    return {"title": title, "message": f"Could not read the backlog from the other machine.\n{why}"}


def _action(memo: memos.Memo) -> dict[str, str]:
    """The one thing a row offers: a ready memo can only be started and any other only refined, as the memo skill's
    `[ready]` mark decides."""
    if memo.detail == memos.READY:
        return {"action": "start", "prompt": _start_prompt(memo.slug)}
    return {"action": "refine", "prompt": f"/refine {memo.slug}"}


def _start_prompt(slug: str) -> str:
    return (f"Start the open memo {slug} now: read it with `python ~/.claude/skills/memo/memos.py show {slug}` "
            "and carry it out as step 4 of the memo skill's backlog review describes for a picked memo.")


def _backlog(directory: str) -> dict:
    """What the page shows for `directory`: the repo's open memos, or the one line saying why there are none."""
    if not directory:
        return {"title": "Memos", "message": "This session reports no working directory."}
    root = memos.git_root(directory)
    if not root:
        return {"title": "Memos", "message": f"No backlog: {directory} is not inside a git repository."}
    name = os.path.basename(root)
    # The same refusal every memos.py command makes, so the page never shows an empty backlog over a file
    # holding items in a repo that has not adopted the layout.
    try:
        memos.refuse_if_format_unadopted(root)
    except SystemExit as refusal:
        return {"title": f"Memos · {name}", "message": str(refusal)}
    if not os.path.isdir(memos.dirs(root)[0]):
        return {"title": f"Memos · {name}", "message": f"No backlog in {name}."}
    rows = [{"number": n, "slug": m.slug, "title": m.title, "tag": m.tag.strip(), "captured": memos.epoch(m.created),
             "body": m.body, **_action(m)}
            for n, m in enumerate(memos.open_memos(root), 1)]
    if not rows:
        return {"title": f"Memos · {name}", "message": f"No open memos in {name}."}
    return {"title": f"Memos · {name} · {len(rows)} open", "rows": rows}


PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ margin: 0; padding: 6px 10px 10px; font: 12px -apple-system, system-ui, sans-serif;
         background: var(--agterm-background); color: var(--agterm-foreground); }}
  header {{ display: flex; align-items: baseline; gap: 8px; padding: 2px 2px 6px; }}
  h1 {{ flex: 1; font-size: 13px; margin: 0; }}
  .message, #status {{ opacity: .75; padding: 4px 2px; white-space: pre-wrap; }}
  #status:empty {{ display: none; }}
  #status.error {{ opacity: 1; color: var(--agterm-color-1); }}
  .row {{ padding: 6px 2px; border-bottom: 1px solid color-mix(in srgb, var(--agterm-foreground) 15%, transparent); }}
  .head {{ display: flex; gap: 6px; align-items: flex-start; line-height: 18px; }}
  .num {{ opacity: .55; min-width: 1.4em; text-align: right; }}
  .title {{ flex: 1; overflow-wrap: anywhere; cursor: pointer; }}
  .age {{ opacity: .55; white-space: nowrap; }}
  .tag {{ color: var(--agterm-color-4); margin-right: 4px; }}
  .body {{ margin: 6px 0 2px 1.9em; white-space: pre-wrap; overflow-wrap: anywhere; opacity: .9; }}
  .body[hidden] {{ display: none; }}
  .act {{ flex: none; width: 20px; height: 18px; padding: 0; border: 0; border-radius: 4px; cursor: pointer;
          display: grid; place-items: center; color: inherit; background: transparent; opacity: .7; }}
  .act:hover {{ opacity: 1; background: color-mix(in srgb, var(--agterm-foreground) 15%, transparent); }}
  .act svg {{ width: 13px; height: 13px; fill: none; stroke: currentColor; stroke-width: 1.6;
             stroke-linecap: round; stroke-linejoin: round; }}
</style></head>
<body>
<header><h1 id="heading"></h1></header>
<div id="status"></div>
<div id="list"></div>
<script id="data" type="application/json">{data}</script>
<script>
const data = JSON.parse(document.getElementById('data').textContent);
const list = document.getElementById('list');
const status = document.getElementById('status');
document.getElementById('heading').textContent = data.title;

function say(text, error) {{ status.textContent = text; status.className = error ? 'error' : ''; }}

function age(epoch) {{
  if (!epoch) return '';
  const minutes = Math.max(0, (Date.now() / 1000 - epoch) / 60);
  if (minutes < 60) return `${{Math.floor(minutes)}}m`;
  if (minutes < 60 * 24) return `${{Math.floor(minutes / 60)}}h`;
  return `${{Math.floor(minutes / 60 / 24)}}d`;
}}

// The page's own session, named explicitly: it is the one whose left pane the page sits beside.
async function session() {{
  const {{tree}} = await agterm.request('tree');
  for (const ws of tree.workspaces) for (const s of ws.sessions) if (s.id === data.session) return s;
  throw new Error('this page\\'s session is no longer in the window');
}}

const runsClaude = (s) => (s.foreground || []).some((arg) => arg.split('/').pop() === 'claude');
// A remote tab's foreground is attach.sh on this Mac, so whether Claude Code is at its prompt over there is read from
// the status glyph the far session forwards into the tab's title, after the badge.
const farAtPrompt = (s) => data.promptGlyphs.includes(((s.title || '').split(' ')[1]) || '');

// Typing goes only into a left pane whose foreground is Claude Code at a prompt that takes it: anywhere else the text
// would run as a command, or answer a question.
async function type(text) {{
  const s = await session();
  const why = data.remote
    ? (farAtPrompt(s) ? '' : 'the session on the other machine is not at its prompt')
    : (runsClaude(s) ? '' : `${{s.name}} is not running Claude Code`);
  if (why) {{
    await agterm.request('session.hud.open', {{target: s.id, args: {{
      message: `Nothing was typed: ${{why}}.`, hideAfter: 5, pane: 'left'}}}});
    return false;
  }}
  await agterm.request('session.type', {{target: s.id, args: {{text, pane: 'left'}}}});
  await readBack(s.id, text);
  await agterm.request('session.type', {{target: s.id, args: {{text: '\\r', pane: 'left'}}}});
  return true;
}}

// Return goes as its own request once the composer shows the text. Sent as the text's trailing newline, which agterm
// presses 10 ms after the text (KeystrokeSegments.submitGap), it left a typed start prompt unsubmitted. The
// composer wraps a long prompt over several rows, so the check compares only non-space characters, and only the
// text's tail, which is on screen even when the composer has scrolled.
async function readBack(id, text) {{
  const tail = text.replace(/\\s+/g, '').slice(-40);
  for (let tries = 0; tries < 40; tries++) {{
    const {{text: screen}} = await agterm.request('session.text', {{target: id, args: {{pane: 'left'}}}});
    if ((screen || '').replace(/\\s+/g, '').includes(tail)) return;
    await new Promise((done) => setTimeout(done, 50));
  }}
  throw new Error('the composer did not show the typed text within 2 s, so Return was not pressed');
}}

// Once its prompt is typed the page closes itself and puts the split back with the request `_restore` gave in
// data.restoreSplit. The split request goes first and is awaited: agterm refuses a page's request with "page closed"
// once the page has left its slot, so after the overlay closes nothing else this page sends is carried out. A
// request marked endsPage closes the split, which tears down the right pane's overlay with it (AppStore.closeSplit),
// so that path sends no overlay close, which would be refused the same way. The last request is left unawaited
// because carrying it out ends this page.
async function closePage() {{
  const restore = data.restoreSplit;
  if (restore) {{
    const sent = agterm.request(restore.cmd, {{target: data.session, args: restore.args}});
    if (restore.endsPage) return;
    await sent;
  }}
  agterm.request('session.overlay.close', {{target: data.session, args: {{pane: 'right'}}}});
}}

const icons = {{
  start: {{label: 'Start', svg: '<svg viewBox="0 0 16 16"><path d="M5 3.5v9l7-4.5z" fill="currentColor"/></svg>'}},
  refine: {{label: 'Refine', svg: '<svg viewBox="0 0 16 16"><path d="M10.5 2.5l3 3L6 13H3v-3z"/><path d="M9 4l3 3"/></svg>'}},
}};

if (data.message) {{
  const line = list.appendChild(document.createElement('div'));
  line.className = 'message';
  line.textContent = data.message;
}}
for (const row of data.rows || []) {{
  const item = list.appendChild(document.createElement('div'));
  item.className = 'row';
  const head = item.appendChild(document.createElement('div'));
  head.className = 'head';
  head.appendChild(Object.assign(document.createElement('span'), {{className: 'num', textContent: row.number}}));
  const title = head.appendChild(Object.assign(document.createElement('span'), {{className: 'title'}}));
  if (row.tag) title.appendChild(Object.assign(document.createElement('span'), {{className: 'tag', textContent: row.tag}}));
  title.appendChild(document.createTextNode(row.title));
  head.appendChild(Object.assign(document.createElement('span'), {{className: 'age', textContent: age(row.captured)}}));
  const {{label, svg}} = icons[row.action];
  const button = head.appendChild(Object.assign(document.createElement('button'), {{type: 'button', className: 'act',
    title: label, innerHTML: svg}}));
  button.setAttribute('aria-label', label);
  button.onclick = async () => {{
    say('');
    try {{ if (await type(row.prompt)) await closePage(); }} catch (error) {{ say(`${{label}} failed: ${{error.message || error}}`, true); }}
  }};
  const body = Object.assign(document.createElement('div'), {{className: 'body', hidden: true,
    textContent: row.body || 'This memo has no body beyond its title.'}});
  title.onclick = () => {{ body.hidden = !body.hidden; }};
  item.appendChild(body);
}}
</script>
</body></html>
"""


# What puts back a split the toggle made to open the page, keyed by what it did: `word` is the `session split`
# subcommand the toggle's close branch runs, and the rest is the same command as the page request closePage() sends.
# The request names come from agterm's ControlProtocol.swift (claude/learnings/agterm.md); `endsPage` marks one that
# removes the right pane's overlay along with the split.
_RESTORE = {
    "created": {"word": "close", "cmd": "session.split.close", "args": {}, "endsPage": True},
    "shown": {"word": "off", "cmd": "session.split", "args": {"mode": "off"}, "endsPage": False},
}


def _restore(made: str) -> dict:
    """How to put back a split the toggle `made` to open the page: closed for one it created, hidden for one it
    showed."""
    return _RESTORE[made]


def _render(view: dict, session: str, remote: bool, made: str | None) -> str:
    """`made` is what the toggle did to the split to open the page, `created`, `shown` or None for nothing."""
    view = {**view, "session": session, "remote": remote, "promptGlyphs": PROMPT_GLYPHS,
            "restoreSplit": _restore(made) if made else None}
    # `</` is escaped so a memo title holding `</script>` cannot end the data block early.
    data = json.dumps(view, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.format(title=html.escape(view["title"]), data=data)


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _shows_memos(session: dict) -> bool:
    """Whether the session's right pane holds a page from STATE_DIR."""
    return any(page.get("pane") == "right" and page.get("file")
               and os.path.dirname(os.path.realpath(page["file"])) == os.path.realpath(STATE_DIR)
               for page in session.get("htmlOverlays") or [])


def _toggle() -> None:
    window, target = _env("AGT_WINDOW_ID"), _env("AGT_SESSION_ID")
    sessions = _sessions(window)
    session = sessions.get(target)
    if not session:
        raise AgtermError(f"session {target} is not in window {window}")
    marker = os.path.join(STATE_DIR, f"{target}.split")
    if _shows_memos(session):
        _agtermctl("session", "overlay", "close", "--pane", "right", "--target", target)
        if os.path.exists(marker):
            with open(marker, encoding="utf-8") as fh:
                made = fh.read().strip()
            _agtermctl("session", "split", _restore(made)["word"], "--target", target)
            os.remove(marker)
        return
    page = os.path.join(STATE_DIR, f"{target}.html")
    far = _far_project(session, sessions)
    view = _far_backlog(far) if far else _backlog(_directory(session, sessions))
    made = None
    if not session.get("hasSplit"):
        _agtermctl("session", "split", "on", "--axis", "vertical", "--target", target)
        made = "created"
    elif not session.get("split"):
        _agtermctl("session", "split", "on", "--target", target)
        made = "shown"
    elif os.path.exists(marker):
        # Left by a page that closed some other way, through cmd+W, its pane closing or a Start or Refine click:
        # the split showing now is the user's, so the next toggle must not put it back.
        os.remove(marker)
    if made:
        _write(marker, f"{made}\n")
    _write(page, _render(view, target, bool(far), made))
    _agtermctl("session", "overlay", "open", "--html", page, "--js", "--chromeless", "--pane", "right", "--target", target)


def _report(error: BaseException) -> None:
    """A custom command runs detached with nowhere to print, so a failure goes to the log and, where the session
    can still be reached, to a HUD over it."""
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(LOG, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {' '.join(sys.argv[1:])}\n{traceback.format_exc()}\n")
    target = os.environ.get("AGT_SESSION_ID")
    if not target:
        return
    try:
        _agtermctl("session", "hud", f"Memo panel failed: {error}"[:256], "--hide-after", "8", "--target", target)
    except AgtermError:
        pass  # the log above already holds the failure; a session that cannot take a HUD has nowhere else to show it


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "backlog":
        print(json.dumps(_backlog(sys.argv[2]), ensure_ascii=False))
        return
    if sys.argv[1:] != ["toggle"]:
        sys.exit("usage: memos_panel.py toggle | backlog <directory>")
    try:
        _toggle()
    except Exception as error:
        _report(error)
        sys.exit(f"memos_panel.py: {error}")


if __name__ == "__main__":
    main()
