# Previewing a gmailctl change on a copy of the config

To see what an edit would do to Gmail without touching the live config folder, copy `config.jsonnet` and every file
it imports into a scratch folder, edit the copy, and run `gmailctl diff` **from inside that folder**:

```bash
cd <scratch> && gmailctl --config . diff --color=never
```

Running it from the live folder with `--config <scratch>` prints an empty diff that reads as "this edit changes
nothing". Measured 2026-12-29 with a config that reads its rules through `importstr 'rules.json'`: the edit was in the
copied `rules.json`, the command run from the live folder reported no difference, and the same command run from the
scratch folder showed the filter being removed.

An import is resolved against the current directory, not against the folder `--config` names. With the imported file
deleted from the scratch folder, the command run from the live folder still exited 0 with an empty diff, because it
read the live folder's copy; run from the scratch folder it failed on the missing import.

The `diff` command still needs Gmail credentials, so where they come from a folder-scoped source, name that source
explicitly: the scratch folder has no binding of its own.

## Seeing the Gmail query a rule becomes

Running `gmailctl --config . debug` prints a `# Search:` line above each rule, the query Gmail would run. It needs no
credentials and no network, so it works on a scratch config with only the rule in question, and the printed query can
be pasted into Gmail's search to count what the rule would have matched.

The same output shows how quotes are added. Measured 2026-12-29: `has: 'two words'` renders as `"two words"`, while a
single word such as `has: 'macos-latest'` renders bare. A value that already carries quotes, `has: '"two words"'`,
renders with that one pair, so quoting a phrase in the config is safe for one word and for several.
