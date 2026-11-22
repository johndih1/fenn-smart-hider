"""Smart Hider for Fenn: tucks the notch away while an app window is under it.

About 5 times a second it looks at the windows on screen (one EnumWindows
call). When an app window reaches into the notch's spot at the top of the
screen, the notch slides up off the screen with an eased animation, and slides
back down when the window moves away or when you push the pointer against the
top edge.

It moves Fenn's window instead of hiding it: hiding made Fenn re-lay-out its
window and show it again (the jumping). Moving keeps Fenn's window "visible",
so Fenn has nothing to react to. If Fenn still pulls the notch back, the
plugin leaves it alone until that window moves away, instead of fighting.

Nothing is sent to Fenn unless something on the tile or page changed.
"""

import sys
import time

import debug  # DEBUG
import fenn
import media
import winwatch as ww

app = fenn.Plugin()
dbg = debug.Recorder(app.data_dir)  # DEBUG

DEFAULTS = {
    "enabled": True,      # smart hiding on
    "reveal": True,       # pointer held at the top edge brings the notch back
    "reveal_ms": 150,     # pop-up delay: hold the pointer at the top this long (a quick tab reach doesn't count)
    "keep_for_media": True,  # peek when music starts or the song changes
    "peek_ms": 5000,         # ...for this long
    "active_only": False, # only the window in front counts
    "delay_ms": 250,      # how long a window must be under the notch before it hides
    "zone_pt": 44,        # how far down from the top edge counts as "under the notch"
    "notch_width_pt": 300,  # width of the notch itself (for "on the notch" vs "near it")
    "instant_fallback": True,   # if Fenn won't let its notch move: hide it in place instead
    "animation": "wipe",        # in-place animation: wipe (retract upward), fade or none
    "stay_ms": 2500,            # after you've used or called up the notch, it stays this long
    "nearness": "low",          # with music: how readily it moves away when the pointer comes near
}
ANIMATIONS = ["wipe", "fade", "none"]
NEARNESS_LEVELS = ["low", "medium", "high"]
# nearness -> (how near counts, in pt around the notch; how long the pointer must stay near, s)
NEARNESS = {"low": (50, 0.6), "medium": (70, 0.3), "high": (90, 0.0)}
CHOICES = {"animation": ANIMATIONS, "nearness": NEARNESS_LEVELS}
def clean_settings(raw):
    """Settings from disk, with anything missing or of the wrong type reset."""
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        for k, default in DEFAULTS.items():
            v = raw.get(k)
            if isinstance(default, bool):
                if isinstance(v, bool):
                    out[k] = v
            elif isinstance(default, str):
                if v in CHOICES.get(k, ()):
                    out[k] = v
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = int(v)
    out["delay_ms"] = min(max(out["delay_ms"], 0), 1500)
    out["zone_pt"] = min(max(out["zone_pt"], 16), 120)
    out["reveal_ms"] = min(max(out["reveal_ms"], 0), 1500)
    out["notch_width_pt"] = min(max(out["notch_width_pt"], 120), 800)
    out["stay_ms"] = min(max(out["stay_ms"], 500), 5000)
    out["peek_ms"] = min(max(out["peek_ms"], 2000), 15000)
    return out


settings = clean_settings(app.load("settings", {}))

status = {"notches": 0, "covering": "", "hidden": 0, "seen": [], "parent": "", "backoff": False, "why": ""}
VERSION = "1.13.0"

HIDE_SECONDS = 0.30       # hiding animation
SHOW_SECONDS = 0.36       # showing animation
IDLE = 0.2                # tick rate otherwise
NOTCH_WIDTH_PT = 420      # assumed notch width when Fenn's window is much wider
FIGHTS_TO_BACK_OFF = 2    # Fenn moved it back this many times within FIGHT_WINDOW s:
FIGHT_WINDOW = 3.0        # then leave the notch alone until that window goes away
SETTLE = 0.4              # Fenn's window must be still this long before we move it...
SETTLE_MAX = 1.5          # ...but never wait longer than this after a window came under it
JITTER = 2                # pixel changes this small don't count as Fenn moving its window
PROBE_PX = 2              # test nudge before the first slide: does Fenn let its notch move?
PROBE_WAIT = 0.15         # seconds to let the nudge land before checking
NOTCH_HEIGHT_PT = 56      # visible notch height inside Fenn's tall transparent window (wipe range)
EDGE_STILL_PT = 6         # the pointer may wander this much while resting at the top edge
TOP_BAND_PT = 8           # "at the top edge" = within this of the top (no pixel-perfect aim needed)
NEAR_TOP_PT = 120         # pointer this close to the top: check it 20x a second (cheap, pointer only)
SPOT_MARGIN_PT = 8        # this close around the notch counts as "on it"
ABOVE_BAND_PT = 60        # with a monitor above, the pointer overshoots onto it: this much of it counts too
EDGE_POLL = 0.05          # check this often while the pointer rests at the edge
# (how near counts as "coming near" is the "nearness" setting)
TAB_GRACE = 1.0           # after leaving the tabs, wait this long before music brings the notch back

# Media (from media.py): is something playing, the current song's code, and
# until when the notch peeks out because music started or the song changed.
playing = {"now": False, "error": "", "track": None, "peek_until": 0.0}


def peek():
    playing["peek_until"] = time.monotonic() + settings["peek_ms"] / 1000

# Fenn's closed (collapsed) notch height per screen size, remembered across
# restarts: needed to tell an open or pinned panel apart from the closed notch
# even when the plugin starts while the panel is open (installing or updating
# it by dropping the zip on the open notch does exactly that).
collapsed = app.load("collapsed", {}) or {}


def screen_key(sc):
    m = sc.monitor
    return f"{m.right - m.left}x{m.bottom - m.top}@{sc.scale:g}"


def learn_collapsed(sc, h, height):
    """Remember the smallest height seen for this window (and this screen size)."""
    key = screen_key(sc)
    known = collapsed.get(key)
    if isinstance(known, (int, float)) and known > 0:
        height = min(height, int(known))
    if sc.min_h.get(h) is None or height < sc.min_h[h]:
        sc.min_h[h] = height
    if not isinstance(known, (int, float)) or height < known:
        collapsed[key] = height
        app.save("collapsed", collapsed)


