"""Placeholder gesture recognizer: hand-written rules over per-frame features.

The app only needs `update(FrameFeatures) -> Gesture | None` and a `state`
string, so a trained model can replace this class later without touching the app.

Rules (thresholds in config/gesture_config.json):
  SWIPE_*    the hand enters and leaves the view within T_SWIPE_MAX_MS, nothing
             else fired meanwhile, and its centroid moved >= SWIPE_FRAC of the
             grid; direction = dominant axis and sign of (exit - entry).
  PUSH/PULL  the hand hovers still for T_ANCHOR_MS (anchor depth), moves, then is
             still again for T_END_MS: PUSH if at any point it came closer than
             the anchor by more than PUSH_BINS, else PULL if it went further by
             more than PULL_BINS. Push-and-return in one motion still counts.
  DWELL      the hand stays still for DWELL_MS after arriving, before anything
             else fired while it is in view.
  CIRCLE_CW/CCW  over the last CIRCLE_WINDOW_MS, the centroid sweeps at least
             CIRCLE_TURN_DEG around the mean of its own path, with mean radius
             >= CIRCLE_MIN_R (fraction of the grid) and >= CIRCLE_MIN_POINTS
             frames. Clockwise as drawn on the heatmap (x right, y down). Checked
             before PUSH/PULL/DWELL; a straight swipe sweeps at most ~180 deg.
  After any gesture, input is ignored for T_REFRAC_MS and the anchor is reset.
"""
import math
from dataclasses import dataclass, field


@dataclass
class Gesture:
    label: str
    t: float
    info: dict = field(default_factory=dict)


class RuleRecognizer:
    def __init__(self, cfg):
        self.c = cfg
        self.reset()

    def reset(self):
        self._refrac_until = -math.inf
        self._clear()

    def _clear(self):
        self._present = False
        self._t0 = self._t_last = self._prev_t = None
        self._first = self._last = self._s = None
        self._still_since = None
        self._anchor = self._dmin = self._dmax = None
        self._moved = False
        self._fired = False
        self._path = []          # (t, cx, cy) within CIRCLE_WINDOW_MS

    @property
    def state(self):
        if not self._present:
            return "NO HAND"
        if self._t_last < self._refrac_until:
            return "REFRACTORY"
        return "ANCHORED" if self._anchor is not None else "TRACKING"

    def _fire(self, label, t, **info):
        self._fired = True
        self._refrac_until = t + self.c["T_REFRAC_MS"] / 1000
        self._anchor = None
        self._moved = False
        self._path = []
        return Gesture(label, t, info)

    def _circle(self, t):
        c = self.c
        if len(self._path) < c["CIRCLE_MIN_POINTS"]:
            return None
        xs = [p[1] for p in self._path]
        ys = [p[2] for p in self._path]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        if sum(math.hypot(x - mx, y - my) for x, y in zip(xs, ys)) / len(xs) < c["CIRCLE_MIN_R"]:
            return None
        ang = [math.atan2(y - my, x - mx) for x, y in zip(xs, ys)]
        swept = math.degrees(sum((b - a + math.pi) % (2 * math.pi) - math.pi for a, b in zip(ang, ang[1:])))
        if abs(swept) < c["CIRCLE_TURN_DEG"]:
            return None
        return self._fire("CIRCLE_CW" if swept > 0 else "CIRCLE_CCW", t, swept_deg=round(swept))

    def _on_exit(self):
        c, t = self.c, self._t_last
        if self._fired or t < self._refrac_until or t - self._t0 > c["T_SWIPE_MAX_MS"] / 1000:
            return None
        dx = self._last[0] - self._first[0]
        dy = self._last[1] - self._first[1]
        if max(abs(dx), abs(dy)) < c["SWIPE_FRAC"]:
            return None
        if abs(dx) >= abs(dy):
            label = "SWIPE_RIGHT" if dx > 0 else "SWIPE_LEFT"
        else:
            label = "SWIPE_DOWN" if dy > 0 else "SWIPE_UP"
        return self._fire(label, t, dx=round(dx, 3), dy=round(dy, 3), duration=round(t - self._t0, 3))

    def update(self, f):
        c = self.c
        if f.n_present < c["K_MIN_ZONES"]:
            if self._present and f.t - self._t_last >= c["T_GONE_MS"] / 1000:
                g = self._on_exit()
                self._clear()
                return g
            return None

        if not self._present:
            self._present, self._t0, self._first = True, f.t, (f.cx, f.cy)
        self._t_last, self._last = f.t, (f.cx, f.cy)

        # Smoothed position, speeds and stillness.
        p = (f.cx, f.cy, f.depth)
        still = False
        if self._s is None:
            self._s = p
        else:
            a = c["SMOOTH_ALPHA"]
            s = tuple(a * pi + (1 - a) * si for pi, si in zip(p, self._s))
            dt = max(f.t - self._prev_t, 1e-6)
            v_lat = math.hypot(s[0] - self._s[0], s[1] - self._s[1]) / dt
            v_d = abs(s[2] - self._s[2]) / dt
            self._s = s
            still = v_lat < c["V_STILL"] and v_d < c["VD_STILL"]
        self._prev_t = f.t
        if still:
            if self._still_since is None:
                self._still_since = f.t
        else:
            self._still_since = None
            if self._anchor is not None:
                self._moved = True
        still_for = f.t - self._still_since if self._still_since is not None else 0.0
        d = self._s[2]

        self._path = [p for p in self._path if f.t - p[0] <= c["CIRCLE_WINDOW_MS"] / 1000]
        self._path.append((f.t, f.cx, f.cy))

        if f.t < self._refrac_until:
            return None
        g = self._circle(f.t)
        if g:
            return g
        if self._anchor is None:
            if still_for >= c["T_ANCHOR_MS"] / 1000:
                self._anchor = self._dmin = self._dmax = d
                self._moved = False
            return None
        self._dmin, self._dmax = min(self._dmin, d), max(self._dmax, d)
        if self._moved and still_for >= c["T_END_MS"] / 1000:
            down, up = self._dmin - self._anchor, self._dmax - self._anchor
            self._anchor = self._dmin = self._dmax = d
            self._moved = False
            if down < -c["PUSH_BINS"]:
                return self._fire("PUSH", f.t, depth_change=round(down, 3))
            if up > c["PULL_BINS"]:
                return self._fire("PULL", f.t, depth_change=round(up, 3))
            return None
        if not self._moved and not self._fired and still_for >= c["DWELL_MS"] / 1000:
            return self._fire("DWELL", f.t, still_s=round(still_for, 3))
        return None
