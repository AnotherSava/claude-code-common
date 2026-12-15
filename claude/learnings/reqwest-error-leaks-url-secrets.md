# reqwest errors print the request URL, secrets in it included

A `reqwest::Error`'s `Display` names the URL it failed on: `error sending request for url (https://api.example/bot<token>/method)`. An API that puts its credential in the path or query string, as Telegram's Bot API does (`https://api.telegram.org/bot<token>/<method>`), therefore writes the secret into every log line, `anyhow` chain and error message that formats the error. Successful calls log nothing, so the leak only shows up once the network misbehaves: timeouts, connect failures and 5xx responses. That can be weeks after the code shipped.

Measured in a Tauri app that wrapped Telegram calls: its JSON log held the bot token 103 times, all from `deleteMessage` and `sendMessage` timeouts, before anyone noticed.

## Fix

Strip the URL where the error enters your own error type, so no later formatting can bring it back:

```rust
impl From<reqwest::Error> for CallError {
    fn from(e: reqwest::Error) -> Self {
        Self::Http(e.without_url())
    }
}
```

`without_url()` consumes the error and returns it with the URL removed. The kind predicates (`is_timeout`, `is_connect`, `is_status`) still work, so retry logic built on them is unaffected. Convert before any `inspect_err` or logging closure runs. A closure that logs the raw `&reqwest::Error` first still leaks.

When the credential can go in a header instead (`Authorization: Bearer …`), prefer that, since headers never appear in the error. Telegram offers no header form, so stripping is the only option there.

## After a leak

Rotate the credential. Deleting the log lines is not enough: the same text has usually also reached an agent's transcript or a synced log on another machine.
