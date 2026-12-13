#!/usr/bin/env python3
"""Calibrated continuous three-layer heterogeneous RWR on the Dec. 7 cohort.

Run from the repository root:

  PYTHONPATH=implementation implementation/.venv/bin/python \
    implementation/experiments/heterogeneous_rwr_exploration.py \
    --out final-evaluation/heterogeneous-rwr-calibrated

The runner copies and canonicalizes source captures in a temporary directory.
It leaves raw data, frozen continuous Pearson code, and prior exploratory
results untouched.  For every held-out recording, all RWR settings and the
complete-linkage cutoff are selected solely by pooled training-recording F1.
Direct multimodal fusion receives the same leave-one-recording-out treatment.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from colocation import heterogeneous, windows
from colocation.evaluate import score_groups
from colocation.models import reference_transmitter_ids
from colocation.storage import load_observations


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "final-evaluation/results-analysis/people-only"
TRIALS = (
    "finalt1_square_20261207-204133",
    "finalt1_20261207-205637",
    "finalt1_20261207-210820",
    "finalt1_10pose_20261207-211539",
)
MIN_PACKETS_PER_WINDOW = 3
MIN_SHARED_WINDOWS = 3
RWR_GRID = {
    "restart_probability": (0.10, 0.20, 0.35),
    "cross_layer_probability": (0.10, 0.30, 0.50),
    "top_k": (1, 2, "all"),
    "transform": heterogeneous.TRANSFORMS,
}
DIRECT_WEIGHT_GRID = (
    {"rssi": 1.0, "csi_amplitude": 1.0, "csi_iqr": 1.0},
    {"rssi": 2.0, "csi_amplitude": 1.0, "csi_iqr": 1.0},
    {"rssi": 1.0, "csi_amplitude": 2.0, "csi_iqr": 2.0},
    {"rssi": 1.0, "csi_amplitude": 2.0, "csi_iqr": 1.0},
)


def correlation(left, right):
    """Pearson correlation, with constant vectors explicitly ineligible."""
    left, right = np.asarray(left, dtype=float), np.asarray(right, dtype=float)
    left, right = left - left.mean(), right - right.mean()
    denominator = np.linalg.norm(left) * np.linalg.norm(right)
    if denominator == 0:
        return None
    return float(np.clip(np.dot(left, right) / denominator, -1, 1))


def _unit_correlation(left, right):
    value = correlation(left, right)
    return None if value is None else (value + 1) / 2


def extract_features(rows, devices):
    """Median position features for each layer, using established packet gates."""
    rssi_packets, csi_packets = defaultdict(list), defaultdict(list)
    for row in rows:
        key = row.device_id, row.pose_id
        rssi_packets[key].append(row.rssi_dbm)
        vector = row.csi_magnitudes
        if vector is not None and len(vector) == 52 and any(vector) and max(vector) <= 255:
            values = np.asarray(vector, dtype=float)
            csi_packets[key].append(values / values.mean())
    output = {device: {"rssi": {}, "csi_amplitude": {}, "csi_iqr": {}} for device in devices}
    coverage = {device: {} for device in devices}
    poses = sorted({row.pose_id for row in rows if row.pose_id is not None})
    for device in devices:
        for pose in poses:
            key = device, pose
            rssi, csi = rssi_packets[key], csi_packets[key]
            coverage[device][pose] = {"rssi_packets": len(rssi), "csi_packets": len(csi)}
            if len(rssi) >= MIN_PACKETS_PER_WINDOW:
                output[device]["rssi"][pose] = float(np.median(rssi))
            if len(csi) >= MIN_PACKETS_PER_WINDOW:
                packet_array = np.asarray(csi)
                output[device]["csi_amplitude"][pose] = np.median(packet_array, axis=0)
                output[device]["csi_iqr"][pose] = np.percentile(packet_array, 75, axis=0) - np.percentile(packet_array, 25, axis=0)
    counts = {
        device: {layer: len(output[device][layer]) for layer in heterogeneous.LAYERS}
        for device in devices
    }
    return output, coverage, counts


def layer_similarities(features, devices):
    """Create pair scores from trajectories, retaining all 52 CSI tones."""
    result = {layer: {} for layer in heterogeneous.LAYERS}
    evidence = {layer: {} for layer in heterogeneous.LAYERS}
    for left, right in combinations(devices, 2):
        for layer in heterogeneous.LAYERS:
            shared = sorted(set(features[left][layer]) & set(features[right][layer]))
            value, reason = None, None
            if len(shared) < MIN_SHARED_WINDOWS:
                reason = "insufficient_shared_windows"
            elif layer == "rssi":
                value = _unit_correlation(
                    [features[left][layer][pose] for pose in shared],
                    [features[right][layer][pose] for pose in shared],
                )
                reason = "constant_trajectory" if value is None else None
            else:
                # Each amplitude or IQR vector contributes a 52-tone trajectory
                # across receiver positions.  The pair score is its median valid
                # subcarrier correlation, not a four-band compression.
                tone_scores = [
                    _unit_correlation(
                        [features[left][layer][pose][tone] for pose in shared],
                        [features[right][layer][pose][tone] for pose in shared],
                    )
                    for tone in range(52)
                ]
                tone_scores = [score for score in tone_scores if score is not None]
                if tone_scores:
                    value = float(np.median(tone_scores))
                else:
                    reason = "constant_subcarrier_trajectories"
            result[layer][left, right] = result[layer][right, left] = value
            detail = {"shared_windows": shared, "similarity": value, "eligible": value is not None}
            if reason:
                detail["reason"] = reason
            evidence[layer][left, right] = evidence[layer][right, left] = detail
    return result, evidence


def _pooled(metrics):
    tp = sum(metric["true_positive_pairs"] for metric in metrics)
    fp = sum(metric["false_positive_pairs"] for metric in metrics)
    fn = sum(metric["false_negative_pairs"] for metric in metrics)
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0,
    }


def _thresholds(score_maps):
    values = sorted({float(value) for scores in score_maps for value in scores.values() if value is not None})
    if not values:
        return [1.0]
    # Complete linkage changes only when it crosses an observed association.
    # The sentinel permits the all-singleton prediction without a special case.
    return values + [float(np.nextafter(values[-1], np.inf))]


def _settings_key(settings):
    return json.dumps(settings, sort_keys=True, separators=(",", ":"))


def rwr_candidates():
    return [
        dict(restart_probability=restart, cross_layer_probability=cross, top_k=top_k, transform=transform)
        for restart in RWR_GRID["restart_probability"]
        for cross in RWR_GRID["cross_layer_probability"]
        for top_k in RWR_GRID["top_k"]
        for transform in RWR_GRID["transform"]
    ]


def direct_candidates():
    return [dict(transform=transform, weights=weights) for transform in heterogeneous.TRANSFORMS for weights in DIRECT_WEIGHT_GRID]


def association_for(data, method, settings):
    if method == "heterogeneous_rwr":
        scores, directional, selected = heterogeneous.rwr_association(data["devices"], data["similarities"], **settings)
        return scores, {"directional_association": directional, "selected_edges": selected}
    if method == "direct_multimodal":
        scores, available = heterogeneous.direct_association(data["devices"], data["similarities"], **settings)
        return scores, {"available_layers": available}
    raise ValueError(method)


def choose_threshold(training, score_maps):
    """Pick the complete-linkage cut only from a fold's training recordings."""
    candidates = []
    for threshold in _thresholds([score_maps[name] for name in training]):
        metrics = []
        for name in training:
            base = training[name]
            groups = heterogeneous.complete_linkage(base["devices"], score_maps[name], threshold)
            metrics.append(score_groups({"groups": groups}, base["truth"]))
        pooled = _pooled(metrics)
        candidates.append({"threshold": threshold, "training": pooled})
    # Higher cuts make the conservative choice when F1, precision, and recall
    # tie.  No held-out labels participate in this ordering.
    return max(candidates, key=lambda item: (item["training"]["f1"], item["training"]["precision"] or 0, item["training"]["recall"], item["threshold"])), candidates


