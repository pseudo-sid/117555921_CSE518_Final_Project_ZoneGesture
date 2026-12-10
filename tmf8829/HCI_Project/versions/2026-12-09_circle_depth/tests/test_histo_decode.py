"""client/histo_decode.py must match the ams parser bin for bin (needs the ams python root)."""
import ctypes
import sys
from pathlib import Path

import numpy as np
import pytest

HCI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HCI / "client"), str(HCI.parent / "zeromq"), str(HCI.parent)]
ams = pytest.importorskip("tmf8829_application_common")
from tmf8829_application_defines import (TMF8829_FID_HISTOGRAMS, TMF8829_FID_REF_SPAD_SCAN,  # noqa: E402
                                         TMF8829_FID_RESULTS, struct__tmf8829FrameFooter,
                                         struct__tmf8829FrameHeader, struct__tmf8829RefSpadFrame)
from aos_com.register_io import ctypes2Dict  # noqa: E402

import histo_decode as hd  # noqa: E402

C = ams.Tmf8829AppCommon
FOOTER = ctypes.sizeof(struct__tmf8829FrameFooter)


def frame(fid, layout, fnumber, data):
    h = struct__tmf8829FrameHeader()
    h.id, h.layout, h.fNumber = fid, layout, fnumber
    h.payload = ctypes.sizeof(h) - 4 + len(data) + FOOTER
    return bytes(C.PRE_HEADER_SIZE) + bytes(h) + data + bytes(FOOTER)


def result_set(fp_mode, rng, fnumber=1234):
    """Container header + ref spad frame + result frame + all histogram sub-frames (random bins)."""
    n_hist = C.histogramsPerFrame(fp_mode) * C.binsPerHistograms(fp_mode) + 64 * C.REF_PIXEL
    out = bytes(hd.CONTAINER_SIZE)
    ref = bytearray(hd.REF_SPAD_SIZE)
    ref[C.PRE_HEADER_SIZE] = TMF8829_FID_REF_SPAD_SCAN
    out += bytes(ref)
    out += frame(TMF8829_FID_RESULTS | fp_mode, 0, fnumber, bytes(rng.integers(0, 256, 40, dtype=np.uint8)))
    for layout in range(C.numberOfHistogramFramesPerMeasurement(fp_mode)):
        vals = rng.integers(0, 1 << 24, n_hist, dtype=np.uint32)
        data = vals.astype("<u4").view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
        out += frame(TMF8829_FID_HISTOGRAMS | fp_mode, layout, fnumber + 1 + layout, data)
    return out


def ams_grid(data):
    """The ams client's path: split frames, getAllHistogramResults, ctypes2Dict per zone."""
    _, histo_frames, _ = C.getFramesFromMeasurementResult(data[hd.CONTAINER_SIZE:])
    _, hists = C.getAllHistogramResults(histo_frames)
    return np.array([[ctypes2Dict(h)["bin"] for h in row] for row in hists], dtype=np.uint32)


@pytest.mark.parametrize("fp_mode", [C.FP_MODE_8x8A, C.FP_MODE_16x16, C.FP_MODE_32x32, C.FP_MODE_48x32])
def test_matches_ams_parser(fp_mode):
    data = result_set(fp_mode, np.random.default_rng(fp_mode))
    fn, grid = hd.decode_result_set(data)
    assert fn == 1234
    assert grid.shape == (C.pixelRows(fp_mode), C.pixelColumns(fp_mode), C.binsPerHistograms(fp_mode))
    assert np.array_equal(grid, ams_grid(data))
    assert grid.min() >= 0 and (grid > 0).all(axis=2).mean() > 0.99   # every zone filled


def test_missing_histograms_raises():
    data = bytes(hd.CONTAINER_SIZE) + frame(TMF8829_FID_RESULTS | C.FP_MODE_16x16, 0, 1, bytes(40))
    with pytest.raises(ValueError):
        hd.decode_result_set(data)
