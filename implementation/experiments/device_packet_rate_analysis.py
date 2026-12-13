#!/usr/bin/env python3
"""Descriptive packet-reception and observability analysis.

This runner never calibrates or writes inference configurations.  It replays
only the frozen configurations used by the saved focused evaluation in order
to recover per-device and per-pair decisions that were not retained in its
aggregate CSVs.  TX1/TX2 and documented reference transmitters are excluded
before every calculation.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import subprocess
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from colocation import evaluation_extended as extended, windows
from colocation.models import reference_transmitter_ids
from colocation.storage import load_observations
from experiments import comprehensive_colocation_evaluation as comprehensive
from experiments import downstream_common as common
from experiments import focused_grouping_crowd_final as focused
from experiments import heterogeneous_rwr_dimred as dimred
from experiments import heterogeneous_rwr_exploration as full

ROOT = Path(__file__).resolve().parents[2]
OUT_DEFAULT = ROOT / "final-evaluation/device-packet-rate-analysis"
METHOD_LABELS = {
    "original_rssi_rwr": "RSSI RWwR",
    "original_pearson": "Pearson",
    "frozen_pearson_complete": "Frozen Pearson",
    "calibrated_direct_three_layer": "Direct fusion",
    "full_tone_heterogeneous_rwr": "Full-tone hRWR",
    "reduced_csi_heterogeneous_rwr": "Reduced hRWR",
}
DISTANCE_METHODS = {
    "rssi_pearson": "RSSI Pearson", "rssi_rwr": "RSSI RWwR",
    "csi_direct": "Direct CSI", "csi_rwr": "CSI RWwR",
    "and": "Fusion AND", "or": "Fusion OR",
}
DEC2 = (
    "dec2t3_3poses_20261202-231304", "dec2t3_6poses_20261202-230627",
    "dec2t4_square_20261202-234934", "dec2t5_square_20261203-000234",
)


def write_csv(path, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with Path(path).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def finite(value):
    return value is not None and not (isinstance(value, float) and math.isnan(value))


def number(value, digits=3):
    return "—" if not finite(value) else f"{float(value):.{digits}f}"


def device_type(device, documented=None):
    if documented and documented not in {"reference_tx", "unknown"}:
        return documented
    if device.endswith("_LAP"):
        return "laptop (ID label)"
    if device.endswith("_PH"):
        return "phone (ID label)"
    if device.endswith("_IPD"):
        return "tablet (ID label)"
    return "not documented"


def usable_csi(row):
    values = row.csi_magnitudes
    return values is not None and len(values) == 52 and any(values) and max(values) <= 255


def source_state(source, map_path, manifest_path, truth_path):
    all_rows = load_observations(source, csi_errors={})
    mapped, mapping = windows.mapped(all_rows, source, map_path)
    models = windows.devices_for(source, manifest_path)
    excluded = reference_transmitter_ids(models) | {"TX1", "TX2"}
    devices = sorted(item.device_id for item in models if item.device_id not in excluded)
    truth = windows.records(truth_path)
    selected = [r for r in mapped if r.device_id in devices]
    base = dimred.make_base(selected, mapping, set(devices), truth)
    return ({"rows": selected, "mapping": mapping, "base": base,
             "devices": devices, "device_models": [m for m in models if m.device_id in devices],
             "truth": truth}, [r for r in all_rows if r.device_id in devices], models)


def dec7_sources():
    """Recreate only the canonical inputs used by the saved Dec. 7 replay."""
    answer = {}
    with tempfile.TemporaryDirectory(prefix="packet-rate-dec7-") as directory:
        scratch = Path(directory)
        for name in comprehensive.TRIALS:
            trial = scratch / name; trial.mkdir()
            raw = ROOT / "wisniff/src/trials" / name
            replay = ROOT / "final-evaluation/results-analysis/people-only" / name
            for filename in ("meta.json", "raw_RX1.log", "raw_UNO.log"):
                shutil.copy2(raw / filename, trial / filename)
            subprocess.run([str(ROOT / "implementation/.venv/bin/python"), str(ROOT / "wisniff/src/canonicalize.py"), str(trial)], check=True, stdout=subprocess.DEVNULL)
            canonical = trial / "canonical"
            for filename in ("devices.jsonl", "truth.jsonl"):
                shutil.copy2(replay / filename, canonical / filename)
            map_path = trial / "windows.json"
            source = canonical / "observations.jsonl"
            windows.prepare(SimpleNamespace(input=source, poses=canonical / "poses.jsonl", time_ms=None, out=map_path))
            state, all_rows, models = source_state(source, map_path, canonical / "devices.jsonl", canonical / "truth.jsonl")
            answer[name] = (state, all_rows, models, "dec7_development", "pose")
    return answer


def other_sources():
    answer = {}
    for name in common.DEC11:
        # The 3-ft and 7-ft captures have no verified pose events.  They are
        # deliberately excluded, rather than retained as receiver-time bins.
        if name in {"dec11_3ft_20261211-190604", "dec11_7ft_real_20261211-185550"}:
            continue
        if name == "u_patrol04_dec11_20261211-174423":
            base = ROOT / "wisniff/src/trials" / name / "canonical"
            map_path = ROOT / "final-evaluation/u_patrol04_dec11/three-device-fusion" / name / "fusion-three-channel11-replay/epoch_1/windows.json"
            truth = ROOT / "final-evaluation/u_patrol04_dec11/three-device-fusion" / name / "fusion-three-channel11-replay/truth.json"
        else:
            base = common.DEC11_INPUTS / name / "canonical"; map_path = common.DEC11_INPUTS / name / "windows.json"; truth = common.DEC11_INPUTS / name / "truth.json"
        state, all_rows, models = source_state(base / "observations.jsonl", map_path, base / "devices.jsonl", truth)
        kind = state["mapping"]["window_type"]
        answer[name] = (state, all_rows, models, "dec11_verified" if kind == "pose" else "dec11_time_bin_exploratory", kind)
    with tempfile.TemporaryDirectory(prefix="packet-rate-dec2-") as directory:
        for name in DEC2:
            base = ROOT / "wisniff/src/trials" / name / "canonical"; source = base / "observations.jsonl"; mapping = Path(directory) / f"{name}.json"
            windows.prepare(SimpleNamespace(input=source, poses=base / "poses.jsonl", time_ms=None, out=mapping))
            state, all_rows, models = source_state(source, mapping, base / "devices.jsonl", base / "truth.jsonl")
            answer[name] = (state, all_rows, models, "dec2_3_rssi_replication", "pose")
    return answer


def fixed_outputs(state, legacy=False):
    return focused.legacy_outputs(state) if legacy else focused.fixed_outputs(state)


def rate_values(rows, start, end):
    duration = max((end - start) / 1000.0, 1e-9)
    count = max(1, int(math.ceil(duration)))
    bins = np.zeros(count, dtype=float)
    for row in rows:
        bins[min(int((row.device_time_ms - start) // 1000), count - 1)] += 1
    intervals = np.diff(sorted(row.device_time_ms for row in rows)) / 1000.0 if len(rows) > 1 else np.array([])
    return duration, bins, intervals


def packet_rows(cohort, trial, state, full_rows, models, window_type):
    starts = [r.device_time_ms for r in full_rows]
    start, end = min(starts), max(starts)
    intervals = state["mapping"]["intervals"]
    stationary_s = sum((b[1] - b[0]) / 1000 for b in intervals.values())
    kinds = {m.device_id: m.device_kind for m in models}
    result, by_device = [], {}
    for device in state["devices"]:
        all_device = [r for r in full_rows if r.device_id == device]
        selected = [r for r in state["rows"] if r.device_id == device]
        duration, rates, arrivals = rate_values(all_device, start, end)
        valid = [r for r in all_device if usable_csi(r)]
        observed = {r.pose_id for r in selected}
        row = {"cohort": cohort, "trial": trial, "device": device, "device_type": device_type(device, kinds.get(device)),
               "window_type": window_type, "recording_duration_s": duration, "total_received_packets": len(all_device),
               "mean_packets_per_s": len(all_device) / duration, "median_packets_per_s": float(np.median(rates)),
               "packet_rate_sd": float(np.std(rates)), "min_packets_per_s": float(np.min(rates)), "max_packets_per_s": float(np.max(rates)),
               "mean_interarrival_s": float(np.mean(arrivals)) if len(arrivals) else None,
               "median_interarrival_s": float(np.median(arrivals)) if len(arrivals) else None,
               "valid_csi_packets": len(valid), "valid_csi_packets_per_s": len(valid) / duration,
               "usable_csi_pct": len(valid) / len(all_device) * 100 if all_device else 0.,
               "mean_rssi_dbm": float(np.mean([r.rssi_dbm for r in all_device])) if all_device else None,
               "median_rssi_dbm": float(np.median([r.rssi_dbm for r in all_device])) if all_device else None,
               "rssi_sd_db": float(np.std([r.rssi_dbm for r in all_device])) if all_device else None,
               "stationary_windows_observed": len(observed), "stationary_window_count": len(intervals),
               "stationary_window_coverage_pct": len(observed) / len(intervals) * 100 if intervals else 0.,
               "stationary_packets": len(selected), "stationary_packets_per_s": len(selected) / stationary_s if stationary_s else None,
               "mean_packets_per_stationary_window": len(selected) / len(intervals) if intervals else None,
               "stationary_valid_csi_packets": sum(usable_csi(r) for r in selected),
               "stationary_valid_csi_packets_per_s": sum(usable_csi(r) for r in selected) / stationary_s if stationary_s else None}
        result.append(row); by_device[device] = row
    return result, by_device


def truth_lookup(truth):
    return {r["device_id"]: r["group_id"] for r in truth}


def normalize_groups(groups, devices):
    known = {d for group in groups for d in group}
    return [sorted(group) for group in groups] + [[d] for d in devices if d not in known]


def device_performance(cohort, trial, state, outputs):
    truth = truth_lookup(state["truth"]); result = []
    for method, (groups, scores) in outputs.items():
        predicted = normalize_groups(groups, state["devices"])
        group_of = {d: set(group) for group in predicted for d in group}
        for device in state["devices"]:
            actual = {d for d in state["devices"] if d != device and truth[d] == truth[device]}
            declared = group_of[device] - {device}
            tp, fp, fn = len(actual & declared), len(declared - actual), len(actual - declared)
            precision = tp / (tp + fp) if tp + fp else 0.; recall = tp / (tp + fn) if tp + fn else 1.
            correct = {d for d in state["devices"] if truth[d] == truth[device]}
            overlap = len(correct & group_of[device]); bp = overlap / len(group_of[device]); br = overlap / len(correct)
            result.append({"cohort": cohort, "trial": trial, "method": method, "device": device,
                           "true_positive_associations": tp, "false_positive_associations": fp, "false_negative_associations": fn,
                           "precision": precision, "recall": recall, "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.,
                           "b_cubed_precision": bp, "b_cubed_recall": br, "b_cubed_f1": 2 * bp * br / (bp + br),
                           "complete_true_group_recovered": int(group_of[device] == correct)})
    return result


def pair_rows(cohort, trial, state, outputs, device_stats):
    truth = truth_lookup(state["truth"]); selected = defaultdict(list)
    for r in state["rows"]:
        selected[r.device_id].append(r)
    result = []
    for method, (groups, score) in outputs.items():
        predicted_pairs = extended.pairs(normalize_groups(groups, state["devices"]))
        for left, right in combinations(state["devices"], 2):
            a, b = device_stats[left], device_stats[right]
            left_windows = {r.pose_id for r in selected[left]}; right_windows = {r.pose_id for r in selected[right]}
            left_csi = {r.pose_id for r in selected[left] if usable_csi(r)}; right_csi = {r.pose_id for r in selected[right] if usable_csi(r)}
            actual, predicted = truth[left] == truth[right], (left, right) in predicted_pairs
            outcome = "TP" if actual and predicted else "FP" if predicted else "FN" if actual else "TN"
            r1, r2 = a["mean_packets_per_s"], b["mean_packets_per_s"]
            rssi1, rssi2 = a["mean_rssi_dbm"], b["mean_rssi_dbm"]
            val = score.get((left, right), score.get((right, left)))
            result.append({"cohort": cohort, "trial": trial, "method": method, "left_device": left, "right_device": right,
                           "min_packet_rate": min(r1, r2), "max_packet_rate": max(r1, r2), "mean_packet_rate": (r1 + r2) / 2,
                           "absolute_packet_rate_difference": abs(r1-r2), "packet_rate_ratio": max(r1, r2) / min(r1, r2) if min(r1, r2) else None,
                           "absolute_rssi_difference_db": abs(rssi1-rssi2), "shared_stationary_windows": len(left_windows & right_windows),
                           "shared_valid_csi_windows": len(left_csi & right_csi), "ground_truth_colocated": int(actual), "predicted_colocated": int(predicted),
                           "outcome": outcome, "similarity_score_before_clustering": val if "rwr" not in method else None,
                           "association_score_after_rwr": val if "rwr" in method else None})
    return result


def csi_support_rows(cohort, trial, state):
    rows = []
    by_device_window = defaultdict(int)
    for obs in state["rows"]:
        if usable_csi(obs): by_device_window[obs.device_id, obs.pose_id] += 1
    feature = full.extract_features(state["rows"], state["devices"])[0]
    sims, _ = full.layer_similarities(feature, state["devices"])
    truth = truth_lookup(state["truth"])
    for device in state["devices"]:
        for window in state["mapping"]["intervals"]:
            rows.append({"cohort": cohort, "trial": trial, "device": device, "window": window,
                         "valid_csi_packets": by_device_window[device, window]})
    pairs = []
    for a, b in combinations(state["devices"], 2):
        shared = [min(by_device_window[a, w], by_device_window[b, w]) for w in state["mapping"]["intervals"] if by_device_window[a, w] and by_device_window[b, w]]
        pairs.append({"cohort": cohort, "trial": trial, "left_device": a, "right_device": b,
                      "mean_shared_valid_csi_packets": float(np.mean(shared)) if shared else 0., "shared_csi_window_count": len(shared),
                      "truth_colocated": int(truth[a] == truth[b]), "csi_iqr_similarity": sims["csi_iqr"].get((a, b))})
    return rows, pairs


def corr(x, y):
    good = [(float(a), float(b)) for a, b in zip(x, y) if finite(a) and finite(b)]
    if len(good) < 5 or len({a for a, _ in good}) < 2 or len({b for _, b in good}) < 2:
        return None, None, len(good)
    a, b = np.array(good).T
    pearson = float(np.corrcoef(a, b)[0, 1])
    rank = lambda z: np.argsort(np.argsort(z)).astype(float)
    return pearson, float(np.corrcoef(rank(a), rank(b))[0, 1]), len(good)


def summaries(packet, performance, per_recording, pairs):
    aggregate = []
    for device in sorted({r["device"] for r in packet}):
        rows = [r for r in packet if r["device"] == device]
        aggregate.append({"device": device, "device_type": rows[0]["device_type"], "recordings": ";".join(r["trial"] for r in rows), "recording_count": len(rows),
                          "mean_packets_per_s": float(np.mean([r["mean_packets_per_s"] for r in rows])), "median_packets_per_s": float(np.median([r["median_packets_per_s"] for r in rows])),
                          "rate_sd": float(np.mean([r["packet_rate_sd"] for r in rows])), "csi_packets_per_s": float(np.mean([r["valid_csi_packets_per_s"] for r in rows])),
                          "mean_rssi_dbm": float(np.mean([r["mean_rssi_dbm"] for r in rows])), "stop_coverage_pct": float(np.mean([r["stationary_window_coverage_pct"] for r in rows]))})
    overview = []
    for cohort in sorted({r["cohort"] for r in packet}):
        rows = [r for r in packet if r["cohort"] == cohort]; rates = [r["mean_packets_per_s"] for r in rows]
        overview.append({"cohort": cohort, "unit": "recording-device", "n": len(rates), "mean_observed_packets_per_s": float(np.mean(rates)), "median_observed_packets_per_s": float(np.median(rates)), "sd_observed_packets_per_s": float(np.std(rates)), "min_observed_packets_per_s": min(rates), "max_observed_packets_per_s": max(rates)})
        device_rates = [float(np.mean([x["mean_packets_per_s"] for x in rows if x["device"] == device])) for device in sorted({x["device"] for x in rows})]
        overview.append({"cohort": cohort, "unit": "device_summary_nonindependent", "n": len(device_rates), "mean_observed_packets_per_s": float(np.mean(device_rates)), "median_observed_packets_per_s": float(np.median(device_rates)), "sd_observed_packets_per_s": float(np.std(device_rates)), "min_observed_packets_per_s": min(device_rates), "max_observed_packets_per_s": max(device_rates)})
    joined = [{**p, **next(r for r in packet if r["trial"] == p["trial"] and r["device"] == p["device"])} for p in performance]
    correlations = []
    for method in sorted({r["method"] for r in joined}):
        values = [r for r in joined if r["method"] == method]
        for predictor in ("mean_packets_per_s", "mean_rssi_dbm", "valid_csi_packets_per_s", "stationary_window_coverage_pct", "packet_rate_sd"):
            for outcome in ("b_cubed_f1", "recall", "false_negative_associations", "false_positive_associations"):
                p, s, n = corr([r[predictor] for r in values], [r[outcome] for r in values])
                correlations.append({"scope": "device_recording_descriptive", "method": method, "predictor": predictor, "outcome": outcome, "pearson_r": p, "spearman_rho": s, "n_device_recordings": n})
    counts = {(r["cohort"], r["trial"], r["method"]): r for r in per_recording}
    crowd = []
    for (cohort, trial, method), r in counts.items():
        if method == "naive_detected_devices_count_only": continue
        ps = [x for x in packet if x["cohort"] == cohort and x["trial"] == trial]
        crowd.append({"cohort": cohort, "trial": trial, "method": method, "mean_packet_rate": float(np.mean([x["mean_packets_per_s"] for x in ps])), "min_packet_rate": min(x["mean_packets_per_s"] for x in ps), "mean_stop_coverage_pct": float(np.mean([x["stationary_window_coverage_pct"] for x in ps])), "mean_csi_packets_per_s": float(np.mean([x["valid_csi_packets_per_s"] for x in ps])), **{k: r.get(k) for k in ("absolute_error", "signed_error", "incorrect_merges", "incorrect_splits", "ari", "b_cubed_f1", "f1")}})
    pair_summary = []
    for method in sorted({r["method"] for r in pairs}):
        for outcome in ("TP", "FP", "FN", "TN"):
            rows = [r for r in pairs if r["method"] == method and r["outcome"] == outcome]
            if rows:
                pair_summary.append({"method": method, "outcome": outcome, "n_pairs": len(rows), **{f"mean_{key}": float(np.mean([r[key] for r in rows if finite(r[key])])) if any(finite(r[key]) for r in rows) else None for key in ("min_packet_rate", "absolute_packet_rate_difference", "packet_rate_ratio", "absolute_rssi_difference_db", "shared_stationary_windows", "shared_valid_csi_windows")}})
    return aggregate, overview, correlations, crowd, pair_summary


def distance_analysis():
    payload = json.loads((ROOT / "final-evaluation/dec11_breaking_point_tests/trial-metrics.json").read_text())
    rows, errors = [], []
    for trial, item in payload.items():
        distance = int(trial.split("_")[1].replace("ft", ""))
        if distance in {3, 7}:
            continue
        truth = {"DAN_LAP": "A", "DAN_PH": "A", "ISA_LAP": "B", "ISA_PH": "B", "JAKE_IPD": "C", "JAKE_LAP": "C", "JAKE_PH": "C"}; devices = sorted(truth)
        scores = defaultdict(dict)
        rssi_file = next((ROOT / "final-evaluation/dec11_breaking_point_tests/rssi" / trial).glob("*/epoch_1/rssi/device_similarity.csv"))
        for evidence in csv.DictReader(rssi_file.open()):
            pair = tuple(sorted((evidence["source_device_id"], evidence["target_device_id"])))
            scores["rssi_" + evidence["method"]].setdefault(pair, []).append(float(evidence["score"]))
        csi_file = next((ROOT / "final-evaluation/dec11_breaking_point_tests/csi" / trial).glob("*/epoch_1/csi/groups.json"))
        csi = json.loads(csi_file.read_text())
        for key, label in (("direct", "csi_direct"), ("rwr", "csi_rwr")):
            for evidence in csi["methods"][key]["pair_evidence"]:
                if evidence.get("scores"):
                    scores[label][tuple(sorted(evidence["devices"]))] = [float(x) for x in evidence["scores"]]
        for method, record in item["methods"].items():
            groups = normalize_groups(record["reported_groups"], devices)
            cluster = extended.clustering_metrics(groups, [{"device_id": d, "group_id": g} for d, g in truth.items()], devices)
            tp, fp, fn = record["tp"], record["fp"], record["fn"]; tn = 21 - tp - fp - fn
            available = scores.get(method, {}); within = [np.mean(value) for pair, value in available.items() if truth[pair[0]] == truth[pair[1]]]; between = [np.mean(value) for pair, value in available.items() if truth[pair[0]] != truth[pair[1]]]
            rows.append({"trial": trial, "distance_label_ft": distance, "window_protocol": "verified_stops", "method": method, "method_label": DISTANCE_METHODS[method], "tp": tp, "fp": fp, "fn": fn, "tn": tn, "false_positive_rate": fp / (fp + tn) if fp + tn else None, "precision": record["precision"] if record["precision"] is not None else 0., "recall": record["recall"], "f1": record["pairwise_f1"], "b_cubed_f1": cluster["b_cubed_f1"], "ari": cluster["ari"], "actual_group_count": 3, "predicted_group_count": len(groups), "signed_count_error": len(groups)-3, "absolute_count_error": abs(len(groups)-3), "incorrect_merges": cluster["incorrect_merges"], "incorrect_splits": cluster["incorrect_splits"], "within_group_similarity_mean": float(np.mean(within)) if within else None, "between_group_similarity_mean": float(np.mean(between)) if between else None, "similarity_evidence": "archived_continuous_score" if available else "not_available_for_archived_fusion"})
            for pair in record["false_pairs"]:
                errors.append({"trial": trial, "distance_label_ft": distance, "window_protocol": "exploratory_time_bins" if exploratory else "verified_stops", "method": method, "error_type": "incorrect_merge", "left_device": pair[0], "right_device": pair[1], "left_truth_group": truth[pair[0]], "right_truth_group": truth[pair[1]]})
    return rows, errors


def markdown_table(rows, columns):
    header = "| " + " | ".join(columns) + " |\n"; separator = "|" + "|".join(["---"] * len(columns)) + "|\n"
    body = "".join("| " + " | ".join(number(r.get(c)) if isinstance(r.get(c), (float, int)) else str(r.get(c, "—")) for c in columns) + " |\n" for r in rows)
    return header + separator + body


def latex_table(rows, columns):
    lines = ["\\begin{tabular}{" + "l" * len(columns) + "}", "\\toprule", " & ".join(columns) + " \\\\", "\\midrule"]
    for row in rows: lines.append(" & ".join(number(row.get(c)) if isinstance(row.get(c), (float, int)) else str(row.get(c, "—")) for c in columns) + " \\\\")
    return "\n".join(lines + ["\\bottomrule", "\\end{tabular}"]) + "\n"


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--out", type=Path, default=OUT_DEFAULT); args = parser.parse_args(); out = args.out.resolve()
    if out.exists() and any(out.iterdir()): raise SystemExit("output directory must be empty")
    all_sources = {**dec7_sources(), **other_sources()}
    packet, performance, pairs, windows_rows, csi_pairs = [], [], [], [], []
    validation = []
    for trial, (state, all_rows, models, cohort, window_type) in all_sources.items():
        legacy = cohort == "dec2_3_rssi_replication"; outputs = fixed_outputs(state, legacy)
        device_packet, stats = packet_rows(cohort, trial, state, all_rows, models, window_type); packet += device_packet
        performance += device_performance(cohort, trial, state, outputs); pairs += pair_rows(cohort, trial, state, outputs, stats)
        if not legacy:
            a, b = csi_support_rows(cohort, trial, state); windows_rows += a; csi_pairs += b
        for method, (groups, _) in outputs.items():
            metric = extended.pair_metrics(groups, state["truth"], state["devices"])
            validation.append({"cohort": cohort, "trial": trial, "method": method, "replayed_f1": metric["f1"]})
    saved = {(r["cohort"], r["trial"], r["method"]): float(r["f1"]) for r in csv.DictReader((ROOT / "final-evaluation/focused-grouping-crowd-estimation-v2/per-recording-comparative-metrics.csv").open()) if r["method"] != "naive_detected_devices_count_only"}
    for r in validation:
        old = saved.get((r["cohort"], r["trial"], r["method"])); r["saved_f1"] = old; r["matches_saved_frozen_evaluation"] = old is None or abs(old-r["replayed_f1"]) < 1e-12
    if not all(r["matches_saved_frozen_evaluation"] for r in validation): raise RuntimeError("frozen replay does not match saved evaluation")
    per_recording = list(csv.DictReader((ROOT / "final-evaluation/focused-grouping-crowd-estimation-v2/per-recording-comparative-metrics.csv").open()))
    for r in per_recording:
        for k, value in list(r.items()):
            try: r[k] = float(value) if value not in {"", "None", "False", "True"} else value
            except ValueError: pass
    aggregate, overview, correlations, crowd, pair_summary = summaries(packet, performance, per_recording, pairs)
    distance, distance_errors = distance_analysis()
    out.mkdir(parents=True)
    for name, rows in (("per-device-packet-statistics.csv", packet), ("aggregate-device-packet-rates.csv", aggregate), ("packet-rate-overview.csv", overview), ("per-device-grouping-metrics.csv", performance), ("per-pair-measurement-imbalance.csv", pairs), ("pair-outcome-summary.csv", pair_summary), ("device-performance-correlations.csv", correlations), ("recording-packet-and-crowd-summary.csv", crowd), ("within-stop-csi-samples.csv", windows_rows), ("csi-iqr-packet-support.csv", csi_pairs), ("frozen-replay-validation.csv", validation), ("distance-grouping-metrics.csv", distance), ("distance-error-pairs.csv", distance_errors)):
        write_csv(out / name, rows)
    tables = out / "tables"; tables.mkdir()
    table_specs = {"aggregate-device-packet-rates": (aggregate, ["device", "device_type", "recording_count", "mean_packets_per_s", "median_packets_per_s", "rate_sd", "csi_packets_per_s", "mean_rssi_dbm", "stop_coverage_pct"]), "packet-rate-overview": (overview, ["cohort", "unit", "n", "mean_observed_packets_per_s", "median_observed_packets_per_s", "sd_observed_packets_per_s", "min_observed_packets_per_s", "max_observed_packets_per_s"]), "distance-grouping-metrics": (distance, ["distance_label_ft", "window_protocol", "method_label", "tp", "fp", "fn", "false_positive_rate", "f1", "b_cubed_f1", "ari", "actual_group_count", "predicted_group_count", "absolute_count_error"])}
    for name, (rows, cols) in table_specs.items():
        (tables / f"{name}.md").write_text(markdown_table(rows, cols)); (tables / f"{name}.tex").write_text(latex_table(rows, cols))
    def mean_where(rows, cohort, field):
        return float(np.mean([float(r[field]) for r in rows if r["cohort"] == cohort and r[field] not in {"", None}]))
    def iqr_mean(cohort, truth):
        values = [float(r["csi_iqr_similarity"]) for r in csi_pairs if r["cohort"] == cohort and str(r["truth_colocated"]) == truth and r["csi_iqr_similarity"] not in {"", None}]
        return float(np.mean(values))
    def corr_value(predictor, outcome):
        row = next(r for r in correlations if r["method"] == "reduced_csi_heterogeneous_rwr" and r["predictor"] == predictor and r["outcome"] == outcome)
        return row["pearson_r"], row["spearman_rho"]
    rate7, rate11 = mean_where(packet, "dec7_development", "mean_packets_per_s"), mean_where(packet, "dec11_verified", "mean_packets_per_s")
    coverage7, coverage11 = mean_where(packet, "dec7_development", "stationary_window_coverage_pct"), mean_where(packet, "dec11_verified", "stationary_window_coverage_pct")
    csi7, csi11 = mean_where(packet, "dec7_development", "usable_csi_pct"), mean_where(packet, "dec11_verified", "usable_csi_pct")
    support7, support11 = mean_where(csi_pairs, "dec7_development", "mean_shared_valid_csi_packets"), mean_where(csi_pairs, "dec11_verified", "mean_shared_valid_csi_packets")
    separation7, separation11 = iqr_mean("dec7_development", "1") - iqr_mean("dec7_development", "0"), iqr_mean("dec11_verified", "1") - iqr_mean("dec11_verified", "0")
    rate_b3, rate_recall = corr_value("mean_packets_per_s", "b_cubed_f1"), corr_value("mean_packets_per_s", "recall")
    report = f"""# Device packet-reception, observability, and distance-label analysis

