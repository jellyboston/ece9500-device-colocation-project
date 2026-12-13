"""Experimental continuous three-layer heterogeneous random walk with restart.

This module is deliberately separate from :mod:`continuous`: the latter is a
frozen Pearson-based experiment.  Here a device has one node in each of three
position-aware layers (RSSI trajectory, CSI median-amplitude trajectory, and
CSI IQR trajectory).  The caller supplies continuous pair similarities in the
unit interval and chooses all calibration settings outside this module.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np


LAYERS = ("rssi", "csi_amplitude", "csi_iqr")
TRANSFORMS = ("identity", "power_2", "above_chance")


def transform_edge(value: float | None, name: str) -> float | None:
    """Return a non-negative edge weight, preserving absent evidence as None."""
    if value is None:
        return None
    if not 0 <= value <= 1:
        raise ValueError("layer similarities must be in [0, 1]")
    if name == "identity":
        return float(value)
    if name == "power_2":
        return float(value * value)
    if name == "above_chance":
        # Similarities are correlations mapped into [0, 1]; 0.5 is chance.
        return float(max(0.0, 2 * value - 1))
    raise ValueError(f"unknown edge transform: {name}")


def transformed_scores(similarities, transform: str):
    """Transform each layer without changing its missing-data mask."""
    if set(similarities) != set(LAYERS):
        raise ValueError(f"expected exactly the layers {LAYERS}")
    return {
        layer: {pair: transform_edge(value, transform) for pair, value in values.items()}
        for layer, values in similarities.items()
    }


def _selected_edges(devices, scores, top_k):
    """Symmetrize each device's deterministic top-k positive neighbors."""
    if top_k != "all" and (isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1):
        raise ValueError("top_k must be a positive integer or 'all'")
    selected = set()
    for device in devices:
        ranked = [
            (float(value), other)
            for other in devices
            if other != device
            for value in [scores.get((device, other))]
            if value is not None and value > 0
        ]
        ranked.sort(key=lambda item: (-item[0], item[1]))
        if top_k != "all":
            ranked = ranked[:top_k]
        selected.update(tuple(sorted((device, other))) for _, other in ranked)
    return selected


def build_transition(devices, similarities, *, cross_layer_probability: float, top_k, transform: str):
    """Build the row-stochastic multilayer transition matrix.

    ``cross_layer_probability`` is the probability of switching replica when a
    node has at least one selected in-layer edge.  At an otherwise isolated
    node all probability switches layers, rather than creating a self-loop
    which would manufacture same-layer evidence.
    """
    if not 0 <= cross_layer_probability < 1:
        raise ValueError("cross_layer_probability must be in [0, 1)")
    devices = tuple(sorted(devices))
    if len(set(devices)) != len(devices) or not devices:
        raise ValueError("devices must be nonempty and unique")
    values = transformed_scores(similarities, transform)
    n, layer_count = len(devices), len(LAYERS)
    matrix = np.zeros((n * layer_count, n * layer_count), dtype=float)
    selected_by_layer = {}
    for layer_index, layer in enumerate(LAYERS):
        selected = _selected_edges(devices, values[layer], top_k)
        selected_by_layer[layer] = sorted(selected)
        for source_index, source in enumerate(devices):
            source_node = layer_index * n + source_index
            neighbors = []
            for target_index, target in enumerate(devices):
                if source == target or tuple(sorted((source, target))) not in selected:
                    continue
                weight = values[layer].get((source, target))
                if weight is not None and weight > 0:
                    neighbors.append((target_index, weight))
            if neighbors:
                scale = (1 - cross_layer_probability) / sum(weight for _, weight in neighbors)
                for target_index, weight in neighbors:
                    matrix[source_node, layer_index * n + target_index] = scale * weight
                cross_total = cross_layer_probability
            else:
                cross_total = 1.0
            for other_layer in range(layer_count):
                if other_layer != layer_index:
                    matrix[source_node, other_layer * n + source_index] = cross_total / (layer_count - 1)
    if not np.allclose(matrix.sum(axis=1), 1.0):
        raise AssertionError("heterogeneous transition rows must sum to one")
    return matrix, selected_by_layer


def rwr_association(devices, similarities, *, restart_probability: float,
                    cross_layer_probability: float, top_k, transform: str):
    """Compute symmetric device associations from three-layer personalized RWR."""
    if not 0 < restart_probability <= 1:
        raise ValueError("restart_probability must be in (0, 1]")
    devices = tuple(sorted(devices))
    transition, selected = build_transition(
        devices, similarities, cross_layer_probability=cross_layer_probability,
        top_k=top_k, transform=transform,
    )
    n, layer_count = len(devices), len(LAYERS)
    seeds = np.zeros((n * layer_count, n), dtype=float)
    for device_index in range(n):
        for layer_index in range(layer_count):
            seeds[layer_index * n + device_index, device_index] = 1 / layer_count
    # Solve PPR = (1-r) P.T PPR + r Seeds directly.  This avoids an arbitrary
    # iteration cap while remaining exactly the RWR fixed point.
    fixed_point = np.linalg.solve(
        np.eye(n * layer_count) - (1 - restart_probability) * transition.T,
        restart_probability * seeds,
    )
    directional, symmetric = {}, {}
    for source_index, source in enumerate(devices):
        for target_index, target in enumerate(devices):
            if source == target:
                continue
            value = float(sum(fixed_point[layer * n + target_index, source_index] for layer in range(layer_count)))
            directional[source, target] = value
    for left, right in combinations(devices, 2):
        symmetric[left, right] = symmetric[right, left] = (directional[left, right] + directional[right, left]) / 2
    return symmetric, directional, selected


def direct_association(devices, similarities, *, transform: str, weights):
    """Weighted direct multimodal score, normalized over available layers."""
    if set(weights) != set(LAYERS) or any(value < 0 for value in weights.values()) or not any(weights.values()):
        raise ValueError("direct-fusion weights must be nonnegative and include one positive value per known layer")
    values = transformed_scores(similarities, transform)
    scores, available = {}, {}
    for left, right in combinations(sorted(devices), 2):
        present = [(weights[layer], values[layer].get((left, right)), layer) for layer in LAYERS]
        present = [(weight, value, layer) for weight, value, layer in present if weight > 0 and value is not None]
        if present:
            score = sum(weight * value for weight, value, _ in present) / sum(weight for weight, _, _ in present)
            scores[left, right] = scores[right, left] = float(score)
            available[left, right] = available[right, left] = [layer for _, _, layer in present]
    return scores, available


def complete_linkage(devices, scores, threshold: float):
    """Conservative grouping: every cross-pair must clear the association cut."""
    if threshold < 0:
        raise ValueError("threshold must be nonnegative")
    clusters = [tuple([device]) for device in sorted(devices)]
    while True:
        candidates = []
        for left, right in combinations(clusters, 2):
            cross = [scores.get((a, b)) for a in left for b in right]
            if any(value is None for value in cross):
                continue
            similarity = min(cross)
            if similarity >= threshold:
                candidates.append((similarity, tuple(sorted(left + right)), left, right))
        if not candidates:
            break
        _, _, left, right = min(candidates, key=lambda item: (-item[0], item[1]))
        clusters.remove(left)
        clusters.remove(right)
        clusters.append(tuple(sorted(left + right)))
        clusters.sort()
    return [list(cluster) for cluster in sorted(clusters)]
