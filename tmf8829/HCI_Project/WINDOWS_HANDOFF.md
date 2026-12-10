# ZoneGesture: Windows handoff

Read this first in any new Claude Code session on Windows. **Where this file and
CLAUDE.md disagree, this file wins.** CLAUDE.md still describes the older plan
(8×8 mode, JSON-log calibration, rule-based recognizer only), so update it as the
first task below.

User preference: keep replies short (TL;DR style), with only what the user must
know or do.

---

## 1. Setup (one time)

1. **Claude Code on Windows.** Install it natively, not in WSL: the sensor (USB
   shield board), adb and the Android emulator are all Windows-native. Claude Code
   on Windows also needs **Git for Windows**. Follow the official install page:
   https://docs.claude.com/en/docs/claude-code/setup
2. **Folder layout.** Put `HCI_Project` **next to the `zeromq` folder of the
   working TMF8829 pipeline**, i.e. inside the same ams Python root that holds
   `utilities`, `aos_com`, `tmf8829_application_*`:
   ```
   <ams python root>\
     zeromq\          <- existing pipeline (server, client, cfg) - do not edit
     HCI_Project\     <- this project
   ```
   `client\tmf8829_zeromq_client_48x32.py` loads `..\..\zeromq` from its own
   location, so this layout is required.
3. **Do not copy `.venv`** from the Mac (it is macOS-only). Skip `recordings\` and
   `__pycache__\` too.
4. **Python.** Use the same Python/conda env that runs the sensor client, and add:
   ```
   pip install numpy pyzmq pytest PySide6 pyqtgraph
   ```
5. **Start Claude Code:**
   ```
   cd <ams python root>\HCI_Project
   claude --add-dir ..\zeromq
   ```
6. **Check:** `python -m pytest -q` → 30 passed.

---

## 2. Project direction (current)

- **Sensor mode: 48×32**, not 8×8. The user confirmed the hand is clearly visible
  in 48×32 in the Windows viewer.
- **Live stream only.** Histograms come from the client over ZeroMQ; the old JSON
  logs are not used.
- **Pipeline:** histograms → hand maps → recognizer → action on Android.
- **Recognizer:** a rule-based placeholder now; a model trained on recorded
  gesture histograms comes next.
- **Demo:** gestures control a music player on an Android emulator or a USB phone
  via `adb`, all on one Windows machine. Screen-record the hand, the app and the
  phone together (OBS; `scrcpy` for a USB phone).
- **Study:** planned as a separate PySide6 app on Windows (exact timing and
  logging); not built yet.

---

## 3. What exists and how verified

| File | What | Verified |
|---|---|---|
| `client/tmf8829_zeromq_client_48x32.py` + `cfg_client_48x32.json` | Copy of the ams client: preconfig `CMD_LOAD_CFG_48X32`, publishes the **full grid** on `tcp://127.0.0.1:5560` (the original pads/truncates to 64 zones) | **Live, by the user:** 32×48 = 1536 zones × 64 bins; hand raises total counts from ~33k to ~1M |
| `client/check_stream.py` | Prints rows, cols, zones, bins and fps of the stream | Live, by the user |
| `zonegesture/record.py` | Labeled recorder → `recordings/<P>/<S>/<time>_<label>.npz` (raw uint32 zones, rows, cols, frame_number, t) + `.json` sidecar | Tests with a fake publisher only |
| `zonegesture/features.py` | Background-subtracted per-zone peak → amplitude, depth (bins), hand mask, centroid | Tests on synthetic frames |
| `zonegesture/recognizer.py` | Placeholder rules: SWIPE_L/R/U/D, PUSH, PULL, DWELL; interface `update(features) -> Gesture or None` so a trained model can replace it | Tests: each gesture fires once at 10/15/30 fps; idle never fires |
| `zonegesture/action_map.py` | Gesture → action (`ACTION_*` in config). Backends: `log` (dry run), `adb` (persistent `adb shell`, `input keyevent` 87 next, 88 prev, 85 play/pause, 24/25 volume) | Tests with a fake adb only; **never run against a real device** |
| `zonegesture/synth.py` | Fake sensor: publishes scripted gestures on `tcp://127.0.0.1:5561` | Used in tests and the end-to-end run |
| `zonegesture/app.py` | PySide6 app: heatmap, centroid, last gesture, action, state, fps, event log, "Recapture background" button | End to end on macOS offscreen with `synth`: all 7 gestures fired in order |
| `config/gesture_config.json` | All thresholds + gesture→action map. Keys under `LIVE_48x32_note` drive the app; **all are starting guesses, not measurements**. Keys above it are from the old 8×8 log work and are unused by the app | — |
| (not exported) `zonegesture/logjson.py`, `tools/`, `tests/test_phase0.py` | Old 8×8 JSON-log tooling, left on the Mac | Not part of the current path |

