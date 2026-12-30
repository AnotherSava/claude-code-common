# A Cloudflare Tunnel, its WAF rule and its rate limit, set up through the API

Exposes a service listening on loopback on a Windows machine, on a Free-plan zone. Everything here was measured on
2026-12-29 or 2026-12-25 unless a line says otherwise.

## The token

Three permission groups do the whole job, by the names `GET /accounts/{a}/tokens/permission_groups` returns:

- **`Cloudflare Tunnel Write`** on the account
- **`Zone WAF Write`** on the zone, which covers custom rules and rate-limiting rules
- **`DNS Write`** on the zone

A DNS-only token gets `10000 Authentication error` on the ruleset endpoints, but `GET /accounts/{a}/cfd_tunnel` answers
`success: true` with an empty list. Do not read that list as "no tunnels" from a token without the tunnel permission.

## The calls

1. `POST /accounts/{a}/cfd_tunnel` with `name`, `config_src: "cloudflare"` and a base64 32-byte `tunnel_secret`.
2. `PUT /accounts/{a}/cfd_tunnel/{id}/configurations` with `config.ingress`, whose last entry must be a catch-all such
   as `{"service": "http_status:404"}`.
3. `POST /zones/{z}/dns_records`: a proxied CNAME to `<tunnel-id>.cfargotunnel.com`.
4. `PUT /zones/{z}/rulesets/phases/http_request_firewall_custom/entrypoint` for the WAF rule, and
   `.../http_ratelimit/entrypoint` for the rate limit. **`PUT` replaces every rule in the phase**, so read the
   entrypoint first. `10003 could not find entrypoint ruleset` means the phase has no rules yet, and the `PUT`
   creates it.
5. `GET /accounts/{a}/cfd_tunnel/{id}/token` for the connector's token.

A rate-limit rule accepted on the Free plan: `characteristics: ["ip.src", "cf.colo.id"]`, `period: 10`,
`mitigation_timeout: 10`.

## The connector on Windows

Run `winget install --id Cloudflare.cloudflared --scope machine`, then `cloudflared service install <token>`, both
elevated. The program goes to `Program Files (x86)\cloudflared`, and the service starts automatically at boot.

With `cloudflared` 2026.12.2 the install writes the token to `C:\ProgramData\cloudflared\token` and starts the service
with `--token-file` and that path, so the service's command line shows no secret and the file is what needs protecting.
A connector started by hand with `--token <token>` does carry the token on its command line.

The program logs to stderr. In Windows PowerShell with `$ErrorActionPreference = 'Stop'`, redirecting that stream
turns its first `INF` line into a terminating error, so an install that worked reports failure. Read
`Get-Service cloudflared` before running it again. The cause and the fix for a script are in
`powershell-dot-sourced-library.md`, under "Native stderr becomes a terminating error under `Stop` on 5.1".

## Admitting only Anthropic, for a remote MCP server

Anthropic publishes its outbound ranges at `platform.claude.com/docs/en/api/ip-addresses`; read them there, since the
list has grown before. When the server does its own OAuth, the authorize endpoint and the login callback are opened by
the user's browser, from the user's address, so the rule has to leave those two paths open.

The status code says which layer refused:

- **403** with Cloudflare's block page: the WAF rule.
- **502**: the request passed the rule and the tunnel, and nothing is listening behind it.
