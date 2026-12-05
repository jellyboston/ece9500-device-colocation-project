"""Reproduce the Report 2 end-to-end fusion control with both graph pipelines."""

import argparse
import random
from pathlib import Path

from colocation.cli import main as cli
from colocation.models import Observation, Truth
from colocation.storage import write_json, write_observations


CONFIG = Path(__file__).resolve().parent / "config"


def make_recording(seed):
    rng = random.Random(seed)
    signals = []
    # Rotations give five distinct relative RSSI trajectories.
    rssi_patterns = dict(zip("ABCDEFGH", [0, 0, 1, 1, 2, 3, 4, 4]))
    # Four shapes have one strong band. A fifth shape is flat.
    csi_patterns = dict(zip("ABCDEFGH", [0, 0, 1, 2, 3, 3, 4, 4]))
    for stop in range(5):
        for packet in range(4):
            for device in rssi_patterns:
                level = [-12, -5, 0, 5, 12][(stop + rssi_patterns[device]) % 5]
                gain = rng.randint(10, 20)
                shape = csi_patterns[device]
                amps = [gain * (3 if band == shape else 1) + rng.randint(-1, 1)
                        for band in range(4) for _ in range(13)]
                signals.append(Observation(
                    trial_id="fusion_demo", receiver_id="RX1", device_id=device,
                    sample_index=len(signals), device_time_ms=1000 * stop + 10 * packet,
                    channel=6, rssi_dbm=-60 + level + rng.uniform(-0.2, 0.2), csi_magnitudes=amps,
                ))
    return signals


def run(out, seed=9500):
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError("choose a new or empty demo directory")
    source, window_map = out / "observations.jsonl", out / "windows.json"
    write_observations(source, make_recording(seed))
    write_json(out / "provenance.json", dict(source="synthetic", random_seed=seed))
    write_json(out / "profile.json", dict(channel=6, layout="wisniff-52-neg26-pos26-no-dc",
                                          provenance="Generated in firmware order by the fusion control"))
    # Truth is a separate fixture. Inference reads the recording and window map only.
    write_json(out / "truth.json", [Truth(trial_id="fusion_demo", device_id=d, group_id=g)
                                    for d, g in zip("ABCDEFGH", "11223456")])
    commands = [
        ["prepare-windows", "--input", source, "--time-ms", 1000, "--out", window_map],
        ["infer", "--input", source, "--window-map", window_map, "--config", CONFIG / "report1.json",
         "--out", out / "rssi"],
        ["infer-csi", "--input", source, "--window-map", window_map, "--config", CONFIG / "report2_csi.json",
         "--profile", out / "profile.json", "--out", out / "csi"],
        ["fuse", "--graphs", out / "rssi/groups.json", out / "csi/groups.json", "--out", out / "fusion.json"],
        ["evaluate-fusion", "--predictions", out / "fusion.json", "--truth", out / "truth.json",
         "--out", out / "metrics.json"],
    ]
    for command in commands:
        if cli(list(map(str, command))):
            raise RuntimeError(f"{command[0]} failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=9500)
    args = parser.parse_args()
    run(args.out, args.seed)
