# RapidOCR keeps each call's flags for the next call

The `rapidocr` package (3.x, `RapidOCR` engine) applies the keyword flags of `__call__` — `use_det`, `use_cls`,
`use_rec`, `return_word_box`, `return_single_char_box`, `text_score` — by writing them onto the engine object
(`update_params`), and a flag left as `None` keeps whatever an earlier call set. So one engine shared by two kinds of
call breaks the second kind:

- A recognition-only call on a cropped line, `engine(crop, use_det=False, use_cls=False, use_rec=True)`, leaves
  `use_det` off. The next full-image call, written as `engine(image, return_word_box=True)`, then skips detection
  and recognises the whole image as one line: it came back with a single garbage word (`'新'`, confidence 0.14)
  instead of 60 text lines (measured 2026-11-30).
- `return_word_box=True` left on changes the shape of `word_results` for every later call.

**Fix:** keep one dict of flags per kind of call and pass every flag, every time:

```python
LINE = {"use_det": False, "use_cls": False, "use_rec": True, "return_word_box": False}
WORDS = {"use_det": True, "use_cls": False, "use_rec": True,
         "return_word_box": True, "return_single_char_box": True}
result = engine(crop, **LINE)
```

Threads sharing the engine race on the same attributes, so threads may share it only while they all pass the same
flags.

## Word and letter boxes

- With `return_word_box=True`, `result.word_results` is one tuple per detected line of `(text, score, box)` per
  word. The model joins words of two labels set side by side into one line, and now and then two words into one
  (`ArchdemonSpecial`), so a word box can span two things that are separate on screen.
- With `return_single_char_box=True` as well, each entry is one **letter** with its own box, and the spaces are gone.
  The line's text in `result.txts` still has them, so walk the text and the letters together: each non-space
  character takes the next letter box, and each space ends a word. Skip a line whose letter count differs from its
  text's non-space length. A word that crosses a boundary you know (a grid column) can then be cut at the letter
  where it crosses.
- Score a word by the mean of its letters' scores, not the least: one weak letter dropped a correct `First`
  (least 0.52).
