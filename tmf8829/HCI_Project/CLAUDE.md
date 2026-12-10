# CLAUDE.md — ZoneGesture (CSE518 course project)

## How to work (Andrej Karpathy's guidelines)

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

### 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

### 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

### 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

**How they apply here:** the layout and next steps below are the destination, not a to-do list
for today. Build only what the current step needs. The one config file below is requested on
purpose (thresholds must be tunable and every sensor constant needs a source); keep it a flat
JSON, not a config framework.

---

## The project

Touchless mid-air gesture input for phones, using an AMS TMF8829 direct time-of-flight
sensor in 48×32-zone mode. Course: CSE518 Foundations of HCI, Stony Brook (Prof. Xiaojun Bi). Author on all
course submissions: Siddharth Singh.

Longer background and rationale: `TMF8829_GESTURE_CHECKPOINT.md` (written for the older 8×8 plan)
and `WINDOWS_HANDOFF.md` (setup and handoff notes). This file
wins where they differ.

### The research, in four lines

- **Question:** can a low-resolution depth sensor work as an eyes-free phone input device, and what
  does it cost in errors, speed and arm fatigue?
- **Contribution 1:** evaluate it with users as an input method, not just report accuracy.
- **Contribution 2:** use the raw histogram in each zone, where vendor firmware keeps one
  distance, and test whether it separates gestures that distance alone confuses.
- **What the study adds:** which gestures a coarse zone grid can support, at what speed, error and
  fatigue cost, and whether sensors should expose raw histograms.

Every design decision has to keep those answerable. In practice: **always record raw
histograms**, so distance-only and histogram features can both be computed offline from the
same recordings.

**Status:** the 48×32 histogram stream works live. A rule-based recognizer, the live app and
the `adb` action path run end to end on synthetic frames. Next: the Android demo, live tuning
with the sensor, then recording gesture data.

---

## Where things are

Windows machine, native Claude Code (not WSL): the sensor (USB shield board), `adb` and the
Android emulator are all Windows-native.

```
<ams python root>\            # holds utilities\, aos_com\, tmf8829_application_*
  zeromq\                     # existing sensor pipeline: read only
  HCI_Project\                # this project; new code goes here
```

This layout is required: `client\tmf8829_zeromq_client_48x32.py` loads `..\..\zeromq` from its
own location. Start Claude Code with:
```
cd <ams python root>\HCI_Project
claude --add-dir ..\zeromq
```

Use the same Python/conda env that runs the sensor client, plus
`pip install numpy pyzmq pytest PySide6 pyqtgraph`. Never copy a `.venv` from the Mac.

### Files to use

| File | What it is | Rule |
|---|---|---|
| `client\tmf8829_zeromq_client_48x32.py` + `cfg_client_48x32.json` | **The client in use.** Copy of the ams client: preconfig `CMD_LOAD_CFG_48X32`, publishes the full grid on `tcp://127.0.0.1:5560` | Ours; edit with care |
| `client\tmf8829_stream_client.py` + `histo_decode.py` | **Lean client (preferred).** Same sensor setup from the cfg file; numpy decode of histograms only, binary publish on 5560; no ams logger/JSON log | Ours |
| `client\check_stream.py` | Prints rows, cols, zones, bins and fps of the stream | Ours |
| `..\zeromq\tmf8829_zeromq_server.py` (+ variants) | Talks to the sensor | Do not edit |
| `..\zeromq\tmf8829_zeromq_client.py` | Original 8×8-padded client | Do not edit; don't run alongside ours |
| `..\zeromq\TMF8829_zeromq_protocol.md`, `..\zeromq\dist\Readme.md` | Server protocol, log format | Reference |
| `docs\TMF8829_EVM_UG001071_1_00.pdf` | EVM user guide: field of view, zone layout, 48×32 timing | Reference for sensor facts |

**Don't write sensor code from scratch.** Copy the ams code into `HCI_Project\` and edit the
copy (that is how the 48×32 client was made).

The ams client and server import `utilities.tmf8829_logger_service`, which lives in the ams
root. The pipeline already runs on the user's machine; never try to recreate or install it.

