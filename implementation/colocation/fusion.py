"""Combine two complete graph decision tables from the same receiver recording."""

from collections import Counter, defaultdict
from itertools import combinations

import networkx as nx

from .grouping import decide_pairs
from .models import identifier, integer
from .windows import digest


SIGNALS = ("rssi", "csi")
RULES = ("and", "or")
DECISIONS = ("no", "unknown", "yes")
CONTEXT = ("trial_id", "receiver_id", "recording_sha256", "window_map_sha256",
           "window_type", "width_ms", "device_mapping")


def export_context(mapping, map_path, modality, manifest, packets, usable, settings):
    macs = {d.device_id: d.mac for d in manifest}
    return dict(
        trial_id=mapping["trial_id"], receiver_id=mapping["receiver_id"],
        recording_sha256=mapping["recording_sha256"], window_map_sha256=digest(map_path),
        window_type=mapping["window_type"], width_ms=mapping["width_ms"],
        device_mapping={d: macs.get(d) for d in packets}, modality=modality,
        packet_counts=packets, usable_windows={d: sorted(ws) for d, ws in usable.items()},
        settings=settings,
    )


def rssi_export(result, rows, config, mapping, map_path, manifest):
    """Adapt the K=2 walk without promoting a lower-ranked partner after coverage gating."""
    devices = result.devices
    counts = Counter((r.device_id, r.pose_id) for r in rows)
    packets = {d: {w: counts[d, w] for w in mapping["intervals"]} for d in devices}
    usable = {d: set() for d in devices}
    for cell in result.pose_rssi:
        usable[cell.device_id].add(cell.pose_id)
    enough = {d for d in devices if len(usable[d]) >= config["rssi"]["min_poses_per_device"]}
    shared = {}
    for a, b in combinations(devices, 2):
        overlap = sorted(usable[a] & usable[b])
        shared[a, b] = dict(shared_windows=overlap, eligible=(
            a in enough and b in enough and len(overlap) >= config["rssi"]["min_shared_poses"]
        ))
    settings = {name: config[name] for name in ("rssi", "rwr", "grouping")}
    context = export_context(mapping, map_path, "rssi", manifest, packets, usable, settings)
    method = decide_pairs(devices, shared, result.rwr_scores, 0.0, modality="rssi",
                          min_score=config["grouping"]["min_directional_similarity"])
    return dict(**context, methods={"rwr": method})


def _read_signal(export, devices):
    signal = export["modality"]
    method = export["methods"]["rwr"]
    counts, usable = export["packet_counts"], export["usable_windows"]
    for field in (counts, usable, method["tied_candidates"], method["nominations"], method["status"]):
        if set(field) != set(devices):
            raise ValueError(f"{signal}: incomplete device table")
    window_ids = set(counts[devices[0]])
    for d in devices:
        if set(counts[d]) != window_ids or not set(usable[d]) <= window_ids:
            raise ValueError(f"{signal}: inconsistent coverage windows for {d}")
        for count in counts[d].values():
            integer(count, "window packet count")
    pairs = {}
    for row in method["pair_evidence"]:
        ends = row["devices"]
        if not isinstance(ends, list) or len(ends) != 2:
            raise ValueError(f"{signal}: expected two device IDs per pair")
        pair = tuple(sorted(ends))
        if pair in pairs or pair[0] == pair[1] or any(d not in counts for d in pair):
            raise ValueError(f"{signal}: duplicate or invalid pair {pair}")
        shared = sorted(set(usable[pair[0]]) & set(usable[pair[1]]))
        if sorted(row["shared_windows"]) != shared:
            raise ValueError(f"{signal}: inconsistent shared windows for {pair}")
        decision = row["decision"]
        reasons = row["reasons"]
        if decision not in DECISIONS or not isinstance(reasons, list) or not reasons:
            raise ValueError(f"{signal}: invalid decision or missing reason for {pair}")
        evidence = dict(decision=decision, reasons=sorted(reasons), eligible=row["eligible"],
                        shared_windows=shared)
        for field in ("scores", "ranks"):
            if len(row[field]) != 2:
                raise ValueError(f"{signal}: expected two directional {field} for {pair}")
            evidence[field] = list(row[field]) if pair[0] == ends[0] else row[field][::-1]
        pairs[pair] = evidence
    if set(pairs) != set(combinations(devices, 2)):
        raise ValueError(f"{signal}: missing pair evidence; export every expected pair")
    accepted = {p for p in pairs if pairs[p]["decision"] == "yes"}
    groups = method["groups"]
    grouped = [d for g in groups for d in g]
    if (any(len(g) not in (1, 2) for g in groups) or len(grouped) != len(set(grouped))
            or not set(grouped) <= set(devices)
            or {tuple(sorted(g)) for g in groups if len(g) == 2} != accepted):
        raise ValueError(f"{signal}: inconsistent groups and mutual pair decisions")
    details = dict(method="rwr", packet_counts=counts, usable_windows={d: sorted(usable[d]) for d in devices},
                   settings=export["settings"])
    details.update(nominations=method["nominations"],
                   tied_candidates={d: sorted(peers) for d, peers in method["tied_candidates"].items()})
    return pairs, details


