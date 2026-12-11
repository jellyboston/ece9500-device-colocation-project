"""Report 2 decision table, hand calculation, input integrity and recording controls."""

from dataclasses import replace
from itertools import combinations

import pytest

from colocation import csi, fusion, fusion_evaluate, fusion_three, windows
from colocation.cli import main
from colocation.pipeline import infer_observations
from colocation.storage import read_json, write_json, write_observations
from run_report2_fusion_demo import CONFIG, make_recording, run


def export(signal, devices, accepted=(), absent=()):
    devices = sorted(devices)
    edges = {tuple(sorted(p)) for p in accepted}
    peers = {a: b for edge in edges for a, b in (edge, edge[::-1])}
    usable = {d: ([] if d in absent else ["p1", "p2", "p3"]) for d in devices}
    method = dict(nominations={d: peers.get(d) for d in devices}, tied_candidates={d: [] for d in devices},
                  status={}, groups=[list(p) for p in sorted(edges)], pair_evidence=[])
    for d in devices:
        if d in peers:
            method["status"][d] = "paired"
        elif d in absent or all(p == d or p in absent for p in devices):
            method["status"][d] = f"insufficient_{signal}"
        else:
            method["status"][d] = "unmatched"
            method["groups"].append([d])
    for pair in combinations(devices, 2):
        overlap = sorted(set(usable[pair[0]]) & set(usable[pair[1]]))
        decision = "unknown" if not overlap else "yes" if pair in edges else "no"
        reasons = {"unknown": "insufficient_shared_coverage", "yes": "mutual_nomination", "no": "matching_rule_declined"}
        method["pair_evidence"].append(dict(devices=list(pair), shared_windows=overlap, eligible=bool(overlap),
                                           scores=[0.1, 0.2] if pair in edges else [0, 0] if overlap else [None, None],
                                           ranks=[1, 1] if pair in edges else [None, None],
                                           decision=decision, reasons=[reasons[decision]]))
    return dict(trial_id="trial", receiver_id="receiver", recording_sha256="recording", window_map_sha256="map",
                window_type="pose", width_ms=None, device_mapping=dict.fromkeys(devices), modality=signal,
                settings={"config": {}, "profile": {"channel": 6, "layout": csi.LAYOUT}} if signal == "csi" else {},
                packet_counts={d: {w: 3 if w in usable[d] else 0 for w in ["p1", "p2", "p3"]}
                                            for d in devices}, usable_windows=usable, methods={"rwr": method})


def labels(devices, groups, trial="trial"):
    return [dict(device_id=d, trial_id=trial, group_id=g) for d, g in zip(devices, groups)]


def scored_export(signal, devices, scores):
    data = export(signal, devices)
    if signal == "rssi":
        data["settings"]["grouping"] = {"min_directional_similarity": 0.0}
    else:
        data["settings"]["config"]["tie_tolerance"] = 1e-9
    for row in data["methods"]["rwr"]["pair_evidence"]:
        score = scores.get("".join(row["devices"]), 0)
        row["scores"] = list(score) if isinstance(score, tuple) else [score, score]
    return data


@pytest.mark.parametrize("csi_links,and_groups", [
    (("AB", "AC", "BC"), [["A", "B", "C"]]),
    (("BC",), [["A"], ["B"], ["C"]]),
])
def test_three_device_fusion_closes_supported_triangle(csi_links, and_groups):
    rssi_links = ("AB", "AC", "BC") if "AB" in csi_links else ("AB", "AC")
    rssi = scored_export("rssi", "ABC", dict.fromkeys(rssi_links, (0.2, 0.1)))
    csi_input = scored_export("csi", "ABC", dict.fromkeys(csi_links, (0.3, 0.4)))
    result = fusion_three.combine(rssi, csi_input)
    assert result["methods"]["and"]["groups"] == and_groups
    assert result["methods"]["or"]["groups"] == [["A", "B", "C"]]
    assert result["policy"]["max_devices_per_group"] == 3
    report = fusion_evaluate.compare_trial(result, labels("ABC", "111"))
    assert report["views"]["full"]["or"]["final"] == dict(predicted_pairs=3, tp=3, fp=0, fn=0,
                                                         precision=1, recall=1, pairwise_f1=1)
    assert report["exact_trios"]["or"] == dict(predicted=1, true=1, recovered=1)
    assert fusion_evaluate.compare_trial(result)["exact_trios"]["or"]["recovered"] is None
    for source in (rssi, csi_input):
        rows = source["methods"]["rwr"]["pair_evidence"]
        rows.reverse()
        for row in rows:
            for key in ("devices", "scores", "ranks", "shared_windows"):
                row[key].reverse()
    assert fusion_three.combine(csi_input, rssi) == result


