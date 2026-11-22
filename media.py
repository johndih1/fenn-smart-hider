"""Is any app playing media right now? Asks Windows: the same information as
the media controls in Quick Settings (Spotify, browsers, the Media Player...).

Python can't reach that Windows API without extra packages, so a small
PowerShell helper (built into Windows) runs next to the plugin, checks once a
second and prints "playing" or "idle" when that changes, and "track <code>"
when the song changes (a code made from the title and artist: the title itself
never leaves the helper). It quits by itself when the plugin goes away.
"""

import base64
import subprocess
import sys
import threading

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime] | Out-Null
    $type = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($type::RequestAsync()))
    $task.Wait(-1) | Out-Null
    $manager = $task.Result
} catch {
    [Console]::Out.WriteLine("error " + $_.Exception.Message); [Console]::Out.Flush(); exit 1
}
$propsType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]
$asProps = $asTask.MakeGenericMethod($propsType)
$last = ''
$lastTrack = ''
while ($true) {
    if (-not (Get-Process -Id __PARENT__ -ErrorAction SilentlyContinue)) { exit 0 }
    $state = 'idle'
    $track = ''
    try {
        foreach ($session in $manager.GetSessions()) {
            if ($session.GetPlaybackInfo().PlaybackStatus -eq 'Playing') {
                $state = 'playing'
                try {
                    $t = $asProps.Invoke($null, @($session.TryGetMediaPropertiesAsync()))
                    if ($t.Wait(2000)) {
                        $p = $t.Result
                        $track = ([string]$p.Title + '|' + [string]$p.Artist).GetHashCode().ToString()
                    }
                } catch { }
                break
            }
        }
    } catch { }
    if ($state -ne $last) { [Console]::Out.WriteLine($state); [Console]::Out.Flush(); $last = $state }
    if ($track -and $track -ne $lastTrack) {
        [Console]::Out.WriteLine('track ' + $track); [Console]::Out.Flush(); $lastTrack = $track
    }
    Start-Sleep -Milliseconds 1000
}
"""

CREATE_NO_WINDOW = 0x08000000


class MediaWatcher:
    """Calls on_change(True/False) from a background thread when playback starts
    or stops, on_track(code) when the song changes, and on_error(text) if
    Windows can't be asked."""

    def __init__(self, on_change, on_error, on_track=None):
        self.on_change, self.on_error, self.on_track = on_change, on_error, on_track
        self.proc = None

    def start(self):
        if sys.platform != "win32" or self.proc is not None:
            return
        import os
        script = SCRIPT.replace("__PARENT__", str(os.getpid()))
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        try:
            # Windows PowerShell 5.1 (powershell.exe) has the WinRT bridge this needs.
            self.proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-EncodedCommand", encoded],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
        except OSError as e:
            self.on_error(f"couldn't start PowerShell: {e}")
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        proc = self.proc
        for line in proc.stdout:
            line = line.strip()
            if line == "playing":
                self.on_change(True)
            elif line == "idle":
                self.on_change(False)
            elif line.startswith("track ") and self.on_track:
                self.on_track(line[6:])
            elif line.startswith("error"):
                self.on_error(line[6:] or "unknown error")
        self.on_change(False)  # the helper ended: assume nothing is playing

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.kill()
            except OSError:
                pass
            self.proc = None
