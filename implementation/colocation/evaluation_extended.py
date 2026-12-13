"""Extended partition and continuous-score evaluation for offline experiments.

This module consumes predictions and independent labels; it is not imported by
any inference path.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from math import comb, log

import numpy as np


def pairs(groups):
    return {tuple(sorted(pair)) for group in groups for pair in combinations(sorted(group), 2)}


def truth_groups(truth):
    result = defaultdict(list)
    for row in truth:
        result[row["group_id"]].append(row["device_id"])
    return sorted((sorted(group) for group in result.values()), key=tuple)


def pair_metrics(predicted_groups, truth, devices):
    predicted, actual = pairs(predicted_groups), pairs(truth_groups(truth))
    universe = {tuple(pair) for pair in combinations(sorted(devices), 2)}
    tp, fp, fn = len(predicted & actual), len(predicted - actual), len(actual - predicted)
    tn = len(universe - predicted - actual)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    specificity = tn / (tn + fp) if tn + fp else 1.0
    accuracy = (tp + tn) / len(universe) if universe else 1.0
    denominator = (tp + fp) * (tp + fn) * (tn + fp) * (tn + fn)
    mcc = (tp * tn - fp * fn) / denominator ** .5 if denominator else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
            "specificity": specificity, "accuracy": accuracy, "balanced_accuracy": (recall + specificity) / 2,
            "mcc": mcc, "pair_universe": len(universe)}


def _labels(groups, devices):
    result = {}
    for index, group in enumerate(groups):
        for device in group:
            result[device] = index
    if set(result) != set(devices):
        raise ValueError("partition must cover the device population exactly once")
    return result


def clustering_metrics(predicted_groups, truth, devices):
    truth_partition = truth_groups(truth)
    pred_labels, truth_labels = _labels(predicted_groups, devices), _labels(truth_partition, devices)
    n = len(devices)
    pred_sets = defaultdict(set); truth_sets = defaultdict(set)
    for device in devices:
        pred_sets[pred_labels[device]].add(device); truth_sets[truth_labels[device]].add(device)
    contingency = defaultdict(int)
    for device in devices:
        contingency[pred_labels[device], truth_labels[device]] += 1
    sum_comb = sum(comb(value, 2) for value in contingency.values())
    pred_comb = sum(comb(len(group), 2) for group in pred_sets.values())
    truth_comb = sum(comb(len(group), 2) for group in truth_sets.values())
    total_comb = comb(n, 2)
    expected = pred_comb * truth_comb / total_comb if total_comb else 0.0
    maximum = (pred_comb + truth_comb) / 2
    ari = (sum_comb - expected) / (maximum - expected) if maximum != expected else 1.0
    mi = sum(value / n * log(n * value / (len(pred_sets[i]) * len(truth_sets[j])))
             for (i, j), value in contingency.items() if value)
    hp = -sum(len(group) / n * log(len(group) / n) for group in pred_sets.values())
    ht = -sum(len(group) / n * log(len(group) / n) for group in truth_sets.values())
    # Exact hypergeometric expectation used by adjusted mutual information.
    emi = 0.0
    for group_p in pred_sets.values():
        for group_t in truth_sets.values():
            a, b = len(group_p), len(group_t)
            for overlap in range(max(1, a + b - n), min(a, b) + 1):
                probability = comb(a, overlap) * comb(n - a, b - overlap) / comb(n, b)
                emi += overlap / n * log(n * overlap / (a * b)) * probability
    ami_denom = (hp + ht) / 2 - emi
    ami = (mi - emi) / ami_denom if ami_denom else 1.0
    b_precision = np.mean([len(pred_sets[pred_labels[d]] & truth_sets[truth_labels[d]]) / len(pred_sets[pred_labels[d]]) for d in devices])
    b_recall = np.mean([len(pred_sets[pred_labels[d]] & truth_sets[truth_labels[d]]) / len(truth_sets[truth_labels[d]]) for d in devices])
    true_set = {tuple(group) for group in truth_partition}; predicted_set = {tuple(sorted(group)) for group in predicted_groups}
    true_singletons = {next(iter(group)) for group in truth_sets.values() if len(group) == 1}
    predicted_singletons = {next(iter(group)) for group in pred_sets.values() if len(group) == 1}
    return {"ari": ari, "ami": ami, "b_cubed_precision": float(b_precision), "b_cubed_recall": float(b_recall),
            "b_cubed_f1": float(2 * b_precision * b_recall / (b_precision + b_recall) if b_precision + b_recall else 0),
            "exact_true_group_recovery": len(true_set & predicted_set) / len(true_set),
            "exact_partition_recovery": predicted_set == true_set,
            "incorrect_merges": sum(len({truth_labels[d] for d in group}) > 1 for group in predicted_groups),
            "incorrect_splits": sum(len({pred_labels[d] for d in group}) > 1 for group in truth_partition),
            "singleton_identification_accuracy": sum((d in true_singletons) == (d in predicted_singletons) for d in devices) / n,
            "predicted_group_count": len(predicted_groups), "true_group_count": len(truth_partition),
            "predicted_group_sizes": sorted(len(group) for group in predicted_groups),
            "true_group_sizes": sorted(len(group) for group in truth_partition)}


def continuous_curves(labels, scores):
    """ROC/PR curves and ranking metrics, excluding unavailable scores."""
    rows = [(int(label), float(score)) for label, score in zip(labels, scores) if score is not None]
    if not rows or len({label for label, _ in rows}) < 2:
        return {"coverage": len(rows), "roc_auc": None, "pr_auc": None, "average_precision": None, "roc": [], "pr": []}
    rows.sort(key=lambda item: item[1], reverse=True)
    positives, negatives = sum(label for label, _ in rows), sum(1 - label for label, _ in rows)
    thresholds = sorted({score for _, score in rows}, reverse=True)
    roc, pr = [(0., 0., None)], [(0., 1., None)]
    for threshold in thresholds:
        tp = sum(label and score >= threshold for label, score in rows); fp = sum(not label and score >= threshold for label, score in rows)
        recall, precision = tp / positives, tp / (tp + fp) if tp + fp else 1.
        roc.append((fp / negatives, recall, threshold)); pr.append((recall, precision, threshold))
    roc.append((1., 1., None))
    roc_auc = float(np.trapz([point[1] for point in roc], [point[0] for point in roc]))
    pr_auc = float(np.trapz([point[1] for point in pr], [point[0] for point in pr]))
    average_precision = sum((pr[i][0] - pr[i - 1][0]) * pr[i][1] for i in range(1, len(pr)))
    return {"coverage": len(rows), "roc_auc": roc_auc, "pr_auc": pr_auc, "average_precision": average_precision,
            "roc": [{"fpr": x, "tpr": y, "threshold": t} for x, y, t in roc],
            "pr": [{"recall": x, "precision": y, "threshold": t} for x, y, t in pr]}