@pytest.mark.parametrize("extra_link,conflicted", [
    (None, "ABC"),
    ("CD", "ABCD"),
])
def test_three_device_fusion_withholds_open_and_oversized_components(extra_link, conflicted):
    rssi_scores = dict.fromkeys(("AB", "AC", "EF"), 0.8)
    csi_scores = {"EF": 0.8}
    if extra_link:
        rssi_scores["BC"] = 0.8
        csi_scores[extra_link] = 0.8
    result = fusion_three.combine(scored_export("rssi", "ABCDEF", rssi_scores),
                                  scored_export("csi", "ABCDEF", csi_scores))
    groups = result["methods"]["or"]
    assert groups["groups"] == ([["D"], ["E", "F"]] if extra_link is None else [["E", "F"]])
    assert groups["conflicts"][0]["devices"] == list(conflicted)
    assert set(groups["abstentions"]) == set(conflicted)
    assert len(groups["conflicts"][0]["edges"]) == (2 if extra_link is None else 4)


def test_three_device_fusion_preserves_unknowns_and_gates_before_ranking():
    rssi = scored_export("rssi", "ABC", dict.fromkeys(("AB", "AC", "BC"), 0.7))
    csi_input = scored_export("csi", "ABC", {"AB": 0.3, "AC": 0.4, "BC": 0.9})
    csi_input["usable_windows"].update(A=["p1", "p2", "p3", "p4"], C=["p1", "p2", "p4"])
    for counts in rssi["packet_counts"].values():
        counts["p4"] = 0
    for device, counts in csi_input["packet_counts"].items():
        counts.update({w: 3 if w in csi_input["usable_windows"][device] else 0 for w in ("p3", "p4")})
    for row in csi_input["methods"]["rwr"]["pair_evidence"]:
        a, b = row["devices"]
        row["shared_windows"] = sorted(set(csi_input["usable_windows"][a]) & set(csi_input["usable_windows"][b]))
        if len(row["shared_windows"]) < 3:
            row.update(eligible=False, decision="unknown", reasons=["insufficient_shared_coverage"])

    result = fusion_three.combine(rssi, csi_input)
    row = next(p for p in result["pairs"] if p["devices"] == ["B", "C"])
    assert (row["and"], row["or"]) == ("unknown", "yes")
    assert row["evidence"]["csi"]["reasons"] == ["insufficient_shared_coverage"]
    assert row["evidence"]["csi"]["ranks"] == [None, None]
    assert result["methods"]["and"]["groups"] == []
    assert result["methods"]["or"]["groups"] == [["A", "B", "C"]]

    rssi["methods"]["rwr"]["pair_evidence"][-1]["scores"][0] = None
    result = fusion_three.combine(rssi, csi_input)
    row = next(p for p in result["pairs"] if p["devices"] == ["B", "C"])
    assert (row["and"], row["or"]) == ("unknown", "unknown")
    assert row["evidence"]["rssi"]["reasons"] == ["missing_score"]
    assert result["methods"]["or"]["groups"] == []