### Ignore

- The old JSON logs (`..\zeromq\TMF8829_UID0-*.json`): 8×8 NLOS wall scenes, no gestures, not
  48×32. Don't read or use them.
- `..\zeromq\CLAUDE.md` is the NLOS project's instructions; **it does not apply here.**
  This project uses only the first-bounce peak per zone: no forward render model, no particle
  filter, no multi-bounce tail.
- NLOS/demo scripts in `..\zeromq\` (`demo_*.py`, `capture_*.py`, `calibrate.py`, …) and all
  `.zip` archives.

---

## Data contract (consume as-is)

- Sensor: **48×32 zone mode**, histogram output on. Real fps in this mode not measured yet.
- Live message on `tcp://127.0.0.1:5560`: binary two-part ZeroMQ message (`zonegesture/stream.py`):
  JSON header `{"frame_number", "rows", "cols", "bins", "dtype"}` + raw uint32 counts, row by row
  (zone `i` is at row `i // cols`, col `i % cols`). `decode()` still reads the older single JSON
  message (`{"frame_number", "rows", "cols", "zones"}`) sent by `tmf8829_zeromq_client_48x32.py`.
- Frame rate is set by USB readout: with histograms on, the sensor waits until each sub-frame is
  read. Frame numbers count sub-frames (48×32: 2 result + 12 histogram = step 14; 16×16: step 3),
  so a step > 1 is not frame loss. Measured 2026-12-09 by the user with the old client, faster USB
  cable: **48×32 = 0.9 fps** (0.65 on the old cable), **16×16 = 5.6 fps**. Current mode: 16×16
  (`preconfig` in `client\cfg_client_48x32.json`; the name must be `CMD_LOAD_CFG_16X16`, capital X).
- If a client crashes or is killed after IDENTIFY, the server keeps it as config client: restart
  the server before the next client ("Only Logger and no measurement is running"). Physical left/right and up/down orientation
  are not confirmed yet (`GRID_FLIP_X/Y`, `GRID_SWAP_XY` in config).
- Verified live by the user: 1536 zones × 64 bins; a hand raises total counts from ~33k to ~1M.
- `zonegesture.synth` publishes the same shape on `tcp://127.0.0.1:5561` so it never collides
  with the live client. Every consumer takes `--endpoint`.
- Only one process can bind 5560: run the 48×32 client **or** the original, not both.
- Depth stays in **histogram bins**: the 48×32 bin width is not calibrated.

## Ground rules

- **You cannot put a hand over the sensor.** The user runs everything that needs the sensor.
  When a step needs a hardware check, stop, give the exact command and what they should see,
  and wait for their report before moving on.
- **Never guess sensor constants** (bin width, orientation, thresholds). Measure them live, and
  record each in `config/gesture_config.json` with a note saying where the value came from.
  The 48×32 keys there are currently **starting guesses**, not measurements.
- **Never fabricate results.** Every number, table and figure in a report comes from a script
  run on recorded data. If data doesn't exist yet, say so; don't fill in placeholders that look
  like results.
- **No magic numbers.** All thresholds and constants live in `config/gesture_config.json`.
- **Everything runs offline.** Each module must work from synthetic frames and recordings, not
  only live, so it can be tested without hardware.
- **Don't edit anything outside `HCI_Project/`.**
- Keep the Qt GUI thread free of heavy work.
- Run `pytest` after each change. Pause for the user at each hardware step.
- Keep replies short (TL;DR style): only what the user must know or do.

## Layout (inside `HCI_Project/`)

```
config/gesture_config.json   # every tunable + gesture→action map, with provenance
client/                      # 48x32 client copy, cfg, check_stream.py
zonegesture/
  features.py       # background-subtracted per-zone peak → A/D/M maps, centroid, depth
  recognizer.py     # RuleRecognizer: update(features) -> Gesture | None, plus .state
  synth.py          # fake sensor: scripted gestures on 5561
  record.py         # labeled recorder (standalone ZMQ subscriber)
  app.py            # PySide6 + pyqtgraph live app: heatmap, gesture, action, log
  action_map.py     # gesture → media action; backends: log (dry run), adb
docs/                        # EVM user guide; user_feedback.md = log of feedback-driven changes
tests/
recordings/                  # gesture data (gitignored)
```

