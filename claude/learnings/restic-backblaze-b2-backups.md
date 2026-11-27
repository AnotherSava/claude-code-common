# restic backups to Backblaze B2

Everything here was measured while setting up one tenant's nightly backup, 2026-08-31, against restic 0.18.1,
and extended the same day while setting up a second one on the same box. The traps are almost all *silent* —
the backup reports success and exits 0 while being wrong — which is why they are worth writing down rather
than rediscovering.

## `forget` groups by host AND paths, so an unstable source path disables retention

The quietest of the lot, because every command involved reports success. From restic's own documentation:

> restic first loads the list of all snapshots and groups them by their host name and paths. The policy is
> then applied to each group of snapshots individually.

So the absolute path you hand `restic backup` is part of the retention key. Stage into a fresh
`mktemp -d` each night — an obvious-looking choice, since the staged copy is disposable — and every
snapshot lands in a **group of one**. `--keep-daily 14` then matches one snapshot per group and keeps all of
them, forever. The backup succeeds, the prune succeeds, the retention summary looks plausible, and storage
grows without bound.

Use a **fixed** staging path (`/var/lib/<project>/backup-stage`), and assert the property rather than the
intent — one line, and it fails the moment someone reaches for a tmpdir:

```bash
restic snapshots --json | python3 -c 'import json,sys; s=json.load(sys.stdin);
print(len({(x["hostname"], tuple(x["paths"])) for x in s}), "group(s) for", len(s), "snapshot(s)")'
# 1 group(s) for 2 snapshot(s)   <- correct
# 2 group(s) for 2 snapshot(s)   <- retention is a no-op
```

The fixed path pays twice: the restore procedure can quote a path that will actually exist, and
parent-snapshot selection works, so nightly runs stay incremental.

## A young repository keeps one snapshot more than the ladder asks for

`--keep-daily 7` reads as "one per day", so a day holding three runs looks like it should leave one — and it
leaves two. From `restic forget --help`:

> If there are not enough snapshots to keep one for each duration related `--keep-{within-,}*` option, the
> oldest snapshot in the group is kept additionally.

The extra is **conditional on the ladder being underfull**, not a per-window pin: a repository with fewer
snapshots than the policy has slots keeps its oldest on top of whatever matched, and the extra goes once there
are enough to fill them. Reading it as a per-window pin predicts two snapshots every day forever, which is
wrong in the direction that makes a correct repository look broken.

Read `forget`'s own reason column rather than inferring the policy, because it labels the additional one:

```
2c917b9b  …  oldest daily snapshot / oldest weekly snapshot / oldest monthly snapshot
1981eb22  …  daily snapshot / weekly snapshot / monthly snapshot
```

Measured 2026-10-08 on a one-day-old repository with three hand-started runs: the first and last survived and
the middle one was pruned. This matters mainly because it looks like the group-of-one defect under "`forget` groups by host AND paths" and is not —
a count exceeding the ladder by exactly one on a young repository is this, while a count equal to every
snapshot ever taken is that. `forget --dry-run` distinguishes them for free, where arithmetic on the flags does
not.

## Exit code 3 creates a snapshot and reports partial success

`restic backup` exits **3** when some source files could not be read. A snapshot **is** written — it is
simply incomplete. Treat 0 and 3 as different outcomes explicitly, because the natural `if code != 0:`
lumps 3 in with real failures while the natural `if code == 0` lumps it in with success, and only one of
those is even visible:

```python
code, out, err = run("restic", "backup", ...)
if code == 3:
    incomplete = True          # a partial snapshot is not a backup — record WHY, not just that
elif code != 0:
    raise ...
```

A file vanishing mid-walk is the common cause, and for a certificate store that is the same renewal race
the staging copy exists to shrink.

## Use the S3-compatible API, not restic's native `b2:` backend

restic's own documentation steers away from the backend named after the service:

> Due to issues with error handling in the current B2 library that restic uses, the recommended way to
> utilize Backblaze B2 is by using its S3-compatible API.

