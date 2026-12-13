import numpy as np

from colocation import csi_reduction


def test_pooling_never_crosses_the_missing_dc_boundary():
    groups = csi_reduction.contiguous_groups(4)
    assert groups[6] == (24, 25)
    assert groups[7] == (26, 27, 28, 29)
    assert all(not (min(group) < 26 <= max(group)) for group in groups)


def test_subsampling_and_stop_pooling_have_expected_dimensions():
    packets = np.arange(1, 5 * 52 + 1, dtype=float).reshape(5, 52)
    assert csi_reduction.packet_representation(packets, "sub2_o1__mean").shape == (5, 26)
    # Width four produces fourteen same-side groups: six full groups and one
    # two-tone remainder per side.  A 13-column global pooling would cross DC.
    amp, iqr = csi_reduction.stop_features(packets, "pool4_mean_stop__mean")
    assert amp.shape == iqr.shape == (14,)


def test_packet_and_stop_pooling_are_separate_for_iqr():
    packets = np.ones((4, 52), dtype=float)
    packets[:, :2] = [[1, 9], [2, 6], [6, 2], [9, 1]]
    _, packet_iqr = csi_reduction.stop_features(packets, "pool2_mean_packet__none")
    _, stop_iqr = csi_reduction.stop_features(packets, "pool2_mean_stop__none")
    assert packet_iqr[0] != stop_iqr[0]


def test_pca_is_fit_from_training_packets_and_projects_requested_components():
    packets = np.arange(1, 20 * 52 + 1, dtype=float).reshape(20, 52)
    model = csi_reduction.fit_pca(csi_reduction.normalize(packets, "mean"), 13)
    projected = csi_reduction.packet_representation(packets, "pca13__mean", pca=model)
    assert projected.shape == (20, 13)


def test_log_normalizations_keep_a_valid_packet_with_zero_tones():
    packets = np.ones((3, 52), dtype=float)
    packets[:, 0] = 0
    assert np.isfinite(csi_reduction.normalize(packets, "log_centered")).all()
    assert np.isfinite(csi_reduction.normalize(packets, "robust_log")).all()
