# Reading text from game screenshots

A game draws its text into its canvas, so nothing exposes it as text: it has to be recognised from pixels. Glyph
templates fail on counters the game squeezes to fit a badge, since the glyphs touch and the size changes with the
text's length. A small text-recognition model reads them, and drawing a candidate in the game's own font checks
what the model cannot. Measured 2026-11-29 and 2026-11-30 on Windows, on a Unity game's 1080×1920 screenshots, in
Python 3.13.

## The model

The `rapidocr` package (3.10) with `onnxruntime` runs the PaddleOCR models on the CPU with no other install. Use its
recognition stage alone, on a crop holding one line of text: `engine(crop, use_det=False, use_cls=False,
use_rec=True).txts[0]`. Cut the crops yourself (find an anchor by template, take fixed offsets from it), since the
detection stage is the slow and unreliable part on a busy picture.
An engine that also runs detection anywhere has to be given every flag on every call: it keeps the last call's flags (`rapidocr-engine-flags.md`).

Pick the model with `params={"Rec.ocr_version": OCRVersion.PPOCRV6, "Rec.lang_type": LangRec.CH,
"Rec.model_type": ModelType.SMALL, "Global.log_level": "error"}`. The default log level prints every step.

| PP-OCRv6 model | File | Per line | Result |
|---|---|---|---|
| tiny | 4.5 MB | fast | misread a sign with an icon beside it |
| small | 21 MB | about 40 ms | same readings as medium once decimal points are checked by drawing |
| medium | 77 MB | about 155 ms | still dropped decimal points |

The PP-OCRv5 server model (85 MB) read digits well and serif titles as noise, and the English mobile models lost
points and slashes. The model's character set covers Chinese, so `LangRec.CH` is right for Latin text too.

**Keep the crop to the text and its plain background.** A few columns of picture behind a badge inside the crop
made the model drop decimal points it otherwise read. Paint pixels outside the badge's shape with the badge colour.

## Where the model fails: squeezed decimal points

A game that fits a number into a fixed badge keeps each glyph's shape and tightens the spacing, so a decimal point
ends up under the overhang of the next digit. Every model size dropped it: `2.964K` came back `2964K` and `2.91K`
as `291K`. The model's own probability for a point after the `2` was under 0.001, so no score threshold catches it.
Stretching the crop sideways changed which crops failed without fixing any reliably.

The digits are right; only the points are wrong. Settle them by drawing.

## Checking a reading by drawing it in the game's font

1. **Get the font the game ships.** A Unity game keeps TextMeshPro font bundles on the device, here as
   `files/Android/font/en/<name>_<hash>.mmc` under the game's data folder. Each was a 32-byte header starting
   `MOMC` followed by an ordinary `UnityFS` bundle. Cut the header, set `UnityPy.config.FALLBACK_UNITY_VERSION`
   (the bundle's own version string is blanked), load it with UnityPy, and the `Font` object's `m_FontData` is the
   whole TrueType file. Check its `name` table for the licence before committing it; the two fonts found were
   under the SIL Open Font License.
2. **Draw a candidate the way the game does.** Draw each glyph at its natural shape with Pillow at a large size
   (160 px to the em), advance by its width plus a tracking value, and take the union of the glyphs. Derive the
   tracking from the width the text has in the screenshot, for each size tried (20 to 46 px to the em), and
   scale the drawing down with `INTER_AREA`. Squeezed counters measured −0.13 to −0.07 em of tracking.
3. **Score against the crop's ink.** Turn the crop into a contrast map against its median (keep only the side the
   text is on: darker, or lighter for light text over a picture) and compare with `TM_CCOEFF_NORMED`.
4. **Rank every placement of the points.** For each number with a magnitude suffix, try every place a point could
   sit (at most three digits before it). True texts matched at 0.90 to 0.98 and every wrong placement at 0.84 or
   less, 0.09 or more behind. Require the best above about 0.87 and ahead of the next by about 0.04.

A score for the whole text does not catch one digit read as a similar one: `17:08` for `17:09` still matched at
0.89. Scoring only that glyph's own place, once as read and once for each look-alike, does: every true digit led
its nearest look-alike by 0.14 or more, and all 114 one-digit misreads led by less than 0.07.

## Running many lines

Each recognition call already starts one thread per physical core, but a single short line cannot keep 24 of them
busy. Run lines on a thread pool sharing one engine; the readings were identical to sequential calls.

| 20 lines, small model | Time |
|---|---|
| One after another | 0.78 s |
| One batch through `text_rec` | 0.19 s |
| 4 threads | 0.08 s |
| 8 threads | 0.07 s |

Limiting each call to one intra-op thread made things far slower, so leave that setting at its default
unless several processes read at once (`python-native-libraries-size-by-core-count.md`). Load the engine once before
starting the threads, so they do not race to load it.
