"""Smart Hider for Fenn: hides the notch while an app window is under it.

Every 0.2 s it looks at the windows on screen (cheap: one EnumWindows call).
When a window reaches into the notch's spot at the top of the screen, the
notch is hidden; it comes back when the window moves away, or right away when
you push the pointer against the top edge above it. Nothing is sent to Fenn
unless something changed.
"""

import sys
import time

import fenn
import winwatch as ww

app = fenn.Plugin()

DEFAULTS = {
    "enabled": True,      # smart hiding on
    "reveal": True,       # pointer at the top edge brings the notch back
    "active_only": False, # only the window in front counts
    "delay_ms": 250,      # how long a window must be under the notch before it hides
    "zone_pt": 44,        # how far down from the top edge counts as "under the notch"
}
settings = {**DEFAULTS, **(app.load("settings", {}) or {})}

# Notch windows this plugin hid (hwnd -> last known rect), saved so a crash
# never leaves the notch hidden: the next start shows them again.
hidden = {}
covered_since = {}       # hwnd -> when a window first came under it
revealed_until = {}      # hwnd -> keep shown until (pointer reveal)
status = {"notches": 0, "covering": "", "hidden": 0}
REVEAL_HOLD = 0.8        # seconds the notch stays after the pointer leaves it


def save_hidden():
    app.save("hidden", [int(h) for h in hidden])


def restore_after_crash():
    for h in app.load("hidden", []) or []:
        if ww.is_window(h):
            ww.show(h)
    app.save("hidden", [])


def show_all():
    for h in list(hidden):
        ww.show(h)
    hidden.clear()
    save_hidden()


def zone_for(notch_rect, monitor, scale):
    """The strip at the top of the screen that the notch covers."""
    depth = settings["zone_pt"] * scale
    return ww.Rect(notch_rect.left, monitor.top, notch_rect.right, int(monitor.top + depth))


def window_under(zone, wins, notch_hwnd):
    """The first app window (front to back) reaching into the zone, or None."""
    front = ww.foreground_root() if settings["active_only"] else None
    for w in wins:
        if w.hwnd == notch_hwnd or w.exe in ww.FENN_EXES or ww.is_shell(w):
            continue
        if front is not None and w.hwnd != front:
            continue
        if ww.intersects(w.rect, zone):
            return w
    return None


def tick():
    if not settings["enabled"]:
        if hidden:
            show_all()
            update_status(0, "", 0)
        return

    now = time.monotonic()
    wins = ww.snapshot()
    notches = {n.hwnd: n for n in ww.find_notches(wins)}
    # Notches we hid are invisible now, so snapshot() skips them: add them back.
    for h, (rect, mon, scale) in list(hidden.items()):
        if not ww.is_window(h):
            del hidden[h]
            save_hidden()
        elif h not in notches:
            notches[h] = ww.Notch(h, rect, mon, scale)

    pointer = ww.cursor()
    covering_name = ""
    for h, n in notches.items():
        zone = zone_for(n.rect, n.monitor, n.scale)
        under = window_under(zone, wins, h)
        if under is not None and not covering_name:
            covering_name = ww.title(under.hwnd) or under.exe

        # Pointer: inside the (visible) notch or panel keeps it; touching the
        # top edge above a hidden notch brings it back.
        if pointer is not None:
            x, y = pointer
            current = ww.window_rect(h) if h not in hidden else None
            inside = current is not None and ww.contains(current, x, y)
            edge = settings["reveal"] and y <= n.monitor.top + 1 and zone.left - 24 <= x <= zone.right + 24
            if inside or edge:
                revealed_until[h] = now + REVEAL_HOLD
        held = revealed_until.get(h, 0) > now or app.page_open

        if under is None or held:
            covered_since.pop(h, None)
            if h in hidden:
                ww.show(h)
                del hidden[h]
                save_hidden()
        else:
            since = covered_since.setdefault(h, now)
            if h not in hidden and now - since >= settings["delay_ms"] / 1000:
                hidden[h] = (n.rect, n.monitor, n.scale)
                save_hidden()
                ww.hide(h)
            elif h in hidden and ww.is_visible(h):
                ww.hide(h)  # Fenn showed it again on its own

    update_status(len(notches), covering_name, len(hidden))


