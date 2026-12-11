"""Run pose-based CSI or RSSI analysis on a canonical capture."""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from shutil import copyfile

from colocation.cli import main as cli
from colocation.evaluate import score_groups
from colocation.models import Truth
from colocation.storage import write_json
from colocation.windows import manifest_path, records


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXPERIMENTS = ROOT / "docs" / "report2_steering" / "experiments"
FUSION_OUTPUTS = {"fusion": "fusion.json", "fusion-three": "fusion_three.json"}
INFERENCE_MODES = ("rssi", "csi", *FUSION_OUTPUTS)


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
        print(f"{args[0]} failed (exit {status})", file=sys.stderr)
        raise SystemExit(status)


def evaluate_rssi(predictions, truth, output):
    result = records(predictions)
    excluded = set(result.get("excluded_reference_transmitters", []))
    labels = [row for row in records(truth) if row["device_id"] not in excluded]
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


def analyze(capture, pipeline="csi", *, output=None):
    if pipeline not in INFERENCE_MODES:
        raise ValueError(f"Unknown pipeline: {pipeline}")
    source = capture / "observations.jsonl"
    poses_path = capture / "poses.jsonl"
    poses = records(poses_path)
    epochs = clock_epochs(source)
    if not poses or (len(epochs) > 1 and not any(labels for _, labels in epochs)):
        raise ValueError("Trial has no assignable stops")
    if len(epochs) > 1:
        for pose in poses:
            if sum(pose["pose_id"] in labels for _, labels in epochs) != 1:
                raise ValueError(f"Cannot assign stop {pose['pose_id']} to a unique clock epoch")

    if output is None:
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
    truth_ids = set()
    if source_truth.is_file():
        copyfile(source_truth, truth)
        trial_id = poses[0]["trial_id"]
        for row in records(truth):
            label = Truth(**row)
            if label.trial_id != trial_id:
                raise ValueError(f"{truth}: expected trial {trial_id}, found {label.trial_id}")
            if label.device_id in truth_ids:
                raise ValueError(f"{truth}: duplicate label for {label.device_id}")
            truth_ids.add(label.device_id)
    for number, (lines, labels) in enumerate(epochs, start=1):
        epoch = output / f"epoch_{number}"
        epoch.mkdir()
        observations, stops = source, poses_path
        if len(epochs) > 1:
            if not labels:
                reason = f"{len(lines)} observations; no labeled stops."
                print(f"Skipping epoch {number}: {reason}")
                (epoch / "SKIPPED.txt").write_text(reason + "\n")
                continue
            observations, stops = epoch / "observations.jsonl", epoch / "poses.json"
            observations.write_text("".join(lines))
            write_json(stops, [p for p in poses if p["pose_id"] in labels])
        windows = epoch / "windows.json"
        print(f"Epoch {number}: {len(lines)} observations", flush=True)
        run("prepare-windows", "--input", observations, "--poses", stops, "--out", windows)
        if not any(value is not None for value in records(windows)["assignments"].values()):
            if len(epochs) == 1:
                raise ValueError("Trial has no assignable stops")
            # Multi-epoch pose checks require a matching labeled packet for each stop.
            raise ValueError(f"Epoch {number} has labeled stops but no assigned packets")
        if pipeline == "rssi" or pipeline in FUSION_OUTPUTS:
            config = "report1_k3.json" if pipeline == "rssi" else "report1.json"
            run("infer", "--input", observations, "--window-map", windows,
                *(("--devices", devices) if devices else ()),
                "--config", HERE / "config" / config, "--out", epoch / "rssi")
            if pipeline == "rssi" and truth_ids:
                try:
                    evaluate_rssi(epoch / "rssi/groups.json", truth, epoch / "evaluation.json")
                except (ValueError, KeyError, TypeError) as exc:
                    raise ValueError(f"evaluate-rssi failed: {exc}") from exc
        if pipeline == "rssi":
            continue
        run("infer-csi", "--input", observations, "--window-map", windows,
            *(("--devices", devices) if devices else ()),
            "--profile", HERE / "config/csi_profile.example.json",
            "--config", HERE / "config/report2_csi.json", "--out", epoch / "csi")
        if pipeline in FUSION_OUTPUTS:
            command = "fuse-three" if pipeline == "fusion-three" else "fuse"
            run(command, "--graphs", epoch / "rssi/groups.json", epoch / "csi/groups.json",
                "--out", epoch / FUSION_OUTPUTS[pipeline])
        elif truth.is_file():
            predictions = epoch / "csi/groups.json"
            assessed = {device for method in records(predictions)["methods"].values()
                        for group in method["groups"] for device in group}
            missing = sorted(assessed - truth_ids)
            if missing:
                reason = "Missing ground truth for assessed devices: " + ", ".join(missing)
                write_json(epoch / "evaluation.json", {"status": "skipped", "reason": reason})
                print(f"CSI evaluation skipped: {reason}")
                continue
            run("evaluate-csi", "--predictions", predictions,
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
