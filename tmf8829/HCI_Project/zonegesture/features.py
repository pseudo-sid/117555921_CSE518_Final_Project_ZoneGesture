"""Reduce one histogram frame (zones x bins) to hand maps and per-frame features.

Two ways to find the hand, chosen by DETECT_MODE in config:

"background": the hand is whatever is new relative to a background captured with
no hand in view: residual = frame - background mean, per zone and bin.
  peak     argmax of the residual within PEAK_BIN_MIN..PEAK_BIN_MAX
  floor    background at the peak

"depth": no background; the hand is any return within a near range of bins.
  residual = frame - floor, floor = median over the zone's bins (ambient level)
  peak     argmax of the residual within NEAR_MIN_BIN..NEAR_MAX_BIN
           (NEAR_MIN_BIN must skip the sensor's own crosstalk bins)

Then, per zone in both modes:
  pos      sub-bin peak position (3-bin centroid), in bins: the depth proxy
  amp      residual at the peak (counts)
  present  amp > AMP_MIN + NOISE_K * sqrt(floor + 1)  (Poisson noise)
Depth stays in bins: the bin width is not calibrated for 16x16 / 48x32.
"""
from dataclasses import dataclass

import numpy as np


class Background:
    """Mean histogram per zone over the first n_frames frames."""

    def __init__(self, n_frames):
        self.n_frames = n_frames
        self.reset()

    def reset(self):
        self._sum, self.count, self.mean = None, 0, None

    @property
    def ready(self):
        return self.mean is not None

    def add(self, zones):
        z = np.asarray(zones, dtype=float)
        self._sum = z if self._sum is None else self._sum + z
        self.count += 1
        if self.count >= self.n_frames:
            self.mean = self._sum / self.count


@dataclass
class FrameFeatures:
    t: float
    A: np.ndarray      # amplitude above background (rows x cols, after orientation)
    D: np.ndarray      # depth in bins, NaN where no hand
    M: np.ndarray      # hand mask
    n_present: int
    cx: float          # centroid: 0 = left .. 1 = right
    cy: float          # 0 = top .. 1 = bottom
    depth: float       # amplitude-weighted mean depth of hand zones, bins


def orient(m, cfg):
    if cfg["GRID_SWAP_XY"]:
        m = m.T
    if cfg["GRID_FLIP_X"]:
        m = m[:, ::-1]
    if cfg["GRID_FLIP_Y"]:
        m = m[::-1, :]
    return m


def _peaks(r, floor, lo, cfg):
    """Residual r (zones x bins of the search range starting at bin lo) -> amp, pos, present."""
    idx = np.arange(len(r))
    k = r.argmax(axis=1)
    amp = r[idx, k]
    kk = k.clip(1, r.shape[1] - 2)
    w = np.stack([r[idx, kk - 1], r[idx, kk], r[idx, kk + 1]], axis=1).clip(min=0)
    pos = lo + kk + (w @ np.array([-1.0, 0.0, 1.0])) / w.sum(axis=1).clip(min=1e-9)
    present = amp > cfg["AMP_MIN"] + cfg["NOISE_K"] * np.sqrt(floor[idx, k] + 1)
    return amp, pos, present


def frame_features(zones, rows, cols, bg_mean, cfg, t):
    """bg_mean is used only in "background" mode (may be None in "depth" mode)."""
    z = np.asarray(zones, dtype=float)
    if cfg["DETECT_MODE"] == "depth":
        n = z.shape[1]   # keep >= 3 bins in range, whatever the live spin boxes say
        lo = max(0, min(cfg["NEAR_MIN_BIN"], n - 3))
        hi = max(lo + 2, min(cfg["NEAR_MAX_BIN"], n - 1))
        floor = np.median(z, axis=1, keepdims=True)
        r = z[:, lo:hi + 1] - floor
        amp, pos, present = _peaks(r, np.broadcast_to(floor, r.shape), lo, cfg)
    else:
        lo, hi = cfg["PEAK_BIN_MIN"], cfg["PEAK_BIN_MAX"]
        b = bg_mean[:, lo:hi + 1]
        amp, pos, present = _peaks(z[:, lo:hi + 1] - b, b, lo, cfg)

    A = orient(amp.reshape(rows, cols), cfg)
    M = orient(present.reshape(rows, cols), cfg)
    D = np.where(M, orient(pos.reshape(rows, cols), cfg), np.nan)
    n = int(M.sum())
    if n == 0:
        return FrameFeatures(t, A, D, M, 0, np.nan, np.nan, np.nan)
    wt = np.where(M, A, 0.0)
    s = wt.sum()
    ys, xs = np.indices(M.shape)
    cx = (wt * xs).sum() / s / max(M.shape[1] - 1, 1)
    cy = (wt * ys).sum() / s / max(M.shape[0] - 1, 1)
    depth = (wt * np.where(M, D, 0.0)).sum() / s
    return FrameFeatures(t, A, D, M, n, float(cx), float(cy), float(depth))
