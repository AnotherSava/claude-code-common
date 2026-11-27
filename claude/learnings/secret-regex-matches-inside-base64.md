# Secret-shaped regexes match inside base64 blobs

Bound every fixed-length secret pattern on both sides before trusting its hit count. A prefix-plus-length regex such as `AIza[0-9A-Za-z_-]{35}` or `AKIA[0-9A-Z]{16}` has no anchor of its own, so it matches any run of base64 that happens to contain the prefix. Large base64 fields make that likely: across a few thousand Claude Code session files the unbounded Google-key pattern found 15 distinct values, and 13 were slices of thinking-block `signature` fields, image `data` fields and encoded tool output.

The fix is a lookbehind and lookahead over the token's own alphabet plus the base64 extras:

```python
re.compile(r"(?<![0-9A-Za-z+/_-])AIza[0-9A-Za-z_-]{35}(?![0-9A-Za-z+/_-])")
```

A real key in a URL query (`?key=…&`), a quoted config value or a JSON string still matches, because `=`, `&`, quotes and whitespace sit outside that class. The trailing bound only works on fixed-length patterns: on an open-ended `{24,}` pattern the greedy quantifier already consumes the following characters, so only the leading bound does anything.

## Sorting the hits that survive

A key-shaped string the scan finds is not necessarily anyone's secret. Before treating one as a leak, classify it locally without calling the issuing service:

- **Google keys in a page's HTML** (`maps.googleapis.com/...?key=`, a `places_key` in a site's inline config) are browser-side keys the site ships to every visitor, restricted by referrer. One scraped from a third-party page is that site's, not the user's.
- **JWTs** carry their own expiry. Decode the payload segment (base64url, padded) and read `iss`, `aud` and `exp`: GitHub's signed-URL tokens (`aud` of `raw.githubusercontent.com` or `release-assets.githubusercontent.com`) live for minutes, and a token from a `localhost` issuer dies with that dev server.
- **An AWS key ID in a presigned S3 URL** (`X-Amz-Credential=`) is an access-key ID, which is not secret on its own; the signature beside it expires.
- **Documentation examples** such as the AWS key ending in `EXAMPLE` recur in any corpus that quotes vendor docs.

Print only a masked form and a hash prefix of each value while sorting, and scrub long tokens out of any surrounding context you print, since the context of one secret often holds another.