def test_three_device_fusion_withholds_cutoff_ties_and_keeps_wholly_fitting_ties():
    rssi = scored_export("rssi", "ABCD", {"AB": 0.9, "AC": 0.7, "AD": 0.7})
    csi_input = scored_export("csi", "ABCD", {"AB": 0.8, "AC": 0.8})
    result = fusion_three.combine(rssi, csi_input)
    assert result["inputs"]["rssi"]["nominations"]["A"] == ["B"]
    assert result["inputs"]["rssi"]["tied_candidates"]["A"] == ["C", "D"]
    assert result["inputs"]["csi"]["nominations"]["A"] == ["B", "C"]
    assert result["inputs"]["csi"]["tied_candidates"]["A"] == []
    assert result["pairs"][1]["evidence"]["rssi"]["reasons"] == ["tied_nomination_cutoff"]


def test_three_device_fusion_rejects_incompatible_or_malformed_exports():
    rssi = scored_export("rssi", "ABC", {})
    csi_input = scored_export("csi", "ABC", {})
    with pytest.raises(ValueError, match="window_map_sha256"):
        fusion_three.combine(rssi, dict(csi_input, window_map_sha256="different"))
    with pytest.raises(ValueError, match="recording_sha256"):
        fusion_three.combine(rssi, dict(csi_input, recording_sha256="different"))
    rows = csi_input["methods"]["rwr"]["pair_evidence"]
    for bad in (True, "0.5", float("nan"), float("inf"), 10**500):
        rows[0]["scores"][0] = bad
        with pytest.raises(ValueError, match="finite numeric scores"):
            fusion_three.combine(rssi, csi_input)
    rows.pop(0)
    with pytest.raises(ValueError, match="missing pair evidence"):
        fusion_three.combine(rssi, csi_input)


def test_fusion_evaluation_pools_only_compatible_policies():
    exports = [scored_export(signal, "ABC", dict.fromkeys(("AB", "AC", "BC"), 0.8))
               for signal in fusion.SIGNALS]
    experimental = fusion_three.combine(*exports)
    pair_only = dict(fusion.combine(*exports), trial_id="pair-only")
    truth = labels("ABC", "111")
    report = fusion_evaluate.compare_trials([experimental, pair_only],
                                           {"trial": truth, "pair-only": labels("ABC", "111", "pair-only")})
    assert report["pooled_final_full"] is None
    assert report["pooling_reason"] == "incompatible_settings_or_window_modes"
    assert "exact trio recovery (experimental)" in fusion_evaluate.report_table(report)


@pytest.mark.parametrize("rssi,csi_decision,both,either", [
    ("yes", "yes", "yes", "yes"), ("yes", "no", "no", "yes"), ("yes", "unknown", "unknown", "yes"),
    ("no", "yes", "no", "yes"), ("no", "no", "no", "no"), ("no", "unknown", "no", "unknown"),
    ("unknown", "yes", "unknown", "yes"), ("unknown", "no", "no", "unknown"),
    ("unknown", "unknown", "unknown", "unknown"),
])
def test_decision_table_and_input_order(rssi, csi_decision, both, either):
    inputs = [export(s, "AB", ["AB"] if d == "yes" else [], ["B"] if d == "unknown" else [])
              for s, d in zip(fusion.SIGNALS, (rssi, csi_decision))]
    result = fusion.combine(*inputs)
    pair, = result["pairs"]
    assert (pair["and"], pair["or"]) == (both, either)
    assert [pair["evidence"][s]["decision"] for s in fusion.SIGNALS] == [rssi, csi_decision]
    for source in inputs:
        row = source["methods"]["rwr"]["pair_evidence"][0]
        for key in ("devices", "ranks", "scores", "shared_windows"):
            row[key].reverse()
    assert fusion.combine(*inputs[::-1]) == result