def cubic_bezier(x1, y1, x2, y2):
    """An easing curve like CSS cubic-bezier(): progress 0..1 -> eased 0..1."""
    def coord(t, a, b):
        return 3 * a * (1 - t) ** 2 * t + 3 * b * (1 - t) * t ** 2 + t ** 3

    def ease(p):
        if p <= 0:
            return 0.0
        if p >= 1:
            return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(30):  # find t where x(t) = p
            mid = (lo + hi) / 2
            if coord(mid, x1, x2) < p:
                lo = mid
            else:
                hi = mid
        return coord((lo + hi) / 2, y1, y2)
    return ease


# Gentle curves, no jumps at either end: showing glides in and settles softly
# (CSS "ease"), hiding speeds up and slows down evenly (CSS "ease-in-out").
ease_out = cubic_bezier(0.25, 0.1, 0.25, 1.0)    # showing
ease_in_out = cubic_bezier(0.42, 0.0, 0.58, 1.0)  # hiding


class Screen:
    """Fenn's notch window(s) on one monitor, moved together."""

    def __init__(self, monitor, scale):
        self.monitor, self.scale = monitor, scale
        self.home = {}           # hwnd -> raw Rect where Fenn put it (unmoved)
        self.shape = {}          # hwnd -> visible Rect at home (for the zone)
        self.hidden = False      # target: tucked away
        self.offset = 0.0        # pixels moved up right now (0 = at home)
        self.anim = None         # (from, to, start, seconds, easing)
        self.covered_since = None
        self.revealed_until = 0.0
        self.fights = []
        self.paused_for = None   # window we gave up on (Fenn kept the notch over it)
        self.last_under = None
        self.parked = False      # hidden with ShowWindow (monitor above, or instant fallback)
        self.min_h = {}          # hwnd -> smallest height seen (Fenn's collapsed notch)
        self.movable = None      # does Fenn let its notch move? None = not tested yet
        self.probe_at = None     # when the test nudge was made
        self.vis = 1.0           # in-place animation: 1 = fully shown, 0 = gone
        self.fade = None         # (from, to, start, seconds, easing, mode) while animating in place
        self.wiped = set()       # windows that fade can't handle, wiped instead
        self.edge_since = None   # pointer resting at the top edge since...
        self.edge_anchor = None  # ...around this point
        self.near_since = None   # with music: pointer near the notch since
        self.above = None        # is there a monitor above? (checked now and then)
        self.above_checked = 0.0
        self.tab_reach_until = 0.0  # music keeps it up, but the user is on their tabs
        self.still_since = time.monotonic()  # Fenn's window(s) last changed
        self.dbg_moving = self.dbg_revealed = False  # DEBUG
        self.dbg_under = None  # DEBUG

    def hide_offset(self):
        bottom = max(r.bottom for r in self.home.values())
        return bottom - self.monitor.top + 6

    def overlay(self, r):
        """Fenn draws its notch in a wide, mostly transparent window."""
        return r.right - r.left > (self.monitor.right - self.monitor.left) * 0.6

    def expanded(self):
        """Fenn's panel is open (its window grew from its collapsed size)."""
        grow = 40 * self.scale  # the panel adds ~100 pt; small size changes are not it
        return any(r.bottom - r.top > self.min_h.get(h, r.bottom - r.top) + grow for h, r in self.home.items())

    def rest(self, x, y, now, zone, on_spot):
        """Is the pointer resting at the top edge (or on the notch's spot), and
        has it rested there for the pop-up delay? -> (at_edge, resting, ready)"""
        m = self.monitor
        if self.above is None or now - self.above_checked > 5:
            self.above, self.above_checked = ww.monitor_above(m), now
        above = ABOVE_BAND_PT * self.scale if self.above else 0
        at_edge = (settings["reveal"] and zone.left - 24 <= x <= zone.right + 24
                   and m.top - above <= y <= m.top + TOP_BAND_PT * self.scale)
        resting = at_edge or (settings["reveal"] and on_spot)
        still = EDGE_STILL_PT * self.scale
        if not resting:
            self.edge_since = self.edge_anchor = None
        elif self.edge_anchor is None or abs(x - self.edge_anchor[0]) > still or abs(y - self.edge_anchor[1]) > still:
            self.edge_since, self.edge_anchor = now, (x, y)  # (re)start resting
        ready = resting and now - self.edge_since >= settings["reveal_ms"] / 1000
        return at_edge, resting, ready

    def pill(self):
        """Where the notch itself is: centred, `notch_width_pt` wide, `zone_pt` tall."""
        zone = self.zone()
        centre, half = (zone.left + zone.right) / 2, settings["notch_width_pt"] * self.scale / 2
        return ww.Rect(int(centre - half), self.monitor.top, int(centre + half),
                       int(self.monitor.top + settings["zone_pt"] * self.scale))

    def pointer_on_notch(self, zone, x, y):
        """On the notch itself, or on Fenn's open panel. Not merely inside the
        big transparent window around it."""
        if self.offset >= 1 or self.parked:
            return False
        for r in self.shape.values():
            if not self.overlay(r):
                area = r
            elif self.expanded():
                area = ww.Rect(zone.left, r.top, zone.right, r.bottom)  # the open panel
            else:
                area = zone  # just the pill
            if ww.contains(area, x, y):
                return True
        return False

    def start_probe(self, now):
        """Nudge the notch 2 px to see whether Fenn lets it move."""
        for h, r in self.home.items():
            ww.move(h, r.left, r.top - PROBE_PX)
        self.probe_at = now
        dbg.event("probe_start")  # DEBUG

    def finish_probe(self):
        results = {}
        for h, r in self.home.items():
            raw = ww.raw_rect(h)
            results[h] = raw is not None and abs(raw.top - (r.top - PROBE_PX)) <= 1
            ww.move(h, r.left, r.top)  # put it back
        self.movable = all(results.values()) if results else None
        self.probe_at = None
        dbg.event("probe_result", movable=self.movable, windows=results)  # DEBUG
        if self.movable is False:
            print("smart-hider: Fenn holds its notch in place; sliding is not possible", file=sys.stderr)

    def zone(self):
        """The strip at the top of the screen the notch covers."""
        pill = min(self.shape.values(), key=lambda r: (r.right - r.left) * (r.bottom - r.top))
        left, right = pill.left, pill.right
        if right - left > (self.monitor.right - self.monitor.left) * 0.6:
            # A wide (mostly transparent) Fenn window: watch the middle of it.
            centre, half = (left + right) / 2, NOTCH_WIDTH_PT * self.scale / 2
            left, right = int(centre - half), int(centre + half)
        depth = settings["zone_pt"] * self.scale
        return ww.Rect(left, self.monitor.top, right, int(self.monitor.top + depth))

    def place(self):
        for h, r in self.home.items():
            ww.move(h, r.left, r.top - round(self.offset))

    def slide(self, hidden, now):
        if hidden == self.hidden:
            return  # already there, or already sliding there
        if self.movable is False:
            self.toggle_instant(hidden)
            return
        self.hidden = hidden
        target = self.hide_offset() if hidden else 0.0
        if self.parked and not hidden:
            for h in self.home:
                ww.show(h)
            self.parked = False
        seconds, easing = (HIDE_SECONDS, ease_in_out) if hidden else (SHOW_SECONDS, ease_out)
        self.anim = (self.offset, target, now, seconds, easing)
        dbg.event("slide_start", dir="hide" if hidden else "show", offset=self.offset, target=target)  # DEBUG
        save_moved()

    def step(self, now):
        """Advance the animation. Returns True while it runs."""
        if self.anim is None:
            return False
        start_off, target, t0, seconds, easing = self.anim
        p = min(1.0, (now - t0) / seconds)
        self.offset = start_off + (target - start_off) * easing(p)
        self.place()
        if p < 1.0:
            return True
        self.anim = None
        dbg.event("slide_done", dir="hide" if self.hidden else "show", offset=self.offset,  # DEBUG
                  actual=[tuple(ww.raw_rect(h) or ()) for h in self.home])  # DEBUG
        if self.hidden and ww.monitor_above(self.monitor):
            # Sliding up would show it on the monitor above: hide it there.
            for h in self.home:
                ww.hide(h)
            self.parked = True
        save_moved()
        return False

    # In place: when Fenn won't let its notch move, hide it where it is.

    def wipe_height(self, h):
        """How much of a window to show at full visibility while wiping. In
        Fenn's tall transparent window only the top part (the notch) shows."""
        r = self.home[h]
        height = r.bottom - r.top
        return min(height, round(NOTCH_HEIGHT_PT * self.scale)) if self.overlay(r) else height

    def apply_vis(self, mode):
        for h, r in self.home.items():
            if mode == "fade" and h not in self.wiped:
                if ww.set_alpha(h, 255 * self.vis):
                    continue
                self.wiped.add(h)  # it draws its own transparency: wipe this one
            ww.clip(h, r.right - r.left, self.wipe_height(h) * self.vis)

    def clear_effects(self):
        for h in self.home:
            ww.unclip(h)
            ww.unfade(h)
        self.wiped.clear()

    def toggle_instant(self, hidden):
        """Fallback when Fenn won't let its notch move: hide/show it in place,
        animated (wipe or fade), or at once with animation "none". It comes back
        at exactly its old rectangle so it doesn't jump."""
        if hidden and not settings["instant_fallback"]:
            return
        mode = settings["animation"]
        self.hidden = hidden
        if mode == "none":
            self.fade = None
            for h, r in self.home.items():
                if hidden:
                    ww.hide(h)
                else:
                    ww.show_at(h, r)
            self.parked, self.vis = hidden, 0.0 if hidden else 1.0
            if not hidden:
                self.clear_effects()
            dbg.event("instant", dir="hide" if hidden else "show")  # DEBUG
            save_moved()
            return
        now = time.monotonic()
        if not hidden and self.parked:
            # Start invisible, show at the old spot, then animate in.
            self.vis = 0.0
            self.apply_vis(mode)
            for h, r in self.home.items():
                ww.show_at(h, r)
            self.parked = False
        seconds, easing = (HIDE_SECONDS, ease_in_out) if hidden else (SHOW_SECONDS, ease_out)
        self.fade = (self.vis, 0.0 if hidden else 1.0, now, seconds, easing, mode)
        dbg.event("inplace_start", dir="hide" if hidden else "show", mode=mode, vis=self.vis)  # DEBUG
        save_moved()

    def step_fade(self, now):
        """Advance the in-place animation. Returns True while it runs."""
        if self.fade is None:
            return False
        start, target, t0, seconds, easing, mode = self.fade
        p = min(1.0, (now - t0) / seconds)
        self.vis = start + (target - start) * easing(p)
        self.apply_vis(mode)
        if p < 1.0:
            return True
        self.fade = None
        if self.hidden:
            for h in self.home:
                ww.hide(h)
            self.parked = True
        else:
            self.clear_effects()
        dbg.event("inplace_done", dir="hide" if self.hidden else "show")  # DEBUG
        save_moved()
        return False

    def busy(self):
        """True while we have it moved, moving, parked or being tested."""
        return (bool(self.offset) or self.anim is not None or self.parked or self.probe_at is not None
                or self.fade is not None or self.vis < 1)

    def snap_home(self):
        """Instantly back where Fenn put it (shutdown, crash recovery)."""
        if self.parked:
            for h, r in self.home.items():
                ww.show_at(h, r)
            self.parked = False
        self.clear_effects()
        self.vis, self.fade = 1.0, None
        self.offset, self.anim, self.hidden, self.probe_at = 0.0, None, False, None
        self.place()


