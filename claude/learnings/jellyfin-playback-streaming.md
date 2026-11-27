# Jellyfin API — streaming a film into your own browser player

How to negotiate, stream, subtitle and tear down Jellyfin playback from a third-party web app, instead of deep-linking
to Jellyfin's own web client. Verified live against **Jellyfin 10.11.11**. The companion file
`jellyfin-watch-state-api.md` covers reading a library and writing played state; this one is only about playback.

## Auth: migrate off X-Emby-Token now

Send `Authorization: MediaBrowser Token="<key>", Client="…", Device="…", DeviceId="…", Version="…"`.

- 10.11 added an `EnableLegacyAuthorization` switch; **10.12 defaults it off**, ~10.13 removes the legacy methods
  entirely. Legacy set: `X-Emby-Token`, `X-MediaBrowser-Token`, `X-Emby-Authorization`, `api_key=`. Survivors: the
  `MediaBrowser` header and the `ApiKey=` query param (capital A, capital K).
- Only `Token` is actually validated. Verified: a stale `Version`, an omitted `Version`, extra unknown fields,
  reordered fields, a different `Client`/`Device`/`DeviceId`, even a fully unquoted header — all return 200. Only a
  bad or absent token gives 401. So drift between two copies of the header cannot 401 anything.
- **Under a server API key, Jellyfin overwrites the identity fields** with its own defaults (`Client` = the API key's
  name, `DeviceId` = the server's SystemId), so every API-key caller collapses into one session and you cannot brand
  yourself in Dashboard → Devices.
- **But the DeviceId you send still reaches the transcode job.** It comes back stamped on the `TranscodingUrl`, and
  that is what teardown matches on. Send a stable per-browser id, or two viewers share one job and each other's stop.

## PlaybackInfo: always send a real DeviceProfile

`POST /Items/{itemId}/PlaybackInfo?userId=…` with a body of `{UserId, DeviceProfile, MaxStreamingBitrate,
StartTimeTicks, AudioStreamIndex, EnableDirectPlay, EnableDirectStream, EnableTranscoding, AllowVideoStreamCopy,
AllowAudioStreamCopy, AutoOpenLiveStream}`.

- **Without a profile it claims `SupportsDirectPlay: true` for everything** — including files the browser cannot
  decode. The profile is what makes the answer meaningful.
- Response: `MediaSources[]` with `SupportsDirectPlay/DirectStream/Transcoding`, `TranscodingUrl`,
  `TranscodingSubProtocol` (`hls` | `http`), `Container`, `ETag`, `RunTimeTicks`, `MediaStreams`, plus a
  `PlaySessionId`. There is **no `DirectStreamUrl` field** — build the direct URL yourself.
- `MaxStreamingBitrate` on the request **overrides** the profile's own value (verified: profile 8 Mbps + override
  20 Mbps negotiates at 20). Don't maintain both knobs.
- Changing the audio track is a **re-negotiation**, not a player setting: re-POST with `AudioStreamIndex`, get a new
  `PlaySessionId` and URL, reload, seek back. The master playlist is single-variant with no `EXT-X-MEDIA`, so hls.js
  exposes no alternate audio to switch between. **But see the next section — the index alone does nothing.**

### `AudioStreamIndex` is ignored unless `MediaSourceId` comes with it

The index on its own is **silently dropped**: 200, a valid stream, and the file's default track every time. The
picker moves and the sound doesn't. Verified on a 4-track episode, asking for each track in turn:

```
                                          DefaultAudioStreamIndex   AudioStreamIndex in TranscodingUrl
no request                                          1                            1
body  AudioStreamIndex=3                            1                            1   ← dropped
query audioStreamIndex=3                            1                            1   ← dropped
body  AudioStreamIndex=3 + MediaSourceId            3                            3   ✓
query audioStreamIndex=3 + mediaSourceId            3                            3   ✓
```

Placement is irrelevant — body and query behave identically — the **pairing** is what matters. Unnamed, the request
is about the *item*, and an item has no audio tracks; its media sources do. Take `MediaSourceId` from
`MediaSources[].Id` of the first negotiation and hand it back with every re-negotiation. Expect the same of
`SubtitleStreamIndex`.

Make the two inseparable in your own wrapper — one `audio?: {streamIndex, mediaSourceId}` option rather than two
independent optional parameters. There is no error to catch here, so a caller that forgets the source gets a
plausible stream and a bug nobody notices until they listen.

### Never advertise Matroska for direct play

Chrome answers `canPlayType('video/x-matroska; codecs="avc1.640028, mp4a.40.2"')` = `"probably"` and then **stalls at
0 ms**: `loadstart`, then `stalled`, `readyState` 0, and **no error event ever fires**. Jellyfin's own web client
hard-codes the same exclusion for Chrome. Keep `mkv` out of `DirectPlayProfiles` whatever the browser claims; those
files go down the HLS path, where the video is usually stream-copied and only the audio is re-encoded.

The practical blocker for a typical library is rarely the video codec — it's the container plus AC-3/E-AC-3/DTS
audio, which no desktop browser decodes (Chromium has the code behind a Dolby build flag that ships off).

### HEVC in `TranscodingProfiles` decides copy vs re-encode

