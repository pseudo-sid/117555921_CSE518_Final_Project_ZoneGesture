"""Labeled gesture recorder: subscribes to the histogram stream and saves raw takes.

    python -m zonegesture.record --participant P01 --session S1

At the prompt type a label (e.g. swipe_left), optionally followed by a duration
in seconds for that take (e.g. "idle 30"). Enter alone repeats the last label;
q quits. Each take: countdown, then record, then save

    recordings/<participant>/<session>/<timestamp>_<label>.npz
        zones         frames x (rows*cols) x bins, uint32, raw counts as streamed
        rows, cols    grid shape (zone i is at row i // cols, col i % cols)
        frame_number  sensor frame numbers
        t             host monotonic seconds at receipt
    plus a .json sidecar (participant, session, label, timing, client config).
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import zmq

from zonegesture.stream import decode

ROOT = Path(__file__).resolve().parent.parent
CLIENT_CFG = ROOT / "client" / "cfg_client_48x32.json"


def drain(sock):
    """Drop frames that queued up while waiting at the prompt."""
    n = 0
    while True:
        try:
            sock.recv_multipart(zmq.NOBLOCK)
            n += 1
        except zmq.Again:
            return n


def record_take(sock, seconds):
    """Receive frames for `seconds`. Returns dict of arrays (empty zones if no frames)."""
    zones, fns, ts, rows, cols = [], [], [], None, None
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        if not sock.poll(int(left * 1000) + 1):
            break
        fn, rows, cols, z = decode(sock.recv_multipart())
        ts.append(time.monotonic())
        fns.append(fn)
        zones.append(z.astype(np.uint32))
    return {
        "zones": np.stack(zones) if zones else np.zeros((0, 0, 0), np.uint32),
        "rows": rows, "cols": cols,
        "frame_number": np.asarray(fns), "t": np.asarray(ts),
    }


def save_take(take, out_dir, meta):
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{datetime.now():%Y%m%d-%H%M%S}_{meta['label']}"
    np.savez_compressed(out_dir / f"{stem}.npz", **take)
    (out_dir / f"{stem}.json").write_text(json.dumps(meta, indent=2))
    return out_dir / f"{stem}.npz"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--participant", required=True, help="ID only, e.g. P01")
    ap.add_argument("--session", required=True, help="e.g. S1")
    ap.add_argument("--endpoint", default="tcp://127.0.0.1:5560")
    ap.add_argument("--seconds", type=float, default=3.0, help="default take length")
    ap.add_argument("--countdown", type=int, default=3)
    args = ap.parse_args()

    sock = zmq.Context().socket(zmq.SUB)
    sock.connect(args.endpoint)
    sock.setsockopt_string(zmq.SUBSCRIBE, "")
    out_dir = ROOT / "recordings" / args.participant / args.session
    client_cfg = json.loads(CLIENT_CFG.read_text()) if CLIENT_CFG.exists() else None
    print(f"recording from {args.endpoint} into {out_dir}")
    print("labels e.g.: swipe_left swipe_right swipe_up swipe_down push pull idle")

    last, n_saved = None, 0
    while True:
        line = input(f"\nlabel [{last or ''}] (q to quit): ").strip()
        if line == "q":
            break
        parts = line.split() or ([last] if last else [])
        if not parts:
            continue
        label = parts[0]
        seconds = float(parts[1]) if len(parts) > 1 else args.seconds
        last = label

        for k in range(args.countdown, 0, -1):
            print(f"  {k}...", flush=True)
            time.sleep(1)
        drain(sock)
        print(f"  GO: {label} ({seconds:g} s)", flush=True)
        take = record_take(sock, seconds)

        n = len(take["t"])
        if n == 0:
            print("  no frames received; is the client running? (not saved)")
            continue
        fps = (n - 1) / (take["t"][-1] - take["t"][0]) if n > 1 else 0.0
        totals = take["zones"].reshape(n, -1).sum(axis=1)
        meta = {
            "participant": args.participant, "session": args.session, "label": label,
            "seconds": seconds, "n_frames": n, "fps": round(fps, 2),
            "rows": take["rows"], "cols": take["cols"], "endpoint": args.endpoint,
            "recorded_at": datetime.now().isoformat(timespec="seconds"),
            "client_cfg": client_cfg,
        }
        path = save_take(take, out_dir, meta)
        n_saved += 1
        print(f"  saved {path.name}: {n} frames, {fps:.1f} fps, "
              f"total counts min {totals.min()} / max {totals.max()}  [{n_saved} this session]")


if __name__ == "__main__":
    main()
