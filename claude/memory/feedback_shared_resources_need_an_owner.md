---
name: feedback_shared_resources_need_an_owner
description: A machine-wide helper that sessions start on demand gets one owner process (the dashboard), not whichever session needs it first
metadata:
  type: feedback
---

When several sessions share one machine-wide helper — a loopback server, a daemon — and each starts it
lazily when it finds nothing answering, give it one owner that starts it at login and restarts it,
rather than leaving it to whichever session needs it first. On these machines the owner is the
dashboard, which already starts at login and runs all the time.

**Why:** asked 2026-12-06, about the tailnet publish server: "shouldn't there be something that owns
tailnet server rather than each session trying to handle it on its own?" A lazily started helper runs
as a leftover of the session that happened to start it, so the dashboard's leftovers check asks that
one project about it, and nothing restarts it after a reboot, so everything it served is dead until a
session needs it again. A narrower fix for one symptom (stripping the session variables so no project
is blamed) was offered first and left the reboot gap.

**How to apply:** when a proposal or a fix concerns a helper several sessions share, ask who owns its
lifetime before patching how it is started. Keep the helper's own knowledge (port, protocol, how it
detaches) in the helper and have the owner only ask it to make sure it runs, as `tailnet_publish.py
ensure` does for the dashboard's `publish_server`.
