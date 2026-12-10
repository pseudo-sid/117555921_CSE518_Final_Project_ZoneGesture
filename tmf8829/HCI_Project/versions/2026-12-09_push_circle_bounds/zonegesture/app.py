"""ZoneGesture live app: histograms in, gesture out, action performed.

    python -m zonegesture.app --endpoint tcp://127.0.0.1:5560                 # dry run
    python -m zonegesture.app --endpoint tcp://127.0.0.1:5560 --action adb    # emulator / phone
    python -m zonegesture.app --endpoint tcp://127.0.0.1:5561                 # synthetic (zonegesture.synth)

On start it captures BG_FRAMES frames as the background: keep your hand out of
view until the status says "ready". Receiving, decoding, features and the
recognizer run in a worker thread; the GUI thread only draws.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pyqtgraph as pg
import zmq
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel, QListWidget,
                               QMainWindow, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from zonegesture.action_map import AdbBackend, action_for, make_backend
from zonegesture.features import Background, frame_features
from zonegesture.recognizer import RuleRecognizer
from zonegesture.stream import decode

CONFIG = Path(__file__).resolve().parent.parent / "config" / "gesture_config.json"


class Worker(QObject):
    frame = Signal(object)
    gesture = Signal(object)
    status = Signal(str)

    def __init__(self, endpoint, cfg, recognizer):
        super().__init__()
        self.endpoint, self.cfg, self.rec = endpoint, cfg, recognizer
        self._stop = self._recapture = self._reset = False

    # Called directly from the GUI thread (this thread's event loop is busy in run()).
    def stop(self):
        self._stop = True

    def recapture(self):
        self._recapture = True

    def reset_tracking(self):
        self._reset = True

    def run(self):
        sock = zmq.Context.instance().socket(zmq.SUB)
        sock.connect(self.endpoint)
        sock.setsockopt_string(zmq.SUBSCRIBE, "")
        bg = Background(self.cfg["BG_FRAMES"])
        times = []
        self.status.emit(f"waiting for frames on {self.endpoint}")
        while not self._stop:
            if not sock.poll(200):
                continue
            frame_number, rows, cols, zones = decode(sock.recv_multipart())
            t = time.monotonic()
            zones = zones.astype(float)
            times = (times + [t])[-30:]
            fps = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 else 0.0
            if self._recapture:
                bg.reset()
                self.rec.reset()
                self._recapture = False
            if self._reset:
                self.rec.reset()
                self._reset = False
            if self.cfg["DETECT_MODE"] == "background" and not bg.ready:
                bg.add(zones)
                self.status.emit("background captured: ready" if bg.ready else
                                 f"capturing background {bg.count}/{bg.n_frames}: keep hand out of view")
                continue
            f = frame_features(zones, rows, cols, bg.mean, self.cfg, t)
            g = self.rec.update(f)
            self.frame.emit({"f": f, "fps": fps, "state": self.rec.state, "frame_number": frame_number})
            if g:
                self.gesture.emit(g)
        sock.close(0)


class MainWindow(QMainWindow):
    def __init__(self, cfg, backend):
        super().__init__()
        self.cfg, self.backend = cfg, backend
        self.setWindowTitle("ZoneGesture")

        pg.setConfigOptions(imageAxisOrder="row-major")
        self.plot = pg.PlotWidget()
        self.plot.invertY(True)
        self.plot.setAspectLocked(True)
        self.plot.hideAxis("left")
        self.plot.hideAxis("bottom")
        self.img = pg.ImageItem()
        self.img.setColorMap(pg.colormap.get("viridis"))
        self.plot.addItem(self.img)
        self.dot = pg.ScatterPlotItem(size=16, brush=pg.mkBrush(255, 80, 80), pen=pg.mkPen("w"))
        self.plot.addItem(self.dot)

        self.gesture_lbl = QLabel("-")
        font = QFont()
        font.setPointSize(30)
        font.setBold(True)
        self.gesture_lbl.setFont(font)
        self.gesture_lbl.setAlignment(Qt.AlignCenter)
        self.action_lbl = QLabel("")
        self.action_lbl.setWordWrap(True)
        self.state_lbl = QLabel("starting")
        self.state_lbl.setWordWrap(True)
        self.stats_lbl = QLabel("")
        self.view = QComboBox()
        self.view.addItems(["amplitude", "nearness (hand zones)"])
        self.bg_btn = QPushButton("Recapture background (hand away)")
        self.mode = QComboBox()
        self.mode.addItems(["background", "depth"])
        self.mode.setCurrentText(cfg["DETECT_MODE"])
        self.near_min, self.near_max = QSpinBox(), QSpinBox()
        for sb, key in ((self.near_min, "NEAR_MIN_BIN"), (self.near_max, "NEAR_MAX_BIN")):
            sb.setRange(0, 255)
            sb.setValue(cfg[key])
            sb.valueChanged.connect(lambda v, key=key: self.cfg.__setitem__(key, v))
        near = QHBoxLayout()
        for w in (QLabel("near bins"), self.near_min, QLabel("to"), self.near_max):
            near.addWidget(w)
        self.mode.currentTextChanged.connect(self._mode_changed)
        self._mode_changed(cfg["DETECT_MODE"])
        self.log = QListWidget()

        right = QVBoxLayout()
        for w in (QLabel("Last gesture"), self.gesture_lbl, self.action_lbl, self.state_lbl,
                  self.stats_lbl, self.view, QLabel("Hand detection"), self.mode):
            right.addWidget(w)
        right.addLayout(near)
        for w in (self.bg_btn, QLabel("Events"), self.log):
            right.addWidget(w)
        layout = QHBoxLayout()
        layout.addWidget(self.plot, 3)
        layout.addLayout(right, 1)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.fade = QTimer(self, singleShot=True, interval=1500)
        self.fade.timeout.connect(lambda: self.gesture_lbl.setStyleSheet("color: gray"))

    def _mode_changed(self, mode):
        # The worker reads cfg each frame; it is told separately to reset the recognizer.
        self.cfg["DETECT_MODE"] = mode
        self.near_min.setEnabled(mode == "depth")
        self.near_max.setEnabled(mode == "depth")
        self.bg_btn.setEnabled(mode == "background")

    def add_event(self, text):
        self.log.insertItem(0, f"{time.strftime('%H:%M:%S')}  {text}")

    def show_frame(self, d):
        f = d["f"]
        if self.view.currentIndex() == 0:
            img = np.clip(f.A, 0, None)
        else:
            img = np.where(f.M, self.cfg["PEAK_BIN_MAX"] - np.nan_to_num(f.D), 0.0)
        self.img.setImage(img, autoLevels=True)
        rows, cols = f.M.shape
        if f.n_present >= self.cfg["K_MIN_ZONES"]:
            self.dot.setData([f.cx * (cols - 1) + 0.5], [f.cy * (rows - 1) + 0.5])
        else:
            self.dot.setData([], [])
        self.state_lbl.setText(f"state: {d['state']}")
        self.stats_lbl.setText(f"frame {d['frame_number']}   {d['fps']:.1f} fps   grid {rows}x{cols}\n"
                               f"hand zones {f.n_present}   depth {f.depth:.2f} bins")

    def on_gesture(self, g):
        action = action_for(g.label, self.cfg)
        result = self.backend.run(action) if action else "no action mapped"
        self.gesture_lbl.setText(g.label)
        self.gesture_lbl.setStyleSheet("color: #2a9d3a")
        self.fade.start()
        self.action_lbl.setText(result)
        self.add_event(f"{g.label} -> {result}  {g.info}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="tcp://127.0.0.1:5560")
    ap.add_argument("--action", choices=["log", "adb"], default="log")
    ap.add_argument("--adb-serial", help="e.g. emulator-5554; needed if several devices are attached")
    args = ap.parse_args()
    cfg = json.loads(CONFIG.read_text())

    app = QApplication(sys.argv)
    backend = make_backend(args.action, cfg, args.adb_serial)
    win = MainWindow(cfg, backend)
    if isinstance(backend, AdbBackend):
        win.add_event("adb devices: " + " | ".join(backend.devices().splitlines()))
        win.add_event(f"adb target: {backend.serial or 'none picked (pass --adb-serial)'}")

    thread = QThread()
    worker = Worker(args.endpoint, cfg, RuleRecognizer(cfg))
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.frame.connect(win.show_frame)
    worker.gesture.connect(win.on_gesture)
    worker.status.connect(win.state_lbl.setText)
    win.bg_btn.clicked.connect(lambda: worker.recapture())
    win.mode.currentTextChanged.connect(lambda _: worker.reset_tracking())

    thread.start()
    win.resize(1100, 620)
    win.show()
    code = app.exec()
    worker.stop()
    thread.quit()
    thread.wait()
    backend.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