Backblaze's own restic guide uses S3 as well. The `b2:` backend is not formally deprecated and does work —
a sibling project ran on it nightly for months — but a fresh setup should start on S3. Moving an existing
repository across later costs one URL change, as the next section measures; what it adds is the bucket
lifecycle rule the native backend never needed.

```
b2:<bucket>:<path>                                  # native, not recommended
s3:s3.<region>.backblazeb2.com/<bucket>/<path>      # S3-compatible
```

The credentials go in the **AWS-named** variables, which looks wrong and is not: restic's S3 backend reads
the standard AWS names whatever endpoint sits behind them.

```
AWS_ACCESS_KEY_ID       = the Backblaze application key ID
AWS_SECRET_ACCESS_KEY   = the Backblaze application key
```

**Require restic 0.18.0 or newer on any host running an S3 backup, and assert it during provisioning.** From
0.18.0 restic refuses outright when those two are missing or only half-set; before that it could fall back to
anonymous access instead, logging nothing above debug. The changelog entry is change #5162 in 0.18.0
(2025-03-27), "Graduate feature flags": `explicit-s3-anonymous-auth` and three others "are now stable and can
no longer be disabled".

The difference only shows up on the day something else goes wrong, which is what makes it worth a line in the
runbook. Pair it with a rendered credential file — the shape the whole "render from a workstation" section
describes — and an older restic turns a mis-rendered file into a nightly job that authenticates as
nobody, finds an empty repository, exits 0 and stores nothing. **A dead-man's switch does not catch this**: the
run completes, so it pings success. Nor does the lifecycle check, nor asserting the exit status. One line at
provisioning time does:

```bash
restic version      # 0.18.0 or newer, or stop
```

Ubuntu noble's archive carries 0.16.4, so a distribution a release or two behind is enough to land on the
wrong side of this. Check the archive rather than assuming a current image is current enough.

## Moving an existing repository from `b2:` to `s3:` is a URL change

The two backends address byte-identical object keys. Each parses its own URL down to a bucket and a prefix,
runs the prefix through `path.Clean`, and builds the same `DefaultLayout` over it — so `b2:<bucket>:<path>`
and `s3:s3.<region>.backblazeb2.com/<bucket>/<path>` name the same objects, and restic chooses the backend
purely from the URL scheme. Nothing is re-initialised, migrated or re-indexed: `restic init` is wrong here and
would be refused anyway. The same Backblaze application key becomes the S3 pair unchanged, so the work is
renaming two environment variables and rewriting one URL.

**Set the bucket's lifecycle rule before the switch, not after.** The rule is inert while the native backend
is still in use, because that backend really deletes, so there is no window in which applying it does harm —
whereas the very first `forget --prune` over S3 starts hiding objects, and a rule that arrives afterwards
leaves that night's garbage uncollected with nothing reporting it. Measured 2026-10-06 on a repository of 11
snapshots: 0 hide markers under the prefix before the switch, 12 after the first prune over S3.

**Prove the new URL reached the same repository, not an empty prefix beside it.** A wrong bucket or prefix
authenticates and then finds nothing, which reads as an empty repo rather than a wrong address, so an
existence check proves nothing. Compare the repository id against the one recorded at `init`, on a cold cache
so the answer cannot come from `/var/cache/restic`:

```bash
RESTIC_CACHE_DIR=$(mktemp -d) restic cat config    # "id" must match the id you recorded
```

**Whether a hidden backlog already exists is answerable before you start.** Read the key's capabilities from
`b2_authorize_account`: with `deleteFiles` the native backend was issuing real `b2_delete_file_version`
calls, so nothing is hidden and the new rule has nothing to reclaim. Without it, the backend fell back to
hiding, and every prune since has been accumulating — those versions are all past a one-day threshold, so the
rule collects them on its next daily pass.

Read them at `apiInfo.storageApi.capabilities`, which is where v3 puts them — beside `bucketId`,
`bucketName` and `namePrefix` in the same object, with no top-level `allowed` anywhere in the response.
That object is a v4 addition, and reaching for it against a v3 reply returns nothing rather than failing,
so the probe reports an empty capability list and a key that holds everything reads as a key that holds
nothing. Verified 2026-10-06 by printing the response's own key names after two reads had answered `[]`.

