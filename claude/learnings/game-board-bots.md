# Playing a game's puzzle board from screenshots

A bot that plays a mini game on a grid (a 2048-style merge board, a match-3 board) has two jobs: read the board from
a screenshot, and choose a move. Measured 2026-12-03 on Windows, on a Unity game's 1080×1920 screenshots taken over
adb, in Python 3.13 with OpenCV. Text in general is covered by `game-screenshot-text-recognition.md`.

## Reading the pieces

Cut one reference per piece from a settled board, at a fixed size around each cell's middle (100 px square for a
164 px cell), and match every reference inside a slightly larger crop of each cell with
`cv2.matchTemplate(..., cv2.TM_CCOEFF_NORMED)`. Take the best piece only when it **leads the runner-up** by a margin;
do not demand an absolute score.

| Board state | Right piece | Best other piece |
|---|---|---|
| Settled | 0.93 and more | 0.30 at most |
| Idle, pieces pulsing | down to 0.34 | at least 0.23 behind |
| Idle, a hint hand over the cell | 0.34 | 0.23 behind |

A fixed cutoff of 0.7 rejected six readable cells on an idle board; the lead of 0.15 read all of them. A game shows
its hint after a few seconds without a move, so the first look of a session is the one that meets it. Let a few
cells read as unknown (matching nothing) rather than failing the whole board.

A small icon of the same piece drawn elsewhere (an order panel) is not the board piece scaled down: the art differs,
and scaled references scored 0.3 to 0.6. Cut its own reference, and cut only its core, without background, since
the icon sits some pixels off its slot from one order to the next.

### Numbered tiles

When each tile carries its number in a badge, read the badge, not the picture. The recognition model read circled
digits on a badge as "③", "⑨" and "0". What worked:

1. Find the badge by its flat colour in the cell's corner (a connected component within ±14 per channel).
2. Threshold its light digits, crop the ink to its box, and scale it to a fixed height.
3. Compare with each candidate number drawn in the game's font the same way (correlation), minus
   `abs(log(width_ratio))`, so "1" and "11" are told apart by width.

Settled badges scored 0.86 to 0.95. A sparkle crossing a badge for a moment spoils one read, so retry a board that
does not read for about two seconds before giving up.

## Choosing a move

### 2048-style merge boards

Port the expectimax search of nneonneo's 2048-ai (MIT licence) with its heuristic weights: empty cells, merges ready,
monotonic rows and columns, a penalty on large tiles. In Python, keep the board as a tuple of 16 ranks and cache the
slide and the heuristic per 4-tuple line with `functools.cache`. Search two moves deep, three when 4 or fewer cells
are empty, and prune branches less likely than 0.0001. That took about 0.09 s a move (0.5 s at worst) and survived
400-move simulated games. A rule change such as a top rank that never merges goes into the slide and the merge count.

### Match-3 boards

Planning ahead is NP-hard (Walsh, arXiv:1403.5830), and refills are random. Try every swap of two neighbours,
simulate the clears and cascades with only the pieces already on the board (what falls in is unknown and matches
nothing), and take the swap worth most. Weight the pieces an objective wants, and the specials a long or bent run
leaves. All 71 swaps on a 6×7 board simulate in about a millisecond.

## Driving it

- After each move, wait until the board read differs from the one before the move and holds still across two
  looks; a match-3 cascade took about 2.5 s to settle.
- Check the predicted result where the game is deterministic: a merge board after a swipe is the predicted slide
  plus one new tile in a cell that was empty.
- Read the energy before each move and learn the cost of a move from the first one, since a game's speed mode can
  multiply it.
