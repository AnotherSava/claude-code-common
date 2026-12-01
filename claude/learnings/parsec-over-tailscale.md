# Parsec: connecting over Tailscale when the network defeats its own NAT traversal

When a Parsec client fails with `-6023 / -11011` from a restrictive network (an airport, a hotel, a guest Wi-Fi) while Tailscale reaches the same host directly, route the host's LAN address through the tailnet. Parsec then connects on the LAN address the host offers, and the session runs over the Tailscale path. Fixed this way on 2026-12-01, a macOS client on airport Wi-Fi to a Windows host at home.

## Diagnosing it

Both machines log the failure, and the host's log names the client:

- **macOS client:** `~/.parsec/log.txt` shows `Client disconnected with status code: -6023 / -11011`.
- **Windows host:** `%APPDATA%\Parsec\log.txt` shows `<user>#<id> failed to connect (-6023 / -11011)`.

Parsec's article on the error describes `-11011` as UPnP being off in the app or blocked by a guest network. What it meant here: neither end was open. Run `tailscale netcheck` on each machine to see why:

- The client's network reported `MappingVariesByDestIP: true`, which is a symmetric NAT: it gives every destination a different outgoing port, so the port Parsec learns from its STUN server is useless to the host.
- The host's router reported an empty `PortMapping:`, so it has no UPnP, NAT-PMP or PCP, and Parsec cannot open a port there either.

Parsec needs only one side open, and here neither was. Tailscale still had a `direct` path between the two (`tailscale status`), because its traversal handles a symmetric NAT on one side. Parsec did not use that path on its own: with Tailscale running on both machines it still failed until the route below existed.

## The fix

At each connection attempt the host sends the client its LAN addresses as candidates. Make that address reachable from the client through Tailscale:

1. On the host, advertise its LAN address as a single-address route: `tailscale set --advertise-routes=<host-lan-ip>/32`. The Windows CLI is not on `PATH`; it is `C:\Program Files\Tailscale\tailscale.exe`.
2. Approve the route through the API. Find the host's `nodeId` in `GET /api/v2/tailnet/-/devices`, then `POST /api/v2/device/<nodeId>/routes` with `{"routes":["<host-lan-ip>/32"]}`. The response's `enabledRoutes` confirms it.
3. Check that the client accepts routes: `tailscale debug prefs` must show `"RouteAll": true`. On macOS the GUI app's CLI is `/Applications/Tailscale.app/Contents/MacOS/Tailscale`.
4. From the client, `route -n get <host-lan-ip>` names the Tailscale `utun` interface, and `ping <host-lan-ip>` answers.

The host needs no IP forwarding, because the route's destination is its own address. The Windows firewall needs Parsec allowed inbound on the profile the Tailscale adapter has: here the Parsec rule covered every profile and the adapter was Private.

The client log confirms which path a session took. A line like `net = BUD|::ffff:<host-lan-ip>|<port>` means it connected on the LAN candidate, so over the tunnel.

## Keeping it working

**Reserve the host's LAN address in the router's DHCP settings.** The route names one address, so a new DHCP lease breaks Parsec with the same error until the route is advertised and approved again for the new address.

A `/32` is used instead of the whole home subnet so that only the host's address is routed through the tunnel. Any other device on the home subnet stays off the route.