Probe the machine (`MediaSource.isTypeSupported('video/mp4; codecs="hvc1.1.6.L93.B0"')`) and include `hevc` in the
transcoding profile's `VideoCodec` when supported. Verified on a 10-bit HEVC film:

```
hevc absent  → TranscodeReasons=ContainerNotSupported,VideoCodecNotSupported,AudioChannelsNotSupported
hevc present → TranscodeReasons=ContainerNotSupported,AudioChannelsNotSupported
```

`VideoCodecNotSupported` disappearing is the difference between a remux and a full software x264 encode. HEVC is
hardware-gated with no software fallback in Chrome, so it is a property of the GPU/driver — probe per device, never
cache the answer server-side.

## Use TranscodingUrl verbatim

The server builds it, quirks included: lowercase `/videos/`, the **dashed-GUID** form of the item id, a leading `?&`
(empty first parameter), unencoded commas in codec lists, and keys like `h264-level`. Re-serialising through
`URLSearchParams` "fixes" those and breaks playback. Strip parameters by splitting on `&` and rejoining.

Item ids need normalising for comparison: the API returns **32-hex** ids, every playback URL uses the **dashed GUID**
of the same id.

Two other shapes:
- Direct play: `/Videos/{itemId}/stream.{container}?Static=true&mediaSourceId=…&Tag={ETag}` — honours HTTP Range
  (206 + `Content-Range`), so real seeking.
- Progressive transcode (`stream.mp4` without `static`) returns **`Accept-Ranges: none`** and chunked encoding —
  playable but **unseekable**. Only the HLS path gives a working scrubber.

`GET /Videos/{id}/stream` is declared `[AllowAnonymous]` in the 10.11 spec — verified 206 with no credentials at all.
Anyone who can reach the host can download any item by GUID. Treat that as an upstream gap you tolerate, not a
contract; `master.m3u8` correctly 401s without a token.

## The token only lands in playlists if your request used a query token

This one decides whether you need a playlist rewriter. Jellyfin propagates **whichever auth mechanism the request
used** into the child URLs it generates:

| request auth | tokens inside a 2-hour film's media playlist |
|---|---|
| `?ApiKey=…` query param | **835** |
| `Authorization: MediaBrowser` header | **0** |

So a proxy that authenticates by header gets clean manifests for free. What *does* always arrive with a token baked
in is `MediaSources[].TranscodingUrl` and every subtitle `DeliveryUrl` — strip those yourself.

## Subtitles

- `MediaStreams[]` with `DeliveryMethod: "External"` carry a ready-made `DeliveryUrl`; swap the extension to `.vtt`
  and the server converts server-side (`text/vtt`, no auth needed, ~5 ms). Render as plain `<track>`.
- `DeliveryMethod: "Encode"` means burn-in — image formats (PGSSUB/DVDSUB/VOBSUB) can never be anything else, and
  Jellyfin also refuses ASS→VTT.
- **The burn-in trap.** `SubtitleProfiles` in your DeviceProfile constrains how a track may be *delivered*, **not
  which track the server selects**. If the user's default subtitle is unconvertible, Jellyfin picks it anyway and
  resolves the conflict by burning it in — the `TranscodingUrl` comes back with
  `SubtitleStreamIndex=N&SubtitleMethod=Encode`, and a stream that would have been `-codec:v:0 copy` becomes
  `libx264 … -vf "…,subtitles=…"`. On a box without hardware acceleration the first segment may never arrive.
  **Fix: drop `SubtitleStreamIndex` and `SubtitleMethod` from the URL when `SubtitleMethod=Encode`.** Verified — the
  same title then logs `DirectStream` with `-codec:v:0 copy` and a first segment in ~0.2 s.
  Passing `SubtitleStreamIndex: -1` in the body **or** the query does **not** work. Declaring `ass` as `External`
  also clears the burn-in, but the track then arrives as `Stream.ass`, which no browser renders.