def update_status(notches, covering, hidden_count):
    new = {"notches": notches, "covering": covering, "hidden": hidden_count}
    if new != status:
        status.update(new)
        draw()


# Drawing ---------------------------------------------------------------------

def draw():
    on = settings["enabled"]
    icon = "eye-slash" if on else "eye"
    tip = "Smart Hider: on" if on else "Smart Hider: off"
    if app.tile_size in ("wide", "large"):
        app.tile(fenn.row([
            fenn.icon(icon, size=24, color="accent" if on else "dim"),
            fenn.column([
                fenn.text("Smart hide", size="small", color="dim"),
                fenn.text("On" if on else "Off", size="title"),
            ], gap=0),
        ], gap=10, align="center", tooltip=tip))
    else:
        app.tile(fenn.column([fenn.icon(icon, size=26, color="accent" if on else "dim")],
                             align="center", justify="center", tooltip=tip))
    app.active(on)

    if status["notches"] == 0 and not status["hidden"]:
        found = "Fenn's notch wasn't found yet. Is Fenn's notch on screen?" if sys.platform == "win32" else "Only works on Windows."
    else:
        screens = status["notches"]
        found = f"Watching the notch on {screens} screen{'s' if screens != 1 else ''}."
    if not on:
        now_text = "Smart hiding is off."
    elif status["covering"]:
        now_text = f"Under the notch: {status['covering'][:60]}"
    else:
        now_text = "Nothing is under the notch."

    app.page(fenn.column([
        fenn.card([
            fenn.row([
                fenn.icon("eye-slash", size=22, color="accent"),
                fenn.column([
                    fenn.text("Hide the notch when a window is under it", bold=True),
                    fenn.text("Shortcut: Ctrl+Alt+Shift+H", size="small", color="dim"),
                ], gap=0),
                fenn.spacer(),
                fenn.toggle("enabled", settings["enabled"]),
            ], align="center", gap=10),
        ]),
        fenn.card([
            fenn.row([fenn.text("Bring it back when the pointer touches the top edge"), fenn.spacer(),
                      fenn.toggle("reveal", settings["reveal"])], align="center"),
            fenn.row([fenn.text("Only the window in front counts"), fenn.spacer(),
                      fenn.toggle("active_only", settings["active_only"])], align="center"),
            fenn.row([fenn.text("Hide after", size="small", color="dim"),
                      fenn.slider("delay_ms", settings["delay_ms"], min=0, max=1500, step=50),
                      fenn.text(f"{settings['delay_ms']} ms", size="small", color="dim")], align="center"),
            fenn.row([fenn.text("Watch depth", size="small", color="dim"),
                      fenn.slider("zone_pt", settings["zone_pt"], min=16, max=120, step=4),
                      fenn.text(f"{settings['zone_pt']} pt", size="small", color="dim")], align="center"),
        ], gap=8),
        fenn.row([fenn.icon("monitor", size=16, color="dim"), fenn.text(found, size="small", color="dim", wrap=True)],
                 align="center", gap=6),
        fenn.row([fenn.icon("app-window", size=16, color="dim"), fenn.text(now_text, size="small", color="dim", wrap=True)],
                 align="center", gap=6),
    ], gap=8, scroll=True))


# Events ----------------------------------------------------------------------

def set_setting(key, value):
    settings[key] = value
    app.save("settings", settings)
    if key == "enabled" and not value:
        show_all()
    draw()


for key in ("enabled", "reveal", "active_only"):
    app.on(key)(lambda e, k=key: set_setting(k, bool(e.get("value"))))


@app.on("delay_ms")
def _(e):
    if e.get("kind") == "commit":
        set_setting("delay_ms", int(e.get("value", DEFAULTS["delay_ms"])))


@app.on("zone_pt")
def _(e):
    if e.get("kind") == "commit":
        set_setting("zone_pt", int(e.get("value", DEFAULTS["zone_pt"])))


@app.on_message("hotkey")
def _(m):
    set_setting("enabled", not settings["enabled"])


@app.on_message("layout")
def _(m):
    if m.get("target") == "tile":
        draw()


@app.on_message("shutdown")
def _(m):
    # Never leave the notch hidden when the plugin stops.
    show_all()


if __name__ == "__main__":
    restore_after_crash()
    draw()
    app.every(0.2, tick)
    app.run()
    show_all()
