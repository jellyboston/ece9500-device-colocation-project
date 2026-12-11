"""Repeat the December T2 experiment with the shared CSI command."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "implementation"))

from run_csi import analyze


if __name__ == "__main__":
    analyze(ROOT / "wisniff/src/trials/t2dec1_20261201-085348/canonical")