def calibrate_loro(data, method, candidates):
    """Nested leave-one-recording-out selection for one association method."""
    precomputed = {}
    diagnostics = {}
    for settings in candidates:
        key = _settings_key(settings)
        precomputed[key] = {}
        diagnostics[key] = {}
        for name, base in data.items():
            scores, diagnostic = association_for(base, method, settings)
            precomputed[key][name] = scores
            diagnostics[key][name] = diagnostic
    predictions, selection = {}, {}
    for held_out, held_base in data.items():
        training = {name: base for name, base in data.items() if name != held_out}
        ranked = []
        for settings in candidates:
            key = _settings_key(settings)
            chosen_threshold, threshold_grid = choose_threshold(training, precomputed[key])
            ranked.append({
                "settings": settings,
                "threshold": chosen_threshold["threshold"],
                "training": chosen_threshold["training"],
                "threshold_count": len(threshold_grid),
                "threshold_candidates": threshold_grid,
            })
        # Stable candidate construction resolves an exact metric tie; this
        # avoids consulting held-out labels for an otherwise arbitrary choice.
        chosen = max(ranked, key=lambda item: (item["training"]["f1"], item["training"]["precision"] or 0,
                                               item["training"]["recall"], item["threshold"], _settings_key(item["settings"])))
        key = _settings_key(chosen["settings"])
        scores = precomputed[key][held_out]
        groups = heterogeneous.complete_linkage(held_base["devices"], scores, chosen["threshold"])
        metric = score_groups({"groups": groups}, held_base["truth"])
        predictions[held_out] = {
            "settings": chosen["settings"], "threshold": chosen["threshold"], "groups": groups,
            "metrics": metric, "association_scores": {"--".join(pair): value for pair, value in scores.items() if pair[0] < pair[1]},
            "diagnostics": _jsonable(diagnostics[key][held_out]),
        }
        selection[held_out] = {
            "selected": {name: value for name, value in chosen.items() if name != "threshold_candidates"},
            "candidate_count": len(ranked),
            "candidates": [{name: value for name, value in row.items() if name != "threshold_candidates"} for row in ranked],
        }
    return predictions, selection


