"""Pair-count comparisons for fusion. Only this stage reads independent labels."""

from collections import Counter
from itertools import combinations

from .fusion import SIGNALS, RULES
from .models import Truth
from .storage import read_json, write_json
from .windows import records


METHODS = SIGNALS + RULES


def ratio(num, den):
    return num / den if den else None


def scores(tp, fp, fn):
    return dict(tp=tp, fp=fp, fn=fn, precision=ratio(tp, tp + fp), recall=ratio(tp, tp + fn),
                pairwise_f1=ratio(2 * tp, 2 * tp + fp + fn))


def pair_scores(predicted, truth):
    return scores(len(predicted & truth), len(predicted - truth), len(truth - predicted))


def difference(left, right):
    return {key: left[key] - right[key] if None not in (left[key], right[key]) else None
            for key in ("tp", "fp", "fn", "pairwise_f1")}


def truth_pairs(rows, trial, devices):
    labels = {}
    for item in rows:
        row = Truth(**item)
        if row.trial_id != trial or row.device_id in labels:
            raise ValueError(f"{trial}: duplicate device or wrong trial in truth")
        labels[row.device_id] = row.group_id
    if set(labels) != set(devices):
        raise ValueError(f"{trial}: full-manifest truth required; missing={sorted(set(devices) - labels.keys())}, "
                         f"extra={sorted(labels.keys() - set(devices))}")
    return {pair for pair in combinations(devices, 2) if labels[pair[0]] == labels[pair[1]]}


def _edge_counts(edges, actual):
    counts = {"total": len(edges)}
    if actual is not None:
        counts.update(correct=len(edges & actual), incorrect=len(edges - actual))
    return counts


def _exact_trios(methods, labels):
    truth_groups = {}
    for row in labels or []:
        truth_groups.setdefault(row["group_id"], []).append(row["device_id"])
    true_trios = {tuple(sorted(group)) for group in truth_groups.values() if len(group) == 3}
    results = {}
    for method, result in methods.items():
        predicted = {tuple(sorted(group)) for group in result["groups"] if len(group) == 3}
        results[method] = dict(predicted=len(predicted),
                               true=len(true_trios) if labels is not None else None,
                               recovered=len(predicted & true_trios) if labels is not None else None)
    return results


def compare_trial(prediction, labels=None):
    trial, devices = prediction["trial_id"], sorted(prediction["device_mapping"])
    excluded = set(prediction.get("excluded_reference_transmitters", []))
    measured_labels = [row for row in labels if row["device_id"] not in excluded] if labels is not None else None
    actual = truth_pairs(measured_labels, trial, devices) if measured_labels is not None else None
    rows = {tuple(row["devices"]): row for row in prediction["pairs"]}
    full = set(combinations(devices, 2))
    if set(rows) != full or len(rows) != len(prediction["pairs"]):
        raise ValueError(f"{trial}: expected exactly one prediction per manifest pair")
    common = {p for p in full if all(rows[p][s] != "unknown" for s in SIGNALS)}
    device_abstentions = {}
    views = {name: {} for name in ("full", "common")}
    for method in METHODS:
        result = prediction["methods"][method]
        candidate = {p for p in full if rows[p][method] == "yes"}
        final = {p for g in result["groups"] for p in combinations(sorted(g), 2)}
        if not final <= candidate:
            raise ValueError(f"{trial}: final {method} groups include an unsupported pair")
        withheld = result["abstentions"]
        reasons = Counter(r for rs in withheld.values() for r in set(rs))
        device_abstentions[method] = dict(count=len(withheld), devices=len(devices),
                                          fraction=ratio(len(withheld), len(devices)), by_reason=dict(reasons))
        for name, population in (("full", full), ("common", common)):
            assessed = sum(rows[p][method] != "unknown" for p in population)
            stages = {}
            for stage, edges in (("candidate", candidate), ("final", final)):
                predicted = edges & population
                stages[stage] = {"predicted_pairs": len(predicted)}
                if actual is not None:
                    stages[stage].update(pair_scores(predicted, actual & population))
            views[name][method] = dict(
                decision_coverage=dict(assessed=assessed, expected=len(population),
                                       fraction=ratio(assessed, len(population))),
                conflict_loss=_edge_counts((candidate - final) & population, actual), **stages,
            )
    for name, population in (("full", full), ("common", common)):
        added = {p for p in population if rows[p]["or"] == "yes" and rows[p]["and"] != "yes"}
        comparison = dict(candidate_added=_edge_counts(added, actual), by_other_decision={
            other: _edge_counts({p for p in added if other in (rows[p]["rssi"], rows[p]["csi"])}, actual)
            for other in ("no", "unknown")
        })
        if actual is not None:
            comparison["final_difference"] = difference(views[name]["or"]["final"], views[name]["and"]["final"])
        views[name]["or_minus_and"] = comparison
    result = dict(trial_id=trial, has_truth=actual is not None, views=views, device_abstentions=device_abstentions,
                  decision_counts=prediction["decision_counts"])
    if "policy" in prediction:
        result.update(policy=prediction["policy"], exact_trios=_exact_trios(prediction["methods"], measured_labels))
    return result


