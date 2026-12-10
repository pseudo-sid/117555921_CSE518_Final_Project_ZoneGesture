# Snapshot: push/circle boundaries version (2026-12-09)

Saved before making circles step volume continuously. Adds to 2026-12-09_circle_depth:
approach PUSH (PUSH_APPROACH_BINS), PUSH_MAX_LATERAL / PUSH_MIN_DEPTH_RATIO,
CIRCLE_MAX_DEPTH_RANGE / CIRCLE_MIN_MONOTONIC, set from recordings/P01/S1
(push 9/11, circles unchanged). One volume step per detected circle (>= 300 deg). 53 tests pass.

Run from inside this folder:  python -m zonegesture.app --action adb
Run the sensor client from HCI_Project\client as usual.