`versions/<date>_<name>/`: saved snapshots of earlier app versions (each runs on its own;
pytest skips them). `tools/`: offline analysis scripts.

Not built yet: `hist_features.py` (contribution 2), `replay.py`, `eval/`, `study/`.

## What exists

Changes made because of user feedback are logged in `docs/user_feedback.md` (ID, participant,
feedback, data, change, result); add an entry for every such change.

- **Recognizer** (placeholder rules, thresholds in config): SWIPE_L/R/U/D when the hand enters
  and leaves within `T_SWIPE_MAX_MS` and the centroid moved ≥ `SWIPE_FRAC` of the grid;
  PUSH/PULL from depth change relative to a still-hand anchor; DWELL when still for
  `DWELL_MS`; CIRCLE_CW/CCW when the centroid sweeps ≥ `CIRCLE_TURN_DEG` around its own path's
  mean within `CIRCLE_WINDOW_MS` (clockwise as drawn on the heatmap); refractory `T_REFRAC_MS`.
  Also an approach PUSH: hand enters and ends ≥ `PUSH_APPROACH_BINS` closer without hovering
  first (how the user pushes). Push/circle boundaries, set from `recordings/P01/S1`: PUSH needs
  the hand to stay roughly in place sideways (`PUSH_MAX_LATERAL`, `PUSH_MIN_DEPTH_RATIO`);
  CIRCLE needs level depth (`CIRCLE_MAX_DEPTH_RANGE`) and steps turning one way
  (`CIRCLE_MIN_MONOTONIC`).
  After a circle is detected it works like a knob: each further `CIRCLE_STEP_DEG` of turning (either
  way) sends one more volume step, until the hand is still for `CIRCLE_STOP_MS` or leaves.
  `tools/measure_push_circle.py <recording folder>` measures these on recorded takes.
  Users liked that a random wave is never a push (feedback F5): keep push's hold-still (dwell)
  requirement when tuning.
  In use: swipe R→L next, L→R previous (double press; user feedback F4), push play/pause, circle CW volume up, CCW volume down.
- **Hand detection modes** (`DETECT_MODE`, switchable live in the app): `background`
  (subtract a no-hand background) or `depth` (no background; strongest return within
  `NEAR_MIN_BIN..NEAR_MAX_BIN` above the zone median; range set live with spin boxes, values are
  guesses until tuned). Its interface lets a trained model
  replace it later; the rules stay as baseline and live fallback.
- **App**: captures `BG_FRAMES` frames as background on start (hand out of view), with a
  "Recapture background" button. Receiving, features and recognizer run in a worker thread.
- **adb backend**: one persistent `adb shell`, `input keyevent` 87 next, 88 prev, 85
  play/pause, 24/25 volume; `previous_track` (swipe right) sends 88 twice, `ACTION_REPEAT_GAP_MS`
  apart, because Spotify's first press restarts the song. Commands are written as bytes ending in `\n` (`\r\n` would break
  them). Media keys need a player with an active media session.
  The TMF8829 server's port 5557 is inside adb's emulator scan (5555-5585), so adb lists a fake
  offline `emulator-5556` and plain `adb shell` fails ("more than one device"); the app therefore
  targets the only online device itself (event log: "adb target"), or pass `--adb-serial`. **Never run against a real
  device yet.**
- **Tests**: 57 tests; on Windows `test_record.py::test_record_and_save` fails intermittently (no
  frames within its 0.3 s wait, likely ZMQ subscriber connect timing).

## Next steps (pause for the user at each ⏸)

1. **Android demo without the sensor.**
   ⏸ User: Android Studio emulator with a Google Play image, install a music player (e.g.
   VLC), `adb push <song>.mp3 /sdcard/Music/`, start playing. Then run `synth --loop` and
   `app --endpoint tcp://127.0.0.1:5561 --action adb`. Expect tracks to skip, volume to
   change, play/pause to toggle; the event log shows `adb devices` at start.
