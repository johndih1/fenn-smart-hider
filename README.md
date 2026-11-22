# Smart Hider for Fenn

Hides Fenn's notch while an app window is under it, so it never covers a title
bar, browser tabs or a maximized app. Rest the pointer at the top edge above
the notch and it comes back; it stays while you use it. A quick reach for your
browser tabs doesn't bring it back. When music starts or the song changes,
the notch peeks out for a few seconds so you can see what's playing, then
hides as usual. Your mouse on the notch always keeps it. To bring it back when
it's hidden, rest at the top edge or on the notch's spot (with a monitor
above, resting just across the border counts too).

- **Runtime:** Python 3.8+ (Fenn downloads its own copy if you don't have one).
  No packages; Windows APIs are called through `ctypes`.
- **Sends nothing anywhere.** No network, no files outside its data folder.
- **Music check:** a small PowerShell helper (built into Windows) asks Windows
  once a second whether any app is playing media and whether the song changed
  (as a code made from the title and artist; titles are never stored or logged),
  and quits with the plugin.
- **Shortcut:** Ctrl+Alt+Shift+H turns smart hiding on/off.

## Settings (click the tile)

| Setting | Default | What it does |
|---|---|---|
| Hide the notch when a window is under it | on | The main switch |
| Peek when the song changes | on | Shows the notch when music starts or the song changes (Windows' media info: Spotify, browsers, Media Player…) |
| Peek for | 5 s | How long it peeks |
| Bring it back by resting the pointer at the top edge | on | Reveal by holding the pointer at the top, over the notch |
| Stay after use | 2.5 s | After you've called up or used the notch, it stays this long once the pointer leaves |
| Move-away sensitivity | Low | While peeking: Low waits 0.6 s near the notch before making room, High moves at once |
| Pop-up delay | 150 ms | How long to hold the pointer at the top before the notch pops up (0 = instant). While the pointer is near the top it's checked 20 times a second, so the delay is all you wait |
| Only the window in front counts | off | Ignore windows behind the active one |
| Hide after | 250 ms | How long a window must be under the notch first (stops flicker while dragging) |
| Notch width | 300 pt | How wide the notch itself is (with music, how near counts as "coming near") |
| Watch depth | 44 pt | How far down from the top edge counts as "under the notch" |
| Hide in place | on | If Fenn won't let its notch slide away: hide it where it is |
| Animation | Wipe | Wipe (retracts upward), Fade, or None |

## How it works

About 5 times a second it lists the windows on screen (one `EnumWindows`
call), finds Fenn's notch (the windows of the Fenn process that started this
plugin, at the top centre of each monitor), and checks whether any app window
reaches into the strip the notch covers. Desktop, taskbar, tool and invisible
(cloaked) windows don't count.

To hide, it **slides Fenn's notch up off the screen** with an eased animation
(60 fps while moving, idle otherwise) and slides it back down. It moves the
window rather than hiding it: hiding made Fenn re-lay-out and show it again.
Before the first slide it nudges the notch 2 px to check Fenn lets it move.
Some Fenn versions hold the notch's content window in place; sliding would then
move only the glass behind it (the notch turns see-through), so the plugin
doesn't slide: it hides the notch **in place** instead, with a wipe (the notch
retracts upward, done by clipping Fenn's windows, which never move or resize)
or a fade, and brings it back at exactly the same spot. Every animation frame waits
for the screen's next refresh (`DwmFlush`), so it runs at your monitor's
refresh rate with evenly spaced frames, on gentle ease curves.

If Fenn pulls the notch back, the plugin stops trying until that window moves
away, so the notch never flickers.

Safety: turning it off, quitting or updating puts the notch back. Where moved
windows belong is saved, so even after a crash the next start puts them back.

Fenn's plugin protocol has no "hide the notch" message yet, which is why it
works from the outside; see the feature request in the repository.

## Debug menu (temporary)

The page has a **Settings | Debug** switch. The Debug tab shows the live
state, a timeline of what the plugin decided and what Fenn did to its notch,
and buttons to copy a report, capture the windows near the top of the screen,
record every scan for 60 seconds, open the log folder and clear the log. It
records app names and window types, never window titles. The log is
`debug-log.txt` in the plugin's data folder.

It will be removed in a later version: delete `debug.py` and every line in
`main.py` marked `# DEBUG`.