Set the four-field rule the mandatory-lifecycle-rule section specifies, not the console preset's three. The
fourth field, `"daysFromStartingToCancelingUnfinishedLargeFiles": 1`, collects interrupted multipart uploads,
which are billed and appear in neither restic's view nor an S3 LIST.

**Whether a repository is even exposed to that is decidable without knowing the client's threshold.**
B2's `absoluteMinimumPartSize`, read from `b2_authorize_account` — 5,000,000 bytes on an ordinary account —
is a hard floor under the whole multipart mechanism, so an object below it went up in one part whatever restic's
S3 backend would have chosen, and no unfinished large file can exist to collect. So the question is settled
by the largest object under the prefix, which `b2_list_file_versions` already returns as `contentLength`
beside the `action` field a lifecycle probe reads; `b2_list_unfinished_large_files` then confirms it
directly. Measured 2026-10-07 across three repositories on one account: largest objects of 180 KB, 1.8 MB
and 12 MB, so only the 12 MB one is exposed at all, and `b2_list_unfinished_large_files` returned 0 for every
one of them. Set the field on every bucket regardless: it costs nothing, and a repository under that floor
today crosses it as it grows, with nothing reporting the omission at that point.

## The lifecycle rule is mandatory on S3, and its absence is invisible

**This is the one that will cost money for months without a single error.** The S3 backend only *hides* the
files it deletes, where the native backend removes them. B2 buckets default to keeping every version. So
`restic forget --prune` reclaims nothing: the bucket grows without bound while every nightly run reports
success, exits 0, and prints a plausible retention summary.

Set the bucket's lifecycle to **"Keep only the last version of the file"** — on the create-bucket form, or
afterwards at B2 Cloud Storage → Buckets → the bucket tile → **Lifecycle Settings**. Four presets are offered;
that is the second. It is safe for a restic repo because restic never rewrites a file in place — the repo is
content-addressed, so "last version" is the only version.

Cleanup is not immediate. Backblaze runs it on roughly a daily schedule, so storage keeps showing old
versions for a while after the rule is set. That lag reads exactly like the rule not working.

Note where this failure lives: **entirely in B2**. A monitoring check that asserts the unit's exit status
will stay green forever, and *restic* cannot see it either — an S3 LIST returns only current versions, so
`restic stats` reports restic's own post-prune view and stays flat however much garbage is accumulating.

**But the host is not blind to it — ask B2 instead of restic.** The same bucket-scoped key restic already
uses can read the bucket's lifecycle rules and list file versions over B2's *native* API (HTTP Basic to
`b2_authorize_account`, then plain JSON — no SigV4 signer needed), which makes this checkable from a nightly
job rather than merely known about. Verified 2026-08-31 with a key holding only
`listBuckets, listAllBucketNames, listFiles, readFiles, shareFiles, writeFiles, deleteFiles`:

```
b2_list_buckets       -> buckets[0].lifecycleRules
b2_list_file_versions -> files[].action == "hide" for each hide marker awaiting collection
```

A correct rule reads exactly:

```json
{"daysFromHidingToDeleting": 1, "daysFromStartingToCancelingUnfinishedLargeFiles": 1,
 "daysFromUploadingToHiding": null, "fileNamePrefix": ""}
```

**Assert each field's value, not that a rule exists or that a key is there.** B2 fills a field it holds no
value for with `null` instead of omitting it, so every rule carries all four keys and a presence check passes
anything. Three shapes satisfy "a lifecycle rule exists" and none does the job: one whose `fileNamePrefix`
scopes it to a different path never touches this repository's objects, one with `daysFromUploadingToHiding`
set hides *live* backup data on a timer, and one whose `daysFromStartingToCancelingUnfinishedLargeFiles` is
null leaves interrupted multipart uploads uncollected and billed.