**Stream message** (5560 live, 5561 synthetic):
`{"frame_number": int, "rows": 32, "cols": 48, "zones": [[64 bins] × 1536]}`, row by row.

**Not yet known:** real fps in 48×32 mode, physical left/right orientation, real
threshold values, 48×32 bin width (depth stays in bins).

---

## 4. Next steps (pause for the user at each ⏸)

1. **Update CLAUDE.md** to the direction in section 2 (ask the user before
   rewriting it).
2. **Android demo without the sensor.** No sensor needed for this step.
   - ⏸ User: Android Studio → emulator with a **Google Play** image → install a
     music player (e.g. VLC) → `adb push <song>.mp3 /sdcard/Music/` → start playing.
   - Run `python -m zonegesture.synth --loop` and
     `python -m zonegesture.app --endpoint tcp://127.0.0.1:5561 --action adb`.
   - Expect: tracks skip, volume changes, play/pause toggles. Confirm the persistent
     `adb shell` really delivers key events; the event log shows `adb devices` at start.
3. **Open decision, ask the user:** phone side
   - A: an existing player via media keys (works now, no phone-side feedback), or
   - B: our own small Kotlin app showing the recognized gesture on screen
     (e.g. driven by `adb shell am broadcast`). Recommended: A first, B for the
     final demo.
4. **Live tuning with the sensor.**
   - ⏸ User: run server + `python client\tmf8829_zeromq_client_48x32.py shieldboard`,
     then `python -m zonegesture.app`. Keep the hand away while the background is
     captured.
   - Check that the blob follows the hand. If swipe right reads `SWIPE_LEFT`, set
     `GRID_FLIP_X` (likewise `GRID_FLIP_Y` / `GRID_SWAP_XY`). Tune thresholds from
     what the user reports; record the reason for each change in config.
5. **Record data:** `python -m zonegesture.record --participant P01 --session S1`.
   Target 5–6 gestures + `idle`, about 20–30 takes each per person, 3–5 people, plus
   long idle takes. Use the same label names every time.
6. **Train:** motion-gate segmentation + a light classifier (random forest or kNN),
   with the rules as baseline, evaluated leave-one-participant-out; compare
   distance-only vs histogram-shape features.

---

## 5. Gotchas

- Only one process can bind 5560: run the 48×32 client **or** the original, not both.
- The app takes the first 30 frames as background; recapture if the scene changes.
- adb commands are written as bytes ending in `\n` (Windows `\r\n` would break
  `input keyevent`).
- Media keys need a player with an active media session (start a song first).
- Ground rules from CLAUDE.md still apply: never fabricate results, participants as
  IDs only (P01…), don't edit `..\zeromq`, keep the Qt GUI thread free, run pytest
  after changes.

---

## 6. Working preferences and decisions (from the Mac sessions)

- **Don't write sensor code from scratch.** Copy the ams code and edit the copy
  (that is how `client\tmf8829_zeromq_client_48x32.py` was made). Never edit `..\zeromq`.
- **Don't read or use the old JSON logs** (`TMF8829_UID0-*.json`); they are 8×8 NLOS
  wall scenes. Live 48×32 stream and our own recordings only.
- **The user runs everything that needs the sensor**; give the exact command and
  what they should see, then wait for their report.
- **Demo plan agreed:** everything on one Windows machine (sensor → app → adb →
  emulator), screen-recorded together. No SSH bridge / remote server.
- **Model plan agreed:** record raw histograms first; classifier later. Rules stay
  as the baseline and as the live fallback.

**CLAUDE.md is stale on these points (this file wins):**
- Sensor mode and message: 48×32, 1536 zones, with `rows`/`cols`, not 8×8 / 64 zones.
- Recording format: `record.py` saves `zones` as **uint32** (1536 zones), and the
  sidecar has no git commit or config hash yet. Add those if needed, but keep old
  recordings readable.
- Build order: Phase 0 (log calibration) is dropped; `viewer.py` became `app.py`;
  `replay.py`, `hist_features.py`, `eval\`, `study\` don't exist yet.

**Reference docs:** `docs\TMF8829_EVM_UG001071_1_00.pdf` (EVM user guide: field of
view, zone layout, 48×32 timing). Use it for sensor facts, and still measure
constants live before putting them in config. Protocol and log-format docs are in
`..\zeromq\` (`TMF8829_zeromq_protocol.md`, `dist\Readme.md`); ignore
`..\zeromq\CLAUDE.md` (NLOS project).