- `DefaultSubtitleStreamIndex` can name a track absent from your side-loadable list (because it's `Encode`-only) —
  a naive `find(s => s.index === defaultSubtitleIndex)` returns undefined.

## Which track is "default" is a per-USER setting — there is none per item

Verified against 10.11.11 by reading the server's own spec (`/api-docs/openapi.json`; `/openapi.json` 404s). Nothing
sets a default audio or subtitle track on a movie or show: `UserItemDataDto` carries only `PlaybackPositionTicks`,
`PlayCount`, `Played`, `IsFavorite`, `Rating`; the per-item subtitle endpoints fetch or download files; and
`POST /Items/{itemId}` takes a `BaseItemDto` whose only track-related fields (`HasSubtitles`, `MediaStreams`,
`Audio`) are read-only reflections of the file. The `IsDefault` flag is the container's own disposition.

What exists is one global preference per user — `POST /Users/Configuration?userId=<id>`:

| field | |
|---|---|
| `AudioLanguagePreference` | one language, ISO 639-2 (`"eng"`) |
| `SubtitleLanguagePreference` | one language |
| `SubtitleMode` | `Default` / `Always` / `OnlyForced` / `None` / `Smart` |
| `PlayDefaultAudioTrack` | bool |
| `RememberAudioSelections`, `RememberSubtitleSelections` | bool |

Two traps:

- **`PlayDefaultAudioTrack: true` makes `AudioLanguagePreference` inert.** It is the UI's "play default audio track
  regardless of language". Set it false, or the language preference does nothing at all.
- **The endpoint replaces the whole object.** Read the user's current `Configuration` from `GET /Users`, spread it,
  and post it back with only your fields changed — otherwise every other setting silently resets.

These feed `DefaultAudioStreamIndex` / `DefaultSubtitleStreamIndex` in the PlaybackInfo response, which is why they
matter to a client that picks its own tracks: with the preference set, the server's FIRST answer is already the one
you want, so there is no second negotiation. Measured on a library of English films carrying Russian dubs (the dub
flagged default in the file): items needing a second `PlaybackInfo` fell from **437 to 10**. The residue is the real
limit of the mechanism — one global language cannot express "whatever this title's original language is", so a
client that wants the original still has to retune for foreign-language titles.

## HLS shape and seeking

- `master.m3u8` is a tiny variant index (~700 B) pointing at a relative `main.m3u8`.
- `main.m3u8` is a **complete VOD playlist with `EXT-X-ENDLIST`, generated instantly** from `RunTimeTicks` — ffmpeg
  has not started yet. The player sees full duration and a seekable range immediately.
- `segmentContainer=mp4` → fMP4/CMAF (`EXT-X-VERSION:7` + `EXT-X-MAP` init segment at index `-1`); `ts` → MPEG-TS.
- **Seeking is just requesting a different segment index.** `startTimeTicks` does **not** shift the playlist —
  verified byte-identical with and without it. Set `video.currentTime`; Jellyfin repositions ffmpeg. Cold seek TTFB
  ~0.5 s, then ~0.1 s; already-written segments persist on disk and re-serve in ~0.2 s.
- Omitting `audioCodec` from a hand-built URL makes the server infer it from the path extension and emit
  `AudioCodec=m3u8` — a video-only stream. Another reason to use the server's URL as-is.

## A resumed play starts the encoder TWICE — unless you ask for the resume segment first

`DynamicHlsController.GetDynamicSegment` treats the fMP4 init segment (`/hls1/main/-1.mp4`) as `segmentId = 0` with
`startTranscoding = true`, unconditionally. hls.js must fetch that init segment before any media fragment — it is the
playlist's `EXT-X-MAP` — so a resumed play starts ffmpeg at offset zero whatever the client's `startPosition` says,
and the first real fragment request then kills that job and relaunches at the offset. Two encoder start-ups in
series on the path to the first frame. Measured across 44 resume pairs in three days of one server's logs:

- The two jobs **never overlap**. The segment handler runs its kill inside `using (await
  _transcodeManager.LockAsync(playlistPath))` and `TranscodingJob.Stop()` blocks on `process.WaitForExit(5000)`, so
  the replacement cannot launch until the old process is gone — `FFmpeg exited with code 0` precedes the second
  `"ffmpeg" …` line by 1–13 ms, without exception. The cost is serialized latency, never contention.
- Median 568 ms between the two launches, of which 200–350 ms is pure wait for the first process to die.
- The abandoned job's output is not swept at handover — the kill predicate is `p => false` — so its segments
  (11–12 MiB of NVENC output in the measured cases) survive under the shared playlist prefix until the session's own
  teardown.

The fix is to ask for the resume segment BEFORE letting the init segment load: a one-byte `Range` request on the
fragment containing the resume point. It is the asking that starts the encoder, not the reading, so the single job
that comes up is already at the right offset and the init file is then served off its output. Take the fragment from
the parsed playlist rather than computing `seconds / segmentLength` — segments are keyframe-aligned and not uniform
— and aim at or BEFORE the resume point: a job running at segment 77 relaunches if you ask for 76, and costs nothing
if you ask for 78.

Reading the logs for any of this: `FFmpeg.Transcode-*.log` ends with `[q] command received. Exiting.` followed by
ffmpeg's final `Lsize=` summary, which it prints only on a normal exit. A log's mtime does not prove the process
died; that pair of lines does.

## Teardown is not optional

`DELETE /Videos/ActiveEncodings?deviceId=…&playSessionId=…` (both required; missing `playSessionId` → 400).

- Returns **204 for ids that never existed** and for repeat calls, so success proves nothing — verify via
  `GET /Sessions` and its `TranscodingInfo`.
- With `EnableThrottling` and `EnableSegmentDeletion` both off (the default), **nothing paces ffmpeg to the player**:
  one Play click writes the entire remuxed film to the transcode cache within a minute or two (measured 2.4 GB in
  40 s; 48 segments within 2.5 s of the first segment request). Every abandoned play that misses teardown leaves a
  film-sized directory behind. A successful teardown removes that job's own segments.
- **The sweep is tied to the KILL, not to the job ending.** A job stopped with a `q` — by teardown, by a seek outside
  its range, by the inactivity kill timer — logs `Deleting partial stream file(s)` and leaves nothing behind. A job
  that exits on its own gets neither line and its segments stay: one such play left 143 files / 785 MiB on disk with
  no ffmpeg process alive.
- Call it from `pagehide` with `fetch(…, {keepalive: true})` — a Server Action cannot be sent that way, which is why
  teardown wants to be a plain route.
- `POST /Sessions/Playing/Ping?playSessionId=` keeps a job from being reaped during a long pause.

## Proxying it through your own origin

Serving media from your own app rather than the media server buys three things at once: the credential never reaches
the browser, a plain-HTTP server on a private address stops being blocked as mixed content on an https page, and
there is no CORS to arrange (Jellyfin's default `CorsHosts` is `["*"]`, but a literal `*` also forbids credentialed
requests).

- **Child URLs inside a playlist are relative** (`main.m3u8?…`, `hls1/main/0.mp4?…`). Mirror the upstream path shape
  under your proxy and they resolve back through it with **zero rewriting**.
- **If you rewrite a playlist body, recompute `Content-Length`.** Stripping tokens shortened one real playlist by
  33,400 bytes; forwarding the upstream length makes the player hang waiting for bytes that never arrive. Also don't
  forward `Content-Encoding` — undici has already decompressed.
- Forward the inbound `Range` header and the request's abort signal; hls.js cancels in-flight fragment loads on every
  seek. Do the body read inside the same try as the fetch — an abort after headers but before the body rejects
  separately.
- Allowlist the upstream path root (`videos`) **case-insensitively**: `TranscodingUrl` is lowercase `/videos/`, while
  subtitle `DeliveryUrl` and direct-play URLs use capital `/Videos/`.
- Check the item id in the path against your own records before forwarding, or an allowlist alone turns the endpoint
  into a credential-attaching passthrough for the whole library.

## Reporting playback is a silent no-op under an API key

`POST /Sessions/Playing`, `/Progress`, `/Stopped` all return 204 and **write nothing** when authenticated with a
server API key: the session's `UserId` is the all-zero GUID, so the server iterates zero users. Use the explicit
`?userId=`-taking endpoints instead (`/UserItems/{id}/UserData`, `/UserPlayedItems/{id}`) — an API key carries the
Administrator role, which is what makes those accept another user's id.

**Writing nothing is not doing nothing, and the difference is useful.** The POST still creates a real session
object, and `TranscodingInfo` hangs off a session — so this is the only way to observe a running transcode at all.
Measured on 10.11.11: `/Sessions` held one entry before the POST and two after, the new one carrying
`CompletionPercentage`, `Bitrate`, `Framerate` and `HardwareAccelerationType`; `/Sessions/Playing/Stopped` removed
it again. An app that never reports playback therefore has **no session**, and `/Sessions` tells it nothing about
its own transcode however the request is authenticated.

That combination is the good one for a read-only diagnostic: the API key gets you the session, and with it the
transcode's figures, while the zero GUID guarantees no user's watch state moves. The usual objection to reporting
playback — that the server becomes a second writer of position and played-state alongside your app's own rules —
does not apply on this auth path.

One limit: `CompletionPercentage` **does not advance on its own**. Sampled three times at seven-second intervals it
read `4.78739985234202` identically each time, so deriving an encoder speed from a delta over wall clock needs
`/Progress` calls to move it; a session created and left alone reports a frozen snapshot.

## You cannot measure the encoder's progress by asking for a segment ahead of it

Tempting, and wrong in a way that only shows up on a cold cache. Since Jellyfin blocks a segment request until that
segment exists, a request that returns quickly looks like proof the encoder has already passed it — so walking the
index outward looks like it finds the frontier, and dividing by elapsed time looks like an encoder speed.

It is not. Asking for a segment the encoder has not reached makes Jellyfin **start producing at that offset**:

```
cold item, 2622 segments of ~3.003s
  segment 0                     206 in 694ms      <- encoder starts
  segment 900 (~45 min in)      206 in 796ms      <- CANNOT have been encoded; produced on demand
  segment 1                     206 in   5ms      <- leftovers of the original job
  segment 2                     206 in 1196ms     <- the original position now costs real time
```

45 minutes of video in one second is impossible, so the fast answer is the seek, not the frontier. Two consequences:

- **The derived "speed" is meaningless.** Every probe returns in roughly the time it takes to begin encoding at an
  arbitrary offset (~0.5 s here, the same as segment 0 from cold), so the number measures seek latency and scales
  with how far you chose to probe. An earlier run of this produced a confident "at least 28.4× real time" that was
  entirely an artefact.
- **It is destructive during real playback**, and worst exactly when it matters. A probe only lands past the frontier
  when the encoder is behind — which is the one case you were trying to diagnose — and it then drags the encoder
  further from the playhead. Warm caches hide all of this: re-probing an item an earlier run already transcoded
  returns instantly for every index and looks like confirmation.

The frontier is knowable only from the server side, via the session route in "Reporting playback is a silent no-op under an API key".

## Encoder settings are readable, and the defaults are not what a tuned box uses

`GET /System/Configuration/encoding` (API key is enough) returns `EnableThrottling`, `ThrottleDelaySeconds`,
`EnableSegmentDeletion`, `SegmentKeepSeconds`, `HardwareAccelerationType`, `EnableHardwareEncoding`. Worth reading
before reasoning about transcode behaviour: throttling is **off** by default — which is the case that makes ffmpeg
race ahead and write an entire remuxed film to the cache — but a tuned server may have it on with a lead of a few
minutes, which changes what "the encoder is not waiting" means and whether an abandoned job is expensive.

Do not lower a throttle delay hoping to speed up startup: throttling only acts once the encoder is already ahead by
that margin, so it is inert during the phase you want faster. Set below the player's own forward-buffer target it
does active harm, because the player can then reach the frontier and start waiting on the encoder.

## Telling real playback from a stalled player, from the server log alone

You often cannot see the picture — a headless/automation tab won't autoplay, and screenshots may be unavailable. The
segment request pattern tells you anyway, because hls.js only fetches while its forward buffer is short of target:

```
getMaxBufferLength = min(max(8 * 60e6 / BANDWIDTH, 30), 600)     // hls.js ~1.6, dist/hls.js
```

`BANDWIDTH` is declared in the master playlist. For a 5,582,788 bps remux that is **86 s**, and with 10 s segments a
playhead **pinned at 0** fetches exactly `-1, 0 … 9` and then stops (buffered 95.08 s > 86 s). So:

| pattern in the log | meaning |
|---|---|
| a run of ~N fragments then silence, N ≈ target/segment | the element is PAUSED — buffer filled, playhead never moved |
| fragments continuing 10, 11, 12 … at roughly segment-duration intervals | genuine playback |
| a run, then a jump to a distant index, then another run | a SEEK (scrubbing), not playing |

Group them by `PlaySessionId` — one line per play:

```bash
grep -o 'hls1/main/[0-9-]*\.mp4?[^ ]*PlaySessionId=[a-f0-9]*' dev-server.log   | sed -E 's|hls1/main/([0-9-]+)\.mp4.*PlaySessionId=([a-f0-9]+)| |'   | sort -k1,1 -k2,2n | awk '{s[$1]=s[$1]" "$2} END{for(k in s) print k":"s[k]}'
```

This settled a multi-day misdiagnosis: runs of exactly ten fragments with jumps and no continuation proved the
viewer had been scrubbing, never watching — so "no progress was ever reported" was correct behaviour, not a bug in
the reporting code. Reach for it before theorising about the client.


## Letting the BROWSER fetch the stream (instead of proxying it)

Proxying every byte through your own origin is the safe default, but it is the wrong shape once your app is hosted
somewhere the media isn't: the server pulls the film across the internet and pushes it back, so a viewer sitting
next to the media server pays for two traversals of their own uplink. Pointing the player straight at Jellyfin
removes both. Measured on Jellyfin **10.11.11**.

**Jellyfin is already CORS-open**, so cross-origin fetching needs nothing on the server:

```
GET  /System/Info/Public        → access-control-allow-origin: *
OPTIONS /Videos/{id}/stream     → 204, access-control-allow-headers: authorization,range
                                       access-control-allow-methods: GET
```

**Only some of the player can carry a credential.** This is what decides the design:

| what fetches it | can send a header? | so the credential goes |
|---|---|---|
| hls.js (manifest + segments) | yes — `xhrSetup` | in the `Authorization` header |
| `<video src>` (direct play) | no | `?api_key=` on that one URL |
| `<track>` (subtitles) | no | nowhere — keep these on your own proxy |
| native HLS, no MSE (older iOS Safari) | no | nowhere — fall back to the proxy |

```js
new Hls({ xhrSetup: (xhr) => xhr.setRequestHeader("Authorization", mediaBrowserAuth) })
```

The header route matters for more than tidiness: per the query-token section, a query-authenticated manifest request
comes back with the token stamped into every child URL. Header auth keeps it out of all of them — verified, 0
occurrences in a real transcode manifest. Subtitles are a few hundred KB, so leaving them same-origin costs
nothing and avoids both a second credential-bearing URL and the `crossorigin` attribute entirely.

### Credentials: an API key is not the scoped option

**Every Jellyfin API key is admin-equivalent** — there is no scoping. The credential a *page* holds should instead
be a **user access token** from `POST /Users/AuthenticateByName` (needs the `Authorization: MediaBrowser Client=…,
Device=…, DeviceId=…` header on the request itself). Create a dedicated account for it: `POST /Users/New`, then
`POST /Users/{id}/Policy` with `IsHidden: true`, `IsAdministrator: false`, `EnableContentDeletion: false`,
`EnableContentDownloading: false`, `EnableAllFolders: true`, and the three playback/transcoding flags left on.
Start from the policy the server generated (`GET /Users` → `.Policy`) and mutate it; posting a hand-built policy
drops required fields.

What such a token can and cannot do, verified against a real server:

| call | result |
|---|---|
| `GET /Videos/{id}/master.m3u8`, segments, subtitles | 200 |
| `GET /Auth/Keys` | **403** |
| `POST /UserItems/{item}/UserData?userId=<other user>` | **403** |
| `GET /Users`, `GET /System/Info`, `GET /Sessions` | 200 — but filtered to itself for Sessions |

That last row is the reason to bother: a token scoped to a *user* who happens to be the one you sync can still
rewrite the watch history your app curates. A stream-only account cannot. And the exposure is real even on an
owner-only page — an `httpOnly` session cookie is unreadable by page JS, while this token must be readable to be
attached to a request, so XSS or a hostile extension reaches one and not the other.

### Credentials do not have to match across a play

Negotiating with one credential and streaming with another works, which is what lets the server keep its admin key
while the browser holds a scoped one:

- `PlaybackInfo` requested with the API key; the returned `TranscodingUrl` fetched with the user token → 200.
- The transcode that starts is then **torn down by the API key**: `DELETE /Videos/ActiveEncodings?deviceId=…&
  playSessionId=…` → 204, `ffmpeg` count 1 → 0. Teardown keys on the ids, not on who started the job.

### Streaming alone writes no watch state

A stream request creates **no** `NowPlayingItem` session (`GET /Sessions` stayed empty while a 4.4 MB segment was
being served) and moves no `UserData`. Watch state only moves when a client explicitly reports it. So the account
whose token fetches the bytes never accumulates history, and there is nothing to reconcile between it and the
account your app reports progress for.

### Small 10.11 API notes

- `GET /Users/{userId}/Items/{itemId}` is gone — returns an empty body. Use `GET /Items?userId=…&ids=…`.
- `GET /Users/Me` answers 400 even with valid auth; `/System/Info` is a better auth smoke test (401 unauthenticated).
- `POST /Auth/Keys?App=<name>` returns 204 with no body — list `GET /Auth/Keys` afterwards to find what was made.

## Without an H.264 CodecProfile the server advertises a codec string it then contradicts

**The highest-value gotcha here.** Told nothing about H.264 limits, Jellyfin defaults to advertising **Baseline level
4.1** in the manifest while encoding at whatever size the bitrate ceiling allows. Level 4.1 permits 8192 macroblocks;
a 2560×1384 stream is 13920. Chrome accepts the codec string (`MediaSource.isTypeSupported` returns **true**), builds
a decoder for the promised level, is fed frames that exceed it, and **renders a handful of frames then stops dead** —
no error event, no stall event. It reads as a broken player, not a refused stream.

```
no CodecProfile            → CODECS="avc1.424029"  (Baseline, level 0x29 = 4.1)
+ VideoLevel <= 52         → CODECS="avc1.424033"  (Baseline, level 0x33 = 5.1)
+ VideoProfile high|main|… → CODECS="avc1.640033"  (High 0x64, level 5.1)
```

Always send:

```jsonc
{ "Type": "Video", "Codec": "h264", "Conditions": [
  { "Condition": "EqualsAny",     "Property": "VideoProfile", "Value": "high|main|baseline|constrained baseline", "IsRequired": false },
  { "Condition": "LessThanEqual", "Property": "VideoLevel",   "Value": "52", "IsRequired": false }
]}
```

Level is in tenths (52 = 5.2) and is a **ceiling** — asked for 5.2 the server worked out that 5.1 covered the file and
said so. Verified across 14 titles that adding this changes no title's direct-play/transcode decision; only the
advertised string moves.

### `ProfileCondition` wire format has two surprising defaults

- **`Value` is a C# `string`.** Emitting `"Value": 1280` as a JSON number fails model binding and 400s the *whole*
  PlaybackInfo request, not just the condition.
- **`IsRequired` defaults to `true`** (the parameterless constructor sets it). A required condition the server cannot
  evaluate — a source whose Width the probe never filled in — counts as **failed**, so an omitted `IsRequired` makes a
  resolution cap refuse to play exactly the files with the thinnest metadata. State `false` explicitly.

## `MaxStreamingBitrate` caps bitrate only — it never scales the picture

Verified live: a 3 Mbps cap on a 4K source came back as `VideoBitrate=2616000` with **no `MaxWidth`/`MaxHeight` on the
TranscodingUrl at all** — a 1080p-sized stream squeezed into 3 Mbps, which looks worse than the 720p you wanted.
`PlaybackInfoDto` has no width/height field. Resolution has to come from `CodecProfiles` conditions
(`Width`/`Height` `LessThanEqual`), which the server then resolves into `&MaxWidth=&MaxHeight=` on the URL it hands
back — so the use-the-URL-verbatim rule still holds. Pin both dimensions: a lone `MaxHeight` is discarded.

## Adaptive bitrate streaming is a dead end — build your own ladder

`enableAdaptiveBitrateStreaming` on `master.m3u8` **defaults to false**, the `TranscodingUrl` the server builds never
sets it, and jellyfin-web never sets it either (code search: 0 hits in both `MediaBrowser.Model` and jellyfin-web).
Even switched on, `DynamicHlsHelper` adds only two rungs at `total − variation` and `total − 2×variation`, where
`GetBitrateVariation` gives 2 Mbps for anything ≥10 Mbps — a 20/18/16 Mbps "ladder". And `EnableAdaptiveBitrateStreaming`
returns false when the client is **on the local network** ("this will likely do more harm than good"), when the output
video codec is a **copy** (the common case), when the audio codec is a copy, or on a live stream.

So a quality change is a **re-negotiation**: new `PlaybackInfo` → new `TranscodingUrl` → re-attach at the current
position. That is what jellyfin-web's own quality menu does (`changeStream(player, getCurrentTicks(player), {...})`),
plus a one-shot pre-flight `/Playback/BitrateTest`. It never auto-downshifts mid-play.

**Re-negotiate rather than rewriting the URL in place**: a fresh `PlaybackInfo` mints a new `PlaySessionId`, and
`KillTranscodingJobs` matches on session id — rewriting in place makes your teardown kill the *new* job.

## Segment requests BLOCK until the file exists — which is what makes faults separable

Jellyfin serves an HLS segment by holding the HTTP request open in a ~100 ms poll loop until the segment file is on
disk (no timeout; only the client's cancellation token). So:

- **ffmpeg below realtime** → the wait lands entirely in **time-to-first-byte**; bytes then flow at full speed.
- **A slow link** → TTFB is short and the wait lands entirely in **transfer time**.

Over a segment of length `D`, with `rate` the stream's bitrate and `X` measured throughput:

```
1/R = TTFB/D + rate/X          (R = multiples of realtime achieved)
```

Two additive terms, and each *is* one of the two causes. This is the whole basis for telling "your connection can't
keep up" from "the server can't transcode this fast" client-side, with no server cooperation.

Corollary: a healthy segment already on disk is a plain file read, so TTFB is far below any network round trip. A
useful server-side threshold is `TTFB > max(0.5·D, 4 × baseline_round_trip)`.

### You cannot measure encoder speed by asking for segments — the asking IS what produces them

The obvious probe — fetch segments back to back and divide video seconds by wall clock — does not measure how fast
ffmpeg is running. **Requesting a segment ahead of the encoder repositions it to that offset.** Verified twice, on
two items, from freshly started transcodes:

```
segment 500 of Cloud Atlas (~33 min into a 172 min film)  ->  200 in 1398 ms, 10.18 MB
segment 900 of another item (~45 min in)                  ->  206 in  796 ms
```

Nothing reaches 33 minutes of output in 1.4 seconds. So any "N× real time" figure derived that way is an artefact of
the probe, not a property of the encoder — sequential requests from segment 0 simply push the frontier ahead of
itself, and a warm cache from an earlier probe hides even that.

Two consequences:

- **The probe is destructive during real playback**, and worst exactly when you would reach for it. It only lands
  past the frontier when the encoder is *behind*, which is the one moment repositioning it hurts the viewer.
- **The TTFB signal from "Segment requests BLOCK until the file exists" is still sound**, because a real player requests sequentially at the playhead and never
  jumps ahead of the encoder. The distinction is between passively timing what the player asked for (valid) and
  actively fetching to find out (invalid and harmful).

And the passive signal is not merely the safe one — it is the only one that stays *meaningful* when the encoder is
behind. An active probe past the frontier changes the very quantity it is measuring; a passive wait at the playhead
is exactly what the viewer experiences, which is what makes it fit to carry a user-facing verdict at all. If you are
building a diagnostic, take the numbers off the fragments the player already asked for and add no fetch of your own.

To ask how far the encoder has actually got, look at what exists on disk in the transcode directory, or read the
server's own log — do not ask the server for it.

## `TranscodingInfo` only populates when a client reports playback

`GET /Sessions` shows no `TranscodingInfo` if you fetch segments with raw HTTP — the session is only filled in once a
client posts to `/Sessions/Playing`. To confirm what ffmpeg actually did, read the **server log** instead; it records
the full command line:

```
MediaBrowser.MediaEncoding.Transcoding.TranscodeManager: "ffmpeg" "-analyzeduration 200M -probesize 1G
  -init_hw_device cuda=cu:0 -filter_hw_device cu -hwaccel cuda -hwaccel_output_format cuda … scale_cuda=w=2560:h=1384
  … tonemap_cuda … -preset p1 -b:v 19616000 … h264_nvenc"
```

Software output has no `-hwaccel` at all. `-preset p1` is NVENC-only (libx264 uses named presets), so the preset alone
tells you which encoder ran.

## The probe hands the CONTAINER bitrate to the video stream

`ProbeResultNormalizer`: when ffprobe reports no per-stream `bit_rate` — the ordinary case for mkv — it assigns the
**format's** total bitrate to the video stream, and this runs *before* the BPS/NUMBER_OF_BYTES tag fallbacks, so it
wins even on mkvmerge files carrying real per-stream tags. Any logic comparing a rung or ceiling against
`MediaStreams[video].BitRate` is comparing against a figure inflated by roughly the audio tracks. Require a margin
(e.g. only offer a cap ≤ 0.75 × reported) rather than treating it as exact.

## Dolby Vision profile 8 is cross-compatible — the base layer is plain HEVC

A DoVi file does **not** mean the browser is locked out. For a cross-compatible profile the manifest advertises the
HEVC Main 10 base layer as the primary codec and offers DoVi only as an optional upgrade:

```
CODECS="hvc1.2.4.L150.B0,mp4a.40.2"
SUPPLEMENTAL-CODECS="dvh1.08.06/db1p"
VIDEO-RANGE=PQ
```

Chrome 151 on a machine with HEVC hardware: `hvc1.2.4.L150.B0` → `isTypeSupported` **true**; `dvh1.08.06` → **false**.
So a stream copy plays, as HDR10 rather than Dolby Vision. Judge decodability from the **primary** `CODECS` string,
never from `VideoRangeType: "DOVIWithHDR10Plus"` on the stream metadata.

Caveat: a copy cannot be tone-mapped, so on an SDR display HDR content may look washed out. Whether to raise the
bitrate ceiling past the source (→ remux, HDR on the wire) or keep it below (→ tone-mapped SDR transcode) is a real
trade-off, not a clear win either way.

## Two server-side bitrate caps can silently clamp you

Both default to `0` (unlimited), and either will quietly override whatever your profile asks for:

- `GET /System/Configuration` → `RemoteClientBitrateLimit`
- Per user: `GET /Users` → `Policy.RemoteClientBitrateLimit`

Check these before concluding your own ceiling is the constraint.

## Enabling NVENC is pure config — and three fields, not one

On a host with the GPU present and jellyfin-ffmpeg already carrying `h264_nvenc`/`hevc_nvenc` and a `cuda` hwaccel
(check with `ffmpeg -encoders | grep nvenc` and `ffmpeg -hwaccels`), `POST /System/Configuration/encoding`:

```jsonc
{ "HardwareAccelerationType": "nvenc",                                  // nothing else takes effect without this
  "HardwareDecodingCodecs": ["h264","hevc","vp9","av1","vc1"],          // defaults are ["h264","vc1"] — hevc matters
  "EnableTonemapping": true }                                           // HDR→SDR; without it output is grey/washed
```

POST the **full** object back (it replaces, not merges). `EnableHardwareEncoding` and `EnableEnhancedNvdecDecoder`
default true already and are inert while the type is `none` — a stock server looks equipped but does everything in
software. No restart needed.

Watch the byproduct: with tone mapping previously off, HDR transcodes come out flat and therefore compress to
implausibly low bitrates. A *rise* in output bitrate after enabling it is the expected sign, not a regression.

### Transcodes write the whole film to disk by default

`EnableThrottling` and `EnableSegmentDeletion` both default **false**, so ffmpeg races to the end of the film whether
or not anyone is watching, and keeps every segment. Turn throttling on (`ThrottleDelaySeconds` 180 is a sane default).
Note that throttling deliberately pauses ffmpeg, which in principle can look like a slow transcode
to a TTFB-based diagnostic — it engages only once the client is far ahead, so the segments being asked for are already
written.

**Segment deletion is the one to leave alone, and the `EnableSegmentDeletion` section is why.**

## `EnableSegmentDeletion` costs ~1.8 s on every stream-copy play

This is the single largest term in time-to-first-frame, it is invisible from the client, and nothing about the
setting's name suggests it. `EncodingHelper.cs` adds `-readrate 10` to the ffmpeg command whenever

```
EnableSegmentDeletion && TranscodingType == Hls && IsCopyCodec(OutputVideoCodec)
```

— so it fires on exactly the good case, a remux where the video is `-codec:v copy`. `-readrate 10` throttles input
reading to 10× realtime, and the HLS muxer finalizes segment 0 only when it opens segment 1. The client therefore
waits for **two segments of content at one tenth of realtime**: with `-hls_time 6` that is 12 s ÷ 10 = **1.2 s**,
plus 0.1–0.3 s of genuine process start.

The signature is a *constant* floor that does not vary with file size, codec or bitrate — which is what makes it
look like an unfixable cold start rather than a flag. Measured on one library, time to segment 0 finalized, same
command with only that flag removed:

| title | with `-readrate 10` | without |
|---|---|---|
| A Clockwork Orange | 2348 ms | 270 ms |
| Amour (n=3) | 2017 / 2025 / 2070 ms | 116 / 116 / 118 ms |
| The Hobbit | 1692 ms | 294 ms |
| HP: Goblet of Fire | 1267 ms | 192 ms |

End to end in a real app that number was ~1260 ms of a ~1324 ms open; everything else — all DB work, the whole
PlaybackInfo negotiation, master and child playlists — summed to under 60 ms on loopback. Direct-play titles skip
it entirely and open in 17–83 ms.

**No device profile can dodge it.** The gate reads the *output video codec decision*, which the server makes after
reading your profile, so nothing you send changes the branch. Turn the setting off instead (Dashboard → Playback →
Transcoding, or `POST /System/Configuration/encoding`), and restart Jellyfin.

What you give up is pruning during a play. Throttling still paces the write, so a 2 h film accumulates roughly the
remux — never more than the source — and `stopEncoding` reclaims it when the client tears the job down. Verify the
change took by grepping a *fresh* `FFmpeg.*.log` for `-readrate`; the setting is global, so every client on that
server gets the improvement at once.

`ffmpeg -readrate_initial_burst 30` alongside `-readrate 10` gives 108–117 ms *and* keeps deletion — verified on
ffmpeg 7.1.4-Jellyfin — but Jellyfin emits no such option and exposes no setting for it, so reaching it means
patching Jellyfin or shimming `EncoderAppPath`. Worth knowing the tradeoff is not actually forced; not worth doing
before simply turning the setting off.