**Whether the cancellation field belongs in the verdict or beside it is settled by the repository's object
sizes, not by severity.** The other three are pass/fail wherever they appear: a `fileNamePrefix` that
covers the repository, a small integer `daysFromHidingToDeleting` and a null `daysFromUploadingToHiding`
each decide whether retention works at all, so one wrong value grows the repository without bound or loses
live data. The cancellation field turns on the `absoluteMinimumPartSize` floor. Under that floor no
unfinished large file can exist to collect, so an unset field reports convention drift on a rebuilt bucket
rather than an accrual, and a note is the honest reading — landlord reads it off a prefix-applicable rule
into its stamp and renders `NOT COLLECTED` rather than failing a repository measured well below the floor.
Above the floor the same unset field accrues parts that are billed and invisible to both restic and an S3
LIST, with nothing reporting them, and a verdict is then the honest severity. So measure the largest object
under the prefix before choosing, and record which answer the choice rests on.

Keep a verdict's failure text true either way. Where that text says the bucket never reclaims hidden
versions, folding in an unset cancellation field makes the sentence false about a bucket whose
hidden-version rule is exactly right.

Measured 2026-10-07 reading four buckets on one account under the master key: each rule carried all four
keys, and the one bucket missing the cancellation threshold carried it as `null`. Confirmed the same day by
a second unfiltered read from another session, with `absoluteMinimumPartSize` at 5,000,000 on this account.

Prefer this over a size threshold. Absolute byte floors are the intuitive check and they are useless at
small scale: a few-hundred-KB repository accumulates single-digit KB of unreclaimed garbage per night, so a
"fail above 100 MiB of excess" rule is thousands of nights from firing. Counting hide markers measures the
artefact directly and fires immediately.

## The bucket name is global to all of Backblaze, not to your account

Pick `<project>-backups` and it will eventually be refused, because B2 bucket names are unique across every
Backblaze customer. Common nouns are already taken by strangers.

The refusal is confusing rather than obvious, because the two API calls disagree and both answers are true:

```
b2_list_buckets  {"bucketName": "scheduler-backups"}  -> {"buckets": []}        # not on YOUR account
b2_create_bucket {"bucketName": "scheduler-backups"}  -> duplicate_bucket_name  # taken on SOMEONE's
```

A provisioning script that pre-checks with a filtered list therefore reports the name as free and then fails
creating it. **`b2_create_bucket` is the authoritative answer; the list only ever describes your own account.**
Nothing you can call will say who holds the name, so there is no diagnosis to pursue — pick another name.

Prefix the owner rather than mangling the project: `sava-scheduler-backups` stays globally distinctive and
still sorts and reads as that project's bucket. Expect a convention like `<project>-backups` to acquire
exceptions over time and keep the exceptions written down, since the bucket name is baked into
`RESTIC_REPOSITORY`, into the key's scope and into every runbook that quotes either. Measured 2026-10-08, on an
account whose four existing `<project>-backups` buckets had simply been lucky.

## The application key

A **master** application key cannot be used at all:

> You cannot use your master application key with the S3-Compatible API.

It fails as a credential error, so it presents as a wrong password rather than a wrong *kind* of credential.
The master key's ID is really an account ID, which is the giveaway — and a cheap pre-flight that never prints
the value:

```bash
n=$(printf %s "$KEY_ID" | wc -c)     # 25 => regular application key (account id + 13)
                                     # 12 => the master key, will not work with S3
```

Three more things to get right at creation time, each failing late and confusingly:

| Setting | Why |
|---|---|
| **Read and Write** | `forget --prune` deletes. A read-only key fails only at the prune step — months in, after every earlier run passed. |
| **Allow List All Bucket Names** | Without it S3 `ListBuckets` is refused; clients that call it during init fail with a bare 403 naming neither bucket nor capability. |
| **No expiry** | A key with a duration expires silently, long after anyone remembers the timer exists. |

Copy the secret immediately — Backblaze shows it exactly once. The **S3 endpoint is displayed in that same
box**, which is the easiest place to capture the region.

