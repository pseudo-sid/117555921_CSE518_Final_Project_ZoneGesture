"""Lean histogram streaming client: server (5558) -> numpy decode -> binary publish (5560).

    python client/tmf8829_stream_client.py shieldboard
    python client/tmf8829_stream_client.py shieldboard --cfg client/cfg_client_48x32.json --stats 5

Configures the sensor like tmf8829_zeromq_client_48x32.py (preconfig + measure_cfg
from the cfg file), then for each result set only decodes the histograms
(client/histo_decode.py) and publishes them in the binary format of
zonegesture/stream.py. No distance results, no ams logger, no JSON log file, no
per-frame printing. Prints frames/s and decode time every --stats seconds.
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "zeromq"))   # ams pipeline package
sys.path.insert(0, os.path.join(HERE, ".."))                   # HCI_Project, for zonegesture
import __init__  # noqa: F401  (ams: puts the ams python root on sys.path)

import zmq

from histo_decode import decode_result_set
from register_page_converter import RegisterPageConverter as RegConv
from tmf8829_application_registers import Tmf8829_application_registers as Tmf8829AppRegs
from tmf8829_config_page import Tmf8829_config_page as Tmf8829ConfigRegs
from tmf8829_zeromq_client_48x32 import ZeroMqClient
from utilities.tmf8829_logger_service import TMF8829Logger
from zonegesture.stream import encode


class Client(ZeroMqClient):
    """ZeroMqClient with 5 s request timeouts instead of 1 s. If the server answers IDENTIFY
    after the client gave up, it keeps that lost id as the config client until restarted."""

    def send_request(self, request, request_timeout=5.0, response_timeout=5.0):
        return super().send_request(request, request_timeout, response_timeout)


def connect(target):
    """Identify with the shield board server (local) and/or the evm server (linux), like the ams client."""
    if target in (None, "shieldboard"):
        client = Client()
        client.connect_local()
        try:
            client.identify()
            return client, client.disconnect_local
        except Exception:
            client.disconnect_local()
            print("No connection to Shield board server")
    if target in (None, "evm"):
        client = Client()
        client.connect_linux()
        try:
            client.identify()
            return client, client.disconnect_linux
        except Exception:
            client.disconnect_linux()
            print("No connection to Evm board server")
    sys.exit(1)


def configure(client, cfg):
    if "preconfig" in cfg:
        cmd = getattr(Tmf8829AppRegs.TMF8829_CMD_STAT._cmd_stat, "_" + cfg["preconfig"])
        client.set_pre_config(cmd=cmd.to_bytes(length=1, byteorder="little", signed=False))
    page = RegConv.readPageToDict(client.get_config(), Tmf8829ConfigRegs())
    TMF8829Logger.patch_dict(page, cfg.get("measure_cfg", {}))
    client.set_config(RegConv.readDictToPage(page, Tmf8829ConfigRegs()))
    page = RegConv.readPageToDict(client.get_config(), Tmf8829ConfigRegs())   # read back: we may not be the config client
    if page["histograms"] != 1:
        sys.exit("histograms are off in the device config; set measure_cfg.histograms = 1")
    if page.get("dual_mode", 0) == 1:
        sys.exit("dual mode is not supported by this client")
    return page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", choices=["shieldboard", "evm"], help="default: try both")
    ap.add_argument("--cfg", default=os.path.join(HERE, "cfg_client_48x32.json"))
    ap.add_argument("--endpoint", default="tcp://127.0.0.1:5560")
    ap.add_argument("--hwm", type=int, default=30,
                    help="frames queued per slow subscriber before ZeroMQ drops new ones (~1 s)")
    ap.add_argument("--stats", type=float, default=5.0, help="seconds between rate printouts")
    args = ap.parse_args()

    cfg = TMF8829Logger.readCfgFile(filePathName=args.cfg, in_config={"measure_cfg": {}})
    pub = zmq.Context.instance().socket(zmq.PUB)
    pub.setsockopt(zmq.SNDHWM, args.hwm)
    pub.bind(args.endpoint)

    client, disconnect = connect(args.target)
    page = configure(client, cfg)
    print(f"preconfig {cfg.get('preconfig')}, period {page.get('period')} ms; publishing on {args.endpoint}")

    if not client.start_measurement():
        sys.exit("measurement did not start (another client is the config client?)")
    n, t_dec, t0, last_fn = 0, 0.0, None, None   # rate window starts at the first frame, not at start-up
    try:
        while True:
            try:
                data = client.get_result_data()
            except TimeoutError:
                print("no result data for 5 s")
                continue
            t = time.perf_counter()
            fn, grid = decode_result_set(data)
            pub.send_multipart(encode(fn, grid, grid.shape[0], grid.shape[1]), copy=False)
            now = time.monotonic()
            if t0 is None:
                t0, last_fn = now, fn
                print(f"first frame: grid {grid.shape[0]}x{grid.shape[1]}x{grid.shape[2]}, frame number {fn}")
                continue
            t_dec += time.perf_counter() - t
            n += 1
            if now - t0 >= args.stats:
                print(f"{n / (now - t0):.2f} frames/s, decode+send {1000 * t_dec / n:.1f} ms/frame, "
                      f"frame number step {(fn - last_fn) / n:.1f}")
                n, t_dec, t0, last_fn = 0, 0.0, now, fn
    except KeyboardInterrupt:
        pass
    finally:
        try:
            client.stop_measurement()
            client.leave()
            disconnect()
        except Exception as e:
            print("stop/leave failed:", e)
        pub.close(0)
    print("End")


if __name__ == "__main__":
    main()
