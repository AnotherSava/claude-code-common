# Reading a public Google Sheet as CSV

Two endpoints will hand you a publicly-shared spreadsheet as CSV without credentials. They are not
interchangeable, and picking the convenient one silently corrupts your header row.

## Use `/export`, not `gviz`

```
https://docs.google.com/spreadsheets/d/<spreadsheetId>/export?format=csv&gid=<gid>
```

Returns the tab byte-for-byte: every row, every header cell, in sheet order.

```
https://docs.google.com/spreadsheets/d/<spreadsheetId>/gviz/tq?tqx=out:csv&sheet=<Tab%20Name>
```

Addresses the tab **by name** — which is genuinely tempting, because a name survives the owner copying the
workbook for next year while a `gid` does not. But gviz types each column and **blanks the header label of any
column it decides is numeric**. A sheet whose first row reads

```
Game ID, Game Name, Status, ..., Min Players, Max Players, ..., Start Time (24 hour clock)
```

comes back from gviz as

```
"", "Game Name", "Status", ..., "", "", ..., ""
```

Adding `&headers=0` does **not** fix it. That flag stops gviz treating a row as headers, and the data rows do
come through complete — but the header row itself still arrives with the numeric columns blanked. If you resolve
columns by header name (rather than by fragile position), gviz has destroyed exactly the information you need,
including the id column most identity/diffing logic depends on.

So: pay the `gid`, get the truth.

Find a tab's `gid` by opening it in the browser and reading `#gid=` from the URL, or scrape the workbook's
`/htmlview` page, which embeds a `items.push({name: "<Tab Name>", ... gid: "<gid>"})` list.

## Failure responses are all HTML — sniff the content type

Every failure mode returns `Content-Type: text/html`, and several return HTTP 200 while doing it. Parsing the
body as CSV yields a handful of nonsense rows rather than an error, which is far more dangerous than a throw if
you reconcile the result against stored state.

| Situation | Status | Body |
| --- | --- | --- |
| Fine | 200 | `text/csv` (and a `Content-Disposition` naming the tab) |
| Unknown `gid` | 400 (after a 307 to `doc-*.googleusercontent.com`) | HTML |
| Unknown `spreadsheetId` | 404 | HTML |
| Not shared publicly | 200 | HTML — the sign-in page |

Check `content-type` contains `csv` before trusting a single byte. That one test catches the not-shared case,
which is the only one that looks like success.

Follow redirects: `/export` 307s to a `googleusercontent.com` host that serves the actual bytes.

## Sheets aimed at humans need a header hunt

A sheet people actually use tends to open with banner rows — instructions, merged group labels over column
ranges — before the real header row. Don't hardcode "row 2". Scan the first N rows for the one where your
required columns all resolve, and record which row that was so error messages can cite the row number a person
sees in the browser.

Related: repeated header names are normal in such sheets (helper columns named `Start`/`End` once per day). Parse
to `string[][]` and resolve headers to **indexes**, taking the leftmost match — a CSV parser's "key rows by
header name" mode keeps only the last of each duplicate and quietly loses columns.

## Hyperlinks: the CSV keeps the text, the xlsx keeps the target

A cell hyperlinked behind a word ("Link", "Rules") exports to CSV as the word alone; the address is gone. The
same tab as xlsx carries it, and `gid` scopes that export to the one tab too:

```
https://docs.google.com/spreadsheets/d/<spreadsheetId>/export?format=xlsx&gid=<gid>
```

The zip holds a single `xl/worksheets/sheet1.xml` whose `<hyperlink r:id="rId3" ref="C5"/>` entries name
relationships in `xl/worksheets/_rels/sheet1.xml.rels`, each with the clean `Target` URL. The `ref` row number is
the row the browser shows, so it lines up with CSV record numbering (records, not lines: a quoted cell with a
newline spans two lines). Content type is `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`; the
not-shared case is still an HTML 200. A few-row tab is ~27 KB.

