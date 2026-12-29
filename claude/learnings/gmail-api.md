# Gmail API — labels, IDs, attachments, Spam, search and web URLs

Practical knowledge for any Gmail integration (extension, script, server). Not derivable from a repo — it's how the API itself behaves.

## Label identity

- **System labels** have fixed, account-independent IDs that are identical across every account and (mostly) equal to the name: `INBOX`, `SENT`, `DRAFT`, `SPAM`, `TRASH`, `UNREAD`, `STARRED`, `IMPORTANT`, `CHAT`, and the category labels `CATEGORY_PERSONAL` / `CATEGORY_SOCIAL` / `CATEGORY_PROMOTIONS` / `CATEGORY_UPDATES` / `CATEGORY_FORUMS`. These you can safely hardcode.
- **User-created labels** get an **opaque, server-assigned ID** at creation time, e.g. `Label_5705790327954958474`. That ID:
  - is **not derivable from the name** — it's an arbitrary token, not a hash or transform;
  - is **stable across renames** — renaming a label changes its `name` but keeps its `id` (the id is the durable identity);
  - **changes on delete + recreate** — a new label with the same name gets a fresh id;
  - is **per-account** — the same label name has a different id in a different account, including `/u/0` vs `/u/1` of the same user.
- Consequence: you **cannot ship hardcoded ids for user labels** in a multi-account / multi-user app. The name↔id mapping lives server-side; discover it via `users.labels.list` and match on `name`.

## Read by name, write by ID

- **Reading / filtering** can use the **name** via the search query syntax: `q=label:remind`, `q=label:"ads/deal"`. No id needed — Gmail resolves the name server-side and tolerates a non-existent label (empty result).
- **Writing** (`users.messages.batchModify` / `messages.modify` with `addLabelIds` / `removeLabelIds`) accepts **only label IDs** — there is no name-based variant. Examples: archive = remove `INBOX`; "remove pending" = remove the resolved `pending` label id; trash = `users.messages.trash` (or add the `TRASH` system id).
- So any feature **configured by label name but performing writes** must resolve name→id at least once (a `labels.list` fetch). You can't avoid fetching the label list somewhere.

## Attachments: the MCP connector's structured formats hand over metadata, never bytes

The `claude_ai_Gmail` MCP tools' structured formats can tell you an attachment exists and nothing more. `get_message` with
`FULL_CONTENT` returns `attachments` and `attachment_ids` — filename, MIME type, size, id — and there is no
`GetMessageAttachment` tool exposed to fetch the content, even though the `Attachment` schema on the write side
describes exactly such an id ("can be retrieved in a separate `GetMessageAttachment` request").

This matters more than it sounds, because a large class of senders puts the entire document in the attachment
and leaves the body as a covering letter — airline itinerary receipts and hotel folios are almost all like
this. An extraction that reads only bodies will confidently report "found the mail, it states nothing" for
every one of them.

Two ways out:

- **`messageFormat: 'RAW'` delivers the whole message, attachments included, and the bytes never enter the
  model's context.** Verified 2026-10-18. A message of any real size exceeds the tool-result limit, so the
  harness saves the result to a file under the session's `tool-results/` and returns its path. The file is JSON
  whose `raw` field is the MIME source in base64url, so one line turns it into an `.eml` that any MIME parser
  reads, attachments and all:

  ```bash
  jq -r .raw <saved-result>.txt | tr '_-' '/+' | base64 -D > message.eml   # base64 -d on Linux
  ```

  This is the route for a handful of messages fetched by id. A 1 MB message came through intact.
- **Drive the browser instead**, which is verified end to end as of 2026-09-22 and suits a bulk sweep. See
  `claude-in-chrome-probing.md` for the working route: hash-navigate the Gmail SPA per message, fetch each
  `a[href*="view=att"]` with `disp=inline` swapped for `disp=safe`, and hand the result to a **localhost sink**
  — Chrome refuses every download from `mail.google.com`, and auto mode refuses to bridge a private attachment
  through a third-party origin, so the sink has to be one you serve yourself.

## Quota, and reading label state without fetching messages

Read from Google's quota page on 2026-12-17 (`developers.google.com/workspace/gmail/api/guides/quotas`):
each user gets **6,000 quota units per minute per project**. `messages.get` costs **20** units with
`format=minimal` or `metadata` and 60 with `full` or `raw`; `messages.list` costs 5 per page of up to
500 ids; `messages.batchModify` costs 50 and takes up to 1,000 ids. Older material quoting 250 units per
second and 5 units per `messages.get` is out of date. Standard Tier projects are never billed; the
Scaled Tier's per-request charges start 2027-04-01 and apply only to projects enrolled in it.

So reading each message's labels one by one runs at about 300 messages a minute. Use `messages.list`
with both `q` and `labelIds` instead: it returns the messages that match the query *and* carry every
listed label ID. One list per label gives, for a whole search result, which messages already have that
label, and the set difference gives which lack it, at 5 units per 500 messages. The gmailctl fork's
backfill plans exact per-message label changes this way. That `q` and `labelIds` combine as an AND is
what the API reference says; as of 2026-12-17 the fork had exercised it only against a fake server, not
live Gmail.

