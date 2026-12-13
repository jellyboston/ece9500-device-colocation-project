"""Continuous RSSI/CSI scoring with complete-linkage grouping.

This module deliberately does not import the RSSI or CSI state encoders, the
graph scorer, or the mutual-top-k grouping policy.  It shares the established
packet gates, median aggregation, RSSI centering, CSI packet normalization,
and receiver-clock windows with the original pipelines.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from math import isfinite

import numpy as np

from . import csi
from .features import aggregate_by_pose


def validate(config: dict) -> dict:
    """Validate the intentionally small continuous-method configuration."""
    if not isinstance(config, dict):
        raise ValueError("continuous configuration must be an object")
    try:
        rssi, csi_config, weights, grouping = (
            config[name] for name in ("rssi", "csi", "weights", "grouping")
        )
        for name, value in (("rssi", rssi), ("csi", csi_config), ("weights", weights), ("grouping", grouping)):
            if not isinstance(value, dict):
                raise ValueError(f"continuous.{name} must be an object")
        for name in ("min_packets_per_device_pose", "min_poses_per_device", "min_shared_poses"):
            value = rssi[name]
            if isinstance(value, bool) or not isinstance(value, int) or value < (2 if name == "min_shared_poses" else 1):
                raise ValueError(f"continuous.rssi.{name} must be an integer >= {2 if name == 'min_shared_poses' else 1}")
        for name in ("min_packets", "min_windows", "min_shared"):
            value = csi_config[name]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"continuous.csi.{name} must be an integer >= 1")
        for name in ("rssi", "csi", "pearson"):
            value = weights[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
                raise ValueError(f"continuous.weights.{name} must be finite")
        if weights["rssi"] < 0 or weights["csi"] < 0 or weights["rssi"] + weights["csi"] <= 0:
            raise ValueError("continuous fusion weights must be nonnegative with a positive total")
        if not 0 <= weights["pearson"] <= 1:
            raise ValueError("continuous.weights.pearson must be between 0 and 1")
        threshold = grouping["min_similarity"]
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not isfinite(threshold) or not 0 <= threshold <= 1:
            raise ValueError("continuous.grouping.min_similarity must be between 0 and 1")
    except KeyError as exc:
        raise ValueError(f"missing continuous configuration setting: {exc.args[0]}") from exc
    return config


def _correlation(x: np.ndarray, y: np.ndarray) -> float | None:
    x, y = x - x.mean(), y - y.mean()
    denominator = float(np.linalg.norm(x) * np.linalg.norm(y))
    if denominator == 0:
        return None
    return float(np.clip(np.dot(x, y) / denominator, -1, 1))


def _ranks(values: np.ndarray) -> np.ndarray:
    """Average ranks, matching Spearman's definition when values tie."""
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    start = 0
    while start < len(values):
        end = start + 1
        while end < len(values) and values[order[end]] == values[order[start]]:
            end += 1
        ranks[order[start:end]] = (start + 1 + end) / 2
        start = end
    return ranks


def _rssi_values(pose_rssi):
    values = defaultdict(dict)
    for row in pose_rssi:
        if row.eligible:
            values[row.device_id][row.receiver_id, row.pose_id] = row.rssi_relative_db
    return values


def _rssi_scores(devices, pose_rssi, minimum):
    values, result = _rssi_values(pose_rssi), {}
    for a, b in combinations(devices, 2):
        overlap = sorted(values[a].keys() & values[b].keys())
        evidence = {"shared_windows": [pose for _, pose in overlap], "eligible": len(overlap) >= minimum}
        if len(overlap) >= minimum:
            x = np.asarray([values[a][cell] for cell in overlap], dtype=float)
            y = np.asarray([values[b][cell] for cell in overlap], dtype=float)
            pearson, spearman = _correlation(x, y), _correlation(_ranks(x), _ranks(y))
            if pearson is not None and spearman is not None:
                evidence.update(pearson=pearson, spearman=spearman)
            else:
                evidence["eligible"] = False
                evidence["reason"] = "constant_rssi_trace"
        result[a, b] = result[b, a] = evidence
    return result


def _csi_scores(rows, devices, windows, config, rejected):
    coverage, features = csi.extract(rows, devices, windows, config, rejected, include_state=False)
    by_device = defaultdict(dict)
    for feature in features:
        by_device[feature["device"]][feature["window"]] = np.asarray(feature["shape"], dtype=float)
    enough = {d for d in devices if len(by_device[d]) >= config["min_windows"]}
    result = {}
    for a, b in combinations(devices, 2):
        overlap = sorted(by_device[a].keys() & by_device[b].keys())
        eligible = a in enough and b in enough and len(overlap) >= config["min_shared"]
        evidence = {"shared_windows": overlap, "eligible": eligible}
        if eligible:
            # Full normalized 52-tone shapes retain the information discarded by
            # the historical four-band state encoding.  The RMS distance is
            # continuous and the monotonic transform keeps all scores in [0, 1].
            rms = float(np.mean([
                np.sqrt(np.mean((by_device[a][window] - by_device[b][window]) ** 2))
                for window in overlap
            ]))
            evidence.update(rms_distance=rms, similarity=1 / (1 + rms))
        result[a, b] = result[b, a] = evidence
    return coverage, features, result


