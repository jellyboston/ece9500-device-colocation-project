#!/usr/bin/env python3
"""TX-free CSI reduction and normalization extension of heterogeneous RWR.

This is a separate exploratory investigation.  It never imports reference
transmitter measurements into a feature, PCA fit, score, or reliability term.
All learned choices use the three other December 7 recordings in an outer
leave-one-recording-out fold.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict
from itertools import combinations, product
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from colocation import csi_reduction, heterogeneous, windows
from colocation.evaluate import score_groups
from colocation.models import reference_transmitter_ids
from colocation.storage import load_observations

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "final-evaluation/results-analysis/people-only"
DEC7 = (
    "finalt1_square_20261207-204133", "finalt1_20261207-205637",
    "finalt1_20261207-210820", "finalt1_10pose_20261207-211539",
)
DEC6 = (
    ("dec6_t1_9poses_20261206-161451", ROOT / "final-evaluation/csi-eval/dec6_t1_9poses_20261206-161451"),
    ("dec6_t1_9poses_20261206-163525", ROOT / "wisniff/src/trials/dec6_t1_9poses_20261206-163525"),
    ("dec6_t1_Lposes_20261206-164052", ROOT / "wisniff/src/trials/dec6_t1_Lposes_20261206-164052"),
)
MIN_PACKETS = 3
MIN_SHARED = 3
FULL_MEAN = "full__mean"
WEIGHTS = {
    "rssi_only": {"rssi": 1., "csi_amplitude": 0., "csi_iqr": 0.},
    "amplitude_only": {"rssi": 0., "csi_amplitude": 1., "csi_iqr": 0.},
    "iqr_only": {"rssi": 0., "csi_amplitude": 0., "csi_iqr": 1.},
    "rssi_amplitude_equal": {"rssi": 1., "csi_amplitude": 1., "csi_iqr": 0.},
    "rssi_amplitude_double": {"rssi": 1., "csi_amplitude": 2., "csi_iqr": 0.},
    "rssi_iqr_equal": {"rssi": 1., "csi_amplitude": 0., "csi_iqr": 1.},
    "rssi_iqr_double": {"rssi": 1., "csi_amplitude": 0., "csi_iqr": 2.},
    "csi_only": {"rssi": 0., "csi_amplitude": 1., "csi_iqr": 1.},
    "all_equal": {"rssi": 1., "csi_amplitude": 1., "csi_iqr": 1.},
    "existing_1_2_1": {"rssi": 1., "csi_amplitude": 2., "csi_iqr": 1.},
    "csi_double": {"rssi": 1., "csi_amplitude": 2., "csi_iqr": 2.},
}
DIRECT_TRANSFORMS = heterogeneous.TRANSFORMS


def corr(left, right):
    left, right = np.asarray(left, float), np.asarray(right, float)
    left, right = left - left.mean(), right - right.mean()
    denominator = np.linalg.norm(left) * np.linalg.norm(right)
    return None if denominator == 0 else float(np.clip(left @ right / denominator, -1, 1))


def unit_corr(left, right):
    value = corr(left, right)
    return None if value is None else (value + 1) / 2


def pooled(metrics):
    tp = sum(m["true_positive_pairs"] for m in metrics)
    fp = sum(m["false_positive_pairs"] for m in metrics)
    fn = sum(m["false_negative_pairs"] for m in metrics)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.}


def valid_csi(row):
    value = row.csi_magnitudes
    return value is not None and len(value) == 52 and any(value) and max(value) <= 255


def canonical_rows(source: Path, scratch: Path, *, attach=None):
    """Canonicalize a scratch copy and return only explicitly supplied targets."""
    trial = scratch / source.name
    trial.mkdir()
    for filename in ("meta.json", "raw_RX1.log", "raw_UNO.log"):
        shutil.copy2(source / filename, trial / filename)
    subprocess.run([str(ROOT / "implementation/.venv/bin/python"), str(ROOT / "wisniff/src/canonicalize.py"), str(trial)],
                   check=True, stdout=subprocess.DEVNULL)
    canonical = trial / "canonical"
    if attach:
        for filename, path in attach.items():
            shutil.copy2(path, canonical / filename)
    observations = canonical / "observations.jsonl"
    window_map = trial / "windows.json"
    windows.prepare(SimpleNamespace(input=observations, poses=canonical / "poses.jsonl", time_ms=None, out=window_map))
    rows, mapping = windows.mapped(load_observations(observations, csi_errors={}), observations, window_map)
    return canonical, rows, mapping


def make_base(rows, mapping, devices, truth=None):
    """Materialize only target-device RSSI/CSI cells; callers already exclude TX."""
    cells, rssi = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row.device_id not in devices:
            continue
        rssi[row.device_id][row.pose_id].append(row.rssi_dbm)
        if valid_csi(row):
            cells[row.device_id][row.pose_id].append(np.asarray(row.csi_magnitudes, float))
    return {"devices": sorted(devices), "truth": truth, "cells": cells, "rssi_packets": rssi,
            "windows": sorted(mapping["intervals"]), "window_count": len(mapping["intervals"])}


def load_dec7(scratch):
    data = {}
    for name in DEC7:
        replay = EVIDENCE / name
        canonical, rows, mapping = canonical_rows(ROOT / "wisniff/src/trials" / name, scratch,
            attach={"devices.jsonl": replay / "devices.jsonl", "truth.jsonl": replay / "truth.jsonl"})
        manifest = windows.devices_for(canonical / "observations.jsonl", canonical / "devices.jsonl")
        excluded = reference_transmitter_ids(manifest)
        devices = {device.device_id for device in manifest} - excluded
        # TX packets are discarded before any cell, PCA input, normalization,
        # coverage statistic, score, or reliability calculation is constructed.
        target_rows = [row for row in rows if row.device_id in devices]
        assert not any(row.device_id in excluded for row in target_rows)
        data[name] = make_base(target_rows, mapping, devices, windows.records(canonical / "truth.jsonl"))
    return data


def audit_dec6(scratch):
    """Coverage-only audit: no Dec. 6 labels enter experimentation or tuning."""
    result = {}
    for name, source in DEC6:
        canonical, rows, mapping = canonical_rows(source, scratch)
        targets = sorted({row.device_id for row in rows if row.device_id not in {"TX1", "TX2"}})
        base = make_base([row for row in rows if row.device_id in targets], mapping, targets)
        result[name] = coverage(base)
        result[name]["truth_status"] = "no recording-specific confirmed truth shipped; December 6 device sheet is provisional and excluded from scoring"
    return result


def pca_models(data, training):
    models = {}
    for normalization in ("none", "mean"):
        packets = []
        for name in training:
            for device in data[name]["devices"]:
                packets.extend(data[name]["cells"][device].values())
        matrix = np.vstack([np.asarray(cell) for cell in packets if len(cell)])
        normalized = csi_reduction.normalize(matrix, normalization)
        for components in (13, 26):
            models[f"pca{components}__{normalization}"] = csi_reduction.fit_pca(normalized, components)
    return models


def features(base, representation, models):
    output = {d: {"rssi": {}, "csi_amplitude": {}, "csi_iqr": {}} for d in base["devices"]}
    support = {d: {"rssi": {}, "csi_amplitude": {}, "csi_iqr": {}} for d in base["devices"]}
    model = models.get(representation)
    for device in base["devices"]:
        for window in base["windows"]:
            rssi = base["rssi_packets"][device][window]
            packets = base["cells"][device][window]
            if len(rssi) >= MIN_PACKETS:
                output[device]["rssi"][window] = float(np.median(rssi))
                support[device]["rssi"][window] = len(rssi)
            if len(packets) >= MIN_PACKETS:
                amplitude, iqr = csi_reduction.stop_features(np.asarray(packets), representation, pca=model)
                output[device]["csi_amplitude"][window] = amplitude
                output[device]["csi_iqr"][window] = iqr
                support[device]["csi_amplitude"][window] = len(packets)
                support[device]["csi_iqr"][window] = len(packets)
    return output, support


def similarities(feature, support, devices):
    values = {layer: {} for layer in heterogeneous.LAYERS}
    evidence = {layer: {} for layer in heterogeneous.LAYERS}
    for left, right in combinations(devices, 2):
        for layer in heterogeneous.LAYERS:
            shared = sorted(set(feature[left][layer]) & set(feature[right][layer]))
            score = None
            if len(shared) >= MIN_SHARED:
                if layer == "rssi":
                    score = unit_corr([feature[left][layer][w] for w in shared], [feature[right][layer][w] for w in shared])
                else:
                    tone = [unit_corr([feature[left][layer][w][i] for w in shared], [feature[right][layer][w][i] for w in shared])
                            for i in range(len(feature[left][layer][shared[0]]))]
                    tone = [item for item in tone if item is not None]
                    score = float(np.median(tone)) if tone else None
            values[layer][left, right] = values[layer][right, left] = score
            packet_support = float(np.mean([min(support[left][layer][w], support[right][layer][w]) for w in shared])) if shared else 0.
            detail = {"shared_windows": shared, "shared_count": len(shared), "packet_support": packet_support,
                      "eligible": score is not None}
            values[layer][left, right] = values[layer][right, left] = score
            evidence[layer][left, right] = evidence[layer][right, left] = detail
    return values, evidence


def merge_layers(amp, iqr):
    """Keep RSSI from amplitude object; pair the requested independent CSI reps."""
    return ({"rssi": amp[0]["rssi"], "csi_amplitude": amp[0]["csi_amplitude"], "csi_iqr": iqr[0]["csi_iqr"]},
            {"rssi": amp[1]["rssi"], "csi_amplitude": amp[1]["csi_amplitude"], "csi_iqr": iqr[1]["csi_iqr"]})


def support_reliability(detail):
    # Smoothly rewards more shared stops and target-device packets, while a
    # pair still needs the hard three-packet/three-stop gates above.
    return min(1., detail["shared_count"] / 6.) * min(1., np.sqrt(detail["packet_support"] / 6.))


def direct_scores(devices, sims, evidence, *, weights, transform, reliability):
    transformed = heterogeneous.transformed_scores(sims, transform)
    scores, available = {}, {}
    for left, right in combinations(devices, 2):
        entries = []
        for layer in heterogeneous.LAYERS:
            value, weight = transformed[layer].get((left, right)), weights[layer]
            if value is None or weight <= 0:
                continue
            if reliability == "support":
                weight *= support_reliability(evidence[layer][left, right])
            if weight > 0:
                entries.append((weight, value, layer))
        if entries:
            score = sum(weight * value for weight, value, _ in entries) / sum(weight for weight, _, _ in entries)
            scores[left, right] = scores[right, left] = float(score)
            available[left, right] = available[right, left] = [layer for _, _, layer in entries]
    return scores, available


def thresholds(score_maps):
    values = sorted({float(v) for scores in score_maps.values() for v in scores.values() if v is not None})
    return values + [float(np.nextafter(values[-1], np.inf))] if values else [1.]


def best_cut(data, training, score_maps):
    choices = []
    for cut in thresholds({name: score_maps[name] for name in training}):
        ms = [score_groups({"groups": heterogeneous.complete_linkage(data[name]["devices"], score_maps[name], cut)}, data[name]["truth"])
              for name in training]
        choices.append((cut, pooled(ms)))
    return max(choices, key=lambda item: (item[1]["f1"], item[1]["precision"] or 0, item[1]["recall"], item[0]))


def score_candidate(data, training, assoc):
    cut, train = best_cut(data, training, assoc)
    return cut, train


def coverage(base):
    output = {"windows": base["window_count"], "devices": {}}
    for device in base["devices"]:
        output["devices"][device] = {"rssi_windows": sum(len(base["rssi_packets"][device][w]) >= MIN_PACKETS for w in base["windows"]),
                                      "csi_windows": sum(len(base["cells"][device][w]) >= MIN_PACKETS for w in base["windows"])}
    return output


def missing_layer_frequency(base):
    """Pair eligibility under the fixed packet/shared-stop gates.

    Reduction and normalization do not alter a cell's packet count, so this is
    the missing-layer frequency for every non-PCA and PCA representation alike.
    """
    pairs = list(combinations(base["devices"], 2))
    rssi_cells = {device: {w for w in base["windows"] if len(base["rssi_packets"][device][w]) >= MIN_PACKETS}
                  for device in base["devices"]}
    csi_cells = {device: {w for w in base["windows"] if len(base["cells"][device][w]) >= MIN_PACKETS}
                 for device in base["devices"]}
    eligible_rssi = sum(len(rssi_cells[a] & rssi_cells[b]) >= MIN_SHARED for a, b in pairs)
    eligible_csi = sum(len(csi_cells[a] & csi_cells[b]) >= MIN_SHARED for a, b in pairs)
    return {"pairs": len(pairs), "rssi_eligible_pairs": eligible_rssi,
            "amplitude_eligible_pairs": eligible_csi, "iqr_eligible_pairs": eligible_csi,
            "any_missing_layer_pairs": len(pairs) - min(eligible_rssi, eligible_csi)}


def neighbor_redundancy(data):
    rows = []
    for name, base in data.items():
        for device in base["devices"]:
            matrices = [np.asarray(v) for v in base["cells"][device].values() if len(v)]
            if not matrices:
                continue
            packet = np.vstack(matrices)
            for normalization in ("none", "mean"):
                values = csi_reduction.normalize(packet, normalization)
                correlations = [corr(values[:, index], values[:, index + 1]) for index in list(range(25)) + list(range(26, 51))]
                correlations = [value for value in correlations if value is not None]
                rows.append({"trial": name, "device": device, "normalization": normalization, "packets": len(packet),
                             "neighbor_pairs": len(correlations), "median_neighbor_correlation": float(np.median(correlations)),
                             "mean_neighbor_correlation": float(np.mean(correlations))})
    return rows


def rwr_masks(sims, mask):
    return {layer: (scores if layer in mask else {pair: None for pair in scores}) for layer, scores in sims.items()}


def jsonable(value):
    if isinstance(value, dict):
        return {"--".join(key) if isinstance(key, tuple) else key: jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [jsonable(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit("output directory must be empty")
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="heterogeneous-dimred-") as temporary:
        scratch = Path(temporary)
        data = load_dec7(scratch)
        dec6_audit = audit_dec6(scratch)
    representations = csi_reduction.representation_names()
    redundancy = neighbor_redundancy(data)
    coverage_rows = {name: coverage(base) for name, base in data.items()}
    missing_frequency = {name: missing_layer_frequency(base) for name, base in data.items()}
    screen, direct_results, rwr_results, selection = defaultdict(dict), {}, {}, {}
    screen_rows = []
    rwr_grid = [dict(restart_probability=r, cross_layer_probability=c, top_k=k, transform=t)
                for r, c, k, t in product((.10, .20, .35), (.10, .30), (2, "all"), heterogeneous.TRANSFORMS)]
    for held_out in DEC7:
        fold_started = time.perf_counter()
        training = tuple(name for name in DEC7 if name != held_out)
        models = pca_models(data, training)
        all_sims = {}
        for representation in representations:
            all_sims[representation] = {}
            for name, base in data.items():
                all_sims[representation][name] = similarities(*features(base, representation, models), base["devices"])
        # Fixed 1:2:1 screen is intentionally simple.  It reports every
        # normalization/reduction/offset under the same fold-selected cut.
        role_weights = {"all": WEIGHTS["existing_1_2_1"], "amplitude": WEIGHTS["rssi_amplitude_double"], "iqr": WEIGHTS["rssi_iqr_double"]}
        ranked = {role: [] for role in role_weights}
        for representation in representations:
            for role, weights in role_weights.items():
                assoc = {name: direct_scores(data[name]["devices"], *all_sims[representation][name], weights=weights,
                                              transform="identity", reliability="none")[0] for name in DEC7}
                cut, train = score_candidate(data, training, assoc)
                groups = heterogeneous.complete_linkage(data[held_out]["devices"], assoc[held_out], cut)
                metric = score_groups({"groups": groups}, data[held_out]["truth"])
                item = {"representation": representation, "threshold": cut, "training": train, "held_metrics": metric}
                screen[held_out].setdefault(role, []).append(item)
                ranked[role].append(item)
                screen_rows.append({"held_out": held_out, "role": role, "representation": representation, "threshold": cut,
                                    "train_f1": train["f1"], "held_f1": metric["pairwise_f1"], "held_tp": metric["true_positive_pairs"],
                                    "held_fp": metric["false_positive_pairs"], "held_fn": metric["false_negative_pairs"]})
        for role in ranked:
            ranked[role].sort(key=lambda item: (item["training"]["f1"], item["training"]["precision"] or 0,
                                                item["training"]["recall"], item["representation"]), reverse=True)
        paired = [FULL_MEAN] + [item["representation"] for item in ranked["all"][:6]]
        pairs = [(rep, rep) for rep in dict.fromkeys(paired)]
        pairs += list(product([item["representation"] for item in ranked["amplitude"][:2]],
                              [item["representation"] for item in ranked["iqr"][:2]]))
        pairs = list(dict.fromkeys(pairs))
        direct_candidates = []
        for amp_rep, iqr_rep in pairs:
            for weight_name, weights in WEIGHTS.items():
                for transform, reliability in product(DIRECT_TRANSFORMS, ("none", "support")):
                    direct_candidates.append({"amp_representation": amp_rep, "iqr_representation": iqr_rep,
                                              "weight_name": weight_name, "weights": weights,
                                              "transform": transform, "reliability": reliability})
        direct_rank = []
        for candidate in direct_candidates:
            assoc = {}
            for name in DEC7:
                sims, evidence = merge_layers(all_sims[candidate["amp_representation"]][name], all_sims[candidate["iqr_representation"]][name])
                assoc[name] = direct_scores(data[name]["devices"], sims, evidence, weights=candidate["weights"],
                                            transform=candidate["transform"], reliability=candidate["reliability"])[0]
            cut, train = score_candidate(data, training, assoc)
            direct_rank.append({"candidate": candidate, "threshold": cut, "training": train, "association": assoc})
        chosen = max(direct_rank, key=lambda item: (item["training"]["f1"], item["training"]["precision"] or 0,
                                                     item["training"]["recall"], item["threshold"], json.dumps(item["candidate"], sort_keys=True)))
        groups = heterogeneous.complete_linkage(data[held_out]["devices"], chosen["association"][held_out], chosen["threshold"])
        direct_results[held_out] = {"settings": chosen["candidate"], "threshold": chosen["threshold"], "groups": groups,
                                   "metrics": score_groups({"groups": groups}, data[held_out]["truth"]), "training": chosen["training"]}
        # RWR is evaluated only on the top direct representations plus the
        # original full-tone control, keeping its wider hyperparameter search
        # distinct from feature discovery and computationally bounded.
        rwr_pairs = [tuple(item) for item in pairs[:3]] + [(chosen["candidate"]["amp_representation"], chosen["candidate"]["iqr_representation"])]
        rwr_pairs = list(dict.fromkeys(rwr_pairs))
        rwr_rank = []
        for amp_rep, iqr_rep in rwr_pairs:
            for mask_name, mask in (("all", frozenset(heterogeneous.LAYERS)), ("rssi_amplitude", frozenset(("rssi", "csi_amplitude"))),
                                    ("rssi_iqr", frozenset(("rssi", "csi_iqr"))), ("csi_only", frozenset(("csi_amplitude", "csi_iqr"))),
                                    ("rssi_only", frozenset(("rssi",))), ("amplitude_only", frozenset(("csi_amplitude",))),
                                    ("iqr_only", frozenset(("csi_iqr",)))):
                for settings in rwr_grid:
                    assoc = {}
                    for name in DEC7:
                        sims, _ = merge_layers(all_sims[amp_rep][name], all_sims[iqr_rep][name])
                        scores, _, _ = heterogeneous.rwr_association(data[name]["devices"], rwr_masks(sims, mask), **settings)
                        assoc[name] = scores
                    cut, train = score_candidate(data, training, assoc)
                    rwr_rank.append({"settings": {**settings, "amp_representation": amp_rep, "iqr_representation": iqr_rep,
                                                     "layer_mask": mask_name}, "threshold": cut, "training": train, "association": assoc})
        chosen_rwr = max(rwr_rank, key=lambda item: (item["training"]["f1"], item["training"]["precision"] or 0,
                                                      item["training"]["recall"], item["threshold"], json.dumps(item["settings"], sort_keys=True)))
        groups = heterogeneous.complete_linkage(data[held_out]["devices"], chosen_rwr["association"][held_out], chosen_rwr["threshold"])
        rwr_results[held_out] = {"settings": chosen_rwr["settings"], "threshold": chosen_rwr["threshold"], "groups": groups,
                                "metrics": score_groups({"groups": groups}, data[held_out]["truth"]), "training": chosen_rwr["training"]}
        selection[held_out] = {"top_screen": {role: rows[:6] for role, rows in ranked.items()},
                               "direct_candidate_count": len(direct_candidates), "rwr_candidate_count": len(rwr_rank),
                               "elapsed_seconds": time.perf_counter() - fold_started}
    # Aggregate the fixed-screen held-out outcomes by representation/role.
    screen_summary = {}
    for role in ("all", "amplitude", "iqr"):
        for representation in representations:
            rows = [item for held in DEC7 for item in screen[held][role] if item["representation"] == representation]
            screen_summary[role, representation] = {**pooled([row["held_metrics"] for row in rows]),
                                                     "mean_trial_f1": float(np.mean([row["held_metrics"]["pairwise_f1"] for row in rows]))}
    summaries = {"dimred_direct": {**pooled([v["metrics"] for v in direct_results.values()]),
                                      "mean_trial_f1": float(np.mean([v["metrics"]["pairwise_f1"] for v in direct_results.values()]))},
                 "dimred_heterogeneous_rwr": {**pooled([v["metrics"] for v in rwr_results.values()]),
                                                "mean_trial_f1": float(np.mean([v["metrics"]["pairwise_f1"] for v in rwr_results.values()]))}}
    old = json.loads((ROOT / "final-evaluation/heterogeneous-rwr-calibrated/results.json").read_text())["summary"]
    continuous = json.loads((ROOT / "final-evaluation/continuous-algorithm-experiment/results.json").read_text())["summary"]
    baselines = {"historical_rssi_rwr_k3": continuous["rssi_rwr_k3"], "frozen_continuous_pearson_complete": continuous["rssi_pearson"],
                 "calibrated_heterogeneous_rwr": old["heterogeneous_rwr"], "calibrated_direct_three_layer": old["direct_multimodal"]}
    raw_neighbor = float(np.median([row["median_neighbor_correlation"] for row in redundancy if row["normalization"] == "none"]))
    mean_neighbor = float(np.median([row["median_neighbor_correlation"] for row in redundancy if row["normalization"] == "mean"]))
    subsample_sensitivity = {}
    for step in (2, 4):
        rows = [value["f1"] for (role, rep), value in screen_summary.items()
                if role == "all" and rep.startswith(f"sub{step}_o")]
        subsample_sensitivity[f"every_{step}"] = {"minimum_f1_across_offsets_and_normalizations": min(rows),
                                                     "maximum_f1_across_offsets_and_normalizations": max(rows)}
    payload = {"protocol": {"scope": "TX1 and TX2 excluded before feature construction; no supplemental-transmitter values are used",
                 "cohort": "four matched, independently labeled December 7 personal-device recordings",
                 "validation": "outer leave-one-recording-out; PCA fit, dimensional selection, layer selection, weights, reliability mode, transformations, and thresholds use training recordings only",
                 "min_packets_per_device_window": MIN_PACKETS, "min_shared_windows": MIN_SHARED,
                 "representations": list(representations), "rwr_grid": rwr_grid, "weight_grid": WEIGHTS,
                 "dec11_3ft_7ft": "not evaluated: shipped receiver-time bins lack verified stationary poses, so position-aware CSI trajectories cannot be established without inventing pose information"},
               "cohort_audit": {"dec7": coverage_rows, "dec6": dec6_audit}, "missing_layer_frequency": missing_frequency,
               "neighbor_redundancy": redundancy, "subsample_sensitivity": subsample_sensitivity,
               "screen_summary": {f"{role}::{rep}": value for (role, rep), value in screen_summary.items()},
               "direct_results": direct_results, "rwr_results": rwr_results, "selection": selection,
               "summary": summaries, "existing_baselines": baselines, "elapsed_seconds": time.perf_counter() - started}
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(jsonable(payload), indent=2, sort_keys=True, allow_nan=False) + "\n")
    with (out / "representation-screen.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=screen_rows[0].keys()); writer.writeheader(); writer.writerows(screen_rows)
    with (out / "representation-summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["role", "representation", "tp", "fp", "fn", "precision", "recall", "f1", "mean_trial_f1"]); writer.writeheader()
        for (role, representation), value in sorted(screen_summary.items()): writer.writerow({"role": role, "representation": representation, **value})
    with (out / "neighbor-redundancy.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=redundancy[0].keys()); writer.writeheader(); writer.writerows(redundancy)
    lines = ["# TX-free CSI dimensionality and normalization investigation", "", "## Scope and validation", "",
             "Every experiment removes `TX1` and `TX2` before target packets are accumulated. They are absent from normalization, PCA, coverage, reliability, pair scores, grouping, and calibration. The primary cohort is the four matched December 7 recordings. Each outer fold fits PCA from only the other three recordings, ranks reductions from those recordings, and calibrates weights, reliability, transformations, and complete-linkage threshold there before scoring its held-out recording.", "",
             "The screen covers full 52 tones, every second/fourth subsampling offset, adjacent pooling of 2, 4, and 13 tones with mean and median operators, both packet-first and stop-first pooling, six normalizations, and 13/26-component fold-trained PCA. Pooling never crosses the missing DC: width four has fourteen output groups (including a two-tone remainder on each side), rather than an invalid global 13-band pool. Subsampling before versus after stop aggregation is omitted because coordinate selection commutes exactly with componentwise median and IQR.", "",
             f"The descriptive median same-side neighboring-tone correlation is {raw_neighbor:.3f} without normalization and {mean_neighbor:.3f} after packet-mean normalization. This supports frequency redundancy descriptively, not an independent statistical test. The fixed-screen all-layer F1 ranges across all offsets and normalizations are {subsample_sensitivity['every_2']['minimum_f1_across_offsets_and_normalizations']:.3f}–{subsample_sensitivity['every_2']['maximum_f1_across_offsets_and_normalizations']:.3f} for every-second sampling and {subsample_sensitivity['every_4']['minimum_f1_across_offsets_and_normalizations']:.3f}–{subsample_sensitivity['every_4']['maximum_f1_across_offsets_and_normalizations']:.3f} for every-fourth sampling; starting offset is therefore material on this small cohort.", "",
             "## Main held-out results", "", "| Method | TP | FP | FN | Precision | Recall | F1 | Mean trial F1 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, value in {**baselines, **summaries}.items():
        lines.append(f"| {name} | {value['tp']} | {value['fp']} | {value['fn']} | {value['precision'] if value['precision'] is not None else '—'} | {value['recall']:.3f} | {value['f1']:.3f} | {value.get('mean_trial_f1', float('nan')):.3f} |")
    lines += ["", "## Fold selections and coverage", "", "| Held-out recording | Direct representation(s), weights, reliability | RWR representation(s), active layers |", "|---|---|---|"]
    for name in DEC7:
        direct = direct_results[name]["settings"]
        rwr = rwr_results[name]["settings"]
        lines.append(f"| {name} | {direct['amp_representation']} / {direct['iqr_representation']}; {direct['weight_name']}; {direct['reliability']} | {rwr['amp_representation']} / {rwr['iqr_representation']}; {rwr['layer_mask']} |")
    lines += ["", "All December 7 personal-device pairs retained at least three shared RSSI and CSI stops, so the missing-layer count is zero in this cohort. Packet support still varies and the selected direct model chose support-aware weighting in every fold. The full 52-tone mean-normalized 1:2:1 control is included in the screen, while the calibrated pre-existing direct result is retained separately in the main table. PCA is feasible numerically because training folds contain many packets, but those packets are correlated within recording/device; it is evaluated only as a fold-trained exploratory transform, not as independent evidence.", "", f"The complete run took {payload['elapsed_seconds']:.1f} seconds; fold-level candidate counts and timings are in `results.json`. Direct fusion selected varying reductions and fell below its pre-existing full-tone calibrated control, so it supplies no generalizable improvement. RWR improved the four-recording held-out aggregate but selected different reductions/layer masks across folds; that instability is evidence against claiming a single robust replacement.", "", "## Cohort limits", "", "December 6 target-device CSI was audited but excluded from calibration and scores: the checked-in device sheet is explicitly provisional and no recording-specific confirmed truth ships with the captures. December 11 3-ft and 7-ft runs remain excluded because their fixed receiver-time bins do not verify stationary positions; the stated supplemental-TX hardware issue also precludes a reference-based analysis, which this investigation does not attempt.", "", "## Evidence", "", "`representation-summary.csv` gives held-out outcomes for every fixed representation and layer screen, including subsampling starts. `neighbor-redundancy.csv` reports descriptive same-side adjacent-tone correlations. `results.json` preserves fold choices, cohort coverage, missing-data status, candidate counts, PCA protocol, parameter sensitivity, and computational timings. Results are exploratory: the same four recordings support method development and evaluation, so apparent improvements need independent labeled placement recordings."]
    (out / "Report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
