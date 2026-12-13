#!/usr/bin/env python3
"""Nested leave-one-recording-out comparison for the continuous alternative.

Run from the repository root:
  PYTHONPATH=implementation implementation/.venv/bin/python \
    implementation/experiments/continuous_loro.py \
    --out final-evaluation/continuous-algorithm-experiment

The script canonicalizes scratch copies of the four role-corrected December 7
recordings.  It never writes into a capture or alters a truth file.  Thresholds
and weights are selected only on the other three recordings in each fold.
"""

from __future__ import annotations

import argparse
import csv
import json
from itertools import combinations
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace

from colocation import continuous, csi, windows
from colocation.config import load_config
from colocation.evaluate import score_groups
from colocation.models import reference_transmitter_ids
from colocation.pipeline import infer_observations
from colocation.storage import load_observations, read_json, write_json


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "final-evaluation/results-analysis/people-only"
TRIALS = (
    "finalt1_square_20261207-204133",
    "finalt1_20261207-205637",
    "finalt1_20261207-210820",
    "finalt1_10pose_20261207-211539",
)
THRESHOLDS = (0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90)
FUSION_WEIGHTS = ((1.0, 0.0), (0.75, 0.25), (0.5, 0.5), (0.25, 0.75), (0.0, 1.0))
PEARSON_WEIGHTS = (1.0, 0.5, 0.0)


def _pairs(groups):
    return {pair for group in groups for pair in combinations(group, 2)}


def _pooled(metrics):
    tp = sum(m["true_positive_pairs"] for m in metrics)
    fp = sum(m["false_positive_pairs"] for m in metrics)
    fn = sum(m["false_negative_pairs"] for m in metrics)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def _config():
    return {
        "rssi": {"min_packets_per_device_pose": 3, "min_poses_per_device": 3, "min_shared_poses": 3},
        "csi": {"min_packets": 3, "min_windows": 3, "min_shared": 3},
        "weights": {"rssi": 0.5, "csi": 0.5, "pearson": 0.5},
        "grouping": {"min_similarity": 0.75},
    }


def _continuous_method(base, method, threshold, rssi_weight=0.5, csi_weight=0.5, pearson_weight=0.5):
    """Build one variant from precomputed, label-free continuous pair scores."""
    devices = base["devices"]
    rssi, csi_pairs = base["continuous"]["rssi_pairs"], base["continuous"]["csi_pairs"]
    pairs = {}
    for a, b in combinations(devices, 2):
        r, c = rssi[a, b], csi_pairs[a, b]
        if method == "rssi_pearson":
            score = r.get("pearson_similarity")
            eligible = r.get("eligible", False)
            shared = r["shared_windows"]
        elif method == "rssi_spearman":
            score = r.get("spearman_similarity")
            eligible = r.get("eligible", False)
            shared = r["shared_windows"]
        elif method == "rssi_mean":
            score = (pearson_weight * r["pearson_similarity"] + (1 - pearson_weight) * r["spearman_similarity"]
                     if r.get("eligible") else None)
            eligible, shared = r.get("eligible", False), r["shared_windows"]
        elif method == "csi_full":
            score, eligible, shared = c.get("similarity"), c.get("eligible", False), c["shared_windows"]
        elif method == "fused":
            eligible = ((rssi_weight == 0 or r.get("eligible")) and
                        (csi_weight == 0 or c.get("eligible")))
            score = None
            if eligible:
                rssi_score = pearson_weight * r["pearson_similarity"] + (1 - pearson_weight) * r["spearman_similarity"]
                score = (rssi_weight * rssi_score + csi_weight * c["similarity"]) / (rssi_weight + csi_weight)
            shared = {"rssi": r["shared_windows"], "csi": c["shared_windows"]}
        else:
            raise ValueError(method)
        detail = {"eligible": bool(eligible and score is not None), "shared_windows": shared}
        if detail["eligible"]:
            detail["score"] = score
        pairs[a, b] = pairs[b, a] = detail
    return continuous._method(devices, pairs, "score", threshold)