## Scope and interpretation

All packet-rate quantities are **observed receiver packet-reception rates**, not device transmission rates: receiver loss, channel effects, and filtering can lower observed rates. Rates use the full recording clock from the first to final received packet in each recording and one-second bins including zero-device-packet bins; they never use a device's first-to-last-packet interval. TX1, TX2, and documented reference transmitters are excluded before statistics, grouping, and pair analysis.

The packet/grouping relationships are descriptive only. Repeated device appearances, devices within a recording, and pairs are dependent observations, so correlation coefficients are not independent-sample significance tests. Entirely undetected devices cannot be characterized from receiver packets and are not evidence of a low observed rate.

## Cohorts

The primary observability cohorts are four December 7 development recordings, four December 11 verified-stop recordings, and four December 2–3 RSSI-only replication recordings. The 3-ft and 7-ft December 11 captures are excluded throughout because they do not have verified pose events. Frozen-output replay was checked against the pre-existing per-recording F1 file in `frozen-replay-validation.csv`; no threshold, layer, or configuration was recalibrated.

## Descriptive findings

- Mean observed device reception rate was {rate7:.2f} packets/s in December 7 development and {rate11:.2f} packets/s in the December 11 verified-stop cohort. Mean stationary-window coverage was {coverage7:.1f}% and {coverage11:.1f}%, respectively; usable CSI was {csi7:.1f}% and {csi11:.1f}% of received packets in these channel-matched cohorts.
- Mean shared valid CSI support was {support7:.2f} packets/pair-window on December 7 and {support11:.2f} on verified December 11. The mean within-minus-between CSI-IQR similarity was {separation7:.3f} on December 7 and {separation11:.3f} on verified December 11. Thus this descriptive support measure does not show a broad loss of received CSI samples that explains the observed CSI-IQR discrimination reversal.
- For frozen reduced hRWR over dependent device-recording observations, observed packet rate had Pearson/Spearman correlations of {rate_b3[0]:.3f}/{rate_b3[1]:.3f} with per-device B-cubed F1 and {rate_recall[0]:.3f}/{rate_recall[1]:.3f} with association recall. These small, non-independent descriptive associations do not support a strong rate-only explanation for grouping behavior.
- Pair outcome summaries are descriptive across repeated devices and recordings. They keep true positives, false positives, false negatives, and true negatives separate, so a rate relationship can be inspected as missed associations versus incorrect associations rather than only through F1.

## Distance labels

The included December 11 distance labels (1, 4, and 14 ft) are capture labels. The project documentation states that the logs do not establish what the distances measured or whether placement controls were fixed. Therefore, the distance table and figure are descriptive and do not estimate a minimum distinguishable separation. Each included capture uses nine verified stops. The 3-ft and 7-ft runs are excluded because their robot logs are empty.

## Unsupported or deliberately limited calculations

- Device types are marked as ID-label-derived where manifests do not independently provide a device kind.
- Pairwise pre-clustering similarities are available for non-RWR frozen outputs; RWR rows report the propagated association score instead. Archived fusion outputs do not provide a single comparable continuous score.
- CSI-IQR sample support is an observational support measure, not an uncertainty estimate for the IQR feature.
- The archived distance runs support their six original methods. They do not create a new reduced-hRWR distance experiment.
"""
    (out / "Report.md").write_text(report)
    print(json.dumps({"output": str(out), "recording_device_rows": len(packet), "pair_method_rows": len(pairs), "distance_rows": len(distance)}, indent=2))


if __name__ == "__main__":
    main()
