# Smart Hider for Fenn — 1.14.1

Automatically hides Fenn's notch when an app overlaps its spot, keeping browser
tabs and title bars accessible. Rest your pointer at the top edge above the
notch to reveal it. It stays visible while you use it.

## Install

Download **Smart-Hider-1.14.1.zip** and drop it onto Fenn to install or update.
The plugin ID remains `smart-hider`, so existing settings are retained. Settings
from experimental slide builds automatically use Wipe instead.

Requires Windows and Python 3.8+. No third-party Python packages are needed.
Shortcut: **Ctrl+Alt+Shift+H** toggles smart hiding.

## What's new

- Removed the private debug menu, report capture/copy controls, and detailed
  diagnostic panel from the public build.

- Wipe is the default. Experimental window movement and frozen visual slides
  have been removed from the available animation modes.
- Separate controls for hide and reveal duration (100–2000 ms). Longer is slower.
- Hide after remains a separate delay before the transition starts.
- Existing media peeking, pointer reveal, multi-monitor detection are retained.

## Settings

| Setting | Default | Purpose |
|---|---|---|
| Smart hiding | On | Hide when an app overlaps the notch |
| Animation | Wipe | Wipe, Smooth, Fade or None |
| Hide animation duration | 550 ms | Duration of hiding |
| Reveal animation duration | 320 ms | Duration of revealing |
| Hide after | 250 ms | Wait before starting to hide |
| Pop-up delay | 150 ms | Rest at the edge this long to reveal |
| Stay after use | 2.5 s | Keep showing after using the notch |
| Peek when the song changes | On | Briefly show media when a song changes |
| Peek for | 5 s | Duration of media peeking |
| Move-away sensitivity | Low | How quickly media peeking yields near browser tabs |
| Only the window in front counts | Off | Limit overlap detection to the active window |
| Notch width | 300 pt | Width used for pointer detection |
| Watch depth | 44 pt | Depth used for overlap detection |

Your saved values take precedence over these defaults.

## Behavior and limits

Animations hide the notch in place using clipping or opacity. They do not move
Fenn's live icons and text upward. Fade falls back to clipping if Windows cannot
apply opacity. Fenn's native slide animation is not invoked.

Normal visibility changes do not move or resize Fenn's windows. Startup recovery
can restore positions or unfreeze windows left by older experimental versions.
Disabling the plugin, changing animation or normal shutdown restores visibility.

No network calls are made by the plugin. A Windows PowerShell helper checks
media playback; it stops with the plugin. The public build does not expose the private debug tools.

## Validation

Python compilation and five regression tests passed on Linux with mocked Windows
APIs. Tests cover settings migration, hiding/revealing without window movement,
animation reversal, cleanup, and migration from older fallback preferences.
This release has not been visually verified in Fenn on Windows.

Run tests with `python -m unittest discover -s tests -v`.
