# Calling `POST /api/session/notify` from a service

What a registered service sends, and how it should read each answer. The route's full contract is the dashboard repo's `docs/pages/development/http-api.md`, section `POST /api/session/notify`.

## The request

- Read the token from the file `local_services.py token-path <label>` prints, on every call or after a `401`, so a rotation is picked up without a restart. Never copy the token into the service's config or repo.
- POST to `http://127.0.0.1:9077/api/session/notify` with `Authorization: Bearer <token>`, `Content-Type: application/json`, and no `Origin` header. Use `127.0.0.1` or `localhost`; any other host name is refused.
- Body: `{"text": "...", "message_id": "..."}`. `text` is at most 64 KB. `message_id` is optional, at most 120 printable ASCII characters with no spaces; send one built from the batch (`<service>-<timestamp>`) so a retry is answered `duplicate` instead of written twice.
- Allow a 30-second timeout: when no session is running, the dashboard starts one and waits for it before answering.

```python
import json
import urllib.error
import urllib.request
from pathlib import Path

TOKEN_FILE = Path("<path from token-path>")


def notify(text: str, message_id: str) -> dict:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    req = urllib.request.Request(
        "http://127.0.0.1:9077/api/session/notify",
        data=json.dumps({"text": text, "message_id": message_id}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        return json.load(e)
```

## Reading the answer

Every answer is JSON with `outcome`, `reason`, `detail`, `service`, `project` and `message_id`. Log `outcome`, `reason` and `message_id`.

| `outcome` | What the service does |
|---|---|
| `written`, `started_and_written` | done; the session's inbox took the message |
| `duplicate` | done earlier under the same `message_id`; do not resend |
| `unreachable` | nothing was written; retry the same `message_id` on the next cycle |
| `refused` with `unknown_token` | the service was revoked or its token rotated; re-read the token file once, and stop if it is missing |
| `refused`, any other reason | a setup problem a person has to fix (`start_untrusted_directory`, `service_dir_mismatch`, `ambiguous_target`, …); log it and do not retry in a loop |

A connection refused means the dashboard is not running; retry on the next cycle.
