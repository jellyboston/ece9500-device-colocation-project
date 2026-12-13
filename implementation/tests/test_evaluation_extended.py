from colocation import evaluation_extended as extended


TRUTH = [
    {"trial_id": "x", "device_id": "A", "group_id": "one"},
    {"trial_id": "x", "device_id": "B", "group_id": "one"},
    {"trial_id": "x", "device_id": "C", "group_id": "two"},
]


def test_pair_and_clustering_metrics_for_exact_partition():
    groups = [["A", "B"], ["C"]]
    pair = extended.pair_metrics(groups, TRUTH, ["A", "B", "C"])
    cluster = extended.clustering_metrics(groups, TRUTH, ["A", "B", "C"])
    assert (pair["tp"], pair["fp"], pair["fn"], pair["tn"]) == (1, 0, 0, 2)
    assert cluster["ari"] == cluster["ami"] == cluster["b_cubed_f1"] == 1
    assert cluster["exact_partition_recovery"]


def test_continuous_curves_score_available_pairs_only():
    result = extended.continuous_curves([1, 0, 1], [.9, .1, None])
    assert result["coverage"] == 2
    assert result["roc_auc"] == result["average_precision"] == 1
