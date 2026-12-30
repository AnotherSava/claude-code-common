# Telegram Bot API limits that shape a notifier

Limits a program meets when it sends, edits and removes messages in a chat. The documented ones were read on Telegram's
Bot API and bot FAQ pages on 2026-12-29; the observed ones were seen against the live API the same day.

## Documented

| What | Limit |
|---|---|
| Sending to one chat | about 1 message a second |
| Sending to one group | 20 messages a minute |
| Sending overall, per bot | about 30 messages a second |
| Deleting a message | only within 48 hours of sending it |
| Editing the bot's own message | no age limit for an ordinary message |
| Text length | 4096 characters after entities are parsed |
| Caption length | 1024 characters |
| Album (`sendMediaGroup`) | 2 to 10 items, so a single picture needs `sendPhoto` |

## What follows from them

- **Delivery is at least once**, and a duplicate's id is unknown, so the bot cannot delete it. The reasons, and the
  timeouts and retry backoff that keep repeats down, are in `~/.claude/memory/telegram_no_send_confirmation.md`.
- **A notification that outlives 48 hours cannot be deleted.** Editing still works, so its text can be marked resolved.
  An album's pictures stay.
- **A message meant to disappear by itself needs an expiry safely under 48 hours**, with room for an outage at the end.
- **An edit does not ring.** To ring again, delete the message and send a new one.
- **Count length in code points, and entity offsets in UTF-16 units.** Telegram's
  `core.telegram.org/constructor/config` gives message and caption limits in "utf8 codepoints", and a published test
  of the Bot API (charliemorrison.dev, August 2026) had 4096 emoji accepted and 4097 refused. Counting UTF-16 units
  cuts emoji-heavy text early without ever exceeding the limit.

## Observed

- Message ids in one channel ran in sequence without gaps while one bot was the only author. A gap after a broken send
  could therefore point at a duplicate. Nobody has tested using that to find and delete one.

## What an iPhone reads aloud

These were measured on 2026-12-29 with one bot, Telegram's own iOS client, headphones and Announce Notifications on.
Android, a private chat with the bot and other clients were not tried.

| Sent | Announced |
|---|---|
| Channel post | the channel name, then the text |
| Message in a group with topics | topic, group, sender, so a group and a bot sharing a display name have it read twice |
| Message with `disable_notification` | still announced |
| Post deleted within a second of sending | still announced |

The last two rows come from one channel post, sent silently and then deleted. An edit was not tried with headphones on.

- **For the shortest announcement, post to a channel.** The admin right "Remain anonymous" does not shorten a bot's
  group message: it carried no `sender_chat` and was announced the same way.
- **Silence is not proof of a sending fault.** Two batches of test messages went unannounced and a third was read, with
  nothing changed on the sending side. The cause was not identified. Apple's support page asks for compatible AirPods
  or Beats being worn, a locked iPhone with a dark screen, the setting on, and the app enabled in its list.

## What a bot needs a person for

Observed the same day:

- A bot cannot create a group or a channel, change its own admin rights, or switch topics on in a group.
- Calling `createForumTopic` answers `Bad Request: the chat is not a forum` until a person switches topics on. The bot
  also needs the "Manage topics" right.
- A bot can find the id of a chat it was added to in the `my_chat_member` update. Calling `getUpdates` without an
  offset consumes nothing, so looking is safe.

## Related

`reqwest-error-leaks-url-secrets.md`: the bot token is part of the request URL, so an HTTP client's error text can
carry it into a log.
