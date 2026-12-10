import io
import json
from pathlib import Path

import numpy as np
import pytest

from zonegesture import synth
from zonegesture.action_map import AdbBackend, LogBackend, action_for, online_devices
from zonegesture.features import Background, frame_features
from zonegesture.recognizer import RuleRecognizer

CFG = json.loads((Path(__file__).resolve().parent.parent / "config" / "gesture_config.json").read_text())


def run(gestures, cfg=CFG, fps=15, seed=0):
    """Synthetic frames -> background -> features -> recognizer; returns fired labels."""
    rng = np.random.default_rng(seed)
    bg = Background(cfg["BG_FRAMES"])
    while not bg.ready:
        bg.add(synth.make_frame(rng, None))
    rec, out, t = RuleRecognizer(cfg), [], 0.0
    for name in gestures:
        for hand in synth.path(name, fps):
            t += 1 / fps
            f = frame_features(synth.make_frame(rng, hand), synth.ROWS, synth.COLS, bg.mean, cfg, t)
            g = rec.update(f)
            if g:
                out.append(g.label)
    return out


def test_features_locate_hand():
    rng = np.random.default_rng(1)
    bg = Background(CFG["BG_FRAMES"])
    while not bg.ready:
        bg.add(synth.make_frame(rng, None))
    f = frame_features(synth.make_frame(rng, (0.25, 0.5, 8.0)), synth.ROWS, synth.COLS, bg.mean, CFG, 0.0)
    assert abs(f.cx - 0.25) < 0.03 and abs(f.cy - 0.5) < 0.03
    assert abs(f.depth - 8.0) < 0.1
    assert 80 < f.n_present < 140          # disc of radius 6 zones ~ 113 zones
    empty = frame_features(synth.make_frame(rng, None), synth.ROWS, synth.COLS, bg.mean, CFG, 0.0)
    assert empty.n_present < CFG["K_MIN_ZONES"]


@pytest.mark.parametrize("name", ["swipe_left", "swipe_right", "swipe_up", "swipe_down",
                                  "push", "pull", "dwell", "circle_cw", "circle_ccw"])
@pytest.mark.parametrize("fps", [10, 15, 30])
def test_each_gesture_fires_once(name, fps):
    assert run([name], fps=fps) == [name.upper()]


def test_depth_mode_locates_hand_without_background():
    cfg = dict(CFG, DETECT_MODE="depth", NEAR_MIN_BIN=2, NEAR_MAX_BIN=20)   # synth: hand at bin 8, room at 40
    rng = np.random.default_rng(2)
    f = frame_features(synth.make_frame(rng, (0.75, 0.25, 8.0)), synth.ROWS, synth.COLS, None, cfg, 0.0)
    assert abs(f.cx - 0.75) < 0.03 and abs(f.cy - 0.25) < 0.03 and abs(f.depth - 8.0) < 0.1
    assert 80 < f.n_present < 140
    empty = frame_features(synth.make_frame(rng, None), synth.ROWS, synth.COLS, None, cfg, 0.0)
    assert empty.n_present < cfg["K_MIN_ZONES"]          # the room at bin 40 is outside the near range
    far = dict(cfg, NEAR_MAX_BIN=45)
    assert frame_features(synth.make_frame(rng, None), synth.ROWS, synth.COLS, None, far, 0.0).n_present > 1000


def test_depth_mode_bad_range_does_not_crash():
    cfg = dict(CFG, DETECT_MODE="depth", NEAR_MIN_BIN=200, NEAR_MAX_BIN=3)
    frame_features(synth.make_frame(np.random.default_rng(3), None), synth.ROWS, synth.COLS, None, cfg, 0.0)


def test_idle_never_fires():
    assert run(["idle"] * 10) == []


def test_sequence():
    seq = ["swipe_right", "push", "circle_cw", "dwell", "swipe_up", "circle_ccw", "pull", "swipe_left"]
    assert run(seq) == [s.upper() for s in seq]


def test_orientation_flip():
    assert run(["swipe_right"], cfg={**CFG, "GRID_FLIP_X": True}) == ["SWIPE_LEFT"]
    assert run(["swipe_up"], cfg={**CFG, "GRID_FLIP_Y": True}) == ["SWIPE_DOWN"]
    assert run(["swipe_right"], cfg={**CFG, "GRID_SWAP_XY": True}) == ["SWIPE_DOWN"]


def test_action_mapping():
    assert action_for("SWIPE_RIGHT", CFG) == "next"
    assert action_for("PULL", CFG) is None
    assert "next" in LogBackend().run("next")


class _FakeProc:
    def __init__(self, cmd, **kw):
        self.cmd, self.stdin = cmd, io.BytesIO()
        self.stdin.close = lambda: None

    def poll(self):
        return None


def test_adb_backend_sends_keyevents():
    procs = []
    b = AdbBackend("adb", "emulator-5554", popen=lambda cmd, **kw: procs.append(_FakeProc(cmd)) or procs[-1])
    assert "keyevent 87" in b.run("next")
    assert "keyevent 85" in b.run("play_pause")
    assert len(procs) == 1                                   # one persistent shell
    assert procs[0].cmd == ["adb", "-s", "emulator-5554", "shell"]
    assert procs[0].stdin.getvalue() == b"input keyevent 87\ninput keyevent 85\n"


def test_adb_backend_missing_adb_does_not_raise():
    b = AdbBackend("definitely-not-adb-xyz")
    assert b.run("next").startswith("adb failed")


def test_online_devices_skips_offline_entries():
    out = "List of devices attached\n0123456789ABCDEF\tdevice\nemulator-5556\toffline\n"
    assert online_devices(out) == ["0123456789ABCDEF"]
    assert online_devices("List of devices attached\n") == []
    assert online_devices("List of devices attached\nA\tdevice\nB\tunauthorized\n") == ["A"]