def test_hand_example_and_pooled_counts():
    rssi = export("rssi", "ABCDEF", ["AB", "CD"])
    csi_export = export("csi", "ABCDEF", ["AB", "EF"])
    pred = fusion.combine(rssi, csi_export)
    rssi["methods"]["rwr"]["pair_evidence"].reverse()
    assert fusion.combine(rssi, csi_export) == pred
    truth = labels("ABCDEF", "112234")
    report = fusion_evaluate.compare_trial(pred, truth)
    expected = {"rssi": (2, 0, 0, 1), "csi": (1, 1, 1, 0.5), "and": (1, 0, 1, 2/3), "or": (2, 1, 0, 0.8)}
    for view in report["views"].values():
        for name, (tp, fp, fn, f1) in expected.items():
            metrics = view[name]
            assert metrics["decision_coverage"] == dict(assessed=15, expected=15, fraction=1)
            assert metrics["candidate"] == metrics["final"]
            assert metrics["final"] == dict(predicted_pairs=tp+fp, tp=tp, fp=fp, fn=fn,
                                             precision=tp/(tp+fp), recall=tp/(tp+fn), pairwise_f1=f1)
        added = view["or_minus_and"]
        assert added["by_other_decision"]["no"] == dict(total=2, correct=1, incorrect=1)
        assert added["final_difference"]["pairwise_f1"] == pytest.approx(0.8 - 2/3)

    second = fusion.combine(export("rssi", "AB"), export("csi", "AB", ["AB"]))
    second["trial_id"] = "second"
    multi = fusion_evaluate.compare_trials([pred, second], {"trial": truth, "second": labels("AB", "11", "second")})
    assert multi["pooled_final_full"]["or"] == fusion_evaluate.scores(3, 1, 0)
    assert multi["pooled_final_full"]["and"] == fusion_evaluate.scores(1, 0, 2)
    assert multi["labeled_trials_with_common_pairs"] == 2
    assert multi["paired_final_differences"]["second"]["pairwise_f1"] == 1
    second["width_ms"], second["window_type"] = 1000, "time"
    multi = fusion_evaluate.compare_trials([second, pred], {"trial": truth, "second": labels("AB", "11", "second")})
    assert multi["pooled_final_full"] is None and multi["pooling_reason"]


def test_conflicts_keep_every_edge_and_filter_after_grouping():
    # A-B wins RSSI while A-C wins CSI. An unrelated D-E survives.
    pred = fusion.combine(export("rssi", "ABCDE", ["AB", "DE"]),
                          export("csi", "ABCDE", ["AC", "DE"], absent=["B"]))
    result = pred["methods"]["or"]
    assert result["groups"] == [["D", "E"]]
    assert result["conflicts"] == [dict(devices=["A", "B", "C"], edges=[
        dict(devices=["A", "B"], supported_by=["rssi"]), dict(devices=["A", "C"], supported_by=["csi"]),
    ])]
    assert result["abstentions"] == {d: ["fusion_conflict"] for d in "ABC"}
    report = fusion_evaluate.compare_trial(pred, labels("ABCDE", "12133"))
    assert report["device_abstentions"]["or"] == dict(count=3, devices=5, fraction=0.6, by_reason={"fusion_conflict": 3})
    full, common = report["views"]["full"], report["views"]["common"]
    assert full["or"]["conflict_loss"] == dict(total=2, correct=1, incorrect=1)
    assert full["or_minus_and"]["by_other_decision"]["unknown"] == dict(total=1, correct=0, incorrect=1)
    assert common["or"]["decision_coverage"]["expected"] == 6
    assert common["or"]["conflict_loss"] == dict(total=1, correct=1, incorrect=0)
    assert common["or"]["final"]["fn"] == 1  # Removing B for scoring cannot restore A-C.
    assert full["csi"]["decision_coverage"]["assessed"] == 6


