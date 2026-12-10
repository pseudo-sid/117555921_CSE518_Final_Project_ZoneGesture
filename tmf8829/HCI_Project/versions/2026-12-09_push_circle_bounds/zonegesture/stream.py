"""Histogram stream wire format (port 5560 live, 5561 synthetic).

Binary, two-part ZeroMQ message:
  part 0  JSON header {"frame_number", "rows", "cols", "bins", "dtype"}
  part 1  raw zone counts, rows*cols*bins values of `dtype`, zone-major, row by row
          (zone i is at row i // cols, col i % cols)
decode() also accepts the older single-part JSON message
{"frame_number", ["rows", "cols",] "zones": [[bins...] x zones]}.
"""
import json

import numpy as np

DTYPE = "<u4"


def encode(frame_number, zones, rows, cols):
    """zones: array (rows, cols, bins) or (rows*cols, bins). Returns the message parts."""
    z = np.ascontiguousarray(zones, dtype=DTYPE)
    head = {"frame_number": int(frame_number), "rows": int(rows), "cols": int(cols),
            "bins": int(z.shape[-1]), "dtype": DTYPE}
    return [json.dumps(head).encode(), z.data]


def decode(parts):
    """Message parts -> (frame_number, rows, cols, zones array of shape (rows*cols, bins))."""
    head = json.loads(parts[0])
    if len(parts) == 1:   # older JSON message
        zones = np.asarray(head["zones"], dtype=np.uint32)
        rows = head.get("rows") or int(round(len(zones) ** 0.5))   # old 8x8 client sends no rows/cols
        return head["frame_number"], rows, head.get("cols") or rows, zones
    rows, cols = head["rows"], head["cols"]
    zones = np.frombuffer(parts[1], dtype=head["dtype"]).reshape(rows * cols, head["bins"])
    return head["frame_number"], rows, cols, zones
