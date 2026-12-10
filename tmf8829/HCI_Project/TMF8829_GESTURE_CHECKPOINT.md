# TMF8829 Touchless Gesture Input — Claude Code Checkpoint

## Course submission — Title & Abstract

**Title:** ZoneGesture: Evaluating a Low-Resolution Time-of-Flight Sensor as an Eyes-Free Touchless Input Channel for Smartphones

**Abstract.** Smartphones assume a free hand and visual attention, yet cooking with messy or
gloved hands, carrying groceries, and mid-workout use all make touch impractical.
Low-resolution 8×8-zone time-of-flight (ToF) depth sensors are small, cheap, low-power, and
privacy-preserving, and vendors already ship gesture-recognition firmware for them — but this
capability is typically reported as an engineering benchmark (classification accuracy on a
dataset) rather than evaluated as an interactive smartphone input channel with real users. I
ask how usable a coarse depth grid actually is for eyes-free, hands-occupied phone control,
and at what comfort and error cost. Building on established ToF gesture recognition, I
implement a small vocabulary of physically distinct mid-air gestures (directional swipes,
push/pull, dwell-to-select) on an AMS TMF8829 8×8 sensor with a lightweight recognizer,
on-screen feedback, and idle-state rejection, and center the project on a user evaluation
rather than the recognizer itself. The core pipeline uses the first-bounce distance per zone;
as a differentiating stretch I explore raw per-zone histogram features — peak amplitude and
spread that vendor distance-only pipelines discard — to separate gestures a distance-only map
confuses. I will report per-gesture recognition accuracy, a confusion matrix, false-activation
rate, and latency from a labeled multi-user dataset, and run a within-subjects study
(~10 participants) measuring task-completion time, learning across blocks, and perceived
workload and arm fatigue while the gestures drive a real task such as media control. The
project characterizes how far a privacy-preserving, low-power ToF sensor can serve as an
eyes-free smartphone input channel, quantifies its accuracy–comfort trade-offs, and tests
whether raw histogram features add discrimination beyond the distance-only output that
off-the-shelf gesture firmware relies on.

**Planned method and evaluation.** Each frame is reduced to an 8×8 distance-and-confidence map
by taking the first-bounce peak per zone; a hand is localized as the amplitude-weighted
centroid of occupied zones, and gestures are recognized by a state machine over centroid
trajectory and mean-distance change. The interaction demo maps recognized gestures to a
control task with live recognition feedback (visibility of system status; recognition rather
than recall). As a stretch, per-zone histogram shape (peak amplitude, spread, secondary peaks)
is added as extra features to test discrimination beyond distance alone. Evaluation uses a
counterbalanced within-subjects design to control for learning effects, reporting recognition
accuracy and a confusion matrix, task time, false-activation rate, a per-block learning curve,
and NASA-TLX with an added arm-fatigue item.

---

**Purpose:** Handoff document for implementing a mid-air gesture input technique on the
existing TMF8829 8×8 ToF pipeline, as a CSE518 (Foundations of HCI) course project.
Deliverable = a small gesture vocabulary + recognizer + interactive demo + user study.

**Relationship to the NLOS project:** This reuses the *same hardware + ZeroMQ + GUI
pipeline* but is a **separate, simpler signal problem**. NLOS needs the multi-bounce
histogram *tail* + a particle filter. This project needs only the **direct first-bounce
peak per zone** → a coarse ~30 Hz depth image of the hand above the sensor. None of the
NLOS-specific hard parts (forward render model, particle filter, non-confocal geometry)
are required here. Do not import that complexity.

---

## 1. Feasibility verdict

**Feasible and low-risk.** The expensive plumbing (SPI → server → per-zone histograms →
GUI) already exists and is trusted. The only new work is: (a) peak extraction per zone,
(b) a rule-based recognizer, (c) a heatmap panel, (d) a recorder, (e) an evaluation.
The core recognizer is heuristic (no training data dependency), so a working demo is
guaranteed before any ML is attempted.

---

## 2. Data-path contract (reused, unchanged)

Consumed exactly as-is from the existing pipeline:

- Sensor: 8×8 zone mode, ~30 Hz, histogram output enabled.
- `tmf8829_zeromq_server.py` publishes raw binary frames.
- `tmf8829_zeromq_client.py` extracts per-zone bin arrays and publishes JSON on
  `tcp://127.0.0.1:5560`, shaped:
  ```json
  {"frame_number": <int>, "zones": [[bins...] × 64]}
  ```
- GUI (`demo_original.py`): `zmq_worker` subscribes and populates `self.latest_zone_hists`
  each frame.

**Two consumers of this contract in this project:**
1. In-GUI feature extractor reads `self.latest_zone_hists` (live demo path).
2. Standalone subscriber to `tcp://127.0.0.1:5560` for the **recorder** (offline data
   collection, decoupled from the GUI).