def _group(devices, rows, name, *, max_devices=2):
    graph = nx.Graph()
    unresolved = defaultdict(set)
    signals = SIGNALS if name in RULES else (name,)
    for row in rows:
        a, b = row["devices"]
        decision = row[name]
        if decision == "yes":
            graph.add_edge(a, b, supported_by=[s for s in signals if row[s] == "yes"])
        elif decision == "unknown":
            for s in signals:
                if row[s] == "unknown":
                    for d in (a, b):
                        unresolved[d].update(row["evidence"][s]["reasons"])
    groups, conflicts, status, abstentions = [], [], {}, {}
    for component in nx.connected_components(graph):
        members = sorted(component)
        if len(members) == 2 or (
            max_devices == 3 and len(members) == 3 and graph.subgraph(component).number_of_edges() == 3
        ):
            groups.append(members)
            status.update(dict.fromkeys(members, "paired"))
        else:
            edges = [
                dict(devices=sorted((a, b)), supported_by=support)
                for a, b, support in graph.subgraph(component).edges(data="supported_by")
            ]
            conflicts.append(dict(devices=members, edges=sorted(edges, key=lambda edge: edge["devices"])))
            for d in members:
                status[d] = "ambiguous"
                abstentions[d] = ["fusion_conflict"]
    for d in devices:
        if d in status:
            continue
        if unresolved[d] or len(devices) == 1:
            status[d] = "abstained"
            abstentions[d] = sorted(unresolved[d]) or ["no_peer"]
        else:
            status[d] = "unmatched"
            groups.append([d])
    return dict(groups=sorted(groups), status=status, abstentions=abstentions,
                conflicts=sorted(conflicts, key=lambda c: c["devices"]))


def _read_inputs(first, second):
    for source in (first, second):
        if "device_mapping" not in source or "methods" not in source:
            raise ValueError("fusion requires current graph exports; rerun infer (K=2) and infer-csi with one --window-map")
    sources = {s["modality"]: s for s in (first, second)}
    if set(sources) != set(SIGNALS):
        raise ValueError("fusion needs one RSSI and one CSI graph export")
    context = {}
    for key in CONTEXT:
        if first[key] != second[key]:
            raise ValueError(f"incompatible graph exports: {key} differs")
        context[key] = first[key]
    excluded = first.get("excluded_reference_transmitters", [])
    if excluded != second.get("excluded_reference_transmitters", []):
        raise ValueError("incompatible graph exports: reference transmitter exclusions differ")
    if excluded:
        context["excluded_reference_transmitters"] = excluded
    devices = sorted(context["device_mapping"])
    if not devices or context["window_type"] not in ("time", "pose"):
        raise ValueError("expected a device manifest and a valid shared window mode")
    for key in ("trial_id", "receiver_id", "recording_sha256", "window_map_sha256"):
        identifier(context[key], key)
    tables, inputs = {}, {}
    for s in SIGNALS:
        tables[s], inputs[s] = _read_signal(sources[s], devices)
    if set(inputs["rssi"]["packet_counts"][devices[0]]) != set(inputs["csi"]["packet_counts"][devices[0]]):
        raise ValueError("graph exports count different windows")
    return context, devices, tables, inputs, sources


def _combine_pairs(devices, tables):
    rows = []
    for pair in combinations(devices, 2):
        rssi, csi = (tables[s][pair]["decision"] for s in SIGNALS)
        # With no < unknown < yes, AND takes the lower decision and OR the higher.
        both, either = sorted((rssi, csi), key=DECISIONS.index)
        rows.append({"devices": list(pair), "rssi": rssi, "csi": csi, "and": both, "or": either,
                     "evidence": {s: tables[s][pair] for s in SIGNALS}})
    return rows


def _decision_counts(rows):
    agreements = Counter((row["rssi"], row["csi"]) for row in rows)
    return {a: {b: agreements[a, b] for b in DECISIONS} for a in DECISIONS}


def combine(first, second):
    context, devices, tables, inputs, sources = _read_inputs(first, second)
    rows = _combine_pairs(devices, tables)
    methods = {rule: _group(devices, rows, rule) for rule in RULES}
    for s in SIGNALS:
        # The single-signal baseline uses the source's actual groups and device statuses.
        source = sources[s]["methods"]["rwr"]
        status = source["status"]
        abstentions = {d: ["tied_best_score" if v == "ambiguous" else "insufficient_shared_coverage"]
                       for d, v in status.items() if v in ("ambiguous", f"insufficient_{s}")}
        methods[s] = dict(groups=sorted(sorted(g) for g in source["groups"]), status=status,
                          abstentions=abstentions, conflicts=[])
    return dict(**context, inputs=inputs, pairs=rows, methods=methods, decision_counts=_decision_counts(rows))