def test_unknowns_zero_denominators_and_no_truth():
    pred = fusion.combine(export("rssi", "AB", absent=["B"]), export("csi", "AB", absent=["A"]))
    assert pred["methods"]["and"]["abstentions"] == {d: ["insufficient_shared_coverage"] for d in "AB"}
    report = fusion_evaluate.compare_trial(pred, labels("AB", "11"))
    assert report["views"]["full"]["and"]["final"]["fn"] == 1
    common = report["views"]["common"]["or"]
    assert common["decision_coverage"] == dict(assessed=0, expected=0, fraction=None)
    assert all(common["final"][k] is None for k in ("precision", "recall", "pairwise_f1"))
    table = fusion_evaluate.report_table(fusion_evaluate.compare_trials([pred], {"trial": labels("AB", "11")}))
    assert "0/0 (N/A)" in table and "| OR | final |" in table
    unlabeled = fusion_evaluate.compare_trials([pred], {})
    assert unlabeled["labeled_trials"] == 0 and unlabeled["pooled_final_full"] is None
    assert unlabeled["trials"]["trial"]["views"]["full"]["or"]["final"] == dict(predicted_pairs=0)


@pytest.mark.parametrize("field", fusion.CONTEXT)
def test_incompatible_inputs(field):
    a, b = export("rssi", "AB"), export("csi", "AB")
    b[field] = "different"
    with pytest.raises(ValueError, match=field):
        fusion.combine(a, b)


def test_incomplete_exports_and_partial_labels_are_errors(tmp_path):
    a, b = export("rssi", "ABC"), export("csi", "ABC")
    row = b["methods"]["rwr"]["pair_evidence"].pop()
    with pytest.raises(ValueError, match="missing pair"):
        fusion.combine(a, b)
    b["methods"]["rwr"]["pair_evidence"].extend([row, row])
    with pytest.raises(ValueError, match="duplicate"):
        fusion.combine(a, b)
    b["methods"]["rwr"]["pair_evidence"].pop()
    pred = tmp_path / "fusion.json"
    write_json(pred, fusion.combine(a, b))
    truth = tmp_path / "truth.json"
    write_json(truth, labels("AB", "11"))
    out = tmp_path / "metrics.json"
    assert main(["evaluate-fusion", "--predictions", str(pred), "--truth", str(truth), "--out", str(out)]) == 2
    assert not out.exists()
    assert main(["evaluate-fusion", "--predictions", str(pred), "--out", str(pred)]) == 2


def test_seeded_end_to_end_and_null_packet(tmp_path):
    run(tmp_path, seed=9500)
    pred = read_json(tmp_path / "fusion.json")
    full = read_json(tmp_path / "metrics.json")["trials"]["fusion_demo"]["views"]["full"]
    assert full["or_minus_and"]["candidate_added"] == dict(total=2, correct=1, incorrect=1)
    assert full["and"]["final"]["fp"] == 1  # G-H is a shared mistake.
    assert read_json(tmp_path / "provenance.json")["random_seed"] == 9500
    assert sum(sum(w.values()) for w in pred["inputs"]["csi"]["packet_counts"].values()) == 160

    rows = make_recording(9500)
    rows[0] = replace(rows[0], csi_magnitudes=None)
    path, window_file = tmp_path / "modified.jsonl", tmp_path / "modified_windows.json"
    write_observations(path, rows)
    assert main(["prepare-windows", "--input", str(path), "--time-ms", "1000", "--out", str(window_file)]) == 0
    selected, window_map = windows.mapped(rows, path, window_file)
    assert window_map["assignments"] == read_json(tmp_path / "windows.json")["assignments"]
    config = read_json(CONFIG / "report1.json")
    rssi = fusion.rssi_export(infer_observations(selected, config), selected, config, window_map, window_file, [])
    assert rssi["packet_counts"] == pred["inputs"]["rssi"]["packet_counts"]
    cells, _, _ = csi.infer(selected, sorted(rssi["packet_counts"]), window_map, read_json(CONFIG / "report2_csi.json"),
                            read_json(tmp_path / "profile.json"), {})
    for cell in cells:
        previous = pred["inputs"]["csi"]["packet_counts"][cell["device"]][cell["window"]]
        changed = cell["device"] == "A" and cell["window"] == window_map["assignments"]["0"]
        assert cell["csi_packets"] == previous - int(changed)


