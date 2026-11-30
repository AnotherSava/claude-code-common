# Driving an app in an Android emulator from a script

A game draws its whole interface on one canvas, so the tools that read an app's UI tree (Appium selectors,
`uiautomator`) see a single element and nothing inside it. What works is a loop over `adb`: capture the
screen, recognise it by matching saved image crops, send a tap. This file holds what that loop needs to
know about the emulator, about `adb`, and about matching.

Measured 2026-11-29 on BlueStacks 5.22 with an Android 9 instance, on Windows 11 with Hyper-V on, driving
a Unity game. The sections on capture, input and matching hold for any emulator that exposes `adb`.

## Finding and reaching a BlueStacks instance

BlueStacks keeps its settings in `bluestacks.conf` under its `ProgramData` folder, one `key="value"` per
line, and rewrites the file while it runs. The keys a script needs:

- `bst.enable_adb_access` set to `"1"` turns `adb` on. Edit it while the player is closed.
- `bst.instance.<name>.status.adb_port` is the port the instance listens on, on `127.0.0.1`.
- `bst.instance.<name>.display_name` is the instance's window title.

**Read the port on every connection.** BlueStacks assigns ports in the order instances start: one instance
listened on 5556 when it was started second and on 5555 when it was started alone. A stopped instance
keeps its last number in the file, so two instances can show the same port. After connecting, confirm the
device is the intended one by a package only it has installed (`pm path <package>`).

BlueStacks ships its own `adb` as `HD-Adb.exe` in its program folder (version 1.0.36), so a script needs
no separate platform-tools install.

`HD-Player.exe --instance <name>` starts an instance. Adding `--cmd launchApp --package <id>` also opens
an app in it, which is the form BlueStacks writes into the desktop shortcuts it creates.

**Recognise a running instance by its window title.** The player hides its command line from an
unelevated process (`Win32_Process.CommandLine` comes back empty), so the `--instance` argument cannot be
read. `tasklist /v /fo csv /fi "imagename eq HD-Player.exe"` lists the title, which equals the instance's
`display_name`. That call took about 560 ms, so it does not belong in a polling loop.

**Close the player through its own dialog.** A plain `taskkill` (no `/F`) sends a close request, and the
player answers with a "Would you like to exit" confirmation and keeps running. The config file has no key
that turns the confirmation off. The dialog's red button is exposed to UI Automation as a `Button` named
`Close` under the player's window, and `InvokePattern.Invoke()` presses it without moving the pointer or
taking focus; the process was gone ten seconds later.

BlueStacks 5.20 and later run with Hyper-V on or off, per its support pages. MuMuPlayer's help pages say
to disable Hyper-V and core isolation, which rules it out on a machine that uses WSL2.

The window's size does not affect a script. A capture comes back at the instance's configured resolution
whatever the window measures, and taps use the same coordinates. `wm size` reports the instance's physical
landscape size even while a portrait app is in front and the capture is portrait, so read the size off
the capture.

## Capturing the screen fast

Ask for the raw frame. With `screencap -p` the device compresses each frame to PNG before sending it, and
that costs more than moving the uncompressed pixels over the local connection:

| 1080×1920 frame | PNG (`screencap -p`) | Raw (`screencap`) |
|---|---|---|
| Capture and transfer | 575 ms | 214 ms |
| Decode on the PC | 37 ms | 6 ms |
| Size | 2.8 MB | 8.3 MB |

A raw capture is a header followed by four bytes per pixel in R, G, B, A order. The header holds width,
height and pixel format as 32-bit little-endian integers, plus a fourth integer from Android 9, which
makes it 12 or 16 bytes. Locate the pixels from the end of the buffer (`len - width * height * 4`) and
check the format is 1 (`RGBA_8888`).

**Talk to the adb server over its socket.** Starting the `adb` program for each call has a fixed cost:

| Call | Starting `adb` | Socket |
|---|---|---|
| No-op shell command | 28 ms | 3 ms |
| `dumpsys window windows` piped to `grep` | 149 ms | 8 ms |
| Raw screenshot | 238 ms | 193 ms |

The server listens on `127.0.0.1:5037`. Each request is a four-digit hexadecimal length followed by the
text, answered by `OKAY`, or by `FAIL` and a length-prefixed message. Open a connection, send
`host:transport:<serial>` to route it to the device, then send the service: `shell:<command>` for text, or
`exec:<command>` for binary output such as a capture. The service's output runs until the server closes
the socket. The `shell:` service carries no exit status, so a failing command shows only in its output,
and a `FAIL` means the device itself is gone. Running `adb connect <serial>` once also starts the server.

## Sending input

`input tap`, `input text` and `input keyevent` each start a small program on the device, about 72 ms per
call however the call is sent. Measure that with `input` and no arguments, which prints its usage, since
a real tap sent to a live screen for timing does something there.

`input text` passes its argument through the device's shell and treats `%s` as a space. Wrap the text in
single quotes inside the shell command, since an unquoted `#` starts a comment, and accept only characters
that survive both layers. It types ASCII only.

To empty a field, tap it, send key 123 (move to end), then key 67 (delete) once per character.

## Matching screens

An emulator renders the same screen to the same pixels. A crop cut from one capture matched later captures
of that screen with a score of 1.00 and a pixel difference of 0, and the nearest wrong candidate scored
0.52, so thresholds can be strict.

**Bound the pixel difference as well as the score.** `TM_CCOEFF_NORMED` ignores overall brightness, so a
screen dimmed behind a popup still scores 1.00 against its own bright crop. The mean absolute difference
of the matched patch separates them: 0 for the real screen, 132 for the dimmed one. A selected tab against
its unselected twin scored 0.94 with a difference of 23, so that bound has to sit near 10. Leave it off
for text that fades in and out.

**Check a marker against every route to the screen.** One screen drew an icon's label on two lines after
a cold start and on one line after the app restarted itself, and a crop that included the label matched
only the first. A crop of a plain text link elsewhere on that screen matched both.

Where two screens overlap, the order of the checks decides: test for the popup before the screen it
covers.

## Acting on what was matched

**Tap where a match was found on this capture.** A tap sent to a remembered position after the popup it
was meant for had gone landed on the icon underneath and opened a purchase page.

**Act only when two consecutive captures find the same element in the same place.** That is what a
finished animation looks like, and it replaces a fixed sleep after every tap: a step took about half a
second instead of three. It also skips a screen that shows for a single capture while another slides over
it.

**Then leave that element alone until the screen changes or a few seconds pass.** Two identical captures
can also mean the app has not yet reacted to the tap, and a repeated tap is the one that lands underneath.

**Wait before declaring the final screen.** Popups arrive one after another with the destination visible
in between: the home screen showed for 3 s before the first popup. Count it as reached only once it has
stayed up for several seconds.