## Design implication

- Resolve names→ids **where the label list already lives** (e.g. the background service worker / cache layer that already fetched `labels.list`), not in every UI consumer. Benefits:
  - consumers don't depend on the label list being **pushed** to them (removes a class of "stuck waiting for labels" bugs);
  - resolution stays **always-fresh** against the live list — no persisted id to go stale when a label is deleted+recreated, and no invalidation logic to maintain.
- If the cached value behind the id (e.g. a per-label message-index) is built asynchronously, gate the reply on that value being **ready**, not merely on the id resolving — see the "pull/deferred reply must wait for readiness" note in `chrome-extension.md`.

## The claude.ai Gmail connector cannot see Spam

**To read a mail that went to Spam through the claude.ai Gmail connector, ask the user to press "Not spam" first.**
The connector's `search_threads` leaves Spam out of every result. Its own description says that even a search
with `in:anywhere` leaves out mail that is "spam, confidential, encrypted, or suspicious", which is "still
filtered out for security". Its one flag of this kind, `includeTrash`, covers Trash alone.

- Measured 2026-11-13: a message sitting in Spam was not returned by `from:<sender> newer_than:1d in:anywhere`.
  After the user pressed "Not spam", a search for `from:<sender> newer_than:1d` returned it.
- Measured 2026-11-14: searches for `in:spam` and for `label:spam` returned nothing, with `includeTrash` set and
  without it, though the `SPAM` label held threads according to `list_labels`. A search for `in:trash` returned
  threads without the flag.

So an empty result says nothing about whether a mail arrived in Spam. The one sign of it the connector gives is
the `SPAM` label's `threadsTotal` in `list_labels`; comparing that count before and after a send was not tried.
Whether `get_message` returns a Spam message by its id was not tested either, since no search yields the id.

## Finding mailing-list mail with `list:`

**Search each list host by its domain before calling a set of list mail complete.** Gmail's `list:` operator
matches the List-Id header by domain, so `list:googlegroups.com` finds every Google Group's mail without naming
one group, and `list:groups.io` does the same for groups.io. "Group mail" is not one host: a request phrased as
Google Groups can be about groups.io lists, and an empty `list:googlegroups.com` says nothing about those.

- Measured 2026-12-21 through the claude.ai Gmail connector: `list:googlegroups.com` returned threads from three
  groups, and `(from:googlegroups.com OR to:googlegroups.com OR cc:googlegroups.com) -list:googlegroups.com`
  returned nothing, so `list:` caught every message an address search found.
- The same day, a report built on `list:googlegroups.com` alone missed the mailbox's active list, which was on
  groups.io; `list:groups.io newer_than:6m` found it while `list:googlegroups.com newer_than:6m` was empty.
- Not measured: whether a Google Group on a Workspace custom domain matches `list:googlegroups.com`. Its List-Id
  is expected to carry the custom domain instead, so search that domain too.

## Opening a mail from its browser URL

**Decode the token at the end of a Gmail web URL to get the thread ID the API takes.** The web UI writes
`#inbox/Whct…`, while `get_thread` and `threads.get` take a hex ID. The token is a number written in a 40-character
alphabet with no vowels. Rewritten in base 64 and decoded, it reads `f:<decimal>|msg-f:<decimal>`, and the decimal
converted to hex is the ID:

```python
import base64
SMALL = "BCDFGHJKLMNPQRSTVWXZbcdfghjklmnpqrstvwxz"
FULL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def thread_id(token: str) -> str:
    n = 0
    for c in token:
        n = n * 40 + SMALL.index(c)
    b64 = ""
    while n:
        n, r = divmod(n, 64)
        b64 = FULL[r] + b64
    text = base64.b64decode(b64 + "=" * (-len(b64) % 4)).decode()
    return format(int(text.split("|")[0].split(":")[1]), "x")
```

Measured 2026-12-28 on one received message, whose decoded ID `get_thread` accepted. A thread that starts with a sent
message may carry a different prefix than `f:`; that was not tried.

## Google Calendar notification subjects

Event reminders come from `calendar-notification@google.com` with the subject
`Notification: <title> @ <date and time> (<time zone>) (<calendar>)`. An all-day event has only the date and no time
zone. The date makes every occurrence of a periodic event a different subject, so grouping them means comparing the
part before the date. Cut at the last ` @ `, since a title can hold one of its own. A long title arrives cut short with
`...`, so two events that differ only after that point look the same. Measured over the 50 newest reminders on
2026-12-29: one event had 7 mails and 7 subjects.

To fetch them, a `from:` on that address with `subject:"Notification: <title>"` found the expected mails for titles
with an ampersand, Cyrillic, a trailing `...`, and quotation marks replaced by spaces. The phrase also matches longer
subjects containing it, so compare the Subject header of each result.
