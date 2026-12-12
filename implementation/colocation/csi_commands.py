"""CLI adapters for shared window preparation and CSI inference."""

from pathlib import Path
from tempfile import TemporaryDirectory

from statistics import fmean

import networkx as nx
import numpy as np

from . import csi, windows
from .fusion import export_context
from .evaluate import score_groups
from .models import reference_transmitter_ids
from .plots import plt, _save, plot_similarity_graph
from .storage import load_observations, read_json, write_json


SUBCARRIER_INDICES = (*range(-26, 0), *range(1, 27))


def add_commands(actions):
    legacy = actions.add_parser(
        "convert-merged-csi", help="Convert legacy ESP32/Uno CSV to native observations"
    )
    for key in ("input", "out"):
        legacy.add_argument("--" + key, type=Path, required=True)
    for key in ("receiver-id", "trial-id"):
        legacy.add_argument("--" + key, required=True)
    prep = actions.add_parser("prepare-windows", help="Build shared assignments on a single receiver clock")
    prep.add_argument("--input", type=Path, required=True)
    mode = prep.add_mutually_exclusive_group(required=True)
    mode.add_argument("--poses", type=Path, help="Verified receiver-clock pose intervals in JSON or JSONL")
    mode.add_argument("--time-ms", type=int, help="Exploratory bin width in milliseconds")
    prep.add_argument("--out", type=Path, required=True)
    infer = actions.add_parser("infer-csi", help="Predict from four CSI amplitude bands")
    for key in ("input", "window-map", "config", "profile", "out"):
        infer.add_argument("--" + key, type=Path, required=True)
    infer.add_argument("--devices", type=Path)
    ev = actions.add_parser("evaluate-csi", help="Evaluate assessed CSI devices against independent truth")
    for key in ("predictions", "truth", "out"):
        ev.add_argument("--" + key, required=True, type=Path)


def plot_device_graph(result, devices, path):
    graph = nx.Graph()
    graph.add_edges_from(pair["devices"] for pair in result["pair_evidence"] if pair["decision"] == "yes")
    status_labels = {"ambiguous": "Tied top score", "insufficient_csi": "Insufficient CSI"}
    notes = {device: status_labels[status] for device, status in result["status"].items()
             if status in status_labels}
    plot_similarity_graph(graph, devices, result["groups"], path,
                          title="CSI device similarity graph (mutual RWwR matches)",
                          node_notes=notes)


def plot_band_fingerprints(features, mapping, path):
    window_type = mapping["window_type"]
    title = "CSI band fingerprints by stop" if window_type == "pose" else "CSI band fingerprints by time window"
    if not features:
        fig, ax = plt.subplots(figsize=(9, 4))
        ax.set_title(title)
        ax.text(0.5, 0.5, "No device–window cells passed the CSI packet-count gate",
                ha="center", va="center", transform=ax.transAxes)
        ax.set_axis_off()
        _save(fig, path)
        return

    intervals = mapping["intervals"]
    window_ids = sorted(intervals, key=intervals.get)
    fingerprints = {(row["device"], row["window"]): row["bands"] for row in features}
    fig, axes = plt.subplots(2, 2, figsize=(11, 6), sharex=True, sharey=True)
    for device in sorted({row["device"] for row in features}):
        bands = np.array([fingerprints.get((device, window), [np.nan] * 4) for window in window_ids])
        for index, ax in enumerate(axes.flat):
            ax.plot(bands[:, index], "o-", markersize=3, linewidth=1.4, label=device)

    for index, ax in enumerate(axes.flat):
        first, last = SUBCARRIER_INDICES[index * 13], SUBCARRIER_INDICES[index * 13 + 12]
        ax.set_title(f"Band {index + 1} · Subcarriers {first:+d} to {last:+d}")
        ax.grid(alpha=0.25)
    ticks = np.linspace(0, len(window_ids) - 1, min(len(window_ids), 12), dtype=int)
    for ax in axes[1]:
        ax.set_xticks(ticks, [window_ids[index] for index in ticks], rotation=40, ha="right")
    fig.suptitle(title)
    fig.supxlabel("Receiver stop ID (capture order)" if window_type == "pose" else "Receiver-time window ID")
    fig.supylabel("Median normalized amplitude")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0), ncol=min(len(labels), 5))
    _save(fig, path)


