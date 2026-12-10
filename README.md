# ZoneGesture: touchless phone media control with a TMF8829 time-of-flight sensor

CSE518 Foundations of HCI, Stony Brook University (Prof. Xiaojun Bi). Final project by
Siddharth Singh.

ZoneGesture recognizes mid-air hand gestures over an ams OSRAM **TMF8829** direct
time-of-flight (dToF) sensor and turns them into media controls on an Android phone, sent over
`adb`. It works from the **raw per-zone histograms** the sensor can stream, not only the single
distance per zone the firmware reports. Both kinds of features can then be compared offline on
the same recordings.

| Gesture | Action |
|---|---|
| **Push**: hand toward the sensor, then held still | Play / pause |
| **Swipe** (whole-hand wave) right → left | Next track |
| **Swipe** (whole-hand wave) left → right | Previous track (sent as two "previous" presses) |
| **Circle** clockwise / anticlockwise | Volume up / down: one step per 60° while you keep turning |

![ZoneGesture app: zone heatmap with the hand blob and its centroid, PUSH just recognized, action and event log on the right](docs/app_screenshot.png)

*The ZoneGesture app, here fed by the synthetic sensor (`zonegesture.synth`, 32×48 grid) with the dry-run `log` backend. Left: per-zone amplitude above background, with the hand's centroid (red dot). Right: the last gesture (PUSH, just recognized), the action sent (`play_pause`), the recognizer state, frame rate and hand size, hand-detection settings, the background recapture button and the event log.*

