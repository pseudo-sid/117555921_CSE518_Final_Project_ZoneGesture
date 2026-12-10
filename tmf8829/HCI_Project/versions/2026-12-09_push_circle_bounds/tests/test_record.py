import json
import threading
import time

import numpy as np
import zmq

from zonegesture.record import drain, record_take, save_take


def _publisher(endpoint, stop, rows=4, cols=6, bins=64):
    pub = zmq.Context.instance().socket(zmq.PUB)
    pub.bind(endpoint)
    fn = 0
    while not stop.is_set():
        zones = np.full((rows * cols, bins), fn, dtype=int)
        zones[:, 0] = np.arange(rows * cols)  # zone index in bin 0
        pub.send_string(json.dumps({"frame_number": fn, "rows": rows, "cols": cols,
                                    "zones": zones.tolist()}))
        fn += 1
        time.sleep(0.01)
    pub.close()


def test_record_and_save(tmp_path):
    endpoint = "tcp://127.0.0.1:55871"
    stop = threading.Event()
    th = threading.Thread(target=_publisher, args=(endpoint, stop), daemon=True)
    th.start()
    sub = zmq.Context.instance().socket(zmq.SUB)
    sub.connect(endpoint)
    sub.setsockopt_string(zmq.SUBSCRIBE, "")
    try:
        time.sleep(0.3)          # let frames queue up, as at the prompt
        assert drain(sub) > 0
        take = record_take(sub, 0.3)
    finally:
        stop.set(); th.join(); sub.close()

    n = len(take["t"])
    assert n > 5
    assert take["zones"].shape == (n, 24, 64) and take["zones"].dtype == np.uint32
    assert (take["rows"], take["cols"]) == (4, 6)
    assert take["zones"][0, :, 0].tolist() == list(range(24))     # zone order kept
    assert np.all(np.diff(take["frame_number"]) > 0)

    path = save_take(take, tmp_path / "P01" / "S1", {"label": "push"})
    d = np.load(path)
    assert np.array_equal(d["zones"], take["zones"]) and int(d["cols"]) == 6
    assert json.loads(path.with_suffix(".json").read_text())["label"] == "push"


def test_no_frames_returns_empty():
    sub = zmq.Context.instance().socket(zmq.SUB)
    sub.connect("tcp://127.0.0.1:55872")
    sub.setsockopt_string(zmq.SUBSCRIBE, "")
    take = record_take(sub, 0.1)
    sub.close()
    assert len(take["t"]) == 0
