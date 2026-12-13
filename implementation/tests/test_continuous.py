"""Tests for the graph-free continuous colocation alternative."""

import pytest

from colocation import continuous
from colocation.models import Observation


CONFIG = {
    "rssi": {"min_packets_per_device_pose": 3, "min_poses_per_device": 3, "min_shared_poses": 3},
    "csi": {"min_packets": 3, "min_windows": 3, "min_shared": 3},
    "weights": {"rssi": 0.5, "csi": 0.5, "pearson": 0.5},
    "grouping": {"min_similarity": 0.8},
}


def _rows():
    rows = []
    # A and B share a trajectory and normalized 52-tone CSI shape. C is a
    # different trajectory and shape. Every cell meets the three-packet gate.
    rssi = {"A": [-70, -60, -50], "B": [-65, -55, -45], "C": [-50, -60, -70]}
    shapes = {"A": [1] * 26 + [2] * 26, "B": [1] * 26 + [2] * 26, "C": [2] * 26 + [1] * 26}
    for pose in range(3):
        for packet in range(3):
            for device in "ABC":
                rows.append(Observation(trial_id="demo", receiver_id="RX1", sample_index=len(rows),
                                        device_id=device, device_time_ms=pose * 100 + packet,
                                        pose_id=str(pose), channel=6, rssi_dbm=rssi[device][pose],
                                        csi_magnitudes=[value * 10 for value in shapes[device]]))
    return rows


def test_continuous_uses_shared_normalized_measurements_and_keeps_singletons():
    result = continuous.infer(
        _rows(), list("ABC"), {"intervals": ["0", "1", "2"]}, CONFIG, {}
    )
    assert result["methods"]["rssi_pearson"]["groups"] == [["A", "B"], ["C"]]
    assert result["methods"]["rssi_spearman"]["groups"] == [["A", "B"], ["C"]]
    assert result["methods"]["csi_full"]["groups"] == [["A", "B"], ["C"]]
    assert result["methods"]["fused"]["groups"] == [["A", "B"], ["C"]]
    ab = result["rssi_pairs"]["A", "B"]
    assert ab["pearson"] == pytest.approx(1) and ab["spearman"] == pytest.approx(1)
    assert result["csi_pairs"]["A", "B"]["similarity"] == 1


def test_complete_linkage_does_not_chain_two_good_edges_into_a_bad_trio():
    scores = {("A", "B"): 0.9, ("B", "A"): 0.9, ("B", "C"): 0.9, ("C", "B"): 0.9,
              ("A", "C"): 0.5, ("C", "A"): 0.5}
    assert continuous.complete_linkage(["A", "B", "C"], scores, 0.8) == [["A", "B"], ["C"]]