def test_rssi_export_preserves_an_exact_lexical_tie_and_score_gate(tmp_path):
    from colocation.grouping import mutual_topk

    rows = [replace(r, pose_id=str(r.device_time_ms // 1000)) for r in make_recording(7) if r.device_id in "ABC"]
    config = read_json(CONFIG / "report1.json")
    result = infer_observations(rows, config)
    # Use exact directional scores so floating-point walk convergence cannot remove the tie.
    result.rwr_scores = dict(zip([("A", "B"), ("A", "C"), ("B", "A"), ("C", "A")], [0.2, 0.2, 0.1, 0.15]))
    result.similarity_graph = mutual_topk(result.rwr_scores)
    assert result.similarity_graph.has_edge("A", "B")
    path = tmp_path / "map.json"
    mapping = dict(intervals={r.pose_id: [] for r in rows}, trial_id="trial", receiver_id="RX",
                   recording_sha256="hash", width_ms=None, window_type="pose")
    write_json(path, mapping)
    method = fusion.rssi_export(result, rows, config, mapping, path, [])["methods"]["rwr"]
    assert method["tied_candidates"]["A"] == ["B", "C"]
    assert method["nominations"]["A"] is None
    for row in method["pair_evidence"][:2]:
        assert row["scores"][0] == 0.2 and row["decision"] == "unknown" and row["reasons"] == ["tied_best_score"]
    assert method["pair_evidence"][-1]["decision"] == "no"
    result.rwr_scores["A", "B"] = 0.25
    config["grouping"]["min_directional_similarity"] = 0.11
    method = fusion.rssi_export(result, rows, config, mapping, path, [])["methods"]["rwr"]
    assert method["pair_evidence"][0]["decision"] == "no"


def test_or_abstains_on_an_entire_chain():
    pred = fusion.combine(export("rssi", "ABCDEF", ["AB", "CD", "EF"]), export("csi", "ABCDEF", ["BC"]))
    result = pred["methods"]["or"]
    assert result["groups"] == [["E", "F"]]
    component, = result["conflicts"]
    assert component["devices"] == list("ABCD")
    assert [edge["devices"] for edge in component["edges"]] == [list("AB"), list("BC"), list("CD")]


def test_rssi_adapter_does_not_promote_a_runner_up_after_coverage_gate(tmp_path):
    rows = [replace(r, pose_id=str(r.device_time_ms // 1000)) for r in make_recording(3)
            if r.device_id in "ABC" and not (r.device_id == "A" and r.device_time_ms >= 3000)
            and not (r.device_id == "B" and r.device_time_ms < 2000)]
    result = infer_observations(rows, read_json(CONFIG / "report1.json"))
    # A and B each have three stops, with only one in common. C has all five.
    result.rwr_scores = {("A", "B"): 0.3, ("A", "C"): 0.2, ("B", "A"): 0.3, ("C", "A"): 0.25}
    path = tmp_path / "windows.json"
    mapping = dict(intervals={r.pose_id: [] for r in rows}, trial_id="fusion_demo", receiver_id="RX1",
                   recording_sha256="test", width_ms=None, window_type="pose")
    write_json(path, mapping)
    method = fusion.rssi_export(result, rows, read_json(CONFIG / "report1.json"), mapping, path, [])["methods"]["rwr"]
    ab, ac, _ = method["pair_evidence"]
    assert ab["shared_windows"] == ["2"] and ab["decision"] == "unknown"
    assert ac["eligible"] and ac["decision"] == "no" and ac["ranks"] == [2, 1]


def test_one_manifest_device_has_no_candidate_or_truth_pairs():
    pred = fusion.combine(export("rssi", "A"), export("csi", "A"))
    report = fusion_evaluate.compare_trial(pred, labels("A", "1"))
    assert pred["pairs"] == []
    for name in fusion.RULES:
        assert pred["methods"][name]["abstentions"] == {"A": ["no_peer"]}
        assert report["views"]["full"][name]["final"]["pairwise_f1"] is None
