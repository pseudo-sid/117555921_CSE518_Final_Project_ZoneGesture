# User feedback log

Changes made because of feedback from people using ZoneGesture. One entry per piece of
feedback: who (participant ID only), what they reported, what we found, what changed, and the
evidence. Config keys changed for an entry name it in their `_source` note. Positive feedback
is logged too, so later changes keep what users liked.

| ID | Date | Participant | Feedback | Change |
|---|---|---|---|---|
| F1 | 2026-12-09 | P01 | Push (play/pause) not detected; circles and pushes confused | Approach push; push/circle boundaries |
| F2 | 2026-12-09 | P01 | Swipe left only restarts the song in Spotify | Swipe left sends "previous" twice |
| F3 | 2026-12-09 | P01 | Volume changes once per circle; tiring | Circle works like a volume knob |
| F4 | 2026-12-09 | P01 | Wants right-to-left = next, left-to-right = previous | Swipe actions swapped |
| F5 | 2026-12-09 | several users (IDs not recorded) | Positive: a random wave is never taken as a push | None; keep the hold-still (dwell) requirement |

## F1: push not detected, circles and pushes confused

- **Feedback:** the app could not detect push (play/pause), and confused circles with push.
- **Data:** `recordings/P01/S1`, 16x16 at about 6 fps: 1 idle, 11 push, 11 circle_cw and 10
  circle_ccw takes. Analysed with `tools/measure_push_circle.py`.
- **Findings:**
  - The participant pushes by bringing the hand in from out of view toward the sensor. Depth
    goes from about 6 to about 3 bins while the hand grows to fill all 256 zones, then the hand
    holds.
  - The rule expected a hover first, then a push, then a hold. So 0 of 11 push takes fired PUSH;
    5 fired DWELL and the rest nothing.
  - When the hand hovered first, the push was clear (2.6–3.3 bins closer). But the hand's centre
    moved 0.37–0.45 of the grid as the hand filled it.
  - Circles kept depth within 0.52 bins. The one push take the old circle rule would fire on
    varied by 2.52 bins.
- **Changes** (`zonegesture/recognizer.py`, `config/gesture_config.json`):
  - **Approach push:** fires when the hand comes into view and ends at least
    `PUSH_APPROACH_BINS` = 1.5 closer, without hovering first.
  - **Push stays roughly in place sideways:** `PUSH_MAX_LATERAL` = 0.6 and
    `PUSH_MIN_DEPTH_RATIO` = 3.0.
  - **Circle keeps level depth:** `CIRCLE_MAX_DEPTH_RANGE` = 1.5, and
    `CIRCLE_MIN_MONOTONIC` = 0.7.
- **Result on the same takes:**

  | Takes | Before | After |
  |---|---|---|
  | push | PUSH on 0 of 11 | **PUSH on 9 of 11** |
  | circles | unchanged | unchanged |
  | push read as circle / circle read as push | — | none |

  The thresholds were set and checked on the same takes, so this is optimistic. A live check
  and new takes are still needed.
- **Version before the change:** `versions/2026-12-09_circle_depth`.

## F2: swipe left only restarts the song

- **Feedback:** in Spotify, one "previous" (swipe left) restarts the current song instead of
  going back a track. Two left swipes inside Spotify's short window are hard to do.
- **Change:** the previous-track swipe (`ACTION_SWIPE_LEFT` then; `ACTION_SWIPE_RIGHT` since F4) =
  `previous_track`, which presses "previous" (keyevent 88)
  twice, `ACTION_REPEAT_GAP_MS` = 300 ms apart (`zonegesture/action_map.py`). The 300 ms is a
  starting value, not measured.
- **Known side effect:** in the first few seconds of a song, where one press already goes back,
  it goes back two tracks.
- **Result:** unit test only (the exact adb command). Not yet checked on the phone.

## F3: volume steps once per circle

- **Feedback:** volume changed only once per detected circle (about every second circle at
  about 6 fps). It should change smoothly while circling, because full circles per step tire the
  arm.
- **Change:** after the first circle is detected, each further `CIRCLE_STEP_DEG` = 60° of
  turning sends one more volume step, either way. This continues until the hand is still for
  `CIRCLE_STOP_MS` = 300 ms or leaves. Both are starting values.
- **Result on `recordings/P01/S1`:** 4 s circle takes now send up to 11 volume keys, against at
  most 2 before. Push takes send none.
- **Version before the change:** `versions/2026-12-09_push_circle_bounds`.

## F4: swap the swipe directions

- **Feedback:** previous track should be left-to-right and next track right-to-left, the reverse of the
  original mapping (the participant chose this when asked).
- **Change** (`config/gesture_config.json`): `ACTION_SWIPE_LEFT` (hand moves right to left) = `next`,
  `ACTION_SWIPE_RIGHT` (left to right) = `previous_track`, the double press from F2. Gesture labels and
  grid orientation are unchanged, so recordings labelled `swipe_left` / `swipe_right` still mean the
  physical direction.
- **Result:** unit test of the mapping only. Not yet checked live.

## F5 (positive): a random wave is never taken as a push

- **Feedback:** people liked that the device does not mistake a random wave of the hand for a push
  (play/pause). Reported by the researcher for several users; participant IDs and counts were not
  recorded.
- **Why it behaves this way (dwell):** push needs the hand to stop and hold still, which a passing
  wave never does:
  - **Approach push:** ends with the hand still for `T_END_MS`.
  - **Anchored push:** needs a hover still for `T_ANCHOR_MS` before the push and still again for
    `T_END_MS` after it.
  - "Still" means the hand moves less than `V_STILL` sideways and `VD_STILL` in depth.
  - A hand that only passes through goes to the swipe rule when it leaves, or fires nothing.
- **Change:** none.
- **Keep:** when tuning push (or replacing the rules with a classifier), keep the hold-still
  requirement and check that waves do not fire PUSH. This is a design property users valued.