screens = {}   # monitor Rect -> Screen
owner = {}     # hwnd -> the one Screen that moves it


def save_moved():
    """Remember where moved notches belong, so a crash never strands them.
    The process id is kept too: a window handle can be reused by another app."""
    moved = {str(h): [r.left, r.top, ww.window_pid(h), sc.parked, ww.faded_style(h)]
             for sc in screens.values() if sc.offset or sc.hidden or sc.vis < 1 for h, r in sc.home.items()}
    app.save("moved", moved)


def restore_after_crash():
    for h, entry in (app.load("moved", {}) or {}).items():
        try:
            h, (left, top, pid, parked, style) = int(h), (list(entry) + [None])[:5]
        except (TypeError, ValueError):
            continue  # an old or damaged record
        # Only if it is still the same program's window.
        if ww.is_window(h) and pid and ww.window_pid(h) == pid:
            ww.unclip(h)  # undo a wipe that was cut short
            if style is not None:
                ww.restore_style(h, style)  # undo a fade
            if parked:
                ww.show(h)
            ww.move(h, left, top)
    app.save("moved", {})


def show_all():
    for sc in screens.values():
        sc.snap_home()
    save_moved()


def window_under(zone, wins):
    """The first app window (front to back) reaching into the zone, or None."""
    front = ww.foreground_root() if settings["active_only"] else None
    for w in wins:
        if ww.is_fenn(w) or ww.is_shell(w):
            continue
        if front is not None and w.hwnd != front:
            continue
        if ww.intersects(w.rect, zone):
            return w
    return None


