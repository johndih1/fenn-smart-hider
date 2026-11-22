"""TEMPORARY debug menu for Smart Hider: gathers data on how Fenn behaves on
real PCs, to improve later versions.

To remove it later: delete this file, then delete every line in main.py
marked `# DEBUG` (search for "DEBUG").

What it records: the plugin's decisions and what Fenn does to its notch
(window positions, sizes, process names, window classes). Never window titles
or anything typed. Kept in memory (last 300 events) and in
FENN_DATA_DIR/debug-log.txt (rotated at 1 MB).
"""

import os
import time
from collections import deque

MAX_EVENTS = 300
MAX_FILE = 1_000_000
VERBOSE_SECONDS = 60


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.2f}"
    if isinstance(v, tuple) and len(v) == 4:  # a Rect
        return f"({v[0]},{v[1]},{v[2]},{v[3]})"
    return str(v)


class Recorder:
    def __init__(self, data_dir):
        self.events = deque(maxlen=MAX_EVENTS)
        self.path = os.path.join(data_dir, "debug-log.txt")
        self.start = time.monotonic()
        self.verbose_until = 0.0
        self.tab = 0  # 0 = Settings, 1 = Debug
        self._write(f"--- smart-hider started {time.strftime('%Y-%m-%d %H:%M:%S')} ---")

    # Recording

    def event(self, kind, **data):
        t = time.monotonic() - self.start
        line = f"{t:8.2f}s  {kind:<16} " + "  ".join(f"{k}={_fmt(v)}" for k, v in data.items())
        self.events.append(line)
        self._write(line)

    @property
    def verbose(self):
        return time.monotonic() < self.verbose_until

    def start_verbose(self):
        self.verbose_until = time.monotonic() + VERBOSE_SECONDS
        self.event("verbose_on", seconds=VERBOSE_SECONDS)

    def clear(self):
        self.events.clear()
        try:
            os.remove(self.path)
        except OSError:
            pass
        self.event("log_cleared")

    def _write(self, line):
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_FILE:
                os.replace(self.path, self.path + ".old")
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass  # debugging must never break the plugin

    # Reports

    def windows_near_top(self, ww, wins, screens):
        """Every window touching the top 150 px of a watched monitor."""
        lines = []
        for sc in screens:
            band = ww.Rect(sc.monitor.left, sc.monitor.top, sc.monitor.right, sc.monitor.top + 150)
            lines.append(f"monitor {_fmt(tuple(sc.monitor))}:")
            for w in wins:
                if ww.intersects(w.rect, band):
                    tag = "FENN " if ww.is_fenn(w) else ("shell" if ww.is_shell(w) else "app  ")
                    lines.append(f"  {tag} {w.exe or '?':<24} {w.cls[:32]:<32} {_fmt(tuple(w.rect))}")
        return lines

    @staticmethod
    def fenn_pin_settings():
        """Lines mentioning "pin" in Fenn's settings file (nothing else is read out)."""
        path = os.path.join(os.environ.get("APPDATA", ""), "Fenn", "config.toml")
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = [l.rstrip() for l in f if "pin" in l.lower()]
            changed = time.strftime("%H:%M:%S", time.localtime(os.path.getmtime(path)))
            return [f"config.toml (changed {changed}):"] + (lines or ["(no lines mention pin)"])
        except OSError as e:
            return [f"config.toml not readable: {e}"]

    def report(self, header_lines, window_lines):
        return "\n".join(
            ["=== Smart Hider debug report ===", *header_lines, "",
             "--- windows near the top of the screen ---", *window_lines, "",
             f"--- last {min(len(self.events), 150)} events ---", *list(self.events)[-150:]])
