"""Gesture -> media action, and the backends that perform it.

Actions are set in config as ACTION_<GESTURE> (null = no action).
  log  prints only (dry run)
  adb  sends Android media key events through one persistent `adb shell`;
       the same commands work for the Android Studio emulator and a USB phone.
       Without a serial it targets the only device in state "device": plain
       `adb shell` fails when adb also lists a stray offline entry, e.g. the
       "emulator-5556" adb invents because the TMF8829 server listens on 5557,
       inside adb's emulator port scan (5555-5585).
       An action may send several keys, ACTION_REPEAT_GAP_MS apart: previous_track
       presses "previous" twice, because Spotify's first press only restarts the
       song (user feedback, docs/user_feedback.md F2; mapped to SWIPE_RIGHT since F4).
"""
import subprocess

# android.view.KeyEvent key codes
ADB_KEYCODES = {"play_pause": 85, "next": 87, "previous": 88, "volume_up": 24, "volume_down": 25,
                "previous_track": (88, 88)}


def action_for(label, cfg):
    return cfg.get(f"ACTION_{label}")


class LogBackend:
    def run(self, action):
        msg = f"(dry run) {action}"
        print(msg)
        return msg

    def close(self):
        pass


class AdbBackend:
    def __init__(self, adb_path="adb", serial=None, popen=subprocess.Popen, gap_ms=0):
        self.serial = serial
        self.gap_s = gap_ms / 1000
        self.adb = [adb_path] + (["-s", serial] if serial else [])
        self._popen = popen
        self._proc = None

    def devices(self):
        """Output of `adb devices`, or the error, for the app to show at start."""
        try:
            return subprocess.run(self.adb[:1] + ["devices"], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            return f"adb not usable: {e}"

    def run(self, action):
        codes = ADB_KEYCODES[action]
        codes = codes if isinstance(codes, tuple) else (codes,)
        line = f" ; sleep {self.gap_s:g} ; ".join(f"input keyevent {k}" for k in codes)
        err = None
        for _ in range(2):  # restart the shell once if it died
            try:
                if self._proc is None or self._proc.poll() is not None:
                    self._proc = self._popen(self.adb + ["shell"], stdin=subprocess.PIPE,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                # bytes, so Windows does not turn \n into \r\n
                self._proc.stdin.write(f"{line}\n".encode())
                self._proc.stdin.flush()
                return f"adb: {action} (keyevent {' '.join(map(str, codes))})"
            except OSError as e:
                err, self._proc = e, None
        return f"adb failed: {err}"

    def close(self):
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.stdin.close()
            except OSError:
                pass
            self._proc.terminate()


def online_devices(adb_devices_output):
    """Serials in state "device" (online) from `adb devices` output."""
    rows = [line.split() for line in adb_devices_output.splitlines()[1:]]
    return [r[0] for r in rows if len(r) >= 2 and r[1] == "device"]


def make_backend(kind, cfg, serial=None):
    if kind != "adb":
        return LogBackend()
    if serial is None:
        found = online_devices(AdbBackend(cfg["ADB_PATH"]).devices())
        serial = found[0] if len(found) == 1 else None   # 0 or several online: leave it to adb
    return AdbBackend(cfg["ADB_PATH"], serial, gap_ms=cfg["ACTION_REPEAT_GAP_MS"])