def _jsonable(value):
    if isinstance(value, dict):
        return {"--".join(key) if isinstance(key, tuple) else key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def load_dec7(scratch):
    """Re-canonicalize scratch copies and attach the tracked independent labels."""
    data = {}
    for capture_name in TRIALS:
        source = ROOT / "wisniff/src/trials" / capture_name
        trial = scratch / capture_name
        trial.mkdir()
        for filename in ("meta.json", "raw_RX1.log", "raw_UNO.log"):
            shutil.copy2(source / filename, trial / filename)
        subprocess.run(
            [str(ROOT / "implementation/.venv/bin/python"), str(ROOT / "wisniff/src/canonicalize.py"), str(trial)],
            check=True, stdout=subprocess.DEVNULL,
        )
        canonical = trial / "canonical"
        for filename in ("devices.jsonl", "truth.jsonl"):
            shutil.copy2(EVIDENCE / capture_name / filename, canonical / filename)
        observations = canonical / "observations.jsonl"
        map_path = trial / "windows.json"
        windows.prepare(SimpleNamespace(input=observations, poses=canonical / "poses.jsonl", time_ms=None, out=map_path))
        manifest = windows.devices_for(observations, canonical / "devices.jsonl")
        excluded = reference_transmitter_ids(manifest)
        rows, window_map = windows.mapped(load_observations(observations, csi_errors={}), observations, map_path)
        devices = sorted(({device.device_id for device in manifest} | {row.device_id for row in rows}) - excluded)
        rows = [row for row in rows if row.device_id not in excluded]
        features, coverage, counts = extract_features(rows, devices)
        similarities, pair_evidence = layer_similarities(features, devices)
        data[capture_name] = {
            "devices": devices, "truth": windows.records(canonical / "truth.jsonl"),
            "window_count": len(window_map["intervals"]), "coverage": coverage, "feature_window_counts": counts,
            "similarities": similarities, "pair_evidence": pair_evidence,
        }
    return data


def write_outputs(out, data, results, selections):
    summary = {}
    for method, trials in results.items():
        metrics = [item["metrics"] for item in trials.values()]
        summary[method] = {**_pooled(metrics), "mean_trial_f1": float(np.mean([item["pairwise_f1"] for item in metrics]))}
    payload = {
        "protocol": {
            "cohort": "four December 7 role-corrected personal-device recordings",
            "validation": "leave-one-recording-out; settings and complete-linkage threshold selected only from the other three recordings by pooled pairwise F1, precision, recall, then conservative threshold",
            "truth_use": "truth labels are never an inference feature; they score only training candidates and each held-out prediction",
            "windowing": "recorded stationary receiver-clock stop intervals, with independent TX1/TX2 reference-transmitter exclusion before inference",
            "feature_layers": {
                "rssi": "per-stop median RSSI Pearson trajectory, mapped to [0,1]",
                "csi_amplitude": "per-stop median normalized 52-tone amplitude; median per-tone position correlation",
                "csi_iqr": "per-stop normalized 52-tone CSI IQR; median per-tone position correlation",
            },
            "packet_gate": {"min_packets_per_device_window": MIN_PACKETS_PER_WINDOW, "min_shared_windows": MIN_SHARED_WINDOWS},
            "heterogeneous_rwr_sweep": RWR_GRID,
            "direct_multimodal_sweep": {"transform": list(heterogeneous.TRANSFORMS), "weights": DIRECT_WEIGHT_GRID},
        },
        "trials": {
            name: {key: _jsonable(value) for key, value in base.items() if key not in {"truth", "similarities"}}
            for name, base in data.items()
        },
        "results": _jsonable(results), "selection": _jsonable(selections), "summary": summary,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    with (out / "fold-selection.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["method", "held_out", "settings", "threshold", "train_tp", "train_fp", "train_fn", "train_f1", "held_tp", "held_fp", "held_fn", "held_f1"])
        writer.writeheader()
        for method, folds in selections.items():
            for held_out, fold in folds.items():
                choice, metric = fold["selected"], results[method][held_out]["metrics"]
                train = choice["training"]
                writer.writerow({"method": method, "held_out": held_out, "settings": _settings_key(choice["settings"]), "threshold": choice["threshold"],
                                 "train_tp": train["tp"], "train_fp": train["fp"], "train_fn": train["fn"], "train_f1": train["f1"],
                                 "held_tp": metric["true_positive_pairs"], "held_fp": metric["false_positive_pairs"], "held_fn": metric["false_negative_pairs"], "held_f1": metric["pairwise_f1"]})
    with (out / "pair-scores.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["method", "capture", "pair", "association_score", "threshold", "complete_linkage_direct_edge", "truth_same_group"])
        writer.writeheader()
        for method, trials in results.items():
            for name, trial in trials.items():
                truth = {row["device_id"]: row["group_id"] for row in data[name]["truth"]}
                threshold = trial["threshold"]
                for pair, value in trial["association_scores"].items():
                    left, right = pair.split("--")
                    writer.writerow({"method": method, "capture": name, "pair": pair, "association_score": value, "threshold": threshold,
                                     "complete_linkage_direct_edge": value >= threshold, "truth_same_group": truth[left] == truth[right]})
    lines = [
        "# Calibrated heterogeneous RWR experiment", "",
        "## Protocol", "",
        "The prior preliminary output is unchanged. This run re-canonicalized scratch copies of all four eligible December 7 captures, used their recorded stationary receiver-clock windows, and excluded `TX1`/`TX2` before inference. Every layer requires three packets in a device-stop cell and every pair requires three shared stops. RSSI uses a median trajectory; CSI amplitude and CSI IQR retain all 52 normalized subcarrier values and compare their position trajectories.", "",
        "For each held-out recording, the other three recordings selected every heterogeneous-RWR setting and its complete-linkage threshold by pooled pairwise F1. Ties use precision, recall, then a higher threshold. Direct three-layer fusion uses exactly the same fold procedure. Therefore a held-out recording's labels do not select its cutoff, layer weights, or transformation.", "",
        "## Held-out aggregate", "", "| Method | TP | FP | FN | Precision | Recall | Pooled F1 | Mean trial F1 |", "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method, values in summary.items():
        precision = "—" if values["precision"] is None else f"{values['precision']:.3f}"
        lines.append(f"| {method} | {values['tp']} | {values['fp']} | {values['fn']} | {precision} | {values['recall']:.3f} | {values['f1']:.3f} | {values['mean_trial_f1']:.3f} |")
    lines += ["", "## Evidence", "", "`fold-selection.csv` records the selected settings and training/held-out counts for each outer fold. `pair-scores.csv` records every held-out association and threshold. `results.json` preserves all candidate training summaries, groups, coverage, raw layer evidence, selected sparse graph edges, and directional RWR scores.", "", "## Limits", "", "This is nested validation on the same small, previously inspected four-recording December 7 cohort, not an independent deployment test. A selected setting may differ by fold. These results compare physical placement labels only; they do not establish an ownership rule or a general distance threshold."]
    (out / "Report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True, help="new empty results directory")
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit("--out must be empty so prior evidence is never overwritten")
    with tempfile.TemporaryDirectory(prefix="heterogeneous-rwr-") as directory:
        data = load_dec7(Path(directory))
    rwr, rwr_selection = calibrate_loro(data, "heterogeneous_rwr", rwr_candidates())
    direct, direct_selection = calibrate_loro(data, "direct_multimodal", direct_candidates())
    write_outputs(out, data, {"heterogeneous_rwr": rwr, "direct_multimodal": direct}, {"heterogeneous_rwr": rwr_selection, "direct_multimodal": direct_selection})


if __name__ == "__main__":
    main()
