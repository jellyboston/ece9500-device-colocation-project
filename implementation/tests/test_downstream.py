import numpy as np

from colocation.downstream import (aggregate_population, combine_locations, geometry_subsets,
                                   population_metrics, spectral_eigengap_count, weighted_rssi_centroid)


def test_population_counts_merges_and_splits():
    row = population_metrics([["a", "b", "c"]], [["a", "b"], ["c"]], observed_devices=["a", "b", "c"])
    assert row["signed_error"] == -1 and row["incorrect_merges"] == 1
    summary = aggregate_population([row])
    assert summary["mae"] == 1 and summary["exact_count_accuracy"] == 0


def test_power_relative_centroid_and_group_combine():
    # An equal transmit-power offset leaves the normalized centroid unchanged.
    left = weighted_rssi_centroid([((0, 0), -40), ((10, 0), -52)])
    right = weighted_rssi_centroid([((0, 0), -55), ((10, 0), -67)])
    assert np.allclose(left, right)
    assert np.allclose(combine_locations([left, right], [1, 3]), left)


def test_geometry_subsets_are_matched_size():
    points = {str(i): (float(i), 0.) for i in range(6)}
    subsets = geometry_subsets(points, 3)
    assert subsets["contiguous"] and subsets["distributed"]
    assert all(len(item) == 3 for values in subsets.values() for item in values)


def test_spectral_count_does_not_need_true_group_count():
    devices = ["a", "b", "c", "d"]
    scores = {(a, b): (1. if {a, b} in ({"a", "b"}, {"c", "d"}) else 0.) for a in devices for b in devices if a != b}
    assert spectral_eigengap_count(devices, scores) == 2