def complete_linkage(devices, scores, threshold):
    """Merge only clusters whose *least* similar cross-pair clears threshold."""
    clusters = [tuple([device]) for device in sorted(devices)]
    while True:
        candidates = []
        for left, right in combinations(clusters, 2):
            similarity = min(scores.get((a, b), 0.0) for a in left for b in right)
            if similarity >= threshold:
                merged = tuple(sorted(left + right))
                candidates.append((similarity, merged, left, right))
        if not candidates:
            break
        # Highest complete-linkage similarity first; IDs make ties reproducible.
        _, _, left, right = min(candidates, key=lambda item: (-item[0], item[1]))
        clusters.remove(left)
        clusters.remove(right)
        clusters.append(tuple(sorted(left + right)))
        clusters.sort()
    return [list(cluster) for cluster in sorted(clusters)]


def _method(devices, pair_data, score_key, threshold):
    scores, evidence = {}, []
    for a, b in combinations(devices, 2):
        detail = pair_data[a, b]
        score = detail.get(score_key) if detail["eligible"] else None
        if score is not None:
            scores[a, b] = scores[b, a] = float(score)
        evidence.append(dict(
            devices=[a, b], score=score, eligible=score is not None,
            shared_windows=detail["shared_windows"],
            decision="yes" if score is not None and score >= threshold else "no",
            reason=detail.get("reason", "similarity_threshold" if score is not None else "insufficient_shared_coverage"),
        ))
    groups = complete_linkage(devices, scores, threshold)
    return {"groups": groups, "pair_evidence": evidence, "threshold": threshold,
            "status": {d: "grouped" if any(d in g and len(g) > 1 for g in groups) else "singleton" for d in devices}}


def infer(rows, devices, window_map, config, rejected):
    """Return individually inspectable continuous variants and their fusion."""
    validate(config)
    # aggregate_by_pose intentionally receives only its established RSSI gates.
    rssi_config = {"rssi": {**config["rssi"], "relative_bin_thresholds_db": [], "max_packets_weight": 1},
                   "rwr": {"restart_probability": 0.15, "tolerance": 1e-10, "max_iterations": 1},
                   "grouping": {"max_devices_per_group": 2, "min_directional_similarity": 0},
                   "capture": {"expected_channel": 6}}
    pose_rssi, quality = aggregate_by_pose(rows, rssi_config)
    rssi = _rssi_scores(devices, pose_rssi, config["rssi"]["min_shared_poses"])
    coverage, features, csi_scores = _csi_scores(rows, devices, window_map["intervals"], config["csi"], rejected)

    combined = {}
    pearson_weight = config["weights"]["pearson"]
    modality_weight = config["weights"]["rssi"] + config["weights"]["csi"]
    for a, b in combinations(devices, 2):
        r, c = rssi[a, b], csi_scores[a, b]
        if r.get("eligible"):
            r["pearson_similarity"] = (r["pearson"] + 1) / 2
            r["spearman_similarity"] = (r["spearman"] + 1) / 2
            r["mean_similarity"] = pearson_weight * r["pearson_similarity"] + (1 - pearson_weight) * r["spearman_similarity"]
        eligible = ((config["weights"]["rssi"] == 0 or r.get("eligible")) and
                    (config["weights"]["csi"] == 0 or c.get("eligible")))
        detail = {"shared_windows": {"rssi": r["shared_windows"], "csi": c["shared_windows"]}, "eligible": eligible}
        if eligible:
            value = 0.0
            if config["weights"]["rssi"]:
                value += config["weights"]["rssi"] * r["mean_similarity"]
            if config["weights"]["csi"]:
                value += config["weights"]["csi"] * c["similarity"]
            detail["similarity"] = value / modality_weight
        combined[a, b] = combined[b, a] = detail

    threshold = config["grouping"]["min_similarity"]
    methods = {
        "rssi_pearson": _method(devices, rssi, "pearson_similarity", threshold),
        "rssi_spearman": _method(devices, rssi, "spearman_similarity", threshold),
        "rssi_mean": _method(devices, rssi, "mean_similarity", threshold),
        "csi_full": _method(devices, csi_scores, "similarity", threshold),
        "fused": _method(devices, combined, "similarity", threshold),
    }
    return {"methods": methods, "rssi_pairs": rssi, "csi_pairs": csi_scores,
            "fused_pairs": combined, "pose_rssi": pose_rssi, "quality": quality,
            "coverage": coverage, "features": features}
