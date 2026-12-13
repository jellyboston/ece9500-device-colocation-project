"""Shared, read-only loaders for downstream evaluation experiments."""
from __future__ import annotations

import csv
import json
from itertools import combinations
from pathlib import Path

from colocation import heterogeneous, windows
from colocation.config import load_config
from colocation.models import reference_transmitter_ids
from colocation.pipeline import infer_observations
from colocation.storage import load_observations
from experiments import comprehensive_colocation_evaluation as comprehensive
from experiments import heterogeneous_rwr_dimred as dimred
from experiments import heterogeneous_rwr_exploration as full

ROOT = Path(__file__).resolve().parents[2]
DEC11_INPUTS = ROOT / "final-evaluation/dec11_breaking_point_tests/inputs"
DEC11 = ("dec11_1ft_20261211-192128", "dec11_3ft_20261211-190604", "dec11_4ft_20261211-191506",
         "dec11_7ft_real_20261211-185550", "dec11_14ft_20261211-192759", "u_patrol04_dec11_20261211-174423")
METHODS = comprehensive.METHODS
FROZEN = {
    "frozen_pearson_threshold": .60,
    "direct": {"weights": {"rssi": 1., "csi_amplitude": 2., "csi_iqr": 1.}, "transform": "identity", "threshold": .48121016073721196},
    "full_rwr": {"restart_probability": .10, "cross_layer_probability": .10, "top_k": "all", "transform": "power_2", "threshold": .15348393977464725},
    # This is intentionally a fixed candidate, not the prior fold-adaptive
    # winner: the full three-layer pool-13 setting recurred in two folds.
    "reduced_rwr": {"representation": "pool13_median_packet__robust_log", "layers": ("rssi", "csi_amplitude", "csi_iqr"),
                    "restart_probability": .20, "cross_layer_probability": .10, "top_k": "all", "transform": "above_chance", "threshold": .1213642997533961},
}


def write_csv(path, rows):
    if not rows:
        return
    with Path(path).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)


def truth_groups(truth):
    result = {}
    for row in truth:
        result.setdefault(row["group_id"], []).append(row["device_id"])
    return list(result.values())


def dec7_data():
    return comprehensive.load_data()


def dec7_outputs(data):
    calibrated, reduced = comprehensive.settings()
    pcas = comprehensive.pca_by_held(data)
    return {name: comprehensive.infer_trial(name, state, data, calibrated, reduced, pcas) for name, state in data.items()}


def dec11_state(name):
    if name == "u_patrol04_dec11_20261211-174423":
        directory = ROOT / "wisniff/src/trials" / name
        source = directory / "canonical/observations.jsonl"
        map_path = ROOT / "final-evaluation/u_patrol04_dec11/three-device-fusion" / name / "fusion-three-channel11-replay/epoch_1/windows.json"
        truth_path = ROOT / "final-evaluation/u_patrol04_dec11/three-device-fusion" / name / "fusion-three-channel11-replay/truth.json"
    else:
        directory = DEC11_INPUTS / name
        source = directory / "canonical/observations.jsonl"
        map_path, truth_path = directory / "windows.json", directory / "truth.json"
    rows, mapping = windows.mapped(load_observations(source, csi_errors={}), source, map_path)
    models = windows.devices_for(source, directory / "canonical/devices.jsonl")
    excluded = reference_transmitter_ids(models) | {"TX1", "TX2"}
    devices = [item.device_id for item in models if item.device_id not in excluded]
    rows = [row for row in rows if row.device_id in devices]
    truth = json.loads(truth_path.read_text())
    base = dimred.make_base(rows, mapping, set(devices), truth)
    return {"rows": rows, "mapping": mapping, "devices": sorted(devices), "device_models": [item for item in models if item.device_id in devices],
            "truth": truth, "base": base, "window_type": json.loads(map_path.read_text())["window_type"]}


def symmetric(scores, devices, *, unit=False):
    output = {}
    for left, right in combinations(devices, 2):
        values = [scores[pair] for pair in ((left, right), (right, left)) if pair in scores and scores[pair] is not None]
        if values:
            value = sum(values) / len(values)
            output[left, right] = output[right, left] = (value + 1) / 2 if unit else value
    return output


def dec11_outputs(state):
    """Apply pre-December-11 frozen settings without any data-dependent tuning."""
    devices, rows = state["devices"], state["rows"]
    original = infer_observations(rows, load_config(ROOT / "implementation/config/report1_k3.json"), state["device_models"])
    rwr_score = symmetric(original.rwr_scores, devices)
    pearson_score = symmetric(original.pearson_scores, devices, unit=True)
    features = full.extract_features(rows, devices)[0]
    full_sims, _ = full.layer_similarities(features, devices)
    direct_score, _ = heterogeneous.direct_association(devices, full_sims, **{k: FROZEN["direct"][k] for k in ("weights", "transform")})
    full_score, _, _ = heterogeneous.rwr_association(devices, full_sims, **{k: FROZEN["full_rwr"][k] for k in ("restart_probability", "cross_layer_probability", "top_k", "transform")})
    rep = FROZEN["reduced_rwr"]["representation"]
    amp = dimred.similarities(*dimred.features(state["base"], rep, {}), devices)
    iqr = dimred.similarities(*dimred.features(state["base"], rep, {}), devices)
    reduced_sims, _ = dimred.merge_layers(amp, iqr)
    reduced_score, _, _ = heterogeneous.rwr_association(devices, dimred.rwr_masks(reduced_sims, set(FROZEN["reduced_rwr"]["layers"])),
        **{k: FROZEN["reduced_rwr"][k] for k in ("restart_probability", "cross_layer_probability", "top_k", "transform")})
    return {
        "original_rssi_rwr": (original.groups, rwr_score),
        "original_pearson": (original.baseline_groups, pearson_score),
        "frozen_pearson_complete": (heterogeneous.complete_linkage(devices, pearson_score, FROZEN["frozen_pearson_threshold"]), pearson_score),
        "calibrated_direct_three_layer": (heterogeneous.complete_linkage(devices, direct_score, FROZEN["direct"]["threshold"]), direct_score),
        "full_tone_heterogeneous_rwr": (heterogeneous.complete_linkage(devices, full_score, FROZEN["full_rwr"]["threshold"]), full_score),
        "reduced_csi_heterogeneous_rwr": (heterogeneous.complete_linkage(devices, reduced_score, FROZEN["reduced_rwr"]["threshold"]), reduced_score),
    }
