---
name: feedback_clients_own_their_config
description: A shared service keeps no list of its clients; each client holds its own settings and credentials and brings them
metadata:
  type: feedback
---

A shared service holds no list of its clients, their destinations or their credentials. Each client keeps its own settings and brings them, and the service learns only what it is told.

**Why:** designing a shared notification service, the user questioned three server-side holdings in a row on 2026-12-29: the list of channels and projects, a token shared by all senders, and the service's own bot token. Each time the client could supply the thing, and the service ended up deployable with no knowledge of the projects using it.

**How to apply:** before giving a service a list, a registry file or a secret, ask whether the client can supply it. Where sending a powerful credential with every request is a risk, let the client hand it over once at registration and use a narrow credential of its own afterwards.
