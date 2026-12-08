---
name: feedback_settings_page_save
description: A page that edits settings keeps clicks local, shows saved vs pending, and sends everything on Save, not a request per click
metadata:
  type: feedback
---

A page that edits a set of settings keeps each change on the page until a Save button sends them all; it does not send a request and wait for the backend after every click. Until saved, the page shows the saved value distinctly from the pending one, and offers a way to discard.

On 2026-12-07 a bot's priorities page sent each click to the bot and polled until it applied: "i don't want this page to negotiate with bot after each change; add save button, and show old values as very pale green until saved".

**Why:** a round trip per click makes every edit wait on the backend, and a half-applied set of changes is visible to the system while the user is still deciding.

**How to apply:** stage edits client-side, mark the saved value (here a very pale tint) where a pending one replaces it, enable Save and Discard only with pending changes, and warn before leaving the page with unsaved ones.