def track(wins, now):
    """Find Fenn's notch windows and keep each Screen's home positions current."""
    seen = set()
    for n in ww.find_notches(wins):
        raw = ww.raw_rect(n.hwnd)
        if raw is None:
            continue
        seen.add(n.hwnd)
        current = owner.get(n.hwnd)
        if current is not None and current.busy():
            continue  # we moved it: it stays with its screen (it may look like it's on another)
        sc = screens.get(n.monitor)
        if sc is None:
            sc = screens[n.monitor] = Screen(n.monitor, n.scale)
            dbg.event("notch_found", monitor=tuple(n.monitor), scale=n.scale)  # DEBUG
        if current is not None and current is not sc:
            # The monitor layout changed: hand the window over, never share it.
            dbg.event("handover", hwnd=n.hwnd, to=tuple(n.monitor))  # DEBUG
            current.home.pop(n.hwnd, None)
            current.shape.pop(n.hwnd, None)
        owner[n.hwnd] = sc
        if n.hwnd not in sc.home:
            # A new window (Fenn opened a panel): it starts at its real spot.
            sc.home[n.hwnd], sc.shape[n.hwnd] = raw, n.rect
            sc.still_since = now
            learn_collapsed(sc, n.hwnd, raw.bottom - raw.top)
            sc.movable = None  # a new window (e.g. Fenn restarted): test again
            dbg.event("window_added", hwnd=n.hwnd, rect=tuple(raw), visible=tuple(n.rect))  # DEBUG
            if sc.offset:
                sc.place()
        elif not sc.busy():
            old = sc.home[n.hwnd]
            if max(abs(a - b) for a, b in zip(old, raw)) > JITTER:
                sc.still_since = now  # Fenn is moving/resizing it (its own animation)
                if not sc.dbg_moving:  # DEBUG
                    sc.dbg_moving = True  # DEBUG
                    dbg.event("fenn_moving", hwnd=n.hwnd, old=tuple(old), new=tuple(raw))  # DEBUG
            elif sc.dbg_moving and now - sc.still_since >= SETTLE:  # DEBUG
                sc.dbg_moving = False  # DEBUG
                dbg.event("fenn_still", hwnd=n.hwnd, rect=tuple(raw))  # DEBUG
            sc.home[n.hwnd], sc.shape[n.hwnd] = raw, n.rect   # follow Fenn's own changes
            if raw.bottom - raw.top < sc.min_h.get(n.hwnd, 1 << 30):
                learn_collapsed(sc, n.hwnd, raw.bottom - raw.top)

    # Did Fenn show again a notch we hid instantly?
    for sc in screens.values():
        if sc.parked and sc.fade is None and sc.movable is False and any(ww.is_visible(h) for h in sc.home):
            sc.fights = [t for t in sc.fights if now - t < FIGHT_WINDOW] + [now]
            dbg.event("fenn_reshowed", fights=len(sc.fights))  # DEBUG
            if len(sc.fights) >= FIGHTS_TO_BACK_OFF:
                sc.paused_for = sc.last_under
                sc.fights.clear()
                sc.toggle_instant(False)
            else:
                for h in sc.home:
                    ww.hide(h)

    # Did Fenn move a window we have tucked away?
    for sc in screens.values():
        if sc.anim is not None or sc.parked or not sc.offset:
            continue
        for h in list(sc.home):
            raw = ww.raw_rect(h)
            if raw is None:
                continue
            expected = sc.home[h].top - round(sc.offset)
            if abs(raw.top - expected) <= 3:
                continue
            put_back = raw.top >= sc.monitor.top
            sc.home[h] = ww.Rect(raw.left, raw.top if put_back else raw.top + round(sc.offset),
                                 raw.right, raw.bottom if put_back else raw.bottom + round(sc.offset))
            sc.fights = [t for t in sc.fights if now - t < FIGHT_WINDOW] + [now]
            dbg.event("fenn_moved_back", hwnd=h, expected=expected, actual=tuple(raw), fights=len(sc.fights))  # DEBUG
            if len(sc.fights) >= FIGHTS_TO_BACK_OFF:
                print("smart-hider: Fenn keeps moving the notch back; backing off", file=sys.stderr)
                # Don't cycle (it flickers): wait until this window goes away.
                sc.paused_for = sc.last_under
                dbg.event("back_off", under=sc.last_under)  # DEBUG
                sc.fights.clear()
                sc.slide(False, now)
            else:
                sc.place()
            break

    # Forget windows that are gone, or that Fenn closed while at home.
    for key, sc in list(screens.items()):
        for h in list(sc.home):
            if not ww.is_window(h) or (h not in seen and not sc.busy()):
                sc.home.pop(h, None)
                sc.shape.pop(h, None)
                dbg.event("window_gone", hwnd=h, closed=not ww.is_window(h))  # DEBUG
                if owner.get(h) is sc:
                    del owner[h]
        if not sc.home:
            del screens[key]


last_scan = 0.0


def pointer_near_top(sc, x, y):
    m = sc.monitor
    above = ABOVE_BAND_PT * sc.scale if sc.above else 0
    return m.left <= x < m.right and m.top - above <= y <= m.top + NEAR_TOP_PT * sc.scale


def quick_reveal(now):
    """Pointer-only check (no window scan). Returns True if it handled this tick."""
    pointer = ww.cursor()
    if pointer is None:
        return False
    x, y = pointer
    near = False
    for sc in screens.values():
        if not sc.home or not pointer_near_top(sc, x, y):
            continue
        near = True
        if sc.hidden:
            _, _, ready = sc.rest(x, y, now, sc.zone(), on_notch_spot(sc, x, y))
            if ready:
                dbg.event("reveal", how="edge (quick)", pointer=pointer)  # DEBUG
                sc.revealed_until = now + settings["stay_ms"] / 1000
                sc.covered_since = None
                sc.slide(False, now)
    if not near:
        return False
    moving = any([sc.step(now) or sc.step_fade(now) for sc in screens.values()])
    if moving:
        ww.vsync()
    app.retime(tick, 0 if moving else EDGE_POLL)
    return True


