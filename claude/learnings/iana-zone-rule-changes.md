# When a zone's rules change under you

A zone's offset rules come from the IANA tz database, and each runtime, OS and container image carries its own
copy of it. When a government changes its clocks, every copy is wrong until it is updated, and two copies on one
machine can disagree about the same instant. Check which tzdb release answered before calling either side's
answer a bug.

## British Columbia, tzdb 2026b

British Columbia moved to permanent UTC−07:00 from 2026-11-01, so its clocks did not fall back that autumn. The
change is in tzdb **2026b** and covers `America/Vancouver` and `Canada/Pacific`. Under 2026b:

| Wall time in `America/Vancouver` | Offset |
|---|---|
| 2026-03-01 10:00 | −08:00 (standard time, before the March change) |
| 2026-08-20 10:00 | −07:00 |
| 2026-12-20 10:00 | −07:00, where earlier releases say −08:00 |

A copy older than 2026b still falls back on 2026-11-01. `America/Los_Angeles` keeps its daylight-saving changes,
so it no longer agrees with Vancouver in winter.

## Alberta and Manitoba, after 2026b

Alberta (`America/Edmonton`) and Manitoba (`America/Winnipeg`) also stopped falling back on 2026-11-01, but 2026b
does not carry either change: it gives Edmonton −07:00 and Winnipeg −06:00 in December, where 2026e gives −06:00
and −05:00. Which release between the two first carried them was not measured. Node 24.19.0 bundles 2026b and
24.23.0 bundles 2026e (measured 2026-12-08), so a runtime that is right about Vancouver can still be an hour out
for Calgary and Winnipeg.

## Copies that do not update themselves

- **A floating image tag on a build box.** `FROM node:24-alpine` resolves to whatever that box has cached, and
  `docker compose build` without `--pull` never fetches a newer one. A box that cached the tag before a tzdb
  release keeps building on the old copy. Pin the patch, and bump it to pick up new rules.
- **Instants already stored.** A UTC value computed from a wall time and a zone, then saved, keeps the offset the
  runtime had at the time. Updating the runtime fixes new conversions only; find the stored rows in the changed
  zone dated after the change and recompute them from their stored wall time.
- **winget can lag nodejs.org.** On 2026-12-08 `OpenJS.NodeJS.24` offered 24.22.3 as its newest, while 24.23.0
  was on nodejs.org. The official MSI installs over the winget-installed copy, with one UAC prompt, after checking
  it against the release's `SHASUMS256.txt`:
  `Start-Process msiexec.exe -Verb RunAs -Wait -ArgumentList '/i','"<msi>"','/qn','/norestart','INSTALLDIR="<existing dir>"'`.
  The inner double quotes matter: `Start-Process` joins the elements with spaces and quotes none of them, so the
  default `C:\Program Files\nodejs` otherwise reaches msiexec as two arguments. Leave the trailing backslash off the
  directory, where `\"` would read as an escaped quote.

## Reading which release answered

- **Node:** `process.versions.tz` prints the release bundled with its ICU (for example `2026b`). Luxon and `Intl`
  both read it.
- **moment-timezone:** `moment.tz.dataVersion`.
- **Postgres:** uses the OS zoneinfo or a copy bundled at build time, depending on how it was built, and reports
  no release. Convert one instant in the zone in question and compare it with a runtime whose release you know.
  The `postgres:17-alpine` image reads the image's `tzdata` package; on 2026-11-30 it gave Vancouver −07:00 in
  December and Los Angeles −08:00, both right under 2026b, so a winter −07:00 for Vancouver is not a missing zone
  table.
- **An OS or image:** the `tzdata` package version.

## Tests that expect an instant

Write a fixture that turns a wall time into an expected UTC instant in a zone whose rules are stable and have no
clock changes, such as `Asia/Tokyo`. In a zone that changes its rules, the expected value is wrong after the next
tzdb update, and the test then fails against code that is right. In the trips repo, a fixture expecting
`2026-12-01 10:50` Vancouver time to be `18:50Z` failed under 2026b, which gives `17:50Z`.

Where a test is about a zone's rules themselves, compute the expected value with the same library, or pin the
tzdb release the test was written against and say so.