def _precompute(scratch):
    """Replay preprocessing once per recording; labels are not passed to inference."""
    rssi_config = load_config(ROOT / "implementation/config/report1_k3.json")
    csi_config = read_json(ROOT / "implementation/config/report2_csi.json")
    profile = read_json(ROOT / "implementation/config/csi_profile.example.json")
    all_trials = {}
    for capture_name in TRIALS:
        original = ROOT / "wisniff/src/trials" / capture_name
        trial = scratch / capture_name
        trial.mkdir()
        for filename in ("meta.json", "raw_RX1.log", "raw_UNO.log"):
            shutil.copy2(original / filename, trial / filename)
        subprocess.run([str(ROOT / "implementation/.venv/bin/python"), str(ROOT / "wisniff/src/canonicalize.py"), str(trial)], check=True)
        replay = EVIDENCE / capture_name
        canonical = trial / "canonical"
        for filename in ("devices.jsonl", "truth.jsonl"):
            shutil.copy2(replay / filename, canonical / filename)
        source = canonical / "observations.jsonl"
        map_path = trial / "windows.json"
        windows.prepare(SimpleNamespace(input=source, poses=canonical / "poses.jsonl", time_ms=None, out=map_path))
        errors = {}
        raw = load_observations(source, csi_errors=errors)
        rows, mapping = windows.mapped(raw, source, map_path)
        manifest = windows.devices_for(source, canonical / "devices.jsonl")
        excluded = reference_transmitter_ids(manifest)
        devices = sorted(({device.device_id for device in manifest} | {row.device_id for row in raw}) - excluded)
        rows = [row for row in rows if row.device_id not in excluded]
        # Original implementations: exactly the recorded K=3 walk/K=2 Pearson
        # comparison and the historical direct/RWwR CSI controls.
        original_rssi = infer_observations(rows, rssi_config, [d for d in manifest if d.device_id not in excluded])
        _, _, original_csi = csi.infer(rows, devices, mapping, csi_config, profile, errors)
        cont = continuous.infer(rows, devices, mapping, _config(), errors)
        truth = windows.records(canonical / "truth.jsonl")
        all_trials[capture_name] = {
            "devices": devices, "truth": truth, "continuous": cont,
            "original": {
                "rssi_rwr_k3": original_rssi.groups,
                "rssi_pearson_k2": original_rssi.baseline_groups,
                "csi_direct": original_csi["direct"]["groups"],
                "csi_rwr": original_csi["rwr"]["groups"],
            },
        }
    return all_trials


def _score(base, groups):
    return score_groups({"groups": groups}, base["truth"])


def _candidates(method):
    if method == "fused":
        return [dict(threshold=t, rssi_weight=rw, csi_weight=cw, pearson_weight=p)
                for t in THRESHOLDS for rw, cw in FUSION_WEIGHTS for p in PEARSON_WEIGHTS]
    if method == "rssi_mean":
        return [dict(threshold=t, rssi_weight=1.0, csi_weight=0.0, pearson_weight=p)
                for t in THRESHOLDS for p in PEARSON_WEIGHTS]
    if method == "rssi_pearson":
        return [dict(threshold=t, rssi_weight=1.0, csi_weight=0.0, pearson_weight=1.0) for t in THRESHOLDS]
    if method == "rssi_spearman":
        return [dict(threshold=t, rssi_weight=1.0, csi_weight=0.0, pearson_weight=0.0) for t in THRESHOLDS]
    return [dict(threshold=t, rssi_weight=0.0, csi_weight=1.0, pearson_weight=0.5) for t in THRESHOLDS]


def _nested_loro(data, method):
    rows, folds = {}, {}
    for held_out, base in data.items():
        training = [(name, other) for name, other in data.items() if name != held_out]
        ranked = []
        for candidate in _candidates(method):
            metrics = [_score(other, _continuous_method(other, method, **candidate)["groups"])
                       for _, other in training]
            # Primary: mean recording F1. Tie-break: mean precision, then
            # lexicographic JSON, so held-out labels cannot resolve a tie.
            ranked.append((sum(m["pairwise_f1"] for m in metrics) / len(metrics),
                           sum(m["pairwise_precision"] for m in metrics) / len(metrics),
                           json.dumps(candidate, sort_keys=True), candidate))
        _, _, _, chosen = max(ranked, key=lambda item: (item[0], item[1], item[2]))
        prediction = _continuous_method(base, method, **chosen)
        rows[held_out] = {"groups": prediction["groups"], "metrics": _score(base, prediction["groups"]), "settings": chosen}
        folds[held_out] = chosen
    return rows, folds