def on_notch_spot(sc, x, y):
    pill, margin = sc.pill(), SPOT_MARGIN_PT * sc.scale
    m = sc.monitor
    return (m.left <= x < m.right and m.top <= y < m.bottom and
            ww.contains(ww.Rect(pill.left - margin, pill.top, pill.right + margin, pill.bottom + margin), x, y))
last_wins = []  # DEBUG
dbg_state = {"move_errors": 0, "drawn": None, "drawn_at": 0.0}  # DEBUG


def tick():
    global last_scan
    now = time.monotonic()
    animating = any(sc.anim is not None or sc.fade is not None for sc in screens.values())
    if animating:
        # Mid-animation: only draw the next frame (no window scan, which could
        # cost a frame), then wait for the screen's next refresh so frames are
        # evenly spaced. One cheap check: the mouse went onto a notch that's
        # going away -> bring it straight back.
        pointer = ww.cursor()
        for sc in screens.values():
            if sc.hidden and pointer is not None and sc.home and on_notch_spot(sc, *pointer):
                sc.revealed_until = now + settings["stay_ms"] / 1000
                sc.slide(False, now)
        still = any([sc.step(now) or sc.step_fade(now) for sc in screens.values()])
        if still:
            ww.vsync()
        app.retime(tick, 0 if still else IDLE)
        return
    if now - last_scan < IDLE * 0.9 and settings["enabled"]:
        # Between full scans, while the pointer is near the top: a cheap
        # pointer-only check 20 times a second, so the pop-up delay starts the
        # moment you reach the edge and the notch pops up right when it ends.
        if quick_reveal(now):
            return
    if not settings["enabled"] and not any(sc.busy() for sc in screens.values()):
        # Off and nothing to put back: no scanning at all.
        app.retime(tick, IDLE)
        update_status(len(screens), "", 0, [], False)
        return
    last_scan = now
    wins = ww.snapshot()
    last_wins[:] = wins  # DEBUG
    track(wins, now)
    pointer = ww.cursor()
    covering_name = ""
    for sc in screens.values():
        if sc.probe_at is not None and now - sc.probe_at >= PROBE_WAIT:
            sc.finish_probe()

    for sc in screens.values():
        if not settings["enabled"]:
            sc.covered_since = None
            sc.slide(False, now)
            continue
        zone = sc.zone()
        under = window_under(zone, wins)
        sc.last_under = under.hwnd if under is not None else None
        if sc.last_under != sc.dbg_under:  # DEBUG
            sc.dbg_under = sc.last_under  # DEBUG
            if under is not None:  # DEBUG
                dbg.event("under", hwnd=under.hwnd, exe=under.exe, cls=under.cls, rect=tuple(under.rect),  # DEBUG
                          zone=tuple(zone))  # DEBUG
            else:  # DEBUG
                dbg.event("under_clear")  # DEBUG
        if sc.paused_for is not None and sc.last_under != sc.paused_for:
            dbg.event("back_off_end")  # DEBUG
            sc.paused_for = None  # that window moved away or another one came: try again
        if under is not None and not covering_name:
            # The title only matters on the page; a title that keeps changing
            # (a video timer) must not cause a redraw 5 times a second.
            covering_name = (ww.title(under.hwnd) or under.exe) if app.page_open else under.exe or "a window"

        media_hold = settings["keep_for_media"] and playing["now"] and now < playing["peek_until"]
        if pointer is not None:
            x, y = pointer
            m = sc.monitor
            on_screen = m.left <= x < m.right and m.top <= y < m.bottom  # not a monitor above/beside
            # Up only for the music, with a window under it: is the user going
            # for the notch, or for the tabs near it?
            media_only = media_hold and under is not None and not sc.expanded() and sc.revealed_until <= now
            # On the notch itself (its spot, a little margin around it).
            pill = sc.pill()
            spot_margin = SPOT_MARGIN_PT * sc.scale
            on_spot = on_screen and ww.contains(
                ww.Rect(pill.left - spot_margin, pill.top, pill.right + spot_margin, pill.bottom + spot_margin), x, y)
            # The mouse on the notch always counts as using it, music or not.
            inside = sc.pointer_on_notch(zone, x, y) and (on_spot or not media_only)
            # Bringing it back: rest at the top edge over the notch, or on the
            # notch's spot. A quick reach for browser tabs sweeps or clicks and
            # moves on, so it doesn't. With a monitor above, pushing up doesn't
            # stop at the edge (the pointer slides onto that monitor), so a band
            # across the border counts too.
            at_edge, resting_spot, edge = sc.rest(x, y, now, zone, on_spot)

            # Music holds the notch up over a window. When the pointer stays
            # *beside or below* it for a moment (the "nearness" setting), it
            # moves out of the way for your tabs. Never when you're on it.
            near_pt, near_wait = NEARNESS[settings["nearness"]]
            near = near_pt * sc.scale
            in_near = on_screen and not resting_spot and not on_spot and ww.contains(
                ww.Rect(pill.left - near, pill.top, pill.right + near, pill.bottom + near), x, y)
            if media_only and sc.tab_reach_until > now and (in_near or (at_edge and not on_spot)) and not edge:
                sc.tab_reach_until = now + TAB_GRACE  # already out of the way: stay out while on the tabs
                sc.near_since = None
            elif media_only and in_near:
                sc.near_since = sc.near_since or now
                if now - sc.near_since >= near_wait:
                    dbg.event("tab_reach", pointer=pointer)  # DEBUG
                    sc.tab_reach_until = now + TAB_GRACE
            else:
                sc.near_since = None
            if inside or edge:
                sc.revealed_until = now + settings["stay_ms"] / 1000  # lasts a while after you leave it
            if (sc.revealed_until > now) != sc.dbg_revealed:  # DEBUG
                sc.dbg_revealed = sc.revealed_until > now  # DEBUG
                dbg.event("reveal" if sc.dbg_revealed else "reveal_end",  # DEBUG
                          how="edge" if edge else "inside" if inside else "", pointer=pointer)  # DEBUG
        held = (sc.revealed_until > now or app.page_open or sc.paused_for is not None
                or (media_hold and sc.tab_reach_until <= now)  # music: keep showing it (not over your tabs)
                or (sc.expanded() and sc.offset < 1 and not sc.parked))  # Fenn's panel is open

        if under is None or held:
            sc.covered_since = None
            sc.slide(False, now)
        else:
            since = sc.covered_since = sc.covered_since or now
            settled = now - sc.still_since >= SETTLE or now - since >= SETTLE_MAX
            reaching_tabs = sc.tab_reach_until > now  # get out of the way at once
            if (now - since >= settings["delay_ms"] / 1000 or reaching_tabs) and settled and sc.probe_at is None:
                if sc.movable is None:
                    sc.start_probe(now)  # first time: check Fenn lets it move
                else:
                    sc.slide(True, now)

    animating = any([sc.step(now) or sc.step_fade(now) for sc in screens.values()])
    if animating:
        ww.vsync()
    resting = any(sc.edge_since is not None or sc.near_since is not None for sc in screens.values())
    if not resting and pointer is not None:
        resting = any(sc.hidden and pointer_near_top(sc, *pointer) for sc in screens.values())
    # Music holding the notch up over a window, and the pointer near the top:
    # watch closely so a reach for the tabs is caught quickly. Otherwise stay idle.
    if (not resting and pointer is not None and settings["keep_for_media"] and playing["now"]
            and now < playing["peek_until"]):
        resting = any(sc.last_under is not None and pointer[1] < sc.zone().bottom + 200 * sc.scale
                      for sc in screens.values())
    app.retime(tick, 0 if animating else EDGE_POLL if resting else IDLE)

    status["why"] = why_not_hidden(now)
    if ww.MOVE_ERRORS["count"] != dbg_state["move_errors"]:  # DEBUG
        dbg_state["move_errors"] = ww.MOVE_ERRORS["count"]  # DEBUG
        dbg.event("move_error", **ww.MOVE_ERRORS)  # DEBUG
    if dbg.verbose:  # DEBUG
        for sc in screens.values():  # DEBUG
            dbg.event("scan", under=sc.last_under, offset=sc.offset, hidden=sc.hidden,  # DEBUG
                      rects=[tuple(ww.raw_rect(h) or ()) for h in sc.home], why=status["why"])  # DEBUG
    if app.page_open and dbg.tab == 1 and now - dbg_state["drawn_at"] >= 0.5:  # DEBUG
        dbg_state["drawn_at"] = now  # DEBUG
        if debug_lines() != dbg_state["drawn"]:  # DEBUG
            draw()  # DEBUG
    seen = ww.describe_fenn(wins)[:6] if not screens else []
    backoff = any(sc.paused_for is not None for sc in screens.values())
    update_status(len(screens), covering_name, sum(sc.hidden for sc in screens.values()), seen, backoff)