2. **Open decision, ask the user — phone side:** (A) an existing player via media keys
   (works now, no phone-side feedback) or (B) our own small Kotlin app showing the recognized
   gesture (e.g. via `adb shell am broadcast`). Recommended: A first, B for the final demo.
3. **Live tuning with the sensor.** ⏸ User runs the server + 48×32 client, then the app.
   Check the blob follows the hand; if swipe right reads SWIPE_LEFT set `GRID_FLIP_X` (likewise
   `GRID_FLIP_Y` / `GRID_SWAP_XY`). Tune thresholds from the user's reports; record the reason
   for each change in config.
4. **Record data** with `zonegesture.record`: 5–6 gestures + `idle`, ~20–30 takes each per
   person, 3–5 people, plus long idle takes. Same label names every time.
5. **Train and evaluate:** motion-gate segmentation + a light classifier (random forest or
   k-NN), rules as baseline, leave-one-participant-out. Report per-gesture precision/recall,
   confusion matrix, false triggers per minute on idle takes, and latency.
6. **Histogram features (contribution 2):** `hist_features.py`, per zone peak amplitude,
   width/spread, second-peak presence/position/ratio. Same classifier, compare
   (a) distance only vs (b) distance + histogram shape. Report overall and per-class
   differences, and a null result plainly if there's no gain.
7. **Study app** (separate PySide6 app on Windows, exact timing and logging). Settle with the
   user first: which conditions participants compare (characterization only; distance-only vs
   histogram recognizer; touchless vs touch with gloves) and the final ~5 gestures. Then build
   a media-player task (prompt an action, time to correct gesture, log wrong actions and false
   triggers), counterbalanced blocks, NASA-TLX (six subscales, 0–100) + Borg CR10 arm fatigue
   after each condition, on-screen recognition feedback. Save `trials.csv` (participant,
   condition, block, trial, target, recognized, correct, time_ms, false_triggers) and
   `questionnaires.csv`.
8. **Study analysis:** task time and error rate by condition and block, learning curve, TLX
   and fatigue summaries. With ~10 participants, descriptives and paired Wilcoxon tests; say
   the sample is small.

**Demo:** everything on one Windows machine (sensor → app → adb → emulator or USB phone),
screen-recorded together (OBS; `scrcpy` for a USB phone). No SSH bridge.

**Stretch, only after the study or on request:** static hand shapes and a learned temporal
classifier. Treat how well the sensor resolves them as an open question.

## Recording format

`recordings/<participant>/<session>/<timestamp>_<label>.npz` holding `zones` (uint32,
frames × (rows·cols) × bins, raw as streamed), `rows`, `cols`, `frame_number`, and `t` (host
monotonic seconds), with a `.json` sidecar: participant, session, label, seconds, n_frames,
fps, rows, cols, endpoint, recorded_at, and a copy of `cfg_client_48x32.json`. No git commit
or config hash yet; add them if needed, but keep old recordings readable. Never store derived
features only; everything must be recomputable from raw zones.

Participants are IDs only (P01, P02…). No names or faces anywhere in data or logs. Consent is
handled outside the code.

## Commands

```
# sensor: start the server in ..\zeromq the usual way, then the 48x32 client
python client\tmf8829_stream_client.py shieldboard           # lean client, binary on 5560, prints fps
python client\tmf8829_zeromq_client_48x32.py shieldboard     # older JSON client
python client\check_stream.py                                # rows, cols, bins, fps
python -m zonegesture.synth --endpoint tcp://127.0.0.1:5561 --loop   # fake sensor
python -m zonegesture.app --endpoint tcp://127.0.0.1:5560 [--action adb]
python -m zonegesture.record --participant P01 --session S1
python -m pytest -q
```

Public repo: https://github.com/pseudo-sid/117555921_CSE518_Final_Project_ZoneGesture. It is a
separate export folder (`..\..\..\117555921_CSE518_Final_Project_ZoneGesture`), not this tree:
after changes, rerun `python tools\export_repo.py <that folder>`, then commit and push there.
Recordings and the ams EVM PDF are never exported.
