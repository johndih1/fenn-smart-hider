"""Protect native Windows snips without replacing or blocking their shortcut.

Only Win/Shift/S key states are queried. No key events or screenshot bytes are
recorded. The native snipping overlay supplies its own dimming and capture.
"""
import threading
import time


class ScreenshotGuard:
    def __init__(self, keys, overlay, enabled=lambda: True):
        self.keys, self.overlay, self.enabled = keys, overlay, enabled
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.until = 0.0
        self.last_chord = False
        self.last_shortcut = False
        self.seen_overlay = False
        self.overlay_visible = False
        self.next_overlay = 0.0

    def poll(self, now):
        if not self.enabled():
            with self.lock:
                self.until = 0.0
                self.seen_overlay = self.overlay_visible = False
                self.last_chord = self.last_shortcut = False
            return
        chord, shortcut = self.keys()
        with self.lock:
            # Arm as soon as Win+Shift is down, before Windows consumes S.
            # A second edge on S also covers slower chord entry.
            if (chord and not self.last_chord) or (shortcut and not self.last_shortcut):
                self.until = max(self.until, now + 2.0)
                self.seen_overlay = False
                self.next_overlay = now
            self.last_chord, self.last_shortcut = chord, shortcut
        if now >= self.next_overlay:
            visible = self.overlay()
            self.next_overlay = now + (0.1 if self.active(now) else 0.5)
            with self.lock:
                self.overlay_visible = visible
                if visible:
                    self.seen_overlay = True
                    self.until = max(self.until, now + 0.3)
                elif self.seen_overlay:
                    # Native overlay disappeared: allow a short settling time.
                    self.until = now + 0.3
                    self.seen_overlay = False

    def active(self, now):
        with self.lock:
            return self.overlay_visible or now < self.until

    def start(self):
        if self.thread is not None:
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name='smart-hider-snip', daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            try:
                self.poll(time.monotonic())
            except Exception:
                # If Windows denies a query, leave the native shortcut alone.
                with self.lock:
                    self.overlay_visible = False
            self.stop_event.wait(0.02)

    def stop(self):
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout=0.5)
            self.thread = None
