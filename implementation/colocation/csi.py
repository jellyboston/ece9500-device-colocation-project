"""Amplitude fingerprints, shared-state walk and direct CSI comparator."""

from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import combinations
from math import isfinite
from statistics import fmean

import numpy as np

from .graph import score_states
from .grouping import mutual_topk, clique_constellations
from .models import StateEdge, integer

LAYOUT = "wisniff-52-neg26-pos26-no-dc"


def validate(config, profile):
    if not isinstance(config, dict) or not isinstance(profile, dict):
        raise ValueError("expected configuration and profile objects")
    if profile.get("layout") != LAYOUT or not profile.get("provenance"):
        raise ValueError("declare the supported 52-tone layout and its provenance")
    integer(profile["channel"], "channel", 1)
    if profile["channel"] > 14:
        raise ValueError("invalid profile channel")
    for key in ("min_packets", "min_windows", "min_shared"):
        integer(config[key], key, 1)
    low, high = config["thresholds"]
    if any(
        isinstance(v, bool) or not isinstance(v, (int, float))
        for v in (low, high, config["tie_tolerance"], config["restart_probability"])
    ):
        raise ValueError("thresholds, tie tolerance and restart probability must be numeric")
    if not (isfinite(low) and isfinite(high) and 0 <= low < high):
        raise ValueError("expected two increasing finite band thresholds")
    if not 0 <= config["tie_tolerance"] < 1 or not 0 < config["restart_probability"] <= 1:
        raise ValueError("invalid tie tolerance or restart probability")


def extract(rows, devices, windows, config, rejected):
    counts = defaultdict(Counter)
    packets = defaultdict(list)
    for row in rows:
        key = row.device_id, row.pose_id
        counts[key]["rssi_packets"] += 1
        vec = row.csi_magnitudes
        if row.sample_index in rejected:
            counts[key]["invalid_csi"] += 1
        elif vec is None:
            counts[key]["missing_csi"] += 1
        elif len(vec) != 52 or max(vec) > 255 or not any(vec):
            counts[key]["invalid_csi"] += 1
            rejected[row.sample_index] = {"reason": "expected 52 byte magnitudes with positive mean"}
        else:
            scale = fmean(vec)
            packets[key].append(np.asarray(vec) / scale)
            counts[key]["csi_packets"] += 1

    coverage, features = [], []
    for device in devices:
        for window in windows:
            key = device, window
            coverage.append(
                dict(
                    device=device,
                    window=window,
                    **{
                        name: counts[key][name]
                        for name in ("rssi_packets", "csi_packets", "invalid_csi", "missing_csi")
                    }
                )
            )
            if len(packets[key]) < config["min_packets"]:
                continue
            shape = np.median(packets[key], axis=0)
            bands = np.median(shape.reshape(4, 13), axis=1).tolist()
            features.append(
                dict(
                    device=device,
                    window=window,
                    shape=shape.tolist(),
                    bands=bands,
                    state=[bisect_right(config["thresholds"], x) for x in bands],
                    packet_count=len(packets[key]),
                )
            )
    return coverage, features


def decide(devices, shared, scores, tolerance):
    """Resolve ties before mutual nominations. Retain all eligible pair evidence."""
    choices, ranks, ties = {}, {}, {}
    eligible = set()
    for pair, windows in shared.items():
        if windows["eligible"]:
            eligible.update(pair)
    for d in devices:
        partners = sorted(
            (p for p in devices if (d, p) in scores and scores[d, p] > 0), key=lambda p: (-scores[d, p], p)
        )
        ranks[d] = {p: 1 + sum(scores[d, q] > scores[d, p] + tolerance for q in partners) for p in partners}
        choices[d] = [p for p in partners if scores[d, partners[0]] - scores[d, p] <= tolerance]
        ties[d] = choices[d] if len(choices[d]) > 1 else []
    nominations = {(d, p): scores[d, p] for d in devices for p in choices[d] if not ties[d]}
    graph = mutual_topk(nominations, 2)
    groups = clique_constellations(graph, eligible, 2)
    evidence = []
    for (a, b), detail in shared.items():
        reasons = []
        if not detail["eligible"]:
            reasons.append("insufficient_shared_coverage")
        if b in ties[a] or a in ties[b]:
            reasons.append("tied_best_score")
        decision = "unknown" if reasons else "yes" if graph.has_edge(a, b) else "no"
        evidence.append(
            dict(
                devices=[a, b],
                **detail,
                scores=[scores.get((a, b)), scores.get((b, a))],
                ranks=[ranks[a].get(b), ranks[b].get(a)],
                decision=decision,
                reasons=reasons
            )
        )
    status = {
        d: (
            "insufficient_csi"
            if d not in eligible
            else "ambiguous" if ties[d] else "paired" if d in graph and graph.degree(d) else "unmatched"
        )
        for d in devices
    }
    return dict(
        groups=groups,
        status=status,
        abstentions=sorted(set(devices) - eligible),
        nominations={d: (choices[d][0] if len(choices[d]) == 1 else None) for d in devices},
        candidate_counts={d: len(ranks[d]) for d in devices},
        tied_candidates=ties,
        pair_evidence=evidence,
    )


def infer(rows, devices, window_map, config, profile, rejected):
    validate(config, profile)
    trial = window_map["trial_id"]
    coverage, features = extract(rows, devices, window_map["intervals"], config, rejected)
    by_device = defaultdict(dict)
    for f in features:
        by_device[f["device"]][f["window"]] = f
    enough = {d for d in devices if len(by_device[d]) >= config["min_windows"]}
    edges = []
    for d in enough:
        for w, f in by_device[d].items():
            # Four base-three digits uniquely encode the four ordered band categories.
            code = sum(v * 3**i for i, v in enumerate(f["state"]))
            edges.append(
                StateEdge(
                    trial_id=trial,
                    device_id=d,
                    receiver_id=window_map["receiver_id"],
                    pose_id=w,
                    bin_index=code,
                    weight=1,
                )
            )
    namespace = "/".join(("csi", profile["layout"], window_map["window_type"]))
    walk = {}
    if len(enough) >= 2:
        _, walk = score_states(edges, config["restart_probability"], namespace=namespace)
    shared, direct, gated_walk = {}, {}, {}
    for a, b in combinations(devices, 2):
        overlap = sorted(by_device[a].keys() & by_device[b].keys())
        eligible = a in enough and b in enough and len(overlap) >= config["min_shared"]
        shared[a, b] = dict(shared_windows=overlap, eligible=eligible)
        if eligible:
            distance = fmean(
                abs(x - y)
                for w in overlap
                for x, y in zip(by_device[a][w]["bands"], by_device[b][w]["bands"])
            )
            direct[a, b] = direct[b, a] = 1 / (1 + distance)
            gated_walk[a, b], gated_walk[b, a] = walk[a, b], walk[b, a]
    methods = {
        name: decide(devices, shared, scores, config["tie_tolerance"])
        for name, scores in (("rwr", gated_walk), ("direct", direct))
    }
    return coverage, features, methods
