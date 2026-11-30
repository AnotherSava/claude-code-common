---
name: Press a dialog's button yourself through UI Automation
description: A dialog button reachable through Windows UI Automation can be pressed without the pointer or focus, so do that instead of asking the user to click, above all for a dialog my own action raised
type: feedback
---
When a dialog stands between me and the next step, look for its button through Windows UI Automation before asking the user to click it. `InvokePattern.Invoke()` on the button presses it without moving the pointer or taking focus, so it does not take the machine away from the user.

**Why:** On 2026-11-29 my close request left an app showing an exit confirmation, and I asked the user twice to click its button. The reply was "wait, can't you click close?". Listing the window's UI Automation elements found the button by name, and invoking it closed the app within seconds.

**How to apply:**
- List the window's descendants read-only first, and invoke only when exactly one button carries the expected name.
- A dialog my own action raised is mine to dismiss. For any other dialog, say which button will be pressed before pressing it.
- Fall back to asking for a click only when the button is not exposed, and say that it was looked for.
