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


def detections(labels):
    """Merge each circle's knob steps (repeats of the same CIRCLE label) into one detection."""
    out = []
    for lab in labels:
        if not (out and lab.startswith("CIRCLE") and lab == out[-1]):
            out.append(lab)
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
    assert detections(run([name], fps=fps)) == [name.upper()]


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
    assert detections(run(seq)) == [s.upper() for s in seq]


def test_orientation_flip():
    assert run(["swipe_right"], cfg={**CFG, "GRID_FLIP_X": True}) == ["SWIPE_LEFT"]
    assert run(["swipe_up"], cfg={**CFG, "GRID_FLIP_Y": True}) == ["SWIPE_DOWN"]
    assert run(["swipe_right"], cfg={**CFG, "GRID_SWAP_XY": True}) == ["SWIPE_DOWN"]


def test_action_mapping():
    assert action_for("SWIPE_LEFT", CFG) == "next"            # F4: right-to-left = next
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


def test_adb_previous_track_presses_previous_twice():
    procs = []
    b = AdbBackend("adb", "X", popen=lambda cmd, **kw: procs.append(_FakeProc(cmd)) or procs[-1], gap_ms=300)
    assert "keyevent 88 88" in b.run("previous_track")
    assert procs[0].stdin.getvalue() == b"input keyevent 88 ; sleep 0.3 ; input keyevent 88\n"
    assert action_for("SWIPE_RIGHT", CFG) == "previous_track"


def test_adb_backend_missing_adb_does_not_raise():
    b = AdbBackend("definitely-not-adb-xyz")
    assert b.run("next").startswith("adb failed")


def test_online_devices_skips_offline_entries():
    out = "List of devices attached\n0123456789ABCDEF\tdevice\nemulator-5556\toffline\n"
    assert online_devices(out) == ["0123456789ABCDEF"]
    assert online_devices("List of devices attached\n") == []
    assert online_devices("List of devices attached\nA\tdevice\nB\tunauthorized\n") == ["A"]


# --- push / circle boundaries (recognizer only, hand-made features) ---
from zonegesture.features import FrameFeatures  # noqa: E402
from zonegesture.recognizer import RuleRecognizer  # noqa: E402


def _feed(points, cfg=CFG, fps=6.0):
    """points: (cx, cy, depth) per frame; returns fired labels (hand leaves at the end)."""
    rec, out, t = RuleRecognizer(cfg), [], 0.0
    blank = np.zeros((2, 2))
    for cx, cy, d in points:
        g = rec.update(FrameFeatures(t, blank, blank, blank > 0, 50, cx, cy, d))
        out += [g.label] if g else []
        t += 1 / fps
    g = rec.update(FrameFeatures(t + 1, blank, blank, blank > 0, 0, np.nan, np.nan, np.nan))
    return out + ([g.label] if g else [])


def _hold(cx, cy, d, n):
    return [(cx, cy, d)] * n


def test_push_fires_when_hand_stays_in_place():
    pts = _hold(0.5, 0.5, 10.0, 4) + [(0.5, 0.5, 9.0), (0.5, 0.5, 8.0)] + _hold(0.5, 0.5, 8.0, 4)
    assert _feed(pts) == ["PUSH"]


def test_no_push_when_depth_drops_during_sideways_motion():
    """Pause, then a long sideways move while measured depth wobbles 1 bin closer."""
    pts = _hold(0.15, 0.5, 10.0, 4) + [(0.4, 0.45, 9.6), (0.6, 0.5, 9.3), (0.85, 0.5, 9.0)] + _hold(0.85, 0.5, 9.0, 4)
    old = {**CFG, "PUSH_MAX_LATERAL": float("inf"), "PUSH_MIN_DEPTH_RATIO": 0.0}
    assert "PUSH" in _feed(pts, old)                 # the old rule fired here
    assert "PUSH" not in _feed(pts)


def _ring(n, depth=lambda i: 10.0, r=0.25, turns=1.2):
    import math
    return [(0.5 + r * math.cos(2 * math.pi * turns * i / n), 0.5 + r * math.sin(2 * math.pi * turns * i / n), depth(i))
            for i in range(n)]


def test_circle_fires_with_level_depth():
    assert _feed(_ring(10))[:1] == ["CIRCLE_CW"]


def test_no_circle_when_depth_changes_a_lot():
    assert not any(l.startswith("CIRCLE") for l in _feed(_ring(10, depth=lambda i: 10.0 - 0.6 * i)))


def test_no_circle_from_back_and_forth_jitter():
    """Ring of 8 positions visited forward, forward, back (2/3 of steps one way): net sweep
    > CIRCLE_TURN_DEG, but too many reversals for CIRCLE_MIN_MONOTONIC (0.7)."""
    import math
    k, seq = 0, []
    for i in range(30):
        k += -1 if i % 3 == 2 else 1
        seq.append(k)
    pts = [(0.5 + 0.25 * math.cos(math.pi / 4 * k), 0.5 + 0.25 * math.sin(math.pi / 4 * k), 10.0) for k in seq]
    old = {**CFG, "CIRCLE_MIN_MONOTONIC": 0.0}
    assert any(l.startswith("CIRCLE") for l in _feed(pts, old, fps=10))
    assert not any(l.startswith("CIRCLE") for l in _feed(pts, fps=10))


def test_approach_push_from_out_of_view():
    """As recorded (P01/S1): hand enters at ~6 bins, approaches to ~3, holds; no hover first."""
    pts = [(0.5, 0.9, 6.0), (0.5, 0.8, 5.5), (0.5, 0.6, 4.7), (0.5, 0.5, 3.9), (0.5, 0.5, 3.3)] + _hold(0.5, 0.5, 3.1, 6)
    assert _feed(pts) == ["PUSH"]


def test_no_approach_push_for_small_depth_change():
    pts = [(0.5, 0.5, 6.0), (0.5, 0.5, 5.6), (0.5, 0.5, 5.2)] + _hold(0.5, 0.5, 5.0, 3)   # 1 bin < 1.5
    assert "PUSH" not in _feed(pts)


# --- circle as a knob: volume steps while turning ---
def _turns(turns, n_per_turn=6, start=0.0, sign=1):
    import math
    n = int(turns * n_per_turn)
    return [(0.5 + 0.25 * math.cos(start + sign * 2 * math.pi * i / n_per_turn),
             0.5 + 0.25 * math.sin(start + sign * 2 * math.pi * i / n_per_turn), 10.0) for i in range(n + 1)]


def test_knob_steps_while_circling():
    """3 turns at 6 frames per turn (60 deg per frame): after the first detection, about one step per frame."""
    labels = _feed(_turns(3))
    assert set(labels) == {"CIRCLE_CW"}
    assert 10 <= len(labels) <= 14                     # 1 detection + ~(1080 - 300) / 60 steps


def test_knob_reverses_direction():
    import math
    cw = _turns(2)
    ccw = _turns(2, start=2 * math.pi * 12 / 6, sign=-1)[1:]
    labels = _feed(cw + ccw)
    i = labels.index("CIRCLE_CCW")
    assert set(labels[:i]) == {"CIRCLE_CW"} and labels.count("CIRCLE_CCW") >= 8


def test_knob_stops_when_hand_is_still():
    pts = _turns(2) + _hold(0.75, 0.5, 10.0, 6)
    n_turning = len(_feed(_turns(2)))
    assert len(_feed(pts)) <= n_turning + 1
