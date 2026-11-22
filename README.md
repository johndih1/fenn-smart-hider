# Smart Hider for Fenn

Hides Fenn's notch while an app window is under it, so it never covers a title
bar, browser tabs or a maximized app. Push the pointer against the top edge
above the notch and it comes straight back; it stays while you use it.

- **Runtime:** Python 3.8+ (Fenn downloads its own copy if you don't have one).
  No packages; Windows APIs are called through `ctypes`.
- **Sends nothing anywhere.** No network, no files outside its data folder.
- **Shortcut:** Ctrl+Alt+Shift+H turns smart hiding on/off.

## Settings (click the tile)

| Setting | Default | What it does |
|---|---|---|
| Hide the notch when a window is under it | on | The main switch |
| Bring it back when the pointer touches the top edge | on | Reveal by pushing the pointer up |
| Only the window in front counts | off | Ignore windows behind the active one |
| Hide after | 250 ms | How long a window must be under the notch first (stops flicker while dragging) |
| Watch depth | 44 pt | How far down from the top edge counts as "under the notch" |

## How it works

About 5 times a second it lists the windows on screen (one `EnumWindows`
call), finds Fenn's notch window (a `fenn.exe` window at the top centre of a
monitor), and checks whether any app window reaches into the strip the notch
covers. Desktop, taskbar, tool and invisible (cloaked) windows don't count.
The notch is hidden with `ShowWindow` and shown again without stealing focus.
It only sends anything to Fenn when something changes.

Safety: when the plugin is turned off, quits or is updated, the notch is shown
again. The windows it hid are saved, so even after a crash the next start
brings the notch back.