---

## 3. Phase 0 — Verify before building (do this first)

These are the same unknowns flagged in the NLOS checkpoint; they gate everything here.

- [ ] **Bin count per histogram** — GUI assumes 256. Confirm against the sensor/config.
- [ ] **Bin width** (→ distance scale). A hardcoded constant may not match `cfg_client.json`.
      Distance per zone = `peak_bin_index * bin_width_m`. Wrong width = wrong depth.
- [ ] **Zone raster ordering** — how the 64 zones map to the 8×8 grid (row-major? snake?
      origin corner?). Wrong ordering = mirrored/scrambled gestures.
- [ ] **Crosstalk / early bins** — identify and exclude the near-sensor optical crosstalk
      region so it isn't mistaken for a hand.
- [ ] **Baseline** — capture N frames with no hand; store per-zone baseline amplitude to
      subtract.

**Acceptance:** waving a hand left→right visibly moves a "hot" region left→right across a
printed 8×8 array of distances, with correct near/far values.

---

## 4. Feature layer (per frame → 8×8 maps)

```
For each of 64 zones:
    valid_bins   = bins[crosstalk_cutoff : ]          # skip early crosstalk
    peak_idx     = argmax(valid_bins) + crosstalk_cutoff
    amplitude    = bins[peak_idx] - baseline[zone]
    distance_m   = peak_idx * bin_width_m
    present      = amplitude > AMP_THRESH and D_MIN <= distance_m <= D_MAX

Assemble via verified raster order into:
    D[8][8]  (distance, NaN where not present)
    A[8][8]  (amplitude/confidence)
    M[8][8]  (boolean present mask)
```

Per-frame derived features (over present zones):
- `centroid = amplitude-weighted (row, col) of present zones`
- `mean_dist = mean(D where present)`
- `n_present = count(M)`  (hand proximity / size proxy)
- `motion_energy = mean(|D_t - D_{t-1}|)`  (frame-to-frame change)

Working range starting values (tune in Phase 0): `D_MIN=0.05 m`, `D_MAX=0.30 m`.

> **Novelty hook (stated stretch).** The first-bounce distance-only path above is the
> commoditized approach (vendor firmware does exactly this). The project's differentiator is
> to *also* derive per-zone histogram-shape features — peak amplitude, spread/width, and
> secondary peaks — which distance-only pipelines discard, and test whether they separate
> gestures the distance map confuses (e.g., hand tilt/orientation). Keep this as an optional
> feature-layer extension in `features.py`; the distance-only recognizer must work first.

---

## 5. Recognizer — rule-based state machine (the "it works" milestone)

Vocabulary = **5 physically distinct gestures** (kept coarse for high accuracy at 8×8):
`SWIPE_L`, `SWIPE_R`, `SWIPE_U`, `SWIPE_D`, `PUSH` (select), `PULL` (back), `DWELL` (confirm).
> Pick ~5 of these for the study; more classes = more confusion at this resolution.

```
STATE = IDLE
IDLE:
    if motion_energy > E_ON and n_present >= K_MIN:
        start buffer; STATE = ACTIVE
ACTIVE:
    append (centroid, mean_dist) to buffer
    if motion_energy < E_OFF for T_END ms, or duration > T_MAX:
        classify(buffer); STATE = REFRACTORY
REFRACTORY:
    ignore input for T_REFRAC ms; then IDLE

classify(buffer):
    dx = centroid.col[end] - centroid.col[start]
    dy = centroid.row[end] - centroid.row[start]
    dd = mean_dist[end] - mean_dist[start]
    if max(|dx|,|dy|) > SWIPE_CELLS:
        return horizontal/vertical swipe by dominant axis + sign
    elif dd < -PUSH_M:   return PUSH
    elif dd >  PULL_M:   return PULL
    elif duration > DWELL_MS and centroid_variance < DWELL_VAR:
        return DWELL
    else: return UNKNOWN   # reject; do not fire
```

Placeholder constants (all tunable in Phase 0/2):
`E_ON/E_OFF` normalized, `K_MIN=3`, `SWIPE_CELLS=2`, `PUSH_M/PULL_M=0.04`,
`DWELL_MS=400`, `T_END=150`, `T_MAX=1500`, `T_REFRAC=300`, window ~10–15 frames.

**Design-principle hooks (cheap course points):** on-screen live feedback of the current
detected gesture = *visibility of system status*; icon labels for available gestures =
*recognition rather than recall*; UNKNOWN rejection + refractory = *error prevention*.

---

## 6. GUI integration seams (`demo_original.py`)