Contents: [Demo video](#demo-video) · [How it works](#how-it-works) · [Running a demo](#running-a-demo) ·
[How the code was created](#how-the-code-was-created) · [Code structure](#code-structure) ·
[Repository layout](#repository-layout) ·
[Licences](#licences)

---

## Demo video

> **Not recorded yet.** The link will be added here once the live demo has been recorded.

### What the video shows

1. **Setup:** the TMF8829 board on USB, the phone on USB with Spotify playing, and the
   three terminals (server, client, app) starting.
2. **Background capture:** the app shows "capturing background", then "ready", with no hand in
   view.
3. **Play / pause:** push toward the sensor and hold. Spotify pauses, then resumes on the next
   push.
4. **Next track:** wave right to left. Spotify skips forward.
5. **Previous track:** wave left to right. Spotify goes back a track, not just to the start of
   the song (feedback F2).
6. **Volume knob:** circle clockwise, then anticlockwise. The phone's volume bar moves step by
   step while the hand turns, and stops when the hand stops (F3).
7. **No false play/pause:** a few random waves over the sensor. Nothing toggles (F5).

### How to record it

- Show the app and the phone screen side by side. Mirror the phone with `scrcpy` and record the
  desktop with OBS; a second camera or phone filming the hand over the sensor helps viewers.
- Keep the app's "Last gesture" label and event log visible, so each action can be matched to
  its gesture.
- If the sensor frame rate drops while recording, run `scrcpy` with lighter settings (see Troubleshooting), for example:
  `scrcpy --max-size 800 --max-fps 15`.

### How to add it here

- **Short clip:** edit this README on github.com and drag the `.mp4` into the editor. GitHub
  uploads it and inserts a link that plays inline.
- **Longer video:** upload it (for example as an unlisted YouTube video), then link a frame of it:
  `[![ZoneGesture demo](docs/app_screenshot.png)](https://VIDEO-LINK)`.

---

## How it works

```
TMF8829 on USB shield board
   │  SPI over USB
ams ZeroMQ server  (tmf8829/zeromq/tmf8829_zeromq_server.py, ports 5557/5558)
   │  binary result + histogram frames
our client         (tmf8829/HCI_Project/client/) → histograms on tcp://127.0.0.1:5560
   │
ZoneGesture app    (tmf8829/HCI_Project/zonegesture/app.py)
   │  1. background: mean of the first 30 frames, captured with no hand in view
   │  2. per zone: strongest return above background → hand amplitude and depth (in bins)
   │  3. hand mask → centroid (x, y), mean depth, number of zones covered
   │  4. rule-based recognizer: push / swipe / circle (+ dwell, pull, unused)
   │
adb shell input keyevent  →  phone media session (e.g. Spotify)
```

- **Sensor mode.** The demo runs in **16×16 zones × 64 bins at about 5.6 fps**. With histograms
  on, the sensor waits until each sub-frame has been read over USB. So the frame rate is set by
  USB throughput, not by the measurement period. The user measured 48×32 at only 0.65–0.9 fps
  and 8×8 high accuracy at 3.2 fps.
- **Recognizer.** Hand-written rules in `zonegesture/recognizer.py`, with every threshold in
  `config/gesture_config.json`. Each config key has a `_source` note saying whether its value was
  measured (and on which recordings) or is still a starting value.
  - **Push** needs the hand to end up still, either after moving in from out of view or after a
    hover. A passing wave is never taken as a push.
  - **Swipe** fires when the hand enters and leaves within 1.2 s, having crossed 60% of the grid.
  - **Circle** fires after about 300° of turning at level depth. It then works like a knob: each
    further 60° sends another volume step.
- **Actions.** `zonegesture/action_map.py` keeps one `adb shell` open and writes
  `input keyevent` commands to it: 85 play/pause, 87 next, 88 previous, 24/25 volume.

---

## Running a demo

### What you need

- TMF8829 EVM / shield board on USB, on a **Windows** PC. The ams server talks to the board
  natively.
- An Android phone with **USB debugging** on, connected by USB, with Spotify (or any player
  with a media session) playing.
- Python 3.10+ and Android platform-tools (`adb`) on PATH. On Windows:
  `winget install Google.PlatformTools`.

### 1. Install (once)

From the repository root, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Check the phone

```powershell
adb devices
```

Your phone should be listed as `device`. If it shows `unauthorized`, accept the USB-debugging
prompt on the phone. Start a song in Spotify.

### 3. Start the sensor: three terminals, each with the venv active

**Terminal 1**, the ams server, from the repository root:

```powershell
python .\tmf8829\zeromq\tmf8829_zeromq_server.py
```

**Terminal 2**, the client, which sets 16×16 mode and publishes histograms on port 5560:

```powershell
cd tmf8829\HCI_Project
python client\tmf8829_zeromq_client_48x32.py shieldboard
```

Optional check from another terminal in `tmf8829\HCI_Project`. It should print 16×16 zones,
64 bins and about 5–6 frames/s:

```powershell
python client\check_stream.py
```

**Terminal 3**, the app. **Keep your hand away from the sensor until it says the background is
ready** (about 5 s):

```powershell
cd tmf8829\HCI_Project
python -m zonegesture.app --action adb
```

The event log should show `adb target: <your phone's serial>`.

### 4. Perform the gestures

Hold your hand above the sensor so that it shows up clearly on the app's heatmap.

1. **Play / pause:** move the open hand toward the sensor and hold it still for a moment.
2. **Next track:** wave the whole hand across from right to left, entering and leaving the view.
3. **Previous track:** wave from left to right.
4. **Volume:** draw circles, clockwise for up and anticlockwise for down. After the first full
   circle, the volume keeps stepping as long as you keep turning. Stop or pull the hand away to
   end.

The app shows the zone heatmap, the hand state (NO HAND / TRACKING / ANCHORED / REFRACTORY),
the last gesture and the action sent. Recording the screen with OBS, plus `scrcpy` for the
phone screen, makes a good demo video.

### Demo without hardware

A synthetic sensor publishes scripted gestures on port 5561. The default `log` action only
prints actions, so no phone is needed:

```powershell
cd tmf8829\HCI_Project
python -m zonegesture.synth --endpoint tcp://127.0.0.1:5561 --loop
python -m zonegesture.app --endpoint tcp://127.0.0.1:5561
```

Run the two app commands in separate terminals. Start the app first (it captures the background
from the first frames), then the synth.

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Client prints "Only Logger and no measurement is running" | An earlier client crashed or was killed after connecting, and the server still holds it as the configuring client. Restart the server, then the client. |
| `adb: more than one device/emulator` | The sensor server listens on port 5557, inside adb's emulator scan, so adb lists a fake offline `emulator-5556`. The app picks the single online device itself. In your own `adb` commands, add `-s <serial>`. |
| Frame rate well below 5 fps | USB throughput or CPU in a VM. Use a fast USB cable and port, and close `scrcpy` and other heavy apps. The lean client (`client\tmf8829_stream_client.py shieldboard`) uses much less CPU per frame. |
| Gestures never fire, or fire constantly | The background was captured with a hand in view. Press "Recapture background" with the hand away. |
| Left/right are mirrored after remounting the sensor | Set `GRID_FLIP_X` (or `GRID_FLIP_Y` / `GRID_SWAP_XY`) in `config/gesture_config.json`. |
| Volume steps too fast or too slow | Change `CIRCLE_STEP_DEG` (60 = 6 steps per turn) in the config. |

### Tests and data tools

```powershell
cd tmf8829\HCI_Project
python -m pytest -q
python -m zonegesture.record --participant P01 --session S1
python tools\measure_push_circle.py recordings\P01\S1
```

- **Tests:** 57 tests, all without hardware. `test_record.py::test_record_and_save` is flaky on
  Windows because of ZeroMQ connect timing.
- **Recorder:** saves labelled raw-histogram takes.
- **Measurement tool:** shows what fires on each take, and the push/circle boundary values. Use
  it to set thresholds from data.

---

## How the code was created

ZoneGesture was built in December 2026 on top of the ams OSRAM TMF8829 Python driver. It was
developed with an AI coding assistant (Claude Code): the author set the goals, chose the
gestures and design trade-offs, and ran every test that needed the sensor or the phone. The
assistant wrote and tested code against those results. All tuning numbers come from the
author's live checks or recordings, as noted in the config. The main steps:

1. **Start from the vendor pipeline.** The ams driver already had a ZeroMQ server and an
   example client. That client padded the stream to 8×8 zones, so we copied it
   (`client/tmf8829_zeromq_client_48x32.py`) and changed it to publish the full histogram grid
   of any zone mode on port 5560.
2. **Data contract and offline-first design.** We defined a small stream format
   (`zonegesture/stream.py`: JSON header plus raw uint32 counts) and a synthetic sensor
   (`zonegesture/synth.py`) that scripts each gesture. The features, recognizer, app and tests
   could then be built and tested before any hardware run.
3. **Recognizer and live app.** We wrote a rule-based recognizer with all thresholds in one JSON
   config, and a PySide6 + pyqtgraph app that keeps the receiving and recognition in a worker
   thread, off the GUI thread.
4. **Phone actions.** We added the `adb` backend using one persistent shell. We tested it
   end to end on a real phone (Spotify), and found and fixed the fake `emulator-5556` problem
   caused by the sensor server's port.
5. **Frame rate.** At 48×32 the user measured under 1 fps. We traced this to USB readout:
   with histograms on, frame numbers advance in sub-frame steps, so no frames were being
   dropped. We moved to 16×16 (5.6 fps).
   - We also wrote a lean client with a vectorized numpy decoder
     (`client/histo_decode.py`). It is tested bit-for-bit against the ams parser for
     8×8/16×16/32×32/48×32.
   - It takes about 1 ms per frame against about 55 ms for the original client (timed offline
     on test messages).
6. **Live tuning by recording, not guessing.** We added a labelled recorder and
   `tools/measure_push_circle.py`, which replays recordings through the recognizer.
   - When push failed live, the recordings showed why: the author pushes by bringing the hand
     in from out of view, while the rule expected a hover first.
   - We added an "approach push" and set the push/circle boundaries between the values measured
     on each gesture.
7. **Iterating on user feedback.** Each change driven by feedback is logged with its data and
   result in [`tmf8829/HCI_Project/docs/user_feedback.md`](tmf8829/HCI_Project/docs/user_feedback.md):
   - push not detected (F1);
   - swipe left only restarting the song in Spotify, fixed with a double "previous" press (F2);
   - volume as a continuous knob to reduce arm fatigue (F3);
   - swapped swipe directions (F4);
   - users liking that a random wave never triggers play/pause (F5).
8. **Things tried and dropped.** These are kept as notes or snapshots in `versions/`:
   - a background model copied from the NLOS demo (median + MAD), which made no measurable
     difference on recordings;
   - a "depth mode" without background subtraction, still selectable in the app;
   - sensor modes 48×32 and 8×8 high accuracy, both too slow.

`tmf8829/HCI_Project/CLAUDE.md` has the detailed engineering notes: data contract, frame-rate
measurements, ground rules and next steps.

**Not built yet:** the trained classifier, histogram-shape features (the second research
question: do raw histograms separate gestures that distance alone confuses?), and the
user-study app. Gesture recordings are not included in this repository (participant data).

---

## Code structure

All ZoneGesture code is in `tmf8829/HCI_Project/`. One live frame passes through these modules
in order. Each arrow is a plain Python object, so every stage can be run and tested on its own.

```
client/ ──(ZeroMQ, port 5560)──► stream.decode ──► features.frame_features ──► RuleRecognizer.update ──► action_map ──► adb
          binary 2-part message   (rows, cols,       FrameFeatures                Gesture | None        "next", "volume_up", …
                                   zones[N, bins])
```

### Data types between stages

| Object | Defined in | Contents |
|---|---|---|
| stream message | `zonegesture/stream.py` | JSON header `{frame_number, rows, cols, bins, dtype}` + raw `uint32` counts, zone `i` at row `i // cols`, col `i % cols` |
| `zones` | (numpy array) | `rows*cols × bins` histogram counts for one frame |
| `FrameFeatures` | `zonegesture/features.py` | `t`, per-zone maps `A` (amplitude above background), `D` (depth in bins), `M` (hand mask); `n_present` (zones covered), centroid `cx`, `cy` (0–1), mean hand `depth` |
| `Gesture` | `zonegesture/recognizer.py` | `label` (`PUSH`, `SWIPE_LEFT`, `CIRCLE_CW`, …), time `t`, `info` dict (measured values, e.g. depth change, sweep angle) |
| action | `config/gesture_config.json` | string per gesture, `ACTION_<LABEL>`: `play_pause`, `next`, `previous_track`, `volume_up`, `volume_down`, or `null` |

### Modules

**`zonegesture/`: the app**

| File | Role | Main entry points |
|---|---|---|
| `stream.py` | Wire format for the histogram stream (live 5560, synthetic 5561) | `encode(frame_number, zones, rows, cols)`, `decode(parts) -> (frame_number, rows, cols, zones)`; also reads the older single-JSON message |
| `features.py` | Frame → hand features. Background model, per-zone peak and its sub-bin depth (3-bin centroid), hand mask, centroid, grid orientation | `Background(n_frames)` (`add`, `ready`, `mean`), `frame_features(zones, rows, cols, bg_mean, cfg, t) -> FrameFeatures`, `orient(map, cfg)`; `DETECT_MODE` "background" or "depth" |
| `recognizer.py` | Features → gestures. A small state machine (NO HAND / TRACKING / ANCHORED / REFRACTORY) with the rules for swipe, push (anchored and approach), pull, dwell, circle and knob mode | `RuleRecognizer(cfg)`: `update(f) -> Gesture or None`, `state`, `reset()` |
| `action_map.py` | Gesture → phone action | `action_for(label, cfg)`, `make_backend("log" or "adb", cfg, serial)`, `AdbBackend.run(action)` (one persistent `adb shell`; keys in `ADB_KEYCODES`), `LogBackend` (dry run), `online_devices()` |
| `app.py` | PySide6 + pyqtgraph live app. A `Worker` in a background thread receives frames and runs features + recognizer, and sends Qt signals (`frame`, `gesture`, `status`). `MainWindow` draws the heatmap, state and event log, and runs the action | `python -m zonegesture.app [--endpoint] [--action log or adb] [--adb-serial]` |
| `synth.py` | Fake sensor: makes frames with a hand blob at a given position and depth, scripts each gesture's path, and publishes them | `make_frame(rng, hand)`, `path(name, fps)`, `python -m zonegesture.synth --loop` |
| `record.py` | Labelled recorder: saves raw takes as `recordings/<participant>/<session>/<time>_<label>.npz` plus a `.json` sidecar | `python -m zonegesture.record --participant P01 --session S1` |

**`client/`: from the sensor server to port 5560**

| File | Role |
|---|---|
| `tmf8829_zeromq_client_48x32.py` | Modified ams client (the one used for the demo). It configures the sensor from `cfg_client_48x32.json` (zone mode `preconfig`, histograms on), parses histograms with the ams parser, and publishes them on 5560. |
| `tmf8829_stream_client.py` + `histo_decode.py` | Lean client. Same setup, but `decode_result_set(data)` unpacks the server's binary frames with numpy (24-bit bins, sub-frame placement) and publishes the binary format. |
| `check_stream.py` | Prints grid size, bins and frame rate of whatever is on 5560. |
| `cfg_client_48x32.json` | Sensor mode and measurement settings (currently `CMD_LOAD_CFG_16X16`). |

**Other folders**

| Path | Role |
|---|---|
| `config/gesture_config.json` | Every threshold, timing and gesture→action mapping in one flat JSON, each with a `_source` note: measured (and on which data) or starting value |
| `tools/measure_push_circle.py` | Replays recordings through the recognizer: what fires per take, hand size in zones, and the values behind the push/circle boundaries |
| `tools/export_repo.py` | Builds this repository from the development tree |
| `tests/` | `test_pipeline.py`: synthetic gestures end to end, the push/circle/knob rules, and actions. `test_histo_decode.py`: bit-exact match against the ams parser. `test_stream.py`, `test_record.py` |
| `versions/` | Earlier recognizer versions, each runnable on its own (`python -m zonegesture.app` inside the folder) |
| `docs/user_feedback.md` | User feedback and the changes it led to |

### Where to change things

- **Tune a gesture:** edit its keys in `config/gesture_config.json`, e.g. `SWIPE_FRAC`,
  `PUSH_APPROACH_BINS` or `CIRCLE_STEP_DEG`, and update the key's `_source` note. Check the
  change on recordings with `tools/measure_push_circle.py`, then run `pytest`.
- **Remap a gesture:** set `ACTION_<LABEL>` in the config. Possible actions are the keys of
  `ADB_KEYCODES` in `action_map.py`. A tuple there sends several keys, `ACTION_REPEAT_GAP_MS`
  apart.
- **Add a gesture:** add a rule in `RuleRecognizer.update` (or a helper like `_circle`) that
  returns `self._fire("LABEL", t, ...)`, its thresholds in the config, an `ACTION_LABEL`, a
  scripted path in `synth.path` and a test in `tests/test_pipeline.py`.
- **Replace the rules with a trained model:** the app only uses `update(FrameFeatures) ->
  Gesture | None` and `state`. Any class with that interface can be passed to `Worker` instead of
  `RuleRecognizer`.
- **Change the sensor mode:** set `preconfig` in `client/cfg_client_48x32.json`. The ams name
  must match exactly, e.g. `CMD_LOAD_CFG_16X16` with a capital X. Every module takes the grid
  size from the stream.

---

## Repository layout

```
LICENSE                           MIT licence for ZoneGesture
LICENSES-MIT.TXT, README_ams.md   ams OSRAM driver licence and readme
requirements.txt
packages/                         ams wheels (aos_com, corefw_c)
tmf8829/                          ams TMF8829 Python driver: only the files this project uses
  zeromq/                         ams ZeroMQ sensor server (unmodified)
  HCI_Project/                    ZoneGesture
    zonegesture/                  features, recognizer, app, recorder, synthetic sensor, adb actions
    client/                       sensor clients and the vectorized histogram decoder
    config/gesture_config.json    thresholds and gesture→action map, each with its source
    tools/                        measure_push_circle.py, export_repo.py
    tests/                        pytest suite (no hardware needed)
    docs/user_feedback.md         user feedback log
    versions/                     snapshots of earlier recognizer versions
    CLAUDE.md                     engineering notes
```

The folders follow the ams driver layout because the sensor client loads `../../zeromq`
relative to itself.

## Licences

- **ZoneGesture** (`tmf8829/HCI_Project/`): MIT, © 2026 Siddharth Singh. See `LICENSE`.
- **ams OSRAM driver** (everything else under `tmf8829/`, `packages/`, and the ams-derived
  client `tmf8829/HCI_Project/client/tmf8829_zeromq_client_48x32.py`): © ams OSRAM AG, MIT. See
  `LICENSES-MIT.TXT`.
- The ams EVM user guide is not redistributed; get it from ams OSRAM.