def figures(features, methods, devices, mapping, out):
    plot_device_graph(methods["rwr"], devices, out / "device_similarity_graph.png")
    plot_band_fingerprints(features, mapping, out / "csi_band_fingerprints.png")
    if features:
        f = features[0]
        fig, ax = plt.subplots()
        ax.plot(SUBCARRIER_INDICES, f["shape"])
        ax.set(
            xlabel="Subcarrier index",
            ylabel="Amplitude / packet mean",
            title=f"{f['device']} at {f['window']}",
        )
        _save(fig, out / "subcarrier_shape.png")
    for method, result in methods.items():
        index = {d: i for i, d in enumerate(devices)}
        matrix = np.full((len(devices), len(devices)), np.nan)
        for pair in result["pair_evidence"]:
            a, b = map(index.get, pair["devices"])
            matrix[a, b], matrix[b, a] = pair["scores"]
        fig, ax = plt.subplots()
        im = ax.imshow(matrix, vmin=0, vmax=max(0.01, np.nanmax(matrix)) if np.isfinite(matrix).any() else 1)
        ax.set_xticks(range(len(devices)), devices, rotation=45)
        ax.set_yticks(range(len(devices)), devices)
        ax.set(xlabel="Target", ylabel="Source", title=f"CSI {method} similarity (blank = unavailable)")
        fig.colorbar(im, ax=ax)
        _save(fig, out / f"{method}_similarity.png")


def run_inference(args):
    config, profile = read_json(args.config), read_json(args.profile)
    csi.validate(config, profile)
    errors = {}
    raw = load_observations(args.input, csi_errors=errors)
    if any(r.channel != profile["channel"] for r in raw):
        raise ValueError("recording channel differs from the declared profile")
    rows, mapping = windows.mapped(raw, args.input, args.window_map)
    manifest = windows.devices_for(args.input, args.devices)
    if any(d.trial_id != mapping["trial_id"] for d in manifest) or len(
        {d.device_id for d in manifest}
    ) != len(manifest):
        raise ValueError("duplicate device or incompatible trial in manifest")
    excluded = reference_transmitter_ids(manifest)
    devices = sorted(({d.device_id for d in manifest} | {r.device_id for r in raw}) - excluded)
    if excluded:
        rows = [row for row in rows if row.device_id not in excluded]
        if not devices:
            raise ValueError("no measured devices remain after excluding reference transmitters")
    coverage, features, methods = csi.infer(rows, devices, mapping, config, profile, errors)
    packets = {d: {} for d in devices}
    usable = {d: [] for d in devices}
    for cell in coverage:
        packets[cell["device"]][cell["window"]] = cell["csi_packets"]
    for feature in features:
        usable[feature["device"]].append(feature["window"])
    context = export_context(mapping, args.window_map, "csi", manifest, packets, usable,
                             dict(config=config, profile=profile))
    if excluded:
        context["excluded_reference_transmitters"] = sorted(excluded)
    summary_context = {k: v for k, v in context.items() if k not in ("packet_counts", "usable_windows", "settings")}
    if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
        raise ValueError("choose a new or empty CSI output directory")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as tmp:
        stage = Path(tmp) / "results"
        write_json(stage / "groups.json", dict(**context, methods=methods))
        write_json(stage / "features.json", features)
        write_json(
            stage / "packet_means.json",
            {
                r.sample_index: fmean(r.csi_magnitudes)
                for r in rows
                if r.csi_magnitudes and r.sample_index not in errors
            },
        )
        write_json(stage / "coverage.json", coverage)
        write_json(
            stage / "summary.json",
            dict(
                **summary_context,
                config=config,
                profile=profile,
                input=str(args.input),
                window_map=str(args.window_map),
                devices=devices,
                packet_count=len(raw),
                excluded_by_window=len(raw) - len(rows),
                rejected_csi=errors,
                usable_windows=usable,
            ),
        )
        figures(features, methods, devices, mapping, stage)
        stage.replace(args.out)
    for name, result in methods.items():
        print(f"{name}: groups={result['groups']}, abstentions={result['abstentions']}")


def evaluate(args):
    predicted, truth = read_json(args.predictions), windows.records(args.truth)
    trial = predicted["trial_id"]
    if any(t["trial_id"] != trial for t in truth) or len({t["device_id"] for t in truth}) != len(truth):
        raise ValueError("truth contains different trials or duplicate devices")
    output = {}
    for method, result in predicted["methods"].items():
        assessed = {d for group in result["groups"] for d in group}
        comparable = [t for t in truth if t["device_id"] in assessed]
        if len(comparable) != len(assessed):
            raise ValueError("independent truth missing for an assessed device")
        output[method] = dict(
            assessed=len(assessed),
            total=len(result["status"]),
            fraction_assessed=len(assessed) / len(result["status"]),
            excluded=result["abstentions"],
            metrics=score_groups(result["groups"], comparable) if len(assessed) >= 2 else None,
        )
    write_json(args.out, dict(trial_id=trial, methods=output))
