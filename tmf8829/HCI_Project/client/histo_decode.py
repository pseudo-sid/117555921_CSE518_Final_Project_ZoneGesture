"""Vectorized decode of one server result set (port 5558) into the histogram grid.

Same output as the ams path Tmf8829AppCommon.getFramesFromMeasurementResult +
getAllHistogramResults (non-dual mode), but with numpy instead of one
int.from_bytes call per bin. Sizes, masks and the sub-frame placement rules come
from the ams modules; tests/test_histo_decode.py checks it against the ams parser.
Needs the ams python root on sys.path.
"""
import ctypes

import numpy as np

from tmf8829_application_common import Tmf8829AppCommon as C
from tmf8829_application_defines import (TMF8829_FID_HISTOGRAMS, TMF8829_FID_MASK,
                                         TMF8829_FID_REF_SPAD_SCAN, TMF8829_FID_RESULTS,
                                         TMF8829_FPM_MASK, struct__tmf8829FrameHeader,
                                         struct__tmf8829RefSpadFrame)
from zeromq.tmf8829_host_com_reg import tmf8829ContainerFrameHeader

CONTAINER_SIZE = ctypes.sizeof(tmf8829ContainerFrameHeader)
PRE = C.PRE_HEADER_SIZE
HEADER_SIZE = ctypes.sizeof(struct__tmf8829FrameHeader)
REF_SPAD_SIZE = PRE + ctypes.sizeof(struct__tmf8829RefSpadFrame)
REF_BYTES = 64 * 3 * C.REF_PIXEL            # reference histograms at the start of each histogram frame


def _u24(buf, offset, n):
    """n little-endian 24-bit values starting at offset -> uint32 array."""
    b = np.frombuffer(buf, np.uint8, count=3 * n, offset=offset).reshape(n, 3)
    out = np.zeros((n, 4), np.uint8)
    out[:, :3] = b
    return out.view("<u4").ravel()


def _placement(fp_mode, layout, rows, cols):
    """Row/col slices of the grid that one histogram sub-frame fills (ams getAllHistogramResults)."""
    fov_rows, fov_cols = C.MP_FOV_ROWS, C.MP_FOV_COLUMNS
    if fp_mode < C.FP_MODE_16x16:
        fov_rows, fov_cols = fov_rows // 2, fov_cols // 2
    pr, pc = rows // fov_rows, cols // fov_cols
    left = cols // 2 if layout % 2 else 0
    r_off = c_off = 0
    if fp_mode <= C.FP_MODE_32x32s:
        c_off = 1 if layout in (2, 3, 6, 7) else 0
        r_off = 1 if layout > 3 else 0
    elif fp_mode == C.FP_MODE_48x32:
        c_off = 1 if layout in (2, 3, 8, 9) else 2 if layout in (4, 5, 10, 11) else 0
        r_off = 1 if layout > 5 else 0
    c0 = left + c_off
    return (slice(r_off, r_off + pr * fov_rows, pr),
            slice(c0, c0 + pc * (fov_cols // 2), pc), fov_rows, fov_cols // 2)


def decode_result_set(data):
    """Server message bytes -> (frame_number, grid uint32 array (rows, cols, bins)).

    frame_number is that of the first result frame (as the ams client logs it),
    else of the first histogram frame. Raises ValueError for dual mode or no histograms.
    """
    buf = memoryview(data)
    off, end = CONTAINER_SIZE, len(buf)
    hists, fnumber, fn_hist = [], None, None
    while off < end:
        fid = buf[off + PRE]
        if fid & TMF8829_FID_MASK == TMF8829_FID_REF_SPAD_SCAN:
            off += REF_SPAD_SIZE
            continue
        layout = buf[off + PRE + 1]
        payload = int.from_bytes(buf[off + PRE + 2:off + PRE + 4], "little")
        fn = int.from_bytes(buf[off + PRE + 4:off + PRE + 8], "little")
        if fid & TMF8829_FID_MASK == TMF8829_FID_RESULTS and fnumber is None:
            fnumber = fn
        elif fid & TMF8829_FID_MASK == TMF8829_FID_HISTOGRAMS:
            hists.append((fid & TMF8829_FPM_MASK, layout, off))
            fn_hist = fn if fn_hist is None else fn_hist
        off += PRE + 4 + payload
    if not hists:
        raise ValueError("result set has no histogram frames (is 'histograms' on?)")
    fp_mode = hists[0][0]
    if len(hists) != C.numberOfHistogramFramesPerMeasurement(fp_mode):
        raise ValueError(f"{len(hists)} histogram frames for fp mode {fp_mode}; dual mode is not supported")

    rows, cols, bins = C.pixelRows(fp_mode), C.pixelColumns(fp_mode), C.binsPerHistograms(fp_mode)
    grid = np.zeros((rows, cols, bins), np.uint32)
    for _, layout, off in hists:
        rs, cs, n_r, n_c = _placement(fp_mode, layout, rows, cols)
        grid[rs, cs] = _u24(buf, off + PRE + HEADER_SIZE + REF_BYTES, n_r * n_c * bins).reshape(n_r, n_c, bins)
    return (fnumber if fnumber is not None else fn_hist), grid
