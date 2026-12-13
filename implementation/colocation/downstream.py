"""Read-only downstream metrics and RSSI localization helpers.

These functions deliberately consume inference output and explicit geometry; no
function here is part of, or changes, colocation inference.  Coordinates are
optional: callers must report localization as unsupported when they are not
present rather than substituting pose indices for metres.
"""
from __future__ import annotations

from itertools import combinations
from math import sqrt

import numpy as np


def population_metrics(predicted_groups, truth_groups, *, observed_devices=None):
    """Return count errors, including group merge/split counts.

    The labelled device groups are a *proxy* for people unless a separate
    person-count source is supplied by the caller.
    """
    predicted = [set(group) for group in predicted_groups]
    truth = [set(group) for group in truth_groups]
    estimate, actual = len(predicted), len(truth)
    error = estimate - actual
    return {
        "actual_group_count": actual,
        "predicted_group_count": estimate,
        "detected_personal_device_count": len(observed_devices) if observed_devices is not None else sum(map(len, predicted)),
        "signed_error": error,
        "absolute_error": abs(error),
        "percentage_error": abs(error) / actual * 100 if actual else None,
        "incorrect_merges": sum(len({i for i, group in enumerate(truth) if group & item}) > 1 for item in predicted),
        "incorrect_splits": sum(len({i for i, group in enumerate(predicted) if group & item}) > 1 for item in truth),
    }


def aggregate_population(rows):
    """Aggregate recording-level count rows, without pretending they are IID."""
    errors = np.asarray([row["signed_error"] for row in rows], dtype=float)
    abs_errors = np.abs(errors)
    percentage = [row["percentage_error"] for row in rows if row["percentage_error"] is not None]
    return {
        "recordings": len(rows), "mae": float(abs_errors.mean()) if len(rows) else None,
        "rmse": float(np.sqrt(np.mean(errors ** 2))) if len(rows) else None,
        "mean_signed_error": float(errors.mean()) if len(rows) else None,
        "mape": float(np.mean(percentage)) if percentage else None,
        "exact_count_accuracy": float(np.mean(abs_errors == 0)) if len(rows) else None,
        "within_one_accuracy": float(np.mean(abs_errors <= 1)) if len(rows) else None,
    }


def strongest_rssi_position(samples):
    """Return the receiver location at the strongest median RSSI observation."""
    usable = [(np.asarray(point, float), float(rssi)) for point, rssi in samples if point is not None]
    return None if not usable else max(usable, key=lambda item: item[1])[0]


def weighted_rssi_centroid(samples, *, scale_db=6.0):
    """Power-relative RSSI spatial centroid, invariant to a device power offset.

    Weights are exp((RSSI - device_max)/scale), rather than raw RSSI values,
    so negative dBm values cannot distort a cross-device average.
    """
    usable = [(np.asarray(point, float), float(rssi)) for point, rssi in samples if point is not None]
    if not usable:
        return None
    points = np.vstack([point for point, _ in usable])
    rssi = np.asarray([value for _, value in usable])
    weights = np.exp((rssi - rssi.max()) / scale_db)
    return np.average(points, axis=0, weights=weights)


def combine_locations(estimates, reliabilities=None):
    """Combine device estimates only after each device is power-normalized."""
    available = [(np.asarray(value, float), index) for index, value in enumerate(estimates) if value is not None]
    if not available:
        return None
    points = np.vstack([value for value, _ in available])
    weights = np.ones(len(available)) if reliabilities is None else np.asarray([reliabilities[index] for _, index in available], float)
    return np.average(points, axis=0, weights=np.maximum(weights, 1e-9))


def euclidean(left, right):
    return float(np.linalg.norm(np.asarray(left, float) - np.asarray(right, float)))


def geometry_subsets(points, size, *, repeats=20, seed=9500):
    """Deterministic matched-size contiguous and spatially distributed subsets.

    `points` maps ordered stop IDs to 2-D coordinates.  Contiguous subsets use
    acquisition order. Distributed subsets maximize the minimum pairwise
    spatial separation greedily, cycling deterministic starting stops.
    """
    keys = list(points)
    if size < 2 or size > len(keys):
        return {"contiguous": [], "distributed": []}
    contiguous = [tuple(keys[start:start + size]) for start in range(len(keys) - size + 1)]
    distributed = []
    for start in range(min(repeats, len(keys))):
        chosen = [keys[start]]
        while len(chosen) < size:
            candidates = [key for key in keys if key not in chosen]
            chosen.append(max(candidates, key=lambda key: min(euclidean(points[key], points[other]) for other in chosen)))
        distributed.append(tuple(sorted(chosen, key=keys.index)))
    return {"contiguous": contiguous, "distributed": list(dict.fromkeys(distributed))}


def pairwise_spread(points, subset):
    return float(np.mean([euclidean(points[a], points[b]) for a, b in combinations(subset, 2)])) if len(subset) > 1 else 0.0


def spectral_eigengap_count(devices, scores):
    """Exploratory count-only estimate from an affinity matrix, without labels.

    The selected eigengap is constrained to ``1..n-1`` and no device-group
    assignment is returned, so clustering metrics remain not applicable.
    """
    n = len(devices)
    if n <= 1:
        return n
    affinity = np.zeros((n, n), dtype=float)
    values = [value for value in scores.values() if value is not None]
    low, high = (min(values), max(values)) if values else (0., 0.)
    for i, left in enumerate(devices):
        for j, right in enumerate(devices):
            if i == j:
                continue
            value = scores.get((left, right))
            affinity[i, j] = 0. if value is None or high == low else (value - low) / (high - low)
    degree = affinity.sum(axis=1)
    inverse = np.diag(np.divide(1., np.sqrt(degree), out=np.zeros_like(degree), where=degree > 0))
    laplacian = np.eye(n) - inverse @ affinity @ inverse
    eigen = np.sort(np.linalg.eigvalsh(laplacian))
    return int(np.argmax(np.diff(eigen)) + 1)