def why_not_hidden(now):
    """A short reason when a window is under the notch but it isn't tucked away."""
    for sc in screens.values():
        if sc.last_under is None or sc.offset >= sc.hide_offset() - 1 or sc.parked or sc.fade is not None:
            continue
        if sc.movable is False and not settings["instant_fallback"]:
            return ("Fenn holds its notch in place, so it can't slide away. "
                    "Turn on \u201cHide in place\u201d above.")
        if sc.probe_at is not None:
            return "Checking whether Fenn lets its notch move…"
        if ww.MOVE_ERRORS["count"]:
            return f"Windows refused to move Fenn's notch (error {ww.MOVE_ERRORS['last']})."
        if sc.paused_for is not None:
            return "Fenn moved the notch back, so it's left alone until this window moves."
        if (settings["keep_for_media"] and playing["now"] and now < playing["peek_until"]
                and sc.tab_reach_until <= now):
            return "Showing what's playing for a moment (the song changed)."
        if sc.revealed_until > now:
            return "Kept visible: the pointer is on the notch."
        if app.page_open:
            return "Kept visible while this page is open. Close it to test."
        if sc.expanded():
            return ("Kept visible: Fenn's panel is open." if sc.revealed_until > now
                    else "Kept visible: the notch is pinned open.")
        if now - sc.still_since < SETTLE:
            return "Waiting for Fenn's notch to stop moving."
        if sc.anim is not None:
            return "Sliding…"
    return ""


def debug_text():
    now = time.monotonic()
    lines = [f"smart-hider {VERSION} · started by: {status['parent'] or 'unknown'} · Fenn pids {sorted(ww.FENN_PIDS)}",
             f"media playing: {playing['now']}  {('error: ' + playing['error']) if playing['error'] else ''}",
             f"settings: {settings}",
             f"move errors: {ww.MOVE_ERRORS}"]
    for i, sc in enumerate(screens.values(), 1):
        lines.append(f"screen {i}: monitor {tuple(sc.monitor)} scale {sc.scale}")
        lines.append(f"  zone {tuple(sc.zone())} · under: {sc.last_under} · hidden {sc.hidden} · offset {sc.offset:.0f}"
                     f" · anim {sc.anim is not None} · still for {now - sc.still_since:.1f}s"
                     f" · covered for {(now - sc.covered_since) if sc.covered_since else 0:.1f}s"
                     f" · paused {sc.paused_for} · fights {len(sc.fights)} · movable {sc.movable}"
                     f" · expanded {sc.expanded()} · parked {sc.parked} · min heights {sc.min_h}"
                     f" · vis {sc.vis:.2f} · in-place anim {sc.fade is not None} · wiped {sorted(sc.wiped)}")
        for h, r in sc.home.items():
            now_r = ww.raw_rect(h)
            lines.append(f"  window {h}: home {tuple(r)} · now {tuple(now_r) if now_r else None}")
    if not screens:
        lines += ["no notch found; Fenn windows seen:"] + status["seen"]
    return "\n".join(lines)


drawn_why = [""]