Also: buckets and application keys created before **2020-05-04** are not S3-compatible at all and must be
recreated. Only relevant to old accounts, but it presents as an inexplicable auth failure.

### The master key is useless for S3 and necessary for provisioning

Both halves are true at once, which is why the "cannot be used at all" rule above needs a companion. The
master key cannot authenticate to the **S3** endpoint — but over B2's **native** API it is the only
credential that can create the per-project keys, so it is what makes provisioning scriptable instead of a
console trip per project.

- **Its keyID is the account ID.** There is no separate id to store; `b2_authorize_account` takes
  `Basic base64(<accountId>:<masterKey>)`. That is also the 12-vs-25 character tell in the pre-flight under "The application key".
- **`writeKeys` is not grantable through the console's key form.** A console-created "All buckets / Read and
  Write" key does carry `writeBuckets`, so it can create *buckets* — but not `writeKeys`, `deleteKeys` or
  `listKeys`. Minting a bucket-scoped key with `b2_create_key` therefore requires the master key. (Measured:
  two ordinary per-bucket keys on one account both listed `writeBuckets` and neither listed `writeKeys`.)
- **Regenerating it invalidates only the master secret.** Every application key keeps working — verified by
  regenerating and then re-authenticating three existing bucket-scoped keys, while the previous master secret
  went to HTTP 401. So a leaked master key is cheap to rotate, and rotation is the right move rather than a
  reason to avoid holding one.
- **`b2_create_bucket` takes `lifecycleRules` inline**, so the rule the lifecycle section calls mandatory can be
  set at creation rather than remembered afterwards.
- **Amending that rule later needs the master key too**, which is the half "set it at creation" leaves
  implicit. A project's bucket-scoped key is minted with file capabilities only, so `b2_update_bucket` is
  closed to it and the box that owns the backup cannot repair its own bucket's rule. Measured 2026-10-06
  while adding `daysFromStartingToCancelingUnfinishedLargeFiles` to a bucket that already existed: the key
  in that box's `backup.env` listed `listBuckets, listAllBucketNames, listFiles, readFiles, shareFiles,
  writeFiles, deleteFiles` and no `writeBuckets`, and the amendment had to run from a workstation under the
  master key. Not a contradiction of the `writeKeys` console-key note — that one describes an "All buckets / Read
  and Write" key, which is a different credential from the scoped one this pattern puts on the box.
- **`b2_update_bucket` replaces the rules array wholesale.** Read the bucket first, amend the array you got
  back, and send all of it — a field omitted from the request is a field removed from the bucket. Pass
  `ifRevisionIs` with the `revision` that read returned, so a concurrent change fails the call instead of
  being silently overwritten.

- **It is also the only credential that can audit across buckets**, which the "necessary for provisioning"
  heading undersells. A per-project key carries `bucketName` in `apiInfo.storageApi`, and B2 shows it no
  other bucket at all — `b2_list_buckets` with a neighbour's name returns an empty list rather than an
  error, which reads as "that bucket has no rules" if the caller is not expecting it. So a question of the
  form "do all my buckets still have the right lifecycle rule?" cannot be answered from any one project's
  box; it is one master-key call that returns every bucket. Measured 2026-10-07 reading three tenants'
  rules in a single loop, after the same read from one tenant's own key had seen only its own bucket.

Give each project its own bucket and its own key scoped to it, with file capabilities only and no
bucket-management rights — then a compromise of one project's box cannot read, reconfigure or delete another
project's history. Keep the master key in the secret manager, not on any box it provisions for.

## The endpoint is region-specific, and the region is a property of the account

`s3.<region>.backblazeb2.com` — e.g. `us-west-001`. A B2 account lives in exactly one region and cannot hold
buckets outside it, so this is not a per-bucket choice and every bucket on one account shares it. A guessed
region produces a repository URL that **authenticates and then finds nothing**, which reads like an empty
repo rather than a wrong address.

## Do not enable bucket encryption, and never Object Lock

- **Encryption is redundant.** restic encrypts contents *and* metadata client-side before upload — AES-256
  with Poly1305 authentication, key derived from `RESTIC_PASSWORD` via scrypt. Filenames, sizes and directory
  structure are all ciphertext. Someone with full account access sees opaque blobs. Keep the passphrase in a
  secret manager rather than on the machine being backed up; that, not the bucket setting, is the encryption
  that protects anything.
- **SSE-B2** (Backblaze-managed keys) is transparent to restic and free, so it is harmless if you want it. It
  helps only against a physically stolen drive and does nothing against anyone holding the credentials.
- **SSE-C** (customer-managed keys) is not usable — restic's S3 backend cannot supply a per-request key.
- **Object Lock must stay off.** It makes objects undeletable for the retention window, and the retention
  policy must delete. Enabling it converts a working backup into one that fails every night from the first
  prune onward.

## Getting the credentials onto the box: render from a workstation, not on it

The systemd unit reads an `EnvironmentFile` holding `RESTIC_REPOSITORY`, `RESTIC_PASSWORD`, the two AWS-named
B2 slots and whatever the dump needs. Since the passphrase lives in a secret manager rather than on the
machine being backed up, that file has to be rendered from it — and the obvious runbook line renders it
**on the box**:

```
for k in ...; do echo "$k=$(doppler secrets get "$k" ... --plain)"; done > /etc/app/backup.env && chmod 600 ...
```

Two defects, and both hide until a rebuild.

**The box may not have the secret-manager CLI at all.** A hardened VPS often has no `doppler` binary, so the
loop cannot run where it is documented to run. Nobody notices because the file was created by hand the first
time and has been correct ever since: the method that worked is not the one written down. It surfaces during
a rebuild, which is the worst moment — the `EnvironmentFile` is missing or empty, so the unit loads, the timer
arms, `systemctl status` reads clean, and every fire dies unauthenticated. Render from a workstation instead
and let the values cross the ssh pipe, where they also stay out of both shells' history:

```
for k in RESTIC_REPOSITORY RESTIC_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY MONGODB_URI; do
  printf '%s=%s\n' "$k" "$(doppler secrets get "$k" -p <project> -c <config> --plain)"
