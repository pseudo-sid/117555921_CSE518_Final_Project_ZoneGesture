"""Copy ZoneGesture plus the ams driver files it needs into a clean folder for the public repo.

    python tools/export_repo.py <target folder>

Keeps the ams driver's layout (<root>/tmf8829/{zeromq, HCI_Project, ...}), because the
sensor client loads ../../zeromq relative to itself. Copies only what the server, the
clients and the tests import (traced with modulefinder), plus files the ams code opens by
path (cfg_server.json, firmware hex, the two wheels in packages/) and the ams MIT licence.
Never copies recordings (participant data), virtual envs, caches, the ams EVM user guide
PDF (not covered by the MIT licence), or the NLOS scripts, logs and captures in zeromq/.
Files already in the target (e.g. .git, README.md) are overwritten or kept, never deleted.
"""
import shutil
import sys
from pathlib import Path

HCI = Path(__file__).resolve().parent.parent          # <root>/tmf8829/HCI_Project
TM = HCI.parent                                       # <root>/tmf8829
ROOT = TM.parent                                      # ams driver root

AMS_FILES = [
    "LICENSES-MIT.TXT",
    "packages/aos_com-1.0.19-py3-none-any.whl",
    "packages/corefw_c-2.2.1-cp38-abi3-win_amd64.whl",
    "tmf8829/__init__.py",
    "tmf8829/CHANGELOG.md",
    "tmf8829/register_page_converter.py",
    "tmf8829/tmf8829_application.py",
    "tmf8829/tmf8829_application_common.py",
    "tmf8829/tmf8829_application_defines.py",
    "tmf8829/tmf8829_application_registers.py",
    "tmf8829/tmf8829_bootloader.py",
    "tmf8829/tmf8829_config_page.py",
    "tmf8829/tmf8829_conv.py",
    "tmf8829/tmf8829_host_regs.py",
    "tmf8829/aos_com/register_io.py",
    "tmf8829/hex/tmf8829_application.hex",
    "tmf8829/utilities/__init__.py",
    "tmf8829/utilities/tmf8829_logger_service.py",
    "tmf8829/zeromq/__init__.py",
    "tmf8829/zeromq/cfg_server.json",
    "tmf8829/zeromq/TMF8829_zeromq_protocol.md",
    "tmf8829/zeromq/tmf8829_host_com_reg.py",
    "tmf8829/zeromq/tmf8829_zeromq_common.py",
    "tmf8829/zeromq/tmf8829_zeromq_server.py",
    "tmf8829/zeromq/tmf8829_zeromq_server_core.py",
]
SKIP_DIRS = {"recordings", ".venv", "__pycache__", ".pytest_cache", ".git"}
SKIP_SUFFIXES = {".pdf", ".pyc", ".zip", ".mov", ".mp4", ".pptx"}  # video: GitHub release; deck: docs/ in the repo


def main(target):
    sys.stdout.reconfigure(encoding="utf-8")
    dst = Path(target).resolve()
    if dst == ROOT or HCI in dst.parents or dst == HCI:
        sys.exit("target must be a separate folder, not the driver tree")
    n = 0
    for rel in AMS_FILES:
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, out)
        n += 1
    (dst / "README_ams.md").write_bytes((ROOT / "README.md").read_bytes())
    for f in HCI.rglob("*"):
        rel = f.relative_to(HCI)
        if f.is_dir() or SKIP_DIRS & set(rel.parts) or f.suffix.lower() in SKIP_SUFFIXES:
            continue
        out = dst / "tmf8829" / "HCI_Project" / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out)
        n += 1
    print(f"copied {n + 1} files to {dst}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__))