def update_status(notches, covering, hidden_count, seen=None, backoff=False):
    new = {**status, "notches": notches, "covering": covering, "hidden": hidden_count, "why": status["why"],
           "seen": seen if seen is not None else status["seen"], "backoff": backoff}
    if new != status or status["why"] != drawn_why[0]:
        status.update(new)
        drawn_why[0] = status["why"]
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
        found = (f"Fenn's notch wasn't found. Started by: {status['parent'] or 'unknown'}."
                 if sys.platform == "win32" else "Only works on Windows.")
    else:
        count = status["notches"]
        found = f"Watching the notch on {count} screen{'s' if count != 1 else ''}."
    if not on:
        now_text = "Smart hiding is off."
    elif status["backoff"]:
        now_text = "Fenn keeps the notch over this window, so it's left alone until the window moves."
    elif status["covering"]:
        now_text = f"Under the notch: {status['covering'][:60]}"
    else:
        now_text = "Nothing is under the notch."

    tabs = fenn.chips("tab", ["Settings", "Debug"], selected=dbg.tab)  # DEBUG
    if dbg.tab == 1:  # DEBUG
        app.page(debug_view(tabs))  # DEBUG
        return  # DEBUG
    app.page(fenn.column([
        tabs,  # DEBUG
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
            fenn.row([fenn.column([fenn.text("Peek when the song changes"),
                                   fenn.text("Shows the notch for a moment when music starts or the song changes.",
                                             size="small", color="dim")], gap=0),
                      fenn.spacer(), fenn.toggle("keep_for_media", settings["keep_for_media"])], align="center"),
            fenn.row([fenn.text("Peek for"), fenn.spacer(),
                      fenn.slider("peek_ms", settings["peek_ms"], min=2000, max=15000, step=500, width=220),
                      fenn.text(f"{settings['peek_ms'] / 1000:g} s", size="small", color="dim")], align="center"),
            fenn.row([fenn.column([fenn.text("Move-away sensitivity"),
                                   fenn.text("While peeking: how quickly it makes room when your pointer is near it.",
                                             size="small", color="dim")], gap=0),
                      fenn.spacer(),
                      fenn.chips("nearness", ["Low", "Medium", "High"],
                                 selected=NEARNESS_LEVELS.index(settings["nearness"]))], align="center"),
            *([fenn.text(f"Can't tell if music is playing: {playing['error'][:80]}", size="small", color="orange",
                         wrap=True)] if playing["error"] and settings["keep_for_media"] else []),
            fenn.row([fenn.column([fenn.text("Bring it back by resting the pointer at the top edge"),
                                   fenn.text("A quick reach for your browser tabs won't bring it back.",
                                             size="small", color="dim")], gap=0),
                      fenn.spacer(), fenn.toggle("reveal", settings["reveal"])], align="center"),
            fenn.row([fenn.text("Stay after use"), fenn.spacer(),
                      fenn.slider("stay_ms", settings["stay_ms"], min=500, max=5000, step=250, width=220),
                      fenn.text(f"{settings['stay_ms'] / 1000:g} s", size="small", color="dim")], align="center"),
            fenn.row([fenn.column([fenn.text("Pop-up delay"),
                                   fenn.text("How long to hold the pointer at the top before it pops up. 0 = instant.",
                                             size="small", color="dim")], gap=0),
                      fenn.spacer(),
                      fenn.slider("reveal_ms", settings["reveal_ms"], min=0, max=1000, step=50, width=220),
                      fenn.text(f"{settings['reveal_ms']} ms", size="small", color="dim")], align="center"),
            fenn.row([fenn.text("Only the window in front counts"), fenn.spacer(),
                      fenn.toggle("active_only", settings["active_only"])], align="center"),
            fenn.row([fenn.column([fenn.text("Hide in place"),
                                   fenn.text("When Fenn won't let its notch slide away.", size="small", color="dim")],
                                  gap=0),
                      fenn.spacer(), fenn.toggle("instant_fallback", settings["instant_fallback"])], align="center"),
            fenn.row([fenn.text("Animation"), fenn.spacer(),
                      fenn.chips("animation", ["Wipe", "Fade", "None"], selected=ANIMATIONS.index(settings["animation"]))],
                     align="center"),
            fenn.row([fenn.text("Hide after"), fenn.spacer(),
                      fenn.slider("delay_ms", settings["delay_ms"], min=0, max=1500, step=50, width=220),
                      fenn.text(f"{settings['delay_ms']} ms", size="small", color="dim")], align="center"),
            fenn.row([fenn.text("Notch width"), fenn.spacer(),
                      fenn.slider("notch_width_pt", settings["notch_width_pt"], min=120, max=800, step=10, width=220),
                      fenn.text(f"{settings['notch_width_pt']} pt", size="small", color="dim")], align="center"),
            fenn.row([fenn.text("Watch depth"), fenn.spacer(),
                      fenn.slider("zone_pt", settings["zone_pt"], min=16, max=120, step=4, width=220),
                      fenn.text(f"{settings['zone_pt']} pt", size="small", color="dim")], align="center"),
        ], gap=8),
        fenn.row([fenn.icon("monitor", size=16, color="dim"), fenn.text(found, size="small", color="dim", wrap=True)],
                 align="center", gap=6),
        fenn.row([fenn.icon("app-window", size=16, color="dim"), fenn.text(now_text, size="small", color="dim", wrap=True)],
                 align="center", gap=6),
        *([fenn.row([fenn.icon("info", size=16, color="orange"),
                     fenn.text(status["why"], size="small", color="orange", wrap=True)], align="center", gap=6)]
          if status["why"] and on else []),
        *diagnostics(),
    ], gap=8, scroll=True))


def debug_lines():  # DEBUG
    """Live state for the debug tab (also the report header)."""  # DEBUG
    return debug_text().split("\n")  # DEBUG


