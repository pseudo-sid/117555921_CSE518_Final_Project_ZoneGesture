"""Synthetic histogram frames, scripted gestures, and a fake sensor publisher.

For tests and for running the app without the sensor. The numbers below are
made up (shaped like the 48x32 stream: 32 x 48 zones, 64 bins); they are not
calibrated to the real sensor.

    python -m zonegesture.synth --endpoint tcp://127.0.0.1:5561 --gestures swipe_right,push,dwell --loop
"""
import argparse
import math
import time

import numpy as np

from zonegesture.stream import encode

ROWS, COLS, BINS = 32, 48, 64
AMBIENT = 0.3         # counts per bin with no hand (live: ~33k total over 98k bins)
BG_BIN, BG_AMP = 40.0, 30.0   # weak far return from the room
HAND_AMP = 800.0      # near return, peak counts per zone
PULSE_SIGMA = 0.6     # bins
HAND_RADIUS = 6.0     # zones
HAND_DEPTH = 8.0      # bins, hover depth
MOVE_DEPTH = 2.0      # bins moved by a push or pull
CIRCLE_R = 0.25       # circle radius, fraction of the grid
GESTURES = ["swipe_left", "swipe_right", "swipe_up", "swipe_down", "push", "pull", "dwell",
            "circle_cw", "circle_ccw", "idle"]


def make_frame(rng, hand, rows=ROWS, cols=COLS, bins=BINS):
    """hand = (cx, cy, depth_bin) with cx, cy in 0..1 (may be off-grid), or None."""
    b = np.arange(bins)

    def pulse(c, a):
        return a * np.exp(-0.5 * ((b - c) / PULSE_SIGMA) ** 2)

    lam = np.tile(AMBIENT + pulse(BG_BIN, BG_AMP), (rows * cols, 1))
    if hand is not None:
        x, y, d = hand
        ys, xs = np.indices((rows, cols))
        inside = ((xs - x * (cols - 1)) ** 2 + (ys - y * (rows - 1)) ** 2 <= HAND_RADIUS ** 2).ravel()
        lam[inside] = AMBIENT + pulse(d, HAND_AMP)   # hand occludes the room
    return rng.poisson(lam).astype(np.uint32)


def path(name, fps):
    """Per-frame hand states for one scripted gesture, with 0.5 s of no hand either side."""
    def seg(sec, fn):
        n = max(int(round(sec * fps)), 2)
        return [fn(i / (n - 1)) for i in range(n)]

    def hold(sec, d):
        return seg(sec, lambda u: (0.5, 0.5, d))

    a, z, d0 = -0.15, 1.15, HAND_DEPTH
    moves = {
        "swipe_right": lambda u: (a + (z - a) * u, 0.5, d0),
        "swipe_left": lambda u: (z - (z - a) * u, 0.5, d0),
        "swipe_down": lambda u: (0.5, a + (z - a) * u, d0),
        "swipe_up": lambda u: (0.5, z - (z - a) * u, d0),
    }
    if name in moves:
        body = seg(0.5, moves[name])
    elif name in ("push", "pull"):
        d1 = d0 - MOVE_DEPTH if name == "push" else d0 + MOVE_DEPTH
        body = (hold(0.6, d0) + seg(0.3, lambda u: (0.5, 0.5, d0 + (d1 - d0) * u)) + hold(0.3, d1)
                + seg(0.3, lambda u: (0.5, 0.5, d1 + (d0 - d1) * u)) + hold(0.6, d0))
    elif name == "dwell":
        body = hold(1.5, d0)
    elif name in ("circle_cw", "circle_ccw"):
        # 1.15 turns of radius CIRCLE_R; angle grows clockwise on screen (y points down)
        sign = 1 if name == "circle_cw" else -1
        body = seg(1.6, lambda u: (0.5 + CIRCLE_R * math.cos(sign * 2.3 * math.pi * u),
                                   0.5 + CIRCLE_R * math.sin(sign * 2.3 * math.pi * u), d0))
    elif name == "idle":
        body = seg(2.0, lambda u: None)
    else:
        raise ValueError(f"unknown gesture {name!r}; choose from {GESTURES}")
    gap = seg(0.5, lambda u: None)
    return gap + body + gap


def main():
    import zmq
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="tcp://127.0.0.1:5561")
    ap.add_argument("--gestures", default=",".join(g for g in GESTURES if g != "idle"))
    ap.add_argument("--fps", type=float, default=15.0)
    ap.add_argument("--background-s", type=float, default=3.0, help="no-hand time first")
    ap.add_argument("--loop", action="store_true")
    args = ap.parse_args()

    pub = zmq.Context().socket(zmq.PUB)
    pub.bind(args.endpoint)
    rng = np.random.default_rng()
    fn = 0
    script = ["idle"] * int(np.ceil(args.background_s / 2.0)) + args.gestures.split(",")
    print(f"publishing synthetic {ROWS}x{COLS}x{BINS} frames on {args.endpoint} at {args.fps:g} fps")
    while True:
        for name in script:
            print(f"  {name}")
            for hand in path(name, args.fps):
                zones = make_frame(rng, hand)
                pub.send_multipart(encode(fn, zones, ROWS, COLS))
                fn += 1
                time.sleep(1 / args.fps)
        if not args.loop:
            break
        script = script[int(np.ceil(args.background_s / 2.0)):]


if __name__ == "__main__":
    main()
