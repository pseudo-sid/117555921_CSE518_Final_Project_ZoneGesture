"""Measure the push/circle boundary values on recorded takes.

    python tools/measure_push_circle.py recordings/P01/S1

Needs, in that folder, at least one "idle" take (hand out of view; used as the
background) and takes labelled push, circle_cw, circle_ccw (other labels are
listed too). Each take is run through the recognizer three times:
  as configured        -> which gestures fire now
  push checks relaxed  -> lateral travel and depth/lateral ratio of every PUSH
                          the old rule would fire (PUSH_MAX_LATERAL, PUSH_MIN_DEPTH_RATIO)
  circle checks relaxed-> depth range and monotonic fraction of every CIRCLE the
                          old rule would fire (CIRCLE_MAX_DEPTH_RANGE, CIRCLE_MIN_MONOTONIC)
It also lists the hand's size: zones covered (median and max over the frames
with a hand), to tell a finger (circles) from a whole hand (swipes, pushes).
Thresholds belong between the values seen on the right takes and the wrong ones.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from zonegesture.features import Background, frame_features  # noqa: E402
from zonegesture.recognizer import RuleRecognizer  # noqa: E402

RELAX_PUSH = {"PUSH_MAX_LATERAL": float("inf"), "PUSH_MIN_DEPTH_RATIO": 0.0}
RELAX_CIRCLE = {"CIRCLE_MAX_DEPTH_RANGE": float("inf"), "CIRCLE_MIN_MONOTONIC": 0.0}


def load(path):
    d = np.load(path)
    return d["zones"].astype(float), d["t"], int(d["rows"]), int(d["cols"])


def run(take, bg_mean, cfg):
    zones, t, rows, cols = take
    rec, out = RuleRecognizer(cfg), []
    for z, ti in zip(zones, t):
        g = rec.update(frame_features(z, rows, cols, bg_mean, cfg, ti))
        if g:
            out.append(g)
    t_end = t[-1] + cfg["T_GONE_MS"] / 1000 + 1e-3          # hand gone after the take ends
    empty = np.zeros_like(zones[0]) if bg_mean is None else bg_mean.copy()
    g = rec.update(frame_features(empty, rows, cols, bg_mean, cfg, t_end - 1e-3))
    g = g or rec.update(frame_features(empty, rows, cols, bg_mean, cfg, t_end))
    return out + ([g] if g else [])


def zone_counts(take, bg_mean, cfg):
    """(median, max) zones covered over the frames with a hand, or None."""
    zones, t, rows, cols = take
    n = np.array([frame_features(z, rows, cols, bg_mean, cfg, ti).n_present for z, ti in zip(zones, t)])
    n = n[n >= cfg["K_MIN_ZONES"]]
    return (int(np.median(n)), int(n.max())) if len(n) else None


def main(folder):
    cfg = json.loads((ROOT / "config" / "gesture_config.json").read_text(encoding="utf-8"))
    takes = sorted(Path(folder).glob("*.npz"))
    label = lambda p: p.stem.split("_", 1)[1]
    idle = [p for p in takes if label(p) == "idle"]
    bg_mean = None
    if cfg["DETECT_MODE"] == "background":
        if not idle:
            sys.exit("no idle take in this folder: record one with the hand out of view (label: idle 10)")
        frames = np.concatenate([load(p)[0] for p in idle])
        bg = Background(len(frames))
        for z in frames:
            bg.add(z)
        bg_mean = bg.mean
        print(f"background: mean of {len(frames)} frames from {len(idle)} idle take(s)")

    fired, push_vals, circ_vals, sizes = defaultdict(Counter), defaultdict(list), defaultdict(list), defaultdict(list)
    print(f"\n{'take':34s} {'zones':9s} {'fires now':22s} push (lateral, ratio) | circle (depth range, monotonic)")
    for p in takes:
        if label(p) == "idle":
            continue
        take, lab = load(p), label(p)
        now = [g.label for g in run(take, bg_mean, cfg) if not g.info.get("step")]   # knob steps counted apart
        fired[lab].update(now or ["(nothing)"])
        pushes = [g.info for g in run(take, bg_mean, {**cfg, **RELAX_PUSH})
                  if g.label == "PUSH" and "lateral" in g.info]     # anchored pushes (approach has no lateral check)
        circles = [g.info for g in run(take, bg_mean, {**cfg, **RELAX_CIRCLE})
                   if g.label.startswith("CIRCLE") and "depth_range" in g.info]   # first detection, not knob steps
        pv = [(i["lateral"], -i["depth_change"] / max(i["lateral"], 1e-3)) for i in pushes]
        cv = [(i["depth_range"], i["monotonic"]) for i in circles]
        push_vals[lab] += pv
        circ_vals[lab] += cv
        zc = zone_counts(take, bg_mean, cfg)
        if zc:
            sizes[lab].append(zc)
        fmt = lambda vs: " ".join(f"({a:.2f}, {b:.1f})" for a, b in vs) or "-"
        zs = f"{zc[0]}/{zc[1]}" if zc else "-"
        print(f"{p.stem:34s} {zs:9s} {','.join(now) or '-':22s} {fmt(pv)} | {fmt(cv)}")

    print("\nfires now, per take label:")
    for lab, c in fired.items():
        print(f"  {lab:12s} " + ", ".join(f"{k} x{v}" for k, v in c.most_common()))
    rng = lambda v: f"{min(v):.2f}..{max(v):.2f}" if v else "-"
    print("\nold-rule PUSH firings: lateral / depth-lateral ratio")
    for lab, v in push_vals.items():
        print(f"  {lab:12s} n={len(v):2d}  lateral {rng([a for a, _ in v])}  ratio {rng([b for _, b in v])}")
    print("hand size, zones covered per take: median of the take's frames / max")
    for lab, v in sizes.items():
        print(f"  {lab:12s} n={len(v):2d}  median {rng([a for a, _ in v])}  max {rng([b for _, b in v])}")
    print("old-rule CIRCLE firings: depth range / monotonic")
    for lab, v in circ_vals.items():
        print(f"  {lab:12s} n={len(v):2d}  depth range {rng([a for a, _ in v])}  monotonic {rng([b for _, b in v])}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__))
