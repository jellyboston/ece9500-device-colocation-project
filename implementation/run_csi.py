"""Run pose-based CSI or RSSI analysis on a canonical capture."""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from shutil import copyfile

from colocation.cli import main as cli
from colocation.evaluate import score_groups
from colocation.storage import write_json
from colocation.windows import manifest_path, records


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXPERIMENTS = ROOT / "report2_steering" / "experiments"


def capture_directory(argument):
    path = Path(argument).expanduser()
    if not path.is_dir() and re.fullmatch(r"t\d+", argument, re.IGNORECASE):
        matches = sorted(p for p in ROOT.glob(f"{argument.lower()}*")
                         if re.match(rf"{argument}(?!\d)", p.name, re.IGNORECASE)
                         and (p / "canonical/observations.jsonl").is_file())
        if len(matches) != 1:
            names = ", ".join(p.name for p in matches) or "none"
            raise ValueError(f"Pass a capture folder for {argument}. Matching recordings: {names}")
        path = matches[0]
    if (path / "canonical").is_dir():
        path = path / "canonical"
    if not (path / "observations.jsonl").is_file():
        raise ValueError(f"Missing observations.jsonl in {path}")
    return path.resolve()


def clock_epochs(source):
    """Split at clock decreases while preserving acquisition order and raw rows."""
    epochs = []
    previous_time = previous_index = -1
    with source.open() as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if row["sample_index"] <= previous_index:
                raise ValueError("Expected observations in ascending sample_index order")
            if not epochs or row["device_time_ms"] < previous_time:
                epochs.append(([], set()))
            lines, labels = epochs[-1]
            lines.append(line)
            if row.get("pose_id") is not None:
                labels.add(row["pose_id"])
            previous_index, previous_time = row["sample_index"], row["device_time_ms"]
    if not epochs:
        raise ValueError(f"Empty capture: {source}")
    return epochs


def run(*args):
    status = cli([str(arg) for arg in args])
    if status:
        raise SystemExit(status)


def evaluate_rssi(predictions, truth, output):
    result = records(predictions)
    labels = records(truth)
    labeled = {row["device_id"] for row in labels}
    groups = result["groups"]
    subset = [[d for d in group if d in labeled] for group in groups]
    metrics = score_groups(
        {"trial_id": result["trial_id"], "groups": [group for group in subset if group]}, labels
    )
    write_json(output, {
        "scope": "devices with ground truth", "labeled_devices": sorted(labeled),
        "unlabeled_devices": sorted({d for group in groups for d in group} - labeled),
        "metrics": metrics,
    })


def analyze(capture, pipeline="csi"):
    if pipeline not in ("rssi", "csi"):
        raise ValueError(f"Unknown pipeline: {pipeline}")
    source = capture / "observations.jsonl"
    poses_path = capture / "poses.jsonl"
    poses = records(poses_path)
    epochs = clock_epochs(source)
    if len(epochs) > 1:
        for pose in poses:
            if sum(pose["pose_id"] in labels for _, labels in epochs) != 1:
                raise ValueError(f"Cannot assign stop {pose['pose_id']} to a unique clock epoch")

    folder = capture.parent.name if capture.name == "canonical" else capture.name
    test = re.match(r"t\d+", folder, re.IGNORECASE)
    label = test[0].lower() if test else folder
    now = datetime.now()
    output = EXPERIMENTS / f"{label}_{now:%Y-%m-%d}" / f"run_{pipeline}_{now:%H%M%S-%f}"
    output.mkdir(parents=True)
    print(f"Results directory: {output}", flush=True)
    devices = manifest_path(source)
    truth = output / "truth.jsonl"
    source_truth = capture / "truth.jsonl"
    if source_truth.is_file():
        copyfile(source_truth, truth)
    for number, (lines, labels) in enumerate(epochs, start=1):
        epoch = output / f"epoch_{number}"
        epoch.mkdir()
        observations, stops = source, poses_path
        if len(epochs) > 1:
            observations, stops = epoch / "observations.jsonl", epoch / "poses.json"
            observations.write_text("".join(lines))
            write_json(stops, [p for p in poses if p["pose_id"] in labels])
        windows = epoch / "windows.json"
        print(f"Epoch {number}: {len(lines)} observations", flush=True)
        run("prepare-windows", "--input", observations, "--poses", stops, "--out", windows)
        if pipeline == "rssi":
            run("infer", "--input", observations, "--window-map", windows,
                *(("--devices", devices) if devices else ()),
                "--config", HERE / "config/report1.json", "--out", epoch / "rssi")
            if truth.is_file():
                evaluate_rssi(epoch / "rssi/groups.json", truth, epoch / "evaluation.json")
            continue
        run("infer-csi", "--input", observations, "--window-map", windows,
            *(("--devices", devices) if devices else ()),
            "--profile", HERE / "config/csi_profile.example.json",
            "--config", HERE / "config/report2_csi.json", "--out", epoch / "csi")
        if truth.is_file():
            run("evaluate-csi", "--predictions", epoch / "csi/groups.json",
                "--truth", truth, "--out", epoch / "evaluation.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", help="Test number (e.g. t3), capture folder, or canonical folder")
    parser.add_argument("--pipeline", choices=("csi", "rssi"), default="csi")
    args = parser.parse_args()
    try:
        analyze(capture_directory(args.capture), args.pipeline)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
