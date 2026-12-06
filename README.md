# Smart Hider for Fenn — 1.15.0

Automatically hides Fenn's notch when an app overlaps it. Rest your pointer at
the top edge above the notch to reveal it. The notch stays visible while you
use its panel, then waits for the configured Stay after use interval on leave.

## Install or update

Download **Smart-Hider-1.15.0.zip** from this repository's Releases page and drop
it onto Fenn. Your saved settings are retained. Requires Windows and Python
3.8+, with no additional Python packages.

Shortcut: **Ctrl+Alt+Shift+H** toggles smart hiding.

## New in 1.15.0

- Improved hover detection across the open panel, including its sides and child
  controls. Transparent backdrop windows do not count as panel interaction.
- Stay after use starts on pointer leave. Hovering keeps the panel visible
  indefinitely, and returning restarts the full grace period on the next leave.
- **Protect Windows screenshots**, enabled by default, pauses Smart Hider during
  Win + Shift + S capture. Windows supplies its normal capture overlay. A hide
  that has just started is cancelled; an already hidden notch stays hidden.
- Acrylic timing adjustment: keep the backdrop intact until the foreground
  finishes hiding, then hide the notch layers together. Opacity failures switch
  the whole group to Wipe rather than mixing effects across layers.
- The private debug menu and report-capture controls remain removed.

## Settings

Hide and reveal animation durations are adjustable independently from 100 to
2000 ms. Hide after is a separate delay before hiding starts. Stay after use
controls the grace period after your pointer leaves. Pointer reveal, media
peeking, overlap detection and the other existing settings are retained.

## Behavior and limits

Animations hide the notch in place; they do not invoke Fenn's native slide
animation. The acrylic footprint can remain at full size until the end of the
foreground transition, depending on Fenn and Windows composition.

Screenshot protection does not replace or block the native shortcut and does
not create a black image overlay. It queries only the Win/Shift/S key states;
no typed text or screenshot bytes are recorded. Windows can capture before a
very fast shortcut is detected, and Fenn may independently collapse its panel
on focus changes. Capture behavior can vary with Windows/Fenn updates.

No network calls or third-party Python packages were added. Turning Smart Hider
off, changing animations and normal shutdown restore the notch's visibility.

## Validation

19 regression checks passed on Linux with mocked Windows queries, along with
Python compilation and plugin startup/shutdown checks. User testing confirmed
hover behavior and a saved Windows screenshot containing the expanded panel.
Those checks do not guarantee every Fenn, Windows or multi-monitor setup.

Run the tests with `python -m unittest discover -s tests -v`.