done | ssh root@<host> 'umask 077; mkdir -p /etc/app && cat > /etc/app/backup.env'
```

**Read the config off the project; do not derive it from the naming rule.** Which config holds an app's
values depends on the project's vintage, and the two cases fail in opposite directions. Where apps share a
project and take a config each (`prd_<app>`), the root `prd` is kept permanently empty, so `-c prd` renders
a file of *blank* values — the unit loads it without complaint and the failure surfaces only as a backup
that dies unauthenticated. Where an app still has a project to itself, that same root `prd` is exactly where
its values live and `-c prd` is correct. `doppler configs -p <project>` settles it in one command, and it is
worth the command: a root full of live values and an empty one are indistinguishable from the rule alone.

**`chmod 600` after the redirect is a repair, not a guard.** Root's umask is 022, so the shell creates the
file 0644 and the passphrase sits world-readable until the chmod runs — a window rather than a state, which
is why it reads as correct in review and survives on a box shared with other tenants. Setting `umask 077`
before the write closes it instead.

Worth testing the loop with a stub in place of the secret CLI (`printf 'value-of-%s\n'`) and checking the
resulting mode: it verifies the quoting and the ordering without putting a real passphrase anywhere.

## The ExecStart script's mode is recorded in git, not in your working tree

When the box deploys by cloning the repo, the **git index** is what travels. A script that is `chmod +x`
locally but committed 100644 arrives non-executable and the unit dies `203/EXEC` on every fire —
indistinguishable from an ExecStart pointing at the wrong path, and invisible to any check that asks the
filesystem, because locally the bit really is set. Assert on `git ls-files -s <path>` returning `100755`;
repair with `git update-index --chmod=+x <path>`.

## Verifying a restore, as opposed to declaring one

Two ways a drill can look like it passed without proving anything.

**A dry run reporting zero is indistinguishable from an empty archive.** `mongorestore --dryRun` ends with
`0 document(s) restored successfully`, which is correct for a dry run and identical to what an empty dump
would print. It proves the archive *parses*, nothing more.

Restore into a scratch namespace and count the documents back out:

```bash
mongorestore --uri "$URI" --archive --gzip --nsFrom="app.*" --nsTo="drill.*" < dump.archive.gz
mongosh "$URI" --quiet --eval '
  const d = db.getSiblingDB("drill");
  d.getCollectionNames().sort().forEach(c => print(c + ": " + d[c].countDocuments()));'
