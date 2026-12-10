# Snapshot: circle + depth-mode version (2026-12-09)

Saved before adding push/circle boundary checks. Gestures: push play/pause, swipe R→L previous,
L→R next, circle CW/CCW volume up/down; DETECT_MODE background|depth; mean background.
Client config: 16x16. 45 tests pass (test_record_and_save fails on Windows, pre-existing).

Run this version from inside this folder:
    cd versions\2026-12-09_circle_depth
    python -m zonegesture.app --action adb

The client copy here is for reference only (it loads ..\..\zeromq relative to itself); run the sensor client from HCI_Project\client as usual.
