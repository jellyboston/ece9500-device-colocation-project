"""Unit tests for the separate experimental heterogeneous RWR core."""

import numpy as np
import pytest

from colocation import heterogeneous


def _similarities():
    values = {}
    for layer in heterogeneous.LAYERS:
        values[layer] = {
            ("A", "B"): 0.9, ("B", "A"): 0.9,
            ("A", "C"): 0.7, ("C", "A"): 0.7,
            ("B", "C"): 0.8, ("C", "B"): 0.8,
        }
    return values


def test_transition_honors_cross_layer_probability_and_sparsity():
    transition, selected = heterogeneous.build_transition(
        ["A", "B", "C"], _similarities(), cross_layer_probability=0.25,
        top_k=1, transform="identity",
    )
    # The strongest selected in-layer edge from A is A--B.  Its remaining
    # probability is split among A's two other layer replicas.
    assert selected["rssi"] == [("A", "B"), ("B", "C")]
    assert transition[0, 1] == pytest.approx(0.75)
    assert transition[0, 3] + transition[0, 6] == pytest.approx(0.25)
    assert np.allclose(transition.sum(axis=1), 1)


def test_rwr_association_and_direct_score_are_symmetric_and_transformed():
    scores, directional, _ = heterogeneous.rwr_association(
        ["A", "B", "C"], _similarities(), restart_probability=0.2,
        cross_layer_probability=0.3, top_k="all", transform="power_2",
    )
    assert scores["A", "B"] == pytest.approx(scores["B", "A"])
    assert directional["A", "B"] > 0 and directional["B", "A"] > 0
    direct, available = heterogeneous.direct_association(
        ["A", "B", "C"], _similarities(), transform="above_chance",
        weights={layer: 1 for layer in heterogeneous.LAYERS},
    )
    assert direct["A", "B"] == pytest.approx(0.8)
    assert available["A", "B"] == list(heterogeneous.LAYERS)


def test_complete_linkage_rejects_an_open_chain_and_missing_evidence():
    scores = {("A", "B"): 0.9, ("B", "A"): 0.9, ("B", "C"): 0.9, ("C", "B"): 0.9,
              ("A", "C"): 0.4, ("C", "A"): 0.4}
    assert heterogeneous.complete_linkage(["A", "B", "C"], scores, 0.8) == [["A", "B"], ["C"]]
    assert heterogeneous.complete_linkage(["A", "B", "C"], {("A", "B"): 0.9, ("B", "A"): 0.9}, 0) == [["A", "B"], ["C"]]
