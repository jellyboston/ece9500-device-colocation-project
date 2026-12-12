"""Run the existing RSSI algorithm on explicit, unverified time-window bins.

This is an exploratory experiment, not stationary-pose ingestion. It pools the
selected file without recovering trial boundaries or excluding robot movement.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "implementation"))
spec = importlib.util.spec_from_file_location("capture_audit", HERE / "audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

from colocation.config import load_config
from colocation.models import Device, Observation
from colocation.pipeline import infer_observations
from colocation.plots import plot_bipartite_graph, plot_similarity_graph, plot_similarity_heatmap
from colocation.storage import write_json, write_observations

TARGETS = ("ESP", "MOCK1", "MOCK2", "LAP1")
LIMITATIONS = [
    "EXPLORATORY: time windows are not verified stationary receiver poses.",
    "Robot movement and settling are not excluded; Uno events are not joined.",
    "Appended trial boundaries are unknown; this is one pooled computational run.",
    "Physical group membership is unknown; do not score F1 against these predictions.",
    "Results depend on window width and device coverage; groups need not form two pairs.",
]


def prepare(path, width_ms):
    observations, rejected, counts = [], [], Counter()
    previous_time = None
    with path.open(newline="", errors="replace") as stream:
        for line, raw in enumerate(csv.reader(stream), 1):
            if raw and raw[0] == "UNO":
                counts["robot_rows_not_joined"] += 1
                continue
            try:
                time, rssi, channel, device = audit.parse_rf(raw)
            except ValueError as exc:
                rejected.append({"source_line": line, "reason": str(exc)})
                continue
            if previous_time is not None and time < previous_time:
                raise ValueError(f"Receiver time decreased at line {line}; split recordings before running")
            previous_time = time
            if device not in TARGETS:
                counts["non_target_rows_excluded"] += 1
                continue
            # The core's legacy pose_id field is ONLY an aggregation key here.
            # TW labels are never represented as surveyed or stationary positions.
            observations.append(Observation(
                trial_id="nov9_pooled_time_exploration", receiver_id="RX1",
                sample_index=line - 1, device_id=device, rssi_dbm=rssi,
                channel=channel, device_time_ms=time, pose_id=f"TW{time // width_ms:08d}",
            ))
    if not observations:
        raise ValueError("No intact target RF observations")
    return observations, rejected, counts


def save_figures(result, out, window_seconds):
    """Keep standard output filenames while accurately labeling time windows."""
    import numpy as np
    import matplotlib.pyplot as plt

    retained = result.pose_rssi
    fig, ax = plt.subplots(figsize=(11, 5))
    if retained:
        first = min(int(row.pose_id[2:]) for row in retained)
        last = max(int(row.pose_id[2:]) for row in retained)
        windows = list(range(first, last + 1))
        times = [(window - first + 0.5) * window_seconds for window in windows]
        for device in result.devices:
            values = {int(row.pose_id[2:]): row.rssi_median_dbm
                      for row in retained if row.device_id == device}
            if values:
                ax.plot(times, [values.get(window, np.nan) for window in windows],
                        ".-", label=device, color=audit.COLORS[device], linewidth=1)
        ax.legend()
    else:
        ax.text(.5, .5, "No time-window cells passed the packet-count gate",
                ha="center", transform=ax.transAxes)
    ax.set(xlabel="ESP32 seconds since first retained window starts (not robot position)",
           ylabel="Median RSSI (dBm)",
           title=f"Exploratory RSSI by {window_seconds}-second time window — stationary poses unverified")
    ax.grid(alpha=.25)
    fig.tight_layout()
    fig.savefig(out / "rssi_by_pose.png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    plot_bipartite_graph(result.bipartite_graph, out / "rssistate_graph.png",
                         title="Exploratory device–RSSI-state graph (time-window states)")
    plot_similarity_heatmap(result.rwr_scores, result.devices, out / "similarity_heatmap.png")
    plot_similarity_graph(result.similarity_graph, result.devices, result.groups,
                          out / "device_similarity_graph.png",
                          title=f"Exploratory RWwR grouping — {window_seconds}-second windows")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--window-seconds", type=int, required=True, choices=(1, 2, 5))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    input_path, out = args.input.resolve(), args.out.resolve()
    if input_path == out or input_path in out.parents or out == input_path.parent:
        parser.error("Use a separate output directory")
    rows, rejected, excluded = prepare(input_path, args.window_seconds * 1000)
    config = load_config(ROOT / "implementation/config/report1.json")
    channels = {row.channel for row in rows}
    if len(channels) != 1:
        raise ValueError("Mixed RF channels; inspect the capture before pooling")
    config["capture"]["expected_channel"] = next(iter(channels))
    devices = [Device(trial_id=rows[0].trial_id, device_id=device) for device in TARGETS]
    result = infer_observations(rows, config, devices)
    out.mkdir(parents=True, exist_ok=True)
    output = {
        "analysis_type": "exploratory_time_windows", "stationary_poses_verified": False,
        "trial_id": result.trial_id, "groups": result.groups,
        "baseline_groups": result.baseline_groups, "window_seconds": args.window_seconds,
        "limitations": LIMITATIONS, "metadata": result.summary["grouping"],
    }
    write_json(out / "groups.json", output)
    write_json(out / "observations_summary.json", result.summary)
    write_json(out / "config_used.json", config)
    write_json(out / "provenance.json", {
        "source_file": str(input_path), "source_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
        "analysis_type": "exploratory_time_windows", "physical_trial_boundaries_verified": False,
        "stationary_poses_verified": False, "window_seconds": args.window_seconds,
        "window_origin_esp_ms": 0, "pose_id_semantics": "TW is an unverified time-window aggregation key",
        "target_devices": TARGETS, "excluded_rows": dict(excluded),
        "rejected_rows": rejected, "accepted_rf_rows": len(rows), "limitations": LIMITATIONS,
    })
    # Retained for reproducibility, with explicit provenance alongside it.
    write_observations(out / "experimental_observations.jsonl", rows)
    write_json(out / "devices.json", devices)
    with (out / "device_similarity.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["source_device_id", "target_device_id", "method", "score"])
        for method, scores in (("rwr", result.rwr_scores), ("pearson", result.pearson_scores)):
            for (a, b), score in sorted(scores.items()):
                writer.writerow([a, b, method, score])
    save_figures(result, out, args.window_seconds)
    report = "\n".join([
        "# Exploratory time-window prediction", "", *["- " + note for note in LIMITATIONS], "",
        f"Window width: {args.window_seconds} receiver-clock seconds, anchored to receiver uptime zero.",
        f"Accepted target RF records: {len(rows)}; rejected malformed records: {len(rejected)}.",
        "", "RWwR groups: " + json.dumps(result.groups),
        "Pearson baseline groups: " + json.dumps(result.baseline_groups), "",
        "The core pose-based implementation is reused mathematically with TW aggregation keys. "
        "This is not evidence that each window is stationary, nor a validated physical-person count. "
        "Original observations, thresholds and grouping rules are unchanged. The capture channel "
        "metadata is set to the measured channel. No expected device pairing is supplied.",
        "", "All figures are generated automatically: rssi_by_pose.png, rssistate_graph.png, "
        "similarity_heatmap.png and device_similarity_graph.png. The legacy filename "
        "rssi_by_pose.png plots time windows, not verified receiver poses. Gaps in "
        "the RSSI plot indicate missing or insufficient observations.",
    ])
    (out / "EXPLORATORY.md").write_text(report + "\n")
    print(LIMITATIONS[0])
    print(f"Accepted {len(rows)} RF rows; excluded {dict(excluded)}; malformed {len(rejected)}")
    print("RWwR prediction:", json.dumps(result.groups))
    print("Pearson baseline:", json.dumps(result.baseline_groups))
    print("Per-device coverage:", json.dumps(result.summary["quality"]["per_device"]))
    print("Outputs:", out)


if __name__ == "__main__":
    main()
