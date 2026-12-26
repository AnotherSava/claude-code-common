# Tests that commit and push to a throwaway remote

A test suite that exercises a script's `git commit` and `git push` against a temporary bare repo runs into the
machine's own git configuration, because a throwaway repo still reads the global config.

## The global pre-push hook refuses unsigned commits

This machine sets `core.hooksPath` globally to `~/.git-hooks/`, so its pre-push hook runs even when the push goes
to a bare repo in a temp folder. The hook is the dotfiles repo's `git/hooks/pre-push`, whose header lists every
check it makes; the one a test suite trips is the signature check, which rejects any commit that is not
GPG-signed:

```
REJECTED [7403ccd]: not GPG-signed (status: N)
Push blocked: 1 commit(s) failed validation.
```

So leave `commit.gpgsign` and the identity at their global values in the test repos: setting
`commit.gpgsign=false` (the usual hermetic-test move) makes every push in the suite fail. Pointing the test repo's
`core.hooksPath` at an empty folder would also pass, but it switches off a safety hook to make a test green;
signing with the real key costs nothing. Measured 2026-12-24 on Windows, in the gmailctl config repo's
`add_filter.py` tests.

## Whether unattended signing can prompt

A script that commits with nobody at the keyboard (a server-triggered job) stalls on a pinentry window if the
signing key has a passphrase and the agent's cache has expired. A successful `gpg --batch --pinentry-mode error -s`
proves nothing, since a cached passphrase passes it too. Ask the agent instead:

```bash
K=$(git config user.signingkey)
gpg --with-keygrip --list-secret-keys "$K" | awk '/Keygrip/ {print $3}' |
  while read g; do gpg-connect-agent "keyinfo $g" /bye; done
```

Each line reads `S KEYINFO <keygrip> <type> <serialno> <idstr> <cached> <protection> …`. In the protection field `C`
is clear (no passphrase, so signing never prompts) and `P` is passphrase-protected. The pipeline lists every key
under the signing key, an encryption-only subkey included, and only a key that signs decides whether signing
prompts. Measured 2026-12-24 on this Windows machine: the two keys it lists, the primary key that signs and an
encryption-only subkey, both read `C`.