def debug_view(tabs):  # DEBUG
    """TEMPORARY debug tab. Remove with debug.py."""  # DEBUG
    lines = debug_lines()  # DEBUG
    dbg_state["drawn"] = lines  # DEBUG
    left = max(0, int(dbg.verbose_until - time.monotonic()))  # DEBUG
    return fenn.column([  # DEBUG
        tabs,  # DEBUG
        fenn.text("Temporary: gathers data to improve Smart Hider. Records app names and window types, never titles.",  # DEBUG
                  size="small", color="dim", wrap=True),  # DEBUG
        fenn.row([fenn.button("dbg_copy", "Copy report", icon="copy", primary=True),  # DEBUG
                  fenn.button("dbg_capture", "Capture windows", icon="app-window"),  # DEBUG
                  fenn.button("dbg_verbose", f"Recording… {left}s" if left else "Record every scan (60 s)",  # DEBUG
                              icon="record")], gap=6),  # DEBUG
        fenn.row([fenn.button("dbg_open", "Open log folder", icon="folder-open"),  # DEBUG
                  fenn.button("dbg_clear", "Clear log", icon="trash")], gap=6),  # DEBUG
        fenn.card([fenn.text("Live state", size="small", bold=True),  # DEBUG
                   *[fenn.text(l, size="small", color="dim", mono=True, wrap=True) for l in lines]], gap=2),  # DEBUG
        fenn.card([fenn.text("Recent events (newest last)", size="small", bold=True),  # DEBUG
                   *([fenn.text(e, size="small", color="dim", mono=True, wrap=True)  # DEBUG
                      for e in list(dbg.events)[-12:]] or [fenn.text("None yet.", size="small", color="dim")])],  # DEBUG
                  gap=2),  # DEBUG
    ], gap=8, scroll=True)  # DEBUG


def diagnostics():
    """Shown only while the notch isn't found: what Fenn windows we can see."""
    if status["notches"] or status["hidden"] or sys.platform != "win32":
        return []
    rows = [fenn.text("Fenn windows I can see (send this to the developer):", size="small", bold=True)]
    if not status["seen"]:
        rows.append(fenn.text("None. Open the notch once, then look again.", size="small", color="dim"))
    rows += [fenn.text(line, size="small", color="dim", mono=True) for line in status["seen"]]
    return [fenn.card(rows, gap=2)]


# Events ----------------------------------------------------------------------

def set_setting(key, value):
    settings[key] = value
    dbg.event("setting", key=key, value=value)  # DEBUG
    if key == "instant_fallback" and not value:
        for sc in screens.values():
            if sc.parked and sc.movable is False:
                sc.toggle_instant(False)  # turned off while hidden: bring it back
    app.save("settings", settings)
    draw()


for key in ("enabled", "reveal", "active_only", "instant_fallback", "keep_for_media"):
    app.on(key)(lambda e, k=key: set_setting(k, bool(e.get("value"))))


@app.on("animation")
def _(e):
    index = int((e.get("value") or {}).get("index", 0))
    set_setting("animation", ANIMATIONS[max(0, min(index, len(ANIMATIONS) - 1))])


@app.on("delay_ms")
def _(e):
    if e.get("kind") == "commit":
        set_setting("delay_ms", int(e.get("value", DEFAULTS["delay_ms"])))


@app.on("notch_width_pt")
def _(e):
    if e.get("kind") == "commit":
        set_setting("notch_width_pt", int(e.get("value", DEFAULTS["notch_width_pt"])))


@app.on("stay_ms")
def _(e):
    if e.get("kind") == "commit":
        set_setting("stay_ms", int(e.get("value", DEFAULTS["stay_ms"])))


@app.on("peek_ms")
def _(e):
    if e.get("kind") == "commit":
        set_setting("peek_ms", int(e.get("value", DEFAULTS["peek_ms"])))


@app.on("nearness")
def _(e):
    index = int((e.get("value") or {}).get("index", 0))
    set_setting("nearness", NEARNESS_LEVELS[max(0, min(index, len(NEARNESS_LEVELS) - 1))])


@app.on("reveal_ms")
def _(e):
    if e.get("kind") == "commit":
        set_setting("reveal_ms", int(e.get("value", DEFAULTS["reveal_ms"])))


@app.on_message("x-media")
def _(m):
    if "error" in m:
        playing["error"] = m["error"]
        print(f"smart-hider: media check unavailable: {m['error']}", file=sys.stderr)
    elif "track" in m:
        if m["track"] != playing["track"]:
            playing["track"] = m["track"]
            if playing["now"]:
                peek()  # new song: peek
    else:
        was = playing["now"]
        playing["now"] = bool(m.get("playing"))
        if playing["now"] and not was:
            peek()  # music started: peek
    dbg.event("media", **{k: v for k, v in m.items() if k != "type"})  # DEBUG
    draw()


watcher = media.MediaWatcher(lambda on: app.post({"type": "x-media", "playing": on}),
                             lambda err: app.post({"type": "x-media", "error": err}),
                             lambda code: app.post({"type": "x-media", "track": code}))


@app.on("zone_pt")
def _(e):
    if e.get("kind") == "commit":
        set_setting("zone_pt", int(e.get("value", DEFAULTS["zone_pt"])))


@app.on("tab")  # DEBUG
def _(e):  # DEBUG
    dbg.tab = int((e.get("value") or {}).get("index", 0))  # DEBUG
    draw()  # DEBUG


@app.on("dbg_copy")  # DEBUG
def _(e):  # DEBUG
    app.copy(dbg.report(debug_lines() + ["", "--- all Fenn windows ---"] + ww.all_fenn_windows()  # DEBUG
                        + ["", "--- Fenn settings about pinning ---"] + dbg.fenn_pin_settings(),  # DEBUG
                        dbg.windows_near_top(ww, last_wins, screens.values())))  # DEBUG
    dbg.event("report_copied")  # DEBUG


@app.on("dbg_capture")  # DEBUG
def _(e):  # DEBUG
    lines = dbg.windows_near_top(ww, ww.snapshot(), screens.values())  # DEBUG
    for line in lines:  # DEBUG
        dbg.event("window", line=line.strip())  # DEBUG
    app.copy("\n".join(lines))  # DEBUG
    draw()  # DEBUG


@app.on("dbg_verbose")  # DEBUG
def _(e):  # DEBUG
    dbg.start_verbose()  # DEBUG
    draw()  # DEBUG


@app.on("dbg_open")  # DEBUG
def _(e):  # DEBUG
    app.open(app.data_dir)  # DEBUG


@app.on("dbg_clear")  # DEBUG
def _(e):  # DEBUG
    dbg.clear()  # DEBUG
    draw()  # DEBUG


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
    watcher.stop()
    show_all()


app.every(IDLE, tick)

if __name__ == "__main__":
    chain = ww.find_fenn()
    status["parent"] = " → ".join(exe for _, exe in chain[:3]) or ""
    print(f"smart-hider: started by {status['parent'] or 'unknown'}; Fenn pids {sorted(ww.FENN_PIDS)}", file=sys.stderr)
    restore_after_crash()
    watcher.start()
    draw()
    app.run()
    watcher.stop()
    show_all()