Locate rather than assume line numbers:
- **Feed:** where `self.latest_zone_hists` is updated per frame → call
  `FeatureExtractor.update(hists)`.
- **Panel:** where existing panels/widgets are laid out → add a `GestureHeatmapPanel`
  (pyqtgraph `ImageItem` or matplotlib canvas) rendering `D`/`M` + current gesture label.
- **Recognizer:** instantiate `GestureRecognizer`; on a fired gesture, emit a Qt signal.
- **Action map:** `ActionMapper` slot receives the signal → drives the demo task (Sec. 8).

Keep new code in separate modules (`features.py`, `recognizer.py`, `gesture_panel.py`,
`action_map.py`) and wire them in; avoid editing pipeline files.

---

## 7. Recorder + dataset (Phase 3)

Standalone subscriber to `tcp://127.0.0.1:5560` (same contract):
- Prompt for a label, count down, record a fixed window, save one sample.
- Store `frame_number`, timestamp, raw `zones`, and derived `D/A/M` to JSONL or `.npz`.
- Target: a few dozen instances per gesture, ≥3 people (you + 2 friends), varied hand.
- Same collection pattern as the EMOJINPUT canvas collector; mirror its simplicity.

Use it to: tune thresholds, compute an **offline confusion matrix** for the rule-based
recognizer, and (stretch only) train a light model.

**Stretch (do NOT let the grade depend on it):** kNN + DTW on centroid/distance
trajectories, or a small temporal net; report as a comparison to the rule-based baseline.

---

## 8. Interaction demo (Phase 4)

Map gestures → one real task with visible recognition feedback. Pick one:
- **Media control:** swipes = prev/next + volume, PUSH = play/pause, DWELL = confirm.
- **List nav/select:** swipes move selection, PUSH selects, PULL goes back.

---

## 9. Evaluation (Phase 5)

- **Design:** within-subjects, ~10 participants (grad students), **counterbalanced** block
  order to control learning (per Lecture 1: within-subjects + counterbalancing).
- **Metrics:** recognition accuracy + confusion matrix; per-gesture recognition latency;
  task-completion time; false-activation rate; learning curve across blocks;
  NASA-TLX + an explicit **arm-fatigue** item ("gorilla arm" is a known mid-air cost).
- **Framing decision (open — pick one before the study):**
  - *Characterization* (lower effort, no baseline): "how well can an 8×8 ToF sensor decode
    these gestures, and at what comfort cost?"  ← recommended for a first pass.
  - *Utility* (needs a baseline): touchless vs. touch under a **gloved / hands-occupied**
    condition, to defend the touchless value proposition.

---

## 10. Setup-specific caveats

- Static-sensor aperture / FOV limits the usable interaction volume (same limitation noted
  in NLOS; here it bounds where gestures register — define the working zone in the study).
- Ambient IR / direct sunlight can raise noise floor → run indoors, fixed lighting.
- 8×8 spatial resolution caps gesture granularity → keep the vocabulary coarse & distinct.
- ~30 Hz frame rate caps fast-swipe capture → instruct a moderate swipe speed.
- Single-hand assumption; multiple hands / sleeves in view will corrupt the centroid.
- NLOS caveats (non-confocal geometry, third-bounce detectability) are **irrelevant here** —
  first-bounce only.

---

## 11. Phase plan & acceptance criteria

| Phase | Deliverable | Done when |
|------|-------------|-----------|
| 0 | Verified bin count/width, raster order, baseline | Hand wave moves the hot region correctly with sane depths |
| 1 | Feature layer + live 8×8 heatmap panel | Real-time D/M map renders in GUI |
| 2 | Rule-based recognizer + live label | 5 gestures fire live, idle hand doesn't false-trigger |
| 3 | Recorder + labeled dataset + offline confusion matrix | ≥3 users collected; rule-based accuracy reported |
| 4 | Interaction demo with feedback | Gestures drive the task end-to-end |
| 5 | User study (n≈10, within-subjects) | All metrics collected + analyzed |
| 6 | Report (Bi's 4-move abstract template) + slides | Confusion matrix, task metrics, learning curve written up |

**Pacing:** Phases 0–2 are the real hurdle (~2–3 wks). Once gestures fire live, the rest is
demo polish + a ~1-week study. **Scope knobs:** vocabulary size, the ML stretch, and
whether a baseline condition is included.

---

## 12. New files to create

```
features.py         # per-frame → D/A/M maps + derived features
recognizer.py       # state machine + classify()
gesture_panel.py    # Qt heatmap + gesture label widget
action_map.py       # gesture signal → demo task
record_gestures.py  # standalone ZMQ subscriber recorder
eval/               # confusion matrix, metrics, plots
GESTURE_CONFIG.json # all tunable thresholds (Sec. 4–5) in one place
```
