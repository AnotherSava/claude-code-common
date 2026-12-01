# Measuring how far a scrolled screen moved: template strip versus feature matching

Stitching screenshots of a scrolling app screen needs the offset between two screenfuls. Two standard ways to get it
behave very differently on game and app UIs.

## Template strip matching

Take the leading strip of the newer screenful (about 200 pixels along the scroll axis) and find it in the older one
with `cv2.matchTemplate(..., cv2.TM_CCOEFF_NORMED)`. Accept the best place only above a correlation cutoff and below a
mean-absolute-difference cutoff.

- Pixel-exact, and it compares the strip's whole content: pictures, text and frames together.
- Sensitive to anything that moves on its own inside the strip. An animated sprite in a farm map's top strip pushed
  the true place's mean difference to 12.3 against a cutoff of 12, while the best wrong place differed by 60. The fix
  was a looser cutoff for that strip alone, not a new method.

## Feature matching (ORB keypoints, each match voting for an offset)

Detect ORB keypoints in both crops, match them with a Hamming brute-force matcher and cross-check, keep matches that
lie level across the scroll axis, and take the offset most of them agree on.

- Shrugs off animated sprites and popping bubbles: they become a few disagreeing votes.
- **Fails on lists whose cards repeat.** On a three-column card list with frames, badges and buttons repeating every
  155 pixels, the repeated parts voted for the card pitch as strongly as the true move (89 to 109 votes against a
  rival peak of 81 to 114), and neither reached a majority. Template matching on the same pair found the exact move
  (799 pixels for an 800-pixel drag), because the strip includes each card's distinct picture.
- Speed is not a reason to choose it: on 1080-wide crops both took about the same time (6 to 11 ms on a 130-pixel
  strip, 50 to 75 ms on a full screenful), small next to an adb screenshot.

## What to use

Template strip matching, with thresholds set per scrolling area where an area holds animation. Test any replacement
on a list with repeating cards before adopting it: a single animated-sprite case makes feature matching look strictly
better, and the repetition failure only shows on the other kind of screen.

OpenCV's `cv2.Stitcher` is the wrong tool for offsets: it warps and blends, and does not hand back exact per-screenful offsets.

## Things that look like stitching bugs but are not

- A list or map at its end comes to rest a few pixels from where it rested the time before (1 to 3 pixels, both
  directions, measured on five flicks). A check that waits for an offset of exactly 0 to decide "it stopped moving"
  misses; allow a few pixels either way.
- A web view scrolls with momentum. Take the screenshot that decides where to tap only once two consecutive frames
  agree, or the tap lands on whatever coasted into that place.
