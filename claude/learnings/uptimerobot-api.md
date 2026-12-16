# UptimeRobot through its API

Driving UptimeRobot (v2 API) to watch a set of hostnames for the right content, not only for a 200.

## When a healthchecks.io heartbeat fits instead

Choose the monitor by which side can reach the other:

- **An UptimeRobot keyword monitor** fits anything with a public URL. It fetches the URL from outside and reports
  a host that is up and serving nothing, such as a proxy that failed to start after a reboot. Every job on that
  host keeps running through such an outage, so a heartbeat stays green.
- **A healthchecks.io check** (the `heartbeat` skill) fits anything with no public URL, and any question of
  whether something ran: a scheduled job, or a bot or daemon on a workstation. The process pings while it is
  alive and the check alerts when the pings stop. On a machine that is not always on, a plain timeout alarms
  every time the machine is switched off; the `heartbeat` skill's grace derivation gives the predicate to use
  there (hours up since the last success). healthchecks.io's docs say it only listens for pings, so it reports
  nothing about whether a site answers.

A host that serves sites and runs scheduled jobs takes both. A process on a workstation takes the heartbeat
alone. UptimeRobot sells heartbeat monitors too; a third-party comparison read on 2026-12-10 says they are
paid-only, which UptimeRobot's own pages did not confirm.

## Key and plan

- Monitors can only be created with the **Main API key** (Integrations & API → API). Read-only and
  per-monitor keys cannot write.
- The free plan is 50 monitors at a 5-minute interval, keyword monitors included, and UptimeRobot's own
  help page says it allows commercial use. Third-party comparison posts claim it is non-commercial only;
  the vendor's page is the one to believe.
- Validate the key with `getAccountDetails`; it also reports `monitor_limit` and `monitor_interval`.

## Creating a keyword monitor

Every call is a form-encoded `POST https://api.uptimerobot.com/v2/<method>` with `api_key` and
`format=json`. A monitor that fails when the page lacks a marker:

```
newMonitor  type=2  url=…  keyword_type=2  keyword_value=<marker>  interval=300  alert_contacts=<id>_0_0
```

- `type=2` is a keyword monitor; `type=1` is plain HTTP, which stays green whatever app answers.
- `keyword_type=2` means **alert when the keyword does NOT exist**. `1` is the opposite, alerting when it
  appears, and is the easy wrong choice.
- One monitor covers **half** of the shared-host identity rule (`docker-compose-shared-host-co-tenancy.md`,
  its "Detect it" section): `keyword_type=2` asserts the host's own marker is present, but the rule also wants every
  other tenant's marker absent. `keyword_value` is a single parameter in the v2 docs, with no list syntax, so the
  absent half takes one more `keyword_type=1` monitor per foreign marker on each hostname. That count comes from
  the parameter's documentation, not from a test of a multi-value string.
- `alert_contacts` is `<contact id>_<threshold>_<recurrence>`; read the id from `getAlertContacts`. The
  sign-up address is created as a contact automatically.
- Encode the values (`curl --data-urlencode`, or `urllib.parse.urlencode`). A marker such as
  `What&#x27;s next` carries `&` and `#`, which an unencoded `-d` splits or truncates.
- A value that holds a non-ASCII character, such as a monitor name with a `·` in it, goes through Python when the
  shell is Git Bash on Windows. Git Bash's `curl` receives its arguments in the ANSI code page and sends the dot
  as `%B7`, which the API stores as that literal text while answering `"stat":"ok"`. The measurements and the
  other ways around it are in `git-bash-native-exe-non-ascii-args.md`.

`getMonitors` reports `status`: `2` up, `9` down, `1` not checked yet, `0` paused. A new monitor runs its
first check within about a minute.

## Proving the alarm without breaking anything

Switch one monitor's `keyword_value` (`editMonitor`) to a string the app never emits. It goes `9` at its
next check and the DOWN mail follows; restore the value and the UP mail arrives one interval later. That
exercises monitor → contact → inbox end to end while production stays untouched.

## Things it will not do for you

Nothing keeps the monitors in step with the system they watch. Where a repo already records each
hostname's identity marker, the monitors are a hand-made copy of that list, and a new or renamed hostname
needs its monitor changed in the same piece of work.