# ...then drop the scratch database
```

That also proves the indexes came across, which a document count alone does not — worth checking explicitly
when a unique index is what enforces a domain rule.

**`--dryRun` still needs `--uri` against an authenticated server.** mongorestore asks for `buildInfo` before
it parses anything, so an unauthenticated connection dies at the handshake:

```
error getting server version: error getting buildInfo: (Unauthorized) Command buildInfo requires authentication
```

A runbook that prints a `--dryRun` line without `--uri` — while the swap-in line beneath it has one — makes
the single command meant to *verify* a restore the only one that cannot run. Found by executing the drill
rather than reading it.

## Staggering against a co-tenant

Two restic runs against the same upstream on one small box contend for CPU and bandwidth. If a neighbouring
project already backs up at some hour, offset by enough to clear it (40 minutes was ample for a few-MB
repository) and say why in the timer file, or someone will later "tidy" the two onto the same schedule.

## Pin `--host`: it is the other half of the retention key

The `forget` section treats the *path* half of `(hostname, paths)`. The hostname half is just as capable of
splitting a retention group, and it moves for reasons nothing in the backup config can see: a machine
rename, a corporate domain suffix appearing, a container picking up a random hostname, or the same
repository written from two hosts that were meant to be one logical source.

Pass it explicitly on every backup and the grouping key stops depending on the environment:

```bash
restic backup --host <stable-name> --tag <purpose> /fixed/staging/path
```

Cheap now, and it removes a silent no-op that only shows up as a storage bill months later. The same
one-line group assertion quoted above catches it either way — run it after the first two snapshots.

## Verifying a *filesystem* restore

The database drill in "Verifying a restore, as opposed to declaring one" counts documents back out. The filesystem equivalent is a whole-tree byte
comparison, and it is both stronger and cheaper than a spot check — seconds on a few hundred MB:

```bash
restic restore <snapshot-id> --target /tmp/restore-drill
diff -rq /original/path /tmp/restore-drill/original/path && echo IDENTICAL
```

Two traps, both of which make a passing drill mean nothing:

- **The restore lands under the source's full original path inside the target**, not directly in it —
  `/tmp/restore-drill/original/path/...`. Counting files in the target root returns 0 and reads as a
  failed restore; worse, a `diff` against the wrong directory can trivially "pass" on two empty sets.
- **A file count alone does not catch truncation.** `diff -rq` over the whole tree does, and it is what
  turns "a restore ran" into "the restore is correct". Follow it with a `sha256` on the single largest
  file if you want a second, independent statement.

Never reach for a `--dry-run` in a verification: for the same reason `mongorestore --dryRun` is useless
in the database drill, it reports zero identically for an empty archive, so it cannot distinguish success from never-ran.

## The workstation shape: no systemd, and the credential flow inverts

The server sections of this file assume a Linux box with systemd and no secret-manager CLI. Backing up a *workstation*
(laptop or desktop) changes two halves and leaves the rest intact.

**What ports unchanged:** the whole B2 and restic half — bucket per project, bucket-scoped key with file
capabilities only, the lifecycle rule set at creation, `--host`/fixed-path grouping, exit 3, and the
restore drill. None of it is a property of Linux.

**What does not port:** `.service`/`.timer`, `OnCalendar`, `Persistent`, `systemctl enable --now`, and
staggering against co-tenants — a workstation has no neighbours contending for the same cores. Scheduling
becomes launchd (macOS) or Task Scheduler (Windows), and a non-zero exit needs a new failure surface,
because neither tells anyone: systemd's `OnFailure` mail path has no equivalent.

**The credential flow inverts.** Rendering an `EnvironmentFile` over an ssh pipe exists because the server
deliberately has no secret-manager CLI. A workstation has one, so read at run time and never create the
artefact at all:

```bash
doppler run -p <project> -c <config> --command \
  'RESTIC_REPOSITORY="$RESTIC_REPOSITORY_THIS_MACHINE" restic snapshots'
