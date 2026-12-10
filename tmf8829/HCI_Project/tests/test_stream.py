import json

import numpy as np

from zonegesture.stream import decode, encode


def test_binary_round_trip():
    grid = np.random.default_rng(0).integers(0, 1 << 24, (16, 16, 64), dtype=np.uint32)
    fn, rows, cols, zones = decode([bytes(p) for p in encode(7, grid, 16, 16)])
    assert (fn, rows, cols) == (7, 16, 16)
    assert zones.shape == (256, 64) and np.array_equal(zones, grid.reshape(256, 64))
    assert np.array_equal(zones[1 * 16 + 3], grid[1, 3])     # zone i = row i // cols, col i % cols


def test_old_json_message():
    msg = json.dumps({"frame_number": 3, "rows": 2, "cols": 3, "zones": [[i] * 4 for i in range(6)]})
    fn, rows, cols, zones = decode([msg.encode()])
    assert (fn, rows, cols, zones.shape) == (3, 2, 3, (6, 4))
    fn, rows, cols, zones = decode([json.dumps({"frame_number": 1, "zones": [[0]] * 64}).encode()])
    assert (rows, cols) == (8, 8)
