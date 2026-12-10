# ZoneGesture: touchless phone media control with a TMF8829 time-of-flight sensor

CSE518 Foundations of HCI, Stony Brook University (Prof. Xiaojun Bi). Final project by
Siddharth Singh.

ZoneGesture recognizes mid-air hand gestures over an ams OSRAM **TMF8829** direct
time-of-flight sensor and turns them into media controls on an Android phone, sent over `adb`.
It works from the **raw per-zone histograms**, not just the one distance per zone that the
firmware reports. Both kinds of features can then be compared offline on the same recordings.

| Gesture | Action |
|---|---|
| Push: hand toward the sensor, then held still | Play / pause |
| Swipe (hand wave) right → left | Next track |
| Swipe (hand wave) left → right | Previous track (sent as two "previous" presses) |
| Circle clockwise / anticlockwise | Volume up / down, one step per 60° while turning |

The live pipeline: sensor (USB shield board) → ams ZeroMQ server → our client (histograms on
`tcp://127.0.0.1:5560`) → ZoneGesture app (background subtraction, per-zone peak, rule-based
recognizer) → `adb shell input keyevent` → phone. Gestures have been tuned live in **16×16 zone
mode** (about 6 fps).

## Repository layout

```
LICENSES-MIT.TXT, README_ams.md   ams OSRAM driver licence and readme
packages/                         ams wheels (aos_com, corefw_c)
tmf8829/                          ams TMF8829 Python driver: only the files this project uses
  zeromq/                         ams ZeroMQ sensor server (unmodified)
  HCI_Project/                    ZoneGesture (this project's own code)
    zonegesture/                  features, recognizer, live app, recorder, synthetic sensor, adb actions
    client/                       sensor clients (modified copy of the ams client; lean numpy client)
    config/gesture_config.json    every threshold and gesture→action mapping, each with its source
    tools/                        offline analysis (measure_push_circle.py) and export_repo.py
    tests/                        pytest suite (runs without hardware, on synthetic frames)
    docs/user_feedback.md         user feedback and the changes it led to
    versions/                     snapshots of earlier recognizer versions
    CLAUDE.md                     detailed project notes and data contract
```

The folder layout matches the ams driver's, because the sensor client loads `../../zeromq`
relative to itself.

## Setup (Windows)

Python 3.10 or newer. From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

For the phone: install Android platform-tools (`adb`), enable USB debugging, and keep a music
app (e.g. Spotify) open with an active media session.

## Run

Without hardware (synthetic sensor), from `tmf8829\HCI_Project`:

```powershell
python -m pytest -q
python -m zonegesture.synth --endpoint tcp://127.0.0.1:5561 --loop
python -m zonegesture.app --endpoint tcp://127.0.0.1:5561
```

With the sensor and phone:

```powershell
python .\tmf8829\zeromq\tmf8829_zeromq_server.py
cd tmf8829\HCI_Project
python client\tmf8829_zeromq_client_48x32.py shieldboard
python -m zonegesture.app --action adb
```

Run the commands from the repository root, each in its own terminal. The server, the client and
the app keep running. Keep your hand out of view until the app says the background is ready.
The sensor mode is set by `preconfig` in `client\cfg_client_48x32.json` (currently
`CMD_LOAD_CFG_16X16`).

Record labelled gestures, then measure the push/circle boundaries on them:

```powershell
python -m zonegesture.record --participant P01 --session S1
python tools\measure_push_circle.py recordings\P01\S1
```

## Status and data

- The rule-based recognizer works live. Its thresholds are in `config/gesture_config.json`, and
  each one says whether it was measured (and on which recordings) or is still a starting value.
- Feedback from users so far, and the changes it led to, are in
  `tmf8829/HCI_Project/docs/user_feedback.md`.
- Gesture recordings are **not** included in this repository (participant data). The recording
  format is described in `CLAUDE.md`.
- Not built yet: the trained classifier, the histogram-shape features, and the user-study app.

## Licences

- `tmf8829/` (except `tmf8829/HCI_Project/`), `packages/` and the ams-derived client
  `tmf8829/HCI_Project/client/tmf8829_zeromq_client_48x32.py`: © ams OSRAM AG, MIT licence (see
  `LICENSES-MIT.TXT`).
- The ams EVM user guide is not redistributed; get it from ams OSRAM.
