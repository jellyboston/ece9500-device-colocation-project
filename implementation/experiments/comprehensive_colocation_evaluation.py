#!/usr/bin/env python3
"""Read-only comprehensive evaluation of frozen device-colocation methods.

No inference implementation or calibration is changed here.  The runner uses
the role-corrected four-recording December 7 cohort, copies raw captures to a
temporary directory, and applies already-saved fold settings for the three
heterogeneous methods.  Reference transmitters are removed before any method
receives observations.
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

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from colocation import evaluation_extended as extended
from colocation import heterogeneous, windows
from colocation.config import load_config
from colocation.models import reference_transmitter_ids
from colocation.pipeline import infer_observations
from colocation.storage import load_observations
from experiments import heterogeneous_rwr_dimred as dimred
from experiments import heterogeneous_rwr_exploration as hetero_run

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "final-evaluation/results-analysis/people-only"
TRIALS = ("finalt1_square_20261207-204133", "finalt1_20261207-205637",
          "finalt1_20261207-210820", "finalt1_10pose_20261207-211539")
METHODS = ("original_rssi_rwr", "original_pearson", "frozen_pearson_complete",
           "calibrated_direct_three_layer", "full_tone_heterogeneous_rwr", "reduced_csi_heterogeneous_rwr")


def pairs(groups):
    return extended.pairs(groups)


def all_pairs(devices):
    return [tuple(pair) for pair in combinations(sorted(devices), 2)]


def pool_pair(metrics):
    keys = ("tp", "fp", "fn", "tn")
    total = {key: sum(metric[key] for metric in metrics) for key in keys}
    tp, fp, fn, tn = (total[key] for key in keys)
    precision = tp / (tp + fp) if tp + fp else 0.
    recall = tp / (tp + fn) if tp + fn else 1.
    specificity = tn / (tn + fp) if tn + fp else 1.
    denominator = (tp + fp) * (tp + fn) * (tn + fp) * (tn + fn)
    return {**total, "precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.,
            "specificity": specificity, "accuracy": (tp + tn) / (tp + fp + fn + tn),
            "balanced_accuracy": (recall + specificity) / 2,
            "mcc": (tp * tn - fp * fn) / denominator ** .5 if denominator else 0.}


def macro(rows, fields):
    return {field: float(np.mean([row[field] for row in rows])) for field in fields}


def canonical_trial(name, scratch):
    source, replay = ROOT / "wisniff/src/trials" / name, EVIDENCE / name
    trial = scratch / name; trial.mkdir()
    for filename in ("meta.json", "raw_RX1.log", "raw_UNO.log"):
        shutil.copy2(source / filename, trial / filename)
    subprocess.run([str(ROOT / "implementation/.venv/bin/python"), str(ROOT / "wisniff/src/canonicalize.py"), str(trial)],
                   check=True, stdout=subprocess.DEVNULL)
    canonical = trial / "canonical"
    for filename in ("devices.jsonl", "truth.jsonl"):
        shutil.copy2(replay / filename, canonical / filename)
    source_obs, map_path = canonical / "observations.jsonl", trial / "windows.json"
    windows.prepare(SimpleNamespace(input=source_obs, poses=canonical / "poses.jsonl", time_ms=None, out=map_path))
    rows, mapping = windows.mapped(load_observations(source_obs, csi_errors={}), source_obs, map_path)
    manifest = windows.devices_for(source_obs, canonical / "devices.jsonl")
    excluded = reference_transmitter_ids(manifest)
    device_models = [item for item in manifest if item.device_id not in excluded]
    target_rows = [row for row in rows if row.device_id not in excluded]
    # No TX packet is retained in the state passed to any method, PCA model,
    # dropout realization, coverage calculation, or continuous-score export.
    assert not any(row.device_id in excluded for row in target_rows)
    base = dimred.make_base(target_rows, mapping, {item.device_id for item in device_models}, windows.records(canonical / "truth.jsonl"))
    return {"rows": target_rows, "mapping": mapping, "base": base, "devices": sorted(item.device_id for item in device_models),
            "device_models": device_models, "truth": base["truth"]}


def load_data():
    with tempfile.TemporaryDirectory(prefix="comprehensive-eval-") as directory:
        return {name: canonical_trial(name, Path(directory)) for name in TRIALS}


def state_from_rows(original, rows):
    return {**original, "rows": rows,
            "base": dimred.make_base(rows, original["mapping"], original["devices"], original["truth"])}


def symmetric(scores, devices, *, map_unit=False):
    result = {}
    for left, right in combinations(devices, 2):
        forward, reverse = scores.get((left, right)), scores.get((right, left))
        if forward is None and reverse is None:
            continue
        value = float(np.mean([item for item in (forward, reverse) if item is not None]))
        if map_unit:
            value = (value + 1) / 2
        result[left, right] = result[right, left] = value
    return result


def masked(sims, dropped):
    return {layer: ({pair: None for pair in values} if layer in dropped else values) for layer, values in sims.items()}


def settings():
    calibrated = json.loads((ROOT / "final-evaluation/heterogeneous-rwr-calibrated/results.json").read_text())["results"]
    reduced = json.loads((ROOT / "final-evaluation/heterogeneous-rwr-dimred-normalization-v2/results.json").read_text())["rwr_results"]
    return calibrated, reduced


def pca_by_held(data):
    bases = {name: state["base"] for name, state in data.items()}
    return {held: dimred.pca_models(bases, [name for name in TRIALS if name != held]) for held in TRIALS}


def infer_trial(name, state, data, calibrated, reduced, pca_models, *, dropped_layers=frozenset()):
    """Run frozen/saved configurations on one already-filtered realization."""
    devices, rows = state["devices"], state["rows"]
    rssi_config = load_config(ROOT / "implementation/config/report1_k3.json")
    original = infer_observations(rows, rssi_config, state["device_models"])
    rwr_score = symmetric(original.rwr_scores, devices)
    pearson_score = symmetric(original.pearson_scores, devices, map_unit=True)
    frozen_groups = heterogeneous.complete_linkage(devices, pearson_score, .60)
    features = hetero_run.extract_features(rows, devices)[0]
    sims, _ = hetero_run.layer_similarities(features, devices)
    direct = calibrated["direct_multimodal"][name]
    direct_settings = direct["settings"]
    direct_sims = masked(sims, dropped_layers)
    direct_score, _ = heterogeneous.direct_association(devices, direct_sims, transform=direct_settings["transform"], weights=direct_settings["weights"])
    direct_groups = heterogeneous.complete_linkage(devices, direct_score, direct["threshold"])
    full = calibrated["heterogeneous_rwr"][name]
    full_settings = full["settings"]
    full_score, _, _ = heterogeneous.rwr_association(devices, direct_sims, **full_settings)
    full_groups = heterogeneous.complete_linkage(devices, full_score, full["threshold"])
    reduced_settings = reduced[name]["settings"]
    amp_rep, iqr_rep = reduced_settings["amp_representation"], reduced_settings["iqr_representation"]
    amp = dimred.similarities(*dimred.features(state["base"], amp_rep, pca_models[name]), devices)
    iqr = dimred.similarities(*dimred.features(state["base"], iqr_rep, pca_models[name]), devices)
    reduced_sims, _ = dimred.merge_layers(amp, iqr)
    reduced_sims = masked(reduced_sims, dropped_layers)
    active = {"all": frozenset(heterogeneous.LAYERS), "rssi_amplitude": frozenset(("rssi", "csi_amplitude")),
              "rssi_iqr": frozenset(("rssi", "csi_iqr")), "csi_only": frozenset(("csi_amplitude", "csi_iqr")),
              "rssi_only": frozenset(("rssi",)), "amplitude_only": frozenset(("csi_amplitude",)), "iqr_only": frozenset(("csi_iqr",))}[reduced_settings["layer_mask"]]
    reduced_score, _, _ = heterogeneous.rwr_association(devices, dimred.rwr_masks(reduced_sims, active - set(dropped_layers)),
                                                         restart_probability=reduced_settings["restart_probability"],
                                                         cross_layer_probability=reduced_settings["cross_layer_probability"], top_k=reduced_settings["top_k"], transform=reduced_settings["transform"])
    reduced_groups = heterogeneous.complete_linkage(devices, reduced_score, reduced[name]["threshold"])
    return {
        "original_rssi_rwr": (original.groups, rwr_score), "original_pearson": (original.baseline_groups, pearson_score),
        "frozen_pearson_complete": (frozen_groups, pearson_score), "calibrated_direct_three_layer": (direct_groups, direct_score),
        "full_tone_heterogeneous_rwr": (full_groups, full_score), "reduced_csi_heterogeneous_rwr": (reduced_groups, reduced_score),
    }


def evaluate(data, outputs):
    detail, scores = defaultdict(dict), defaultdict(list)
    for name, method_outputs in outputs.items():
        for method, (groups, score) in method_outputs.items():
            pair = extended.pair_metrics(groups, data[name]["truth"], data[name]["devices"])
            cluster = extended.clustering_metrics(groups, data[name]["truth"], data[name]["devices"])
            detail[method][name] = {"groups": groups, "pair": pair, "clustering": cluster}
            truth_pairs = extended.pairs(extended.truth_groups(data[name]["truth"]))
            for pair_id in all_pairs(data[name]["devices"]):
                scores[method].append({"trial": name, "pair": "--".join(pair_id), "truth": int(pair_id in truth_pairs),
                                       "score": score.get(pair_id), "predicted": int(pair_id in pairs(groups))})
    summaries = {}
    for method, trials in detail.items():
        pairs_by_trial = [item["pair"] for item in trials.values()]
        cluster_by_trial = [item["clustering"] for item in trials.values()]
        summaries[method] = {"pooled_pair": pool_pair(pairs_by_trial),
                             "macro_pair": macro(pairs_by_trial, ("precision", "recall", "f1", "specificity", "accuracy", "balanced_accuracy", "mcc")),
                             "macro_clustering": macro(cluster_by_trial, ("ari", "ami", "b_cubed_precision", "b_cubed_recall", "b_cubed_f1", "exact_true_group_recovery", "singleton_identification_accuracy")),
                             "exact_partition_rate": float(np.mean([item["exact_partition_recovery"] for item in cluster_by_trial])),
                             "per_recording_f1": [item["pair"]["f1"] for item in trials.values()],
                             "f1_standard_deviation": float(np.std([item["pair"]["f1"] for item in trials.values()], ddof=1))}
    return detail, scores, summaries


def dropout_rows(state, *, kind, level, seed):
    rng = np.random.default_rng(seed)
    rows = state["rows"]
    if kind == "packet":
        return [row for row in rows if rng.random() >= level]
    if kind == "stop":
        stops = sorted({row.pose_id for row in rows})
        remove = min(len(stops) - 3, int(round(level * len(stops))))
        removed = set(rng.choice(stops, size=max(remove, 0), replace=False)) if remove else set()
        return [row for row in rows if row.pose_id not in removed]
    raise ValueError(kind)


def robustness(data, calibrated, reduced, pca_models):
    rows = []
    for kind in ("packet", "stop"):
        for level in (0., .25, .50):
            for repeat in range(10):
                states = {name: state_from_rows(state, dropout_rows(state, kind=kind, level=level, seed=9500 + repeat * 101 + index))
                          for index, (name, state) in enumerate(data.items())}
                outputs = {name: infer_trial(name, state, data, calibrated, reduced, pca_models) for name, state in states.items()}
                detail, _, summaries = evaluate(states, outputs)
                for method, summary in summaries.items():
                    rows.append({"experiment": f"{kind}_dropout", "level": level, "repeat": repeat, "method": method,
                                 **summary["pooled_pair"], "macro_f1": summary["macro_pair"]["f1"]})
    return rows


def layer_dropout(data, calibrated, reduced, pca_models):
    rows = []
    for condition, missing in (("none", frozenset()), ("amplitude", frozenset(("csi_amplitude",))),
                               ("iqr", frozenset(("csi_iqr",))), ("both_csi", frozenset(("csi_amplitude", "csi_iqr")))):
        outputs = {name: infer_trial(name, state, data, calibrated, reduced, pca_models, dropped_layers=missing) for name, state in data.items()}
        detail, _, summary = evaluate(data, outputs)
        for method in ("calibrated_direct_three_layer", "full_tone_heterogeneous_rwr", "reduced_csi_heterogeneous_rwr"):
            rows.append({"condition": condition, "method": method, **summary[method]["pooled_pair"],
                         "macro_f1": summary[method]["macro_pair"]["f1"]})
    return rows


def threshold_rows(scores):
    rows = []
    for method, records in scores.items():
        available = [record for record in records if record["score"] is not None]
        if not available:
            continue
        cuts = np.unique(np.quantile([record["score"] for record in available], np.linspace(0, 1, 21)))
        for threshold in cuts:
            tp = sum(record["truth"] and record["score"] >= threshold for record in available)
            fp = sum(not record["truth"] and record["score"] >= threshold for record in available)
            fn = sum(record["truth"] and record["score"] < threshold for record in available)
            tn = sum(not record["truth"] and record["score"] < threshold for record in available)
            precision, recall = tp / (tp + fp) if tp + fp else 0., tp / (tp + fn) if tp + fn else 1.
            rows.append({"method": method, "threshold": float(threshold), "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
                         "precision": precision, "recall": recall, "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.,
                         "coverage": len(available)})
    return rows


def parameter_sensitivity(data, calibrated, reduced, pca_models):
    """One-at-a-time frozen-setting sensitivity; never recalibrates a cutoff."""
    rows = []
    for parameter, values in (("restart_probability", (.10, .20, .35)),
                              ("cross_layer_probability", (.10, .30, .50)),
                              ("top_k", (1, 2, "all"))):
        for method, source in (("full_tone_heterogeneous_rwr", calibrated["heterogeneous_rwr"]),
                               ("reduced_csi_heterogeneous_rwr", reduced)):
            metrics = []
            for name, state in data.items():
                setting = dict(source[name]["settings"])
                for value in values:
                    adjusted = dict(setting); adjusted[parameter] = value
                    if method == "full_tone_heterogeneous_rwr":
                        features = hetero_run.extract_features(state["rows"], state["devices"])[0]
                        sims, _ = hetero_run.layer_similarities(features, state["devices"])
                        scores, _, _ = heterogeneous.rwr_association(state["devices"], sims,
                            restart_probability=adjusted["restart_probability"], cross_layer_probability=adjusted["cross_layer_probability"],
                            top_k=adjusted["top_k"], transform=adjusted["transform"])
                    else:
                        amp = dimred.similarities(*dimred.features(state["base"], adjusted["amp_representation"], pca_models[name]), state["devices"])
                        iqr = dimred.similarities(*dimred.features(state["base"], adjusted["iqr_representation"], pca_models[name]), state["devices"])
                        sims, _ = dimred.merge_layers(amp, iqr)
                        mask = {"all": frozenset(heterogeneous.LAYERS), "rssi_amplitude": frozenset(("rssi", "csi_amplitude")),
                                "rssi_iqr": frozenset(("rssi", "csi_iqr")), "csi_only": frozenset(("csi_amplitude", "csi_iqr")),
                                "rssi_only": frozenset(("rssi",)), "amplitude_only": frozenset(("csi_amplitude",)),
                                "iqr_only": frozenset(("csi_iqr",))}[adjusted["layer_mask"]]
                        scores, _, _ = heterogeneous.rwr_association(state["devices"], dimred.rwr_masks(sims, mask),
                            restart_probability=adjusted["restart_probability"], cross_layer_probability=adjusted["cross_layer_probability"],
                            top_k=adjusted["top_k"], transform=adjusted["transform"])
                    groups = heterogeneous.complete_linkage(state["devices"], scores, source[name]["threshold"])
                    metrics.append((value, extended.pair_metrics(groups, state["truth"], state["devices"])))
            for value in values:
                selected = [metric for candidate, metric in metrics if candidate == value]
                rows.append({"method": method, "parameter": parameter, "value": str(value), **pool_pair(selected)})
    direct_weights = {"1_1_1": {"rssi": 1., "csi_amplitude": 1., "csi_iqr": 1.},
                      "1_2_1": {"rssi": 1., "csi_amplitude": 2., "csi_iqr": 1.},
                      "1_2_2": {"rssi": 1., "csi_amplitude": 2., "csi_iqr": 2.},
                      "rssi_only": {"rssi": 1., "csi_amplitude": 0., "csi_iqr": 0.}}
    for label, weights in direct_weights.items():
        metrics = []
        for name, state in data.items():
            setting = calibrated["direct_multimodal"][name]
            features = hetero_run.extract_features(state["rows"], state["devices"])[0]
            sims, _ = hetero_run.layer_similarities(features, state["devices"])
            scores, _ = heterogeneous.direct_association(state["devices"], sims, transform=setting["settings"]["transform"], weights=weights)
            groups = heterogeneous.complete_linkage(state["devices"], scores, setting["threshold"])
            metrics.append(extended.pair_metrics(groups, state["truth"], state["devices"]))
        rows.append({"method": "calibrated_direct_three_layer", "parameter": "fusion_weights", "value": label, **pool_pair(metrics)})
    return rows


def error_rows(data, detail):
    rows = []
    for method, trials in detail.items():
        for name, value in trials.items():
            truth_pairs, pred_pairs = extended.pairs(extended.truth_groups(data[name]["truth"])), pairs(value["groups"])
            for pair in all_pairs(data[name]["devices"]):
                outcome = "tp" if pair in truth_pairs & pred_pairs else "fp" if pair in pred_pairs else "fn" if pair in truth_pairs else "tn"
                rows.append({"method": method, "trial": name, "pair": "--".join(pair), "outcome": outcome})
    return rows


def support_rows(data, detail):
    rows = []
    for name, state in data.items():
        features, packet_coverage, _ = hetero_run.extract_features(state["rows"], state["devices"])
        for left, right in combinations(state["devices"], 2):
            shared = sorted(set(features[left]["csi_amplitude"]) & set(features[right]["csi_amplitude"]))
            packet = np.mean([min(packet_coverage[left][w]["csi_packets"], packet_coverage[right][w]["csi_packets"])
                              for w in shared]) if shared else 0
            stop_bin = "3-5" if len(shared) <= 5 else "6-8" if len(shared) <= 8 else "9+"
            packet_bin = "<6" if packet < 6 else "6-20" if packet < 20 else "20+"
            for method, trials in detail.items():
                truth_pairs, pred_pairs = extended.pairs(extended.truth_groups(state["truth"])), pairs(trials[name]["groups"])
                pair = tuple(sorted((left, right)))
                outcome = "tp" if pair in truth_pairs & pred_pairs else "fp" if pair in pred_pairs else "fn" if pair in truth_pairs else "tn"
                rows.append({"trial": name, "method": method, "pair": "--".join(pair), "shared_stops": len(shared),
                             "mean_min_csi_packets": float(packet), "shared_stop_bin": stop_bin, "packet_bin": packet_bin, "outcome": outcome})
    return rows


def write_csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)


def plots(out, curves):
    fig, ax = plt.subplots(figsize=(6, 5))
    for method, curve in curves.items():
        if curve["roc"]:
            ax.plot([x["fpr"] for x in curve["roc"]], [x["tpr"] for x in curve["roc"]], label=f"{method} ({curve['roc_auc']:.2f})")
    ax.plot([0, 1], [0, 1], "--", color="grey"); ax.set(xlabel="False-positive rate", ylabel="True-positive rate", title="Pair-score ROC (Dec. 7)")
    ax.legend(fontsize=7); fig.tight_layout(); fig.savefig(out / "roc-curves.png", dpi=170); plt.close(fig)
    fig, ax = plt.subplots(figsize=(6, 5))
    for method, curve in curves.items():
        if curve["pr"]:
            ax.plot([x["recall"] for x in curve["pr"]], [x["precision"] for x in curve["pr"]], label=f"{method} ({curve['average_precision']:.2f})")
    ax.set(xlabel="Recall", ylabel="Precision", title="Pair-score precision-recall (Dec. 7)", xlim=(0, 1), ylim=(0, 1))
    ax.legend(fontsize=7); fig.tight_layout(); fig.savefig(out / "pr-curves.png", dpi=170); plt.close(fig)


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--out", type=Path, required=True); args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit("output directory must be empty")
    data = load_data(); calibrated, reduced = settings(); pcas = pca_by_held(data)
    outputs = {name: infer_trial(name, state, data, calibrated, reduced, pcas) for name, state in data.items()}
    detail, score_records, summaries = evaluate(data, outputs)
    curves = {method: extended.continuous_curves([r["truth"] for r in rows], [r["score"] for r in rows]) for method, rows in score_records.items()}
    robust = robustness(data, calibrated, reduced, pcas)
    layer = layer_dropout(data, calibrated, reduced, pcas)
    thresholds = threshold_rows(score_records); errors = error_rows(data, detail); supports = support_rows(data, detail)
    sensitivity = parameter_sensitivity(data, calibrated, reduced, pcas)
    out.mkdir(parents=True, exist_ok=True)
    payload = {"protocol": {"cohort": "four December 7 independently labeled personal-device recordings", "reference_tx": "TX1/TX2 excluded before every method and every dropout realization",
                 "validation": "original RSSI and frozen Pearson settings are fixed; calibrated/direct/full-tone/reduced heterogeneous settings are the saved leave-one-recording-out selections; no settings are reoptimized",
                 "limits": "four recordings reuse devices and placements and have repeatedly informed development; recording-level metrics are descriptive, not significance tests"},
               "per_recording": detail, "summary": summaries, "continuous_score_curves": curves,
               "robustness": robust, "layer_dropout": layer, "threshold_sensitivity": thresholds, "parameter_sensitivity": sensitivity}
    (out / "results.json").write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n")
    summary_rows = []
    for method, value in summaries.items():
        summary_rows.append({"method": method, **value["pooled_pair"], **{f"macro_{k}": v for k, v in value["macro_pair"].items()},
                             **{f"cluster_{k}": v for k, v in value["macro_clustering"].items()},
                             "exact_partition_rate": value["exact_partition_rate"], "f1_sd": value["f1_standard_deviation"]})
    write_csv(out / "summary.csv", summary_rows)
    write_csv(out / "continuous-pair-scores.csv", [{**record, "method": method} for method, rows in score_records.items() for record in rows])
    write_csv(out / "threshold-sensitivity.csv", thresholds); write_csv(out / "robustness.csv", robust); write_csv(out / "layer-dropout.csv", layer)
    write_csv(out / "parameter-sensitivity.csv", sensitivity); write_csv(out / "error-analysis.csv", errors); write_csv(out / "pair-support.csv", supports)
    shutil.copy2(ROOT / "final-evaluation/heterogeneous-rwr-dimred-normalization-v2/representation-summary.csv", out / "csi-representation-sensitivity.csv")
    plots(out, curves)
    lines = ["# Comprehensive device-colocation evaluation", "", "## Methodology", "",
             "This is a read-only evaluation. All methods receive the same four role-corrected December 7 recordings, personal-device populations, stationary stop maps, and independent placement labels. `TX1` and `TX2` are removed before every inference and dropout realization. The original RSSI RWwR and Pearson use their saved fixed configuration; frozen Pearson uses the saved 0.60 complete-linkage cutoff; calibrated direct, full-tone heterogeneous RWR, and reduced-CSI RWR use their already-saved recording-fold-selected settings. No algorithm or setting is optimized here.", "",
             "Pair metrics score pairs implied by **final groups**. Continuous ROC/PR metrics use pre-clustering scores where the method exposes them and should not be compared as calibrated probabilities across methods. Clustering scores are recording-level partition comparisons. There are only four related recordings with repeated devices and development reuse: macro means, standard deviations, and randomized-dropout ranges are descriptive; no p-values or packet/pair-level significance claims are reported.", "",
             "## Pooled pairwise and macro clustering metrics", "", "| Method | TP | FP | FN | TN | Precision | Recall | F1 | Specificity | MCC | Macro ARI | Macro AMI | B-cubed F1 | Exact partition rate |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in summary_rows:
        lines.append(f"| {row['method']} | {row['tp']} | {row['fp']} | {row['fn']} | {row['tn']} | {row['precision']:.3f} | {row['recall']:.3f} | {row['f1']:.3f} | {row['specificity']:.3f} | {row['mcc']:.3f} | {row['cluster_ari']:.3f} | {row['cluster_ami']:.3f} | {row['cluster_b_cubed_f1']:.3f} | {row['exact_partition_rate']:.3f} |")
    lines += ["", "## Robustness and error analysis", "", "Packet and stop dropout use ten deterministic seeds at 0%, 25%, and 50%; a realization is shared across methods. Stop removal preserves at least three stops, so severe-stop-dropout results are conditional on remaining measurable positions. CSI-layer dropout is reported separately for the multimodal methods and preserves their saved cutoffs/settings while making the specified layer unavailable. `error-analysis.csv` identifies repeated false links and missed true links; `pair-support.csv` connects outcomes to shared-stop and target-packet support. Reduced RWR can be compared directly with full-tone RWR there to determine whether its lower false-positive count also produces better complete partitions.", "",
             "## Unsupported cohorts", "", "December 6 has usable target CSI but only a provisional device sheet, so it is not scored. December 11 3-ft and 7-ft recordings have receiver-time bins rather than verified stationary stops; treating them as position-aware trajectories would invent pose information. They are therefore excluded from this evaluation.", "",
             "## Files", "", "`summary.csv` and `results.json` contain per-recording, pooled, macro, confusion-matrix, and clustering metrics. `continuous-pair-scores.csv`, `roc-curves.png`, `pr-curves.png`, and `threshold-sensitivity.csv` document continuous-score discrimination. `parameter-sensitivity.csv` changes one frozen RWR parameter or direct-fusion weight at a time without recalibration; `csi-representation-sensitivity.csv` is the prior fold-local all-representation screen. `robustness.csv`, `layer-dropout.csv`, `pair-support.csv`, and `error-analysis.csv` document stress tests and failure modes."]
    (out / "Report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
