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
             PUSH also needs the hand to stay in place sideways: centroid at most
             PUSH_MAX_LATERAL (grid fraction) from the anchor position, and depth
             change / that lateral travel >= PUSH_MIN_DEPTH_RATIO (bins per grid).
  PUSH (approach) the hand comes into view, ends at least PUSH_APPROACH_BINS
             closer than the farthest point since it arrived, and is still for
             T_END_MS, without having hovered (anchored) or fired anything since it
             arrived: a push that starts from out of view rather than from a hover.
             Once the hand has hovered, the anchored PUSH/PULL rule decides (so the
             return from a pull is not a push).
  DWELL      the hand stays still for DWELL_MS after arriving, before anything
             else fired while it is in view.
  CIRCLE_CW/CCW  over the last CIRCLE_WINDOW_MS, the centroid sweeps at least
             CIRCLE_TURN_DEG around the mean of its own path, with mean radius
             >= CIRCLE_MIN_R (fraction of the grid) and >= CIRCLE_MIN_POINTS
             frames. Clockwise as drawn on the heatmap (x right, y down). Checked
             before PUSH/PULL/DWELL; a straight swipe sweeps at most ~180 deg.
             Also: depth stays level (max - min over the window <=
             CIRCLE_MAX_DEPTH_RANGE bins) and at least CIRCLE_MIN_MONOTONIC of the
             angle steps turn the same way as the sweep (jitter goes back and forth).
             Then the circle works like a knob: every further CIRCLE_STEP_DEG of
             turning around the path's mean fires another CIRCLE_CW/CCW (one volume
             step), either way, with no refractory, until the hand is still for
             CIRCLE_STOP_MS or leaves. Other rules are paused meanwhile.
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
        self._anchor_xy, self._lat = None, 0.0   # anchor position, max lateral travel from it
        self._dtop = None        # farthest smoothed depth since arrival
        self._moved = False
        self._fired = False
        self._path = []          # (t, cx, cy, depth) within CIRCLE_WINDOW_MS
        self._spin = None        # knob mode after a circle: {"prev": angle, "acc": degrees}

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
        steps = [(b - a + math.pi) % (2 * math.pi) - math.pi for a, b in zip(ang, ang[1:])]
        swept = math.degrees(sum(steps))
        if abs(swept) < c["CIRCLE_TURN_DEG"]:
            return None
        ds = [p[3] for p in self._path]
        if max(ds) - min(ds) > c["CIRCLE_MAX_DEPTH_RANGE"]:
            return None
        same = sum(1 for st in steps if st * swept > 0) / len(steps)
        if same < c["CIRCLE_MIN_MONOTONIC"]:
            return None
        path = self._path
        g = self._fire("CIRCLE_CW" if swept > 0 else "CIRCLE_CCW", t, swept_deg=round(swept),
                       depth_range=round(max(ds) - min(ds), 2), monotonic=round(same, 2))
        self._path, self._refrac_until = path, t       # knob mode keeps the path, no refractory
        self._spin = {"prev": ang[-1], "acc": 0.0, "centre": (mx, my)}
        return g

    def _knob(self, t, still_for):
        """Knob mode: one CIRCLE step per CIRCLE_STEP_DEG turned around the knob centre.
        The centre is the path's mean, refreshed only when a step fires (the hand is
        turning): a hand that stops does not drag the centre and turn the angle."""
        c = self.c
        if still_for >= c["CIRCLE_STOP_MS"] / 1000:
            self._spin, self._path = None, []     # a new circle needs a fresh path
            return None
        sp = self._spin
        (mx, my), (x, y) = sp["centre"], self._path[-1][1:3]
        if math.hypot(x - mx, y - my) < c["CIRCLE_MIN_R"] / 2:   # too near the centre: angle is noise
            return None
        ang = math.atan2(y - my, x - mx)
        sp["acc"] += math.degrees((ang - sp["prev"] + math.pi) % (2 * math.pi) - math.pi)
        sp["prev"] = ang
        if abs(sp["acc"]) < c["CIRCLE_STEP_DEG"]:
            return None
        sign = 1 if sp["acc"] > 0 else -1
        sp["acc"] -= sign * c["CIRCLE_STEP_DEG"]
        xs, ys = [p[1] for p in self._path], [p[2] for p in self._path]
        sp["centre"] = (sum(xs) / len(xs), sum(ys) / len(ys))
        sp["prev"] = math.atan2(y - sp["centre"][1], x - sp["centre"][0])
        return Gesture("CIRCLE_CW" if sign > 0 else "CIRCLE_CCW", t, {"step": True})

    def _set_anchor(self, d):
        self._anchor = self._dmin = self._dmax = d
        self._anchor_xy, self._lat = self._s[:2], 0.0
        self._moved = False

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
        self._dtop = d if self._dtop is None else max(self._dtop, d)

        self._path = [p for p in self._path if f.t - p[0] <= c["CIRCLE_WINDOW_MS"] / 1000]
        self._path.append((f.t, f.cx, f.cy, f.depth))

        if self._spin is not None:
            g = self._knob(f.t, still_for)
            if self._spin is not None:
                return g
        if f.t < self._refrac_until:
            return None
        g = self._circle(f.t)
        if g:
            return g
        if (self._anchor is None and not self._fired
                and self._dtop - d >= c["PUSH_APPROACH_BINS"] and still_for >= c["T_END_MS"] / 1000):
            return self._fire("PUSH", f.t, depth_change=round(d - self._dtop, 3), approach=True)
        if self._anchor is None:
            if still_for >= c["T_ANCHOR_MS"] / 1000:
                self._set_anchor(d)
            return None
        self._dmin, self._dmax = min(self._dmin, d), max(self._dmax, d)
        self._lat = max(self._lat, math.hypot(self._s[0] - self._anchor_xy[0], self._s[1] - self._anchor_xy[1]))
        if self._moved and still_for >= c["T_END_MS"] / 1000:
            down, up = self._dmin - self._anchor, self._dmax - self._anchor
            lat = self._lat
            self._set_anchor(d)
            if (down < -c["PUSH_BINS"] and lat <= c["PUSH_MAX_LATERAL"]
                    and -down >= c["PUSH_MIN_DEPTH_RATIO"] * lat):
                return self._fire("PUSH", f.t, depth_change=round(down, 3), lateral=round(lat, 3))
            if up > c["PULL_BINS"]:
                return self._fire("PULL", f.t, depth_change=round(up, 3))
            return None
        if not self._moved and not self._fired and still_for >= c["DWELL_MS"] / 1000:
            return self._fire("DWELL", f.t, still_s=round(still_for, 3))
        return None