The `/htmlview/sheet?headers=true&gid=<gid>` page also has the links, but wrapped in
`https://www.google.com/url?q=…&sa=D&…` redirects and buried in Google's undocumented table markup, where the
row has to be read back out of `<th id="<gid>R<n>">`. `export?format=html` answers 400.

## Cell colours: the CSV drops them, the xlsx keeps them

The same per-tab xlsx export carries each cell's fill, three hops apart:

1. The cell in `xl/worksheets/sheet1.xml` names a cell format by index: `<c r="C4" s="10" t="s">`. No `s` means
   format 0.
2. `<cellXfs>` in `xl/styles.xml` lists the formats in that order, each `<xf … fillId="5">`.
3. `<fills>` in the same file lists the fills: `<fill><patternFill patternType="solid"><fgColor rgb="FF00FF00"/>`.
   The `rgb` is ARGB, so drop the leading alpha pair. Fills 0 and 1 are always `none` and `lightGray`, the
   defaults every workbook starts with.

Measured 2026-11-29 on a crew shift sheet: every colour a person picked came out as a solid `rgb` fill, never a
theme colour, and the export holds no merged cells for a painted run. Read white as unpainted: it is the sheet's own
background.

## Linking a reader back to one row

The counterpart to reading it: sending someone to the line a row came from. The fragment Sheets' own "get link to
this cell" produces works for anyone with view access, and scrolls the target to the top of the window.

```
https://docs.google.com/spreadsheets/d/<spreadsheetId>/edit?gid=<gid>#gid=<gid>&range=12:12
```

- The `gid` genuinely goes **twice** — the query selects the tab on load, the fragment selects within it.
- `range=12:12` selects the **whole row**; `range=A12` selects one cell. Prefer the row when the point is "here is
  this thing's line", since what a reader wants is usually spread across its columns.
- Row numbers are 1-based as the browser numbers them, so keep the header-row offset from the parse: with
  `skip_empty_lines: false` and `rows = parsed.slice(headerRow + 1)`, item `i` is sheet row `headerRow + 2 + i`.
  Turning that off, or letting a parser drop blank lines, silently shifts every link below the first gap.

**Resolve the row on click, don't store it.** A row number is only true until someone inserts a line above it, so
a stored one goes wrong silently, between syncs, with nothing to notice it. Re-find the row by the source's own
id at click time — one `/export` fetch (~100KB, ~0.4s for a few hundred rows) behind a redirect route. The second
reason is worse than the staleness: if your change feed diffs stored fields, a shifted row number *is* an edit, so
reshaping the document would report every row below the insert as changed.

## Rows have no stable identity

Nothing Google exposes says that row 40 now is the row 40 of an hour ago. Plan identity yourself before building on
a sheet that has no id column of its own:

- **The CSV and xlsx exports and the Sheets API** carry cell values, formatting and positions, and nothing that
  names a row. A row inserted above shifts every position below it.
- **Version history** (Drive API `revisions.list`) gives whole-workbook snapshots, which Google merges into coarse
  versions, and needs OAuth. Pairing two snapshots row to row is the same matching problem as pairing your own syncs.
- **Per-cell edit history** ("Show edit history" on a cell) exists only in the editor UI. There is no API for it.
- **Developer metadata** attached to a row dimension does follow the row through inserts and re-sorts, but writing it
  means editing the owner's document, which a reader with view access cannot do and should not.

The version-history and per-cell history points come from Google's documentation, read 2026-11-28, not measured.

What works: keep your own id per item, and on each poll pair the incoming rows with the previous poll's stored items
by resemblance (title edit distance, same start, same location, overlapping names), accepting only a pair that
clears a threshold and beats the runner-up by a margin. Polls minutes apart rarely see a row renamed and moved at
once, so matching against the last snapshot is safer than any composite key such as name + day + time, which breaks
on the first typo fix. Where some rows carry the source's id, match those exactly and never let resemblance merge an
id'd row into a different one. The same matcher resolves the row on click when there is no id to look up.
