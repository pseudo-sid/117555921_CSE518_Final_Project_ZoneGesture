"""Check what the 48x32 client publishes: grid size, bins per zone, frame rate.

    python client/check_stream.py
    python client/check_stream.py --endpoint tcp://127.0.0.1:5560 --frames 30
"""
import argparse
import os
import sys
import time

import zmq

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from zonegesture.stream import decode

ap = argparse.ArgumentParser()
ap.add_argument("--endpoint", default="tcp://127.0.0.1:5560")
ap.add_argument("--frames", type=int, default=30, help="frames to receive before reporting")
args = ap.parse_args()

sock = zmq.Context().socket(zmq.SUB)
sock.connect(args.endpoint)
sock.setsockopt_string(zmq.SUBSCRIBE, "")
print(f"waiting for frames on {args.endpoint} ...")

times = []
for i in range(args.frames):
    fn, rows, cols, zones = decode(sock.recv_multipart())
    times.append(time.monotonic())
    print(f"frame {fn}: rows={rows} cols={cols} "
          f"zones={len(zones)} bins={zones.shape[1]} total_counts={int(zones.sum(dtype='u8'))}")

if len(times) > 1:
    print(f"\n{len(times)} frames, {(len(times) - 1) / (times[-1] - times[0]):.1f} frames/s")