def compare_trials(predictions, truths):
    trials, protocols = {}, []
    for prediction in predictions:
        trial = prediction["trial_id"]
        if trial in trials:
            raise ValueError(f"duplicate prediction trial {trial}")
        trials[trial] = compare_trial(prediction, truths.get(trial))
        if trial in truths:
            csi = prediction["inputs"]["csi"]["settings"]
            profile = csi["profile"]
            protocols.append((prediction["window_type"], prediction["width_ms"],
                              prediction["inputs"]["rssi"]["settings"], csi["config"],
                              profile["channel"], profile["layout"], prediction.get("policy")))
    if truths.keys() - trials.keys():
        raise ValueError("truth supplied for a trial with no predictions")
    labeled = [t for t in trials.values() if t["has_truth"]]
    differences = {t["trial_id"]: t["views"]["full"]["or_minus_and"]["final_difference"] for t in labeled}
    pooled = None
    if not labeled:
        reason = "no_labeled_trials"
    elif any(protocol != protocols[0] for protocol in protocols):
        reason = "incompatible_settings_or_window_modes"
    else:
        reason = None
        pooled = {}
        for method in METHODS:
            counts = Counter()
            for trial in labeled:
                final = trial["views"]["full"][method]["final"]
                counts.update({k: final[k] for k in ("tp", "fp", "fn")})
            pooled[method] = scores(**counts)
        pooled["or_minus_and"] = difference(pooled["or"], pooled["and"])
    return dict(trials=trials, trial_count=len(trials), labeled_trials=len(labeled),
                labeled_trials_with_common_pairs=sum(
                    t["views"]["common"]["and"]["decision_coverage"]["expected"] > 0 for t in labeled),
                paired_final_differences=differences, pooled_final_full=pooled, pooling_reason=reason)


def _percent(value):
    return "N/A" if value is None else f"{value:.1%}"


def report_table(report):
    """Markdown rows can be pasted directly into the progress report."""
    lines = [f"Evaluated {report['trial_count']} trial(s). {report['labeled_trials']} had full labels. "
             f"{report['labeled_trials_with_common_pairs']} labeled trial(s) had jointly assessed pairs."]
    for trial in report["trials"].values():
        if "policy" in trial:
            lines.extend(["", f"### {trial['trial_id']} exact trio recovery (experimental)", "",
                          "| Method | Predicted trios | True trios | Exact matches |", "|---|---|---|---|"])
            for method in METHODS:
                row = trial["exact_trios"][method]
                true = row["true"] if trial["has_truth"] else "N/A"
                recovered = row["recovered"] if trial["has_truth"] else "N/A"
                lines.append(f"| {method.upper()} | {row['predicted']} | {true} | {recovered} |")
        for name, view in trial["views"].items():
            lines.extend(["", f"### {trial['trial_id']} ({name})", ""])
            columns = ["Method", "Stage", "Predicted pairs", "Decided / expected"]
            if trial["has_truth"]:
                columns.extend(["TP", "FP", "FN", "Precision", "Recall", "F1"])
            lines.extend(["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)])
            for method in METHODS:
                coverage = view[method]["decision_coverage"]
                assessed = f"{coverage['assessed']}/{coverage['expected']} ({_percent(coverage['fraction'])})"
                for stage in ("candidate", "final"):
                    row = view[method][stage]
                    values = [method.upper(), stage, row["predicted_pairs"], assessed]
                    if trial["has_truth"]:
                        values.extend([row["tp"], row["fp"], row["fn"], _percent(row["precision"]),
                                       _percent(row["recall"]), _percent(row["pairwise_f1"])])
                    lines.append("| " + " | ".join(map(str, values)) + " |")
            extra = view["or_minus_and"]["by_other_decision"]
            lines.extend(["", "OR-only candidates by the other signal's decision", "",
                          "| Other decision | Added pairs |" + (" Correct | False |" if trial["has_truth"] else ""),
                          "|---|---|" + ("---|---|" if trial["has_truth"] else "")])
            for other, counts in extra.items():
                row = f"| {other} | {counts['total']} |"
                if trial["has_truth"]:
                    row += f" {counts['correct']} | {counts['incorrect']} |"
                lines.append(row)
            lost = view["or"]["conflict_loss"]
            message = f"OR withheld {lost['total']} candidate pair(s) due to overlap."
            if trial["has_truth"]:
                message += f" Of those, {lost['correct']} were true and {lost['incorrect']} were false."
            lines.extend(["", message])
        lines.extend(["", "| Method | Devices withheld / manifest | Reasons (device counts) |", "|---|---|---|"])
        for method in METHODS:
            abstentions = trial["device_abstentions"][method]
            reasons = ", ".join(f"{r} ({n})" for r, n in sorted(abstentions["by_reason"].items()))
            lines.append(f"| {method.upper()} | {abstentions['count']}/{abstentions['devices']} | {reasons or 'None'} |")
    if report["pooled_final_full"]:
        lines.extend(["", "### Pooled final groups (full trials)", "",
                      "| Method | TP | FP | FN | F1 |", "|---|---|---|---|---|"])
        for method in METHODS:
            row = report["pooled_final_full"][method]
            lines.append(f"| {method.upper()} | {row['tp']} | {row['fp']} | {row['fn']} | {_percent(row['pairwise_f1'])} |")
    return "\n".join(lines)


def run(args):
    truths = {}
    for path in args.truth or []:
        rows = records(path)
        if isinstance(rows, dict):
            rows = rows["truth"]
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"{path}: expected independent truth records")
        trial = rows[0]["trial_id"]
        if trial in truths:
            raise ValueError(f"duplicate truth file for {trial}")
        truths[trial] = rows
    report = compare_trials((read_json(path) for path in args.predictions), truths)
    experimental = any("policy" in trial for trial in report["trials"].values())
    write_json(args.out, report, exclusive=experimental)
    print(report_table(report))
