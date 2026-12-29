# netcup Server Control Panel API — power cycle and snapshot from a script

netcup sometimes requires a full power off and on, for example to move a running VM to an updated KVM version, and a
reboot from inside the guest does not count. The Server Control Panel (SCP) REST API can do it without the panel,
apart from one login the account owner approves in a browser.

The spec is public and needs no login: `https://www.servercontrolpanel.de/scp-core/api/v1/openapi`. Read it before
writing a call, since it is regenerated with each SCP release. What follows ran end to end on 2026-12-28 against a
VPS 1000 G12.

## Logging in

SCP has no static API keys. It uses the OAuth device flow, so 2FA stays with the owner:

1. `POST https://www.servercontrolpanel.de/realms/scp/protocol/openid-connect/auth/device` with `client_id=scp` and
   `scope=openid` returns `verification_uri_complete`, the link to hand over, and `device_code`.
2. Poll `POST …/protocol/openid-connect/token` with
   `grant_type=urn:ietf:params:oauth:grant-type:device_code` until it stops answering `authorization_pending`.
3. Send the access token as a bearer token, and renew it with the refresh token while the script runs.

The link was valid for 600 seconds. Prepare and check everything else before requesting it. Keeping the tokens in the
script's memory leaves nothing to clean up; adding `offline_access` to the scope is for a token meant to be stored.

## Power cycling with a snapshot

All paths sit under `https://www.servercontrolpanel.de/scp-core/api/v1`.

1. `GET /servers` and match on `name`, the `v…` identifier netcup's mail quotes, to get the numeric `id`.
2. `GET /servers/{id}` and read `serverLiveInfo`. A false `latestQemu` means the VM still runs the old version.
3. `POST /servers/{id}/snapshots:dryrun` with `{"diskName": "vda", "onlineSnapshot": false}`. An empty list means the
   snapshot is possible. It answers while the server is still running, so a refusal costs no outage.
4. `PATCH /servers/{id}` with `{"state": "OFF"}` and content type `application/merge-patch+json`. Without a
   `stateOption` this shut the guest down in under 30 seconds; `stateOption=POWEROFF` is the hard variant.
5. Wait for the state `SHUTOFF`, then `POST /servers/{id}/snapshots` with a `name` and the dry run's fields. The spec
   lists an error code for online snapshots of a UEFI server, which is why the snapshot waits for the shutdown.
6. `PATCH` again with `{"state": "ON"}`, wait for `RUNNING`, and check that `latestQemu` is now true.

Power and snapshot calls answer with a task. Poll `GET /tasks/{uuid}` until its `state` leaves `PENDING` and
`RUNNING`, and treat anything other than `FINISHED` as a failure.

**Start the server again on every failure path after step 4.** A script that stops on a failed snapshot leaves the
machine off, and ssh cannot turn it back on.

The snapshot of a 256 GB disk with 160 GB allocated finished within about ten seconds, and the whole outage was about
a minute.