```

The value is expanded inside the subshell, so it never reaches the terminal or shell history — the same
property the rendered file was for, with nothing left on disk to leak or go stale.

**That command does not port to Windows.** `doppler run --command` hands the string to **cmd.exe**, which
has no `VAR=value cmd` prefix syntax and parses it as a command name:

```
'RESTIC_REPOSITORY' is not recognized as an internal or external command
```

Correct on macOS/Linux, silently wrong there. The portable shape is to invoke a script and put the
assignment inside it, which keeps the value out of the terminal just as well:

```bash
doppler run -p <project> -c <config> --command 'bash <script>.sh'
# inside the script:  export RESTIC_REPOSITORY="$RESTIC_REPOSITORY_THIS_MACHINE"
```

**Rehearse on the replaceable copy first.** When the same procedure must run against both a re-creatable
source and an irreplaceable one, run the re-creatable one first even if the irreplaceable one is more
urgent. A first run is where the recipe is wrong, and it is worth being wrong where a mistake costs a
re-run. Doing this surfaced three defects in a written procedure — a missing `--host`, the restore path
shape, and the cmd.exe issue above — before any of them touched the copy that mattered.

## Running restic on a Windows workstation

The B2 half of this document ports unchanged — same S3 endpoint, same lifecycle rule, same `forget`
grouping, same exit 3. The *delivery* half does not: there is no systemd, so the timer, the
`EnvironmentFile` and the `TimeoutStartSec` guard all need Windows equivalents, and one of them has a
non-obvious failure. See the `windows-scheduled-tasks-nonadmin` learning for those.

**`doppler run --command` hands its string to `cmd.exe`, not to a POSIX shell.** So the form that works on
macOS and Linux fails here, and fails in a way that reads like a missing binary rather than a shell
mismatch:

```bash
# works on macOS/Linux, FAILS on Windows:
doppler run -p <proj> -c <config> --command \
  'RESTIC_REPOSITORY="$RESTIC_REPOSITORY_HOSTA" restic snapshots'
# -> 'RESTIC_REPOSITORY' is not recognized as an internal or external command
```

The inline `VAR=value cmd` prefix is shell syntax; `cmd.exe` parses it as a command name. Put the
assignment inside a script and invoke that instead:

```bash
doppler run -p <proj> -c <config> --command 'bash bin/backup.sh'
# with `export RESTIC_REPOSITORY="$RESTIC_REPOSITORY_HOSTA"` as the script's first real line
```

This also preserves the property the inline form was chosen for: the repository URL and password are
expanded inside the subprocess and never appear in a command line, a task definition, or shell history.

**Both `restic` and `doppler` install from winget as App Execution Aliases** — 0-byte reparse points under
`…\WinGet\Links`. Git Bash follows them, so they work interactively and can be trusted in a shell. Do not
trust them from a scheduled context: resolve the real binary under `…\WinGet\Packages\<id>\` and fail
loudly if it is absent, rather than letting a missing alias look like a missing tool.

**Retention is worth almost nothing on an append-only source, and the numbers say so.** For a corpus that
only ever grows, an old snapshot shares nearly every chunk with the newest, so forgetting it reclaims close
to nothing. Measured on one such repository: 7 snapshots of a 754 MiB tree occupied 339 MiB in total — 5.13
GiB logical, deduplicated to 757 MiB unique, compressed 2.23x. The argument for a retention policy there is
a readable snapshot list, not disk space, so prefer a generous policy and run `--prune` weekly rather than
per-run. Pin the snapshot whose restore you actually verified with `--keep-tag`, so a policy change cannot
age out the one you have evidence for.
