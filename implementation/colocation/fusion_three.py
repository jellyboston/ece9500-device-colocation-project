"""Experimental fusion with two nominations per device and a three-device limit."""

from math import isfinite

from . import fusion


POLICY = {
    "name": "fusion-three",
    "version": 1,
    "max_devices_per_group": 3,
    "max_nominations_per_device": 2,
    "rank_after_coverage_gate": True,
    "tie_policy": "withhold_block_at_nomination_cutoff",
    "group_policy": "complete_connected_components",
}


def _nominate(candidates, tolerance):
    ranked = sorted(candidates.items(), key=lambda item: (-item[1], item[0]))
    ranks, nominations, ties = {}, [], []
    start = 0
    limit = POLICY["max_nominations_per_device"]
    while start < len(ranked):
        end = start + 1
        while end < len(ranked) and ranked[start][1] - ranked[end][1] <= tolerance:
            end += 1
        peers = [peer for peer, _ in ranked[start:end]]
        ranks.update(dict.fromkeys(peers, start + 1))
        if end <= limit:
            nominations.extend(peers)
        elif start < limit:
            ties.extend(peers)
        start = end
    return ranks, nominations, ties


def _rank_signal(signal, devices, table, settings):
    minimum = settings["grouping"]["min_directional_similarity"] if signal == "rssi" else 0.0
    tolerance = settings["config"]["tie_tolerance"] if signal == "csi" else 0.0
    candidates = {device: {} for device in devices}
    unresolved = {}
    for pair, row in table.items():
        a, b = pair
        forward, reverse = row["scores"]
        for score in (forward, reverse):
            if score is not None:
                error = f"{signal}: expected finite numeric scores or null for {pair}"
                try:
                    valid = type(score) in (int, float) and isfinite(score)
                except OverflowError:
                    raise ValueError(error) from None
                if not valid:
                    raise ValueError(error)
        if not isinstance(row["eligible"], bool):
            raise ValueError(f"{signal}: expected a coverage eligibility flag for {pair}")
        if not row["eligible"]:
            unresolved[pair] = "insufficient_shared_coverage"
        elif forward is None or reverse is None:
            unresolved[pair] = "missing_score"
        else:
            if forward > 0 and forward >= minimum:
                candidates[a][b] = forward
            if reverse > 0 and reverse >= minimum:
                candidates[b][a] = reverse

    ranks, nominations, ties = {}, {}, {}
    for device, scores in candidates.items():
        ranks[device], nominations[device], ties[device] = _nominate(scores, tolerance)

    decisions = {}
    for (a, b), row in table.items():
        reason = unresolved.get((a, b))
        if reason:
            decision = "unknown"
        elif b in ties[a] or a in ties[b]:
            decision, reason = "unknown", "tied_nomination_cutoff"
        elif b in nominations[a] and a in nominations[b]:
            decision, reason = "yes", "mutual_nomination"
        else:
            decision, reason = "no", "matching_rule_declined"
        decisions[a, b] = dict(row, decision=decision, reasons=[reason],
                               ranks=[ranks[a].get(b), ranks[b].get(a)])
    return decisions, nominations, ties


def combine(first, second):
    context, devices, tables, inputs, _ = fusion._read_inputs(first, second)
    for signal in fusion.SIGNALS:
        details = inputs[signal]
        tables[signal], details["nominations"], details["tied_candidates"] = _rank_signal(
            signal, devices, tables[signal], details["settings"]
        )
    rows = fusion._combine_pairs(devices, tables)
    methods = {
        method: fusion._group(devices, rows, method, max_devices=POLICY["max_devices_per_group"])
        for method in (*fusion.SIGNALS, *fusion.RULES)
    }
    return dict(**context, policy=POLICY.copy(), inputs=inputs, pairs=rows,
                methods=methods, decision_counts=fusion._decision_counts(rows))