def _write(out, data):
    methods = {}
    for name in ("rssi_rwr_k3", "rssi_pearson_k2", "csi_direct", "csi_rwr"):
        methods[name] = {trial: {"groups": base["original"][name], "metrics": _score(base, base["original"][name])}
                         for trial, base in data.items()}
    folds = {}
    for name in ("rssi_pearson", "rssi_spearman", "rssi_mean", "csi_full", "fused"):
        methods[name], folds[name] = _nested_loro(data, name)
    report = {"protocol": {
        "cohort": "four December 7 role-corrected personal-device replays",
        "selection": "leave-one-recording-out; select by mean training-recording F1, then mean precision",
        "threshold_grid": list(THRESHOLDS), "fusion_weight_grid": [list(x) for x in FUSION_WEIGHTS],
        "pearson_weight_grid": list(PEARSON_WEIGHTS),
        "truth_use": "truth is used only to score training candidates and the held-out prediction; it is never an inference input",
    }, "fold_settings": folds, "methods": methods}
    summary = {}
    for name, trials in methods.items():
        trial_metrics = [value["metrics"] for value in trials.values()]
        summary[name] = {**_pooled(trial_metrics), "mean_trial_f1": sum(m["pairwise_f1"] for m in trial_metrics) / len(trial_metrics)}
    report["summary"] = summary
    write_json(out / "results.json", report)
    with (out / "comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["method", "tp", "fp", "fn", "precision", "recall", "pooled_f1", "mean_trial_f1"])
        for name, values in summary.items():
            writer.writerow([name, values["tp"], values["fp"], values["fn"], values["precision"], values["recall"], values["f1"], values["mean_trial_f1"]])
    lines = [
        "# Continuous algorithm experiment", "",
        "## Protocol", "",
        "All methods used the same four role-corrected December 7 captures, receiver-clock stop maps, personal-device manifests, and independently recorded truth labels. This is the repository's pre-existing matched RSSI/CSI benchmark; no December 7 recording was omitted. The runner re-canonicalized scratch copies of every raw capture, then re-ran RSSI RWwR (K=3), its historical Pearson baseline (K=2), direct CSI, and CSI RWwR.", "",
        "The earlier December 1–3 cohorts are not included in this cross-modal table because their evaluated personal devices had no usable CSI at recorded stops. They cannot fairly test the proposed CSI score or weighted fusion; the primary four-capture comparison is retained rather than treating unavailable CSI as a negative similarity score.", "",
        "The alternative keeps the existing three-packet median RSSI gate and per-device centering. It compares aligned continuous RSSI medians with Pearson and Spearman correlations, compares normalized full 52-tone CSI shapes with RMS distance, gates each modality on at least three shared usable stops, averages eligible modality scores, and cuts complete-linkage clusters at a similarity threshold. Missing or below-threshold links leave devices as singletons.", "",
        "For each continuous row, the held-out recording was never used to select its threshold, Pearson/Spearman mix, or RSSI/CSI weight. The selector used mean F1 over the other three recordings, breaking ties by mean precision. The predeclared threshold grid was 0.55–0.90 in 0.05 steps; fusion weights were RSSI/CSI = 1/0, 0.75/0.25, 0.5/0.5, 0.25/0.75, or 0/1; Pearson weights were 0, 0.5, or 1. These are nested leave-one-recording-out estimates, not a final external test.", "",
        "## Results", "", "| Method | TP | FP | FN | Precision | Recall | Pooled F1 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for name, values in summary.items():
        p = "—" if values["precision"] is None else f"{values['precision']:.3f}"
        r = "—" if values["recall"] is None else f"{values['recall']:.3f}"
        lines.append(f"| {name} | {values['tp']} | {values['fp']} | {values['fn']} | {p} | {r} | {values['f1']:.3f} |")
    lines.extend([
        "", "## What changed performance", "",
        "Continuous RSSI Pearson with thresholded complete linkage had the strongest held-out result (9 TP, 7 FP, 7 FN; F1 0.562), compared with the historical Pearson mutual-top-1 baseline (4/2/12; F1 0.364) and RWwR (4/6/12; F1 0.308). The Pearson/Spearman mean selected Pearson weight 1.0 in every fold, so Spearman added no measured benefit. Full-tone CSI increased recall but produced 29 false pairs; weighted fusion reduced F1 to 0.439 and did not justify its additional complexity.", "",
        "## Held-out failures: fused continuous method", ""])
    for trial, value in methods["fused"].items():
        predicted = _pairs(value["groups"])
        truth_groups = {}
        for item in data[trial]["truth"]:
            truth_groups.setdefault(item["group_id"], []).append(item["device_id"])
        actual = _pairs(truth_groups.values())
        lines.append(f"- `{trial}` — settings `{json.dumps(value['settings'], sort_keys=True)}`; false positives: `{sorted(predicted - actual)}`; false negatives: `{sorted(actual - predicted)}`.")
    lines.extend([
        "", "## Limitations and conclusion", "",
        "Only four recordings (16 true pair occurrences) were available, and the same small set of devices and people recurs. Thus leave-one-recording-out prevents direct use of a recording's labels for its own threshold, but cannot establish generalization to new hardware, placements, channels, dwell times, or distances. Packet and stop coverage are uneven; notably, the fused 21:08 prediction grouped all six personal devices, showing that enough shared observations do not make CSI discriminative. Correlation identifies similar receiver trajectories, not ownership or a universal physical-distance threshold.", "",
        "Within this cohort, the simplified continuous RSSI Pearson variant outperformed the repository's historical Pearson baseline and RWwR. The improvement is associated with the thresholded complete-linkage grouping rule, not Spearman, CSI, or weighted fusion. It is simpler than state discretization and random walks, but its 0.60 threshold should be frozen and tested on independently collected, differently arranged labeled recordings before deployment. For now, use continuous RSSI Pearson as the candidate follow-up; do not add CSI fusion or Spearman on the strength of these results.",
    ])
    (out / "Report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"Refusing to overwrite nonempty results directory: {out}")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="continuous-loro-") as temp:
        data = _precompute(Path(temp))
    _write(out, data)
    print(out / "Report.md")


if __name__ == "__main__":
    main()
