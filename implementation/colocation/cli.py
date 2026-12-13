"""Run from analysis/: python -m colocation.cli --help."""

import argparse
from collections import Counter
import csv
from dataclasses import replace
from itertools import combinations
from pathlib import Path
import sys

from . import continuous, csi, csi_commands, fusion, fusion_evaluate, fusion_three, legacy_csi, windows
from .capture import ingest_capture, load_pose_events, load_pose_manifest, parse_capture_samples
from .config import load_config
from .evaluate import score_groups
from .ingest import load_csi_csv, load_wisniff
from .models import Device, Truth, Trial, reference_transmitter_ids
from .pipeline import infer_observations
from .plots import plot_rssi_histogram, save_inference_figures
from .storage import load_devices, load_observations, load_poses, read_json, write_json, write_observations
from .synthetic import generate_synthetic


def _check_output_paths(args) -> None:
    """Protect explicit inputs and discovered sidecars before any output write."""
    input_paths = [getattr(args, name, None) for name in ("input", "config", "predictions", "truth", "graphs", "events", "poses", "devices", "window_map", "profile")]
    if args.command == "infer":
        input_paths.extend(path for name in ("devices.json", "devices.jsonl", "poses.json", "provenance.json", "ingest_report.json") if (path := args.input.parent / name).exists())
    inputs = [Path(path).resolve() for entry in input_paths if entry is not None
              for path in (entry if isinstance(entry, list) else [entry])]
    files_by_command = {
        "synthesize": ["observations.jsonl", "devices.json", "poses.json", "truth.json", "trial.json", "config_used.json", "provenance.json"],
        "infer": ["groups.json", "observations_summary.json", "config_used.json", "provenance.json", "ingest_report.json", "device_similarity.csv", "rssi_by_pose.png", "rssistate_graph.png", "similarity_heatmap.png", "device_similarity_graph.png"],
        "summarize-wisniff": ["summary.json", "rssi_histogram.png"],
        "ingest-capture": ["observations.jsonl", "devices.json", "poses.json", "ingest_report.json", "trial.json", "provenance.json"],
    }
    outputs = [args.out / name for name in files_by_command[args.command]] if args.command in files_by_command else [args.out]
    for output in outputs:
        resolved = output.resolve()
        if resolved in inputs or (output.exists() and any(path.exists() and output.samefile(path) for path in inputs)):
            raise ValueError(f"output would overwrite input {output}; choose a separate output path")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Offline RSSI, CSI, and graph fusion for device colocation.")
    actions = parser.add_subparsers(dest="command", required=True)
    synth = actions.add_parser("synthesize", help="Generate seeded toy RSSI data and separate evaluation truth")
    synth.add_argument("--config", required=True, type=Path)
    synth.add_argument("--seed", required=True, type=int)
    synth.add_argument("--out", required=True, type=Path)
    infer = actions.add_parser("infer", help="Infer groups from canonical pose-labeled observations")
    infer.add_argument("--input", required=True, type=Path)
    infer.add_argument("--config", required=True, type=Path)
    infer.add_argument("--devices", type=Path, help="Override automatic sibling devices.json discovery")
    infer.add_argument("--out", required=True, type=Path)
    evaluate = actions.add_parser("evaluate", help="Score a prediction against independently recorded truth")
    evaluate.add_argument("--predictions", required=True, type=Path)
    evaluate.add_argument("--truth", required=True, type=Path)
    evaluate.add_argument("--out", required=True, type=Path)
    summary = actions.add_parser("summarize-wisniff", help="Summarize ambient RSSI; no colocation inference")
    summary.add_argument("--input", required=True, type=Path)
    summary.add_argument("--out", required=True, type=Path)
    csi = actions.add_parser("ingest-csi", help="Exploratory single-known-TX CSI adapter; positions remain unknown")
    csi.add_argument("--input", required=True, type=Path)
    csi.add_argument("--trial-id", required=True)
    csi.add_argument("--receiver-id", required=True)
    csi.add_argument("--device-id", required=True, help="Operator assertion of one known controlled transmitter")
    csi.add_argument("--out", required=True, type=Path)
    capture = actions.add_parser("ingest-capture", help="Join samples and stationary pose events from one ESP32 recording")
    capture.add_argument("--input", required=True, type=Path)
    capture.add_argument("--events", required=True, type=Path)
    capture.add_argument("--poses", required=True, type=Path)
    capture.add_argument("--format", required=True, choices=["csi-legacy", "observed-csv"])
    capture.add_argument("--trial-id", required=True)
    capture.add_argument("--receiver-id", required=True)
    capture.add_argument("--single-known-transmitter", action="store_true")
    capture.add_argument("--device-id")
    capture.add_argument("--config", required=True, type=Path)
    capture.add_argument("--out", required=True, type=Path)
    infer.add_argument("--window-map", type=Path, help="Use shared receiver-clock assignments")
    continuous_infer = actions.add_parser(
        "infer-continuous",
        help="Use continuous Pearson/Spearman RSSI, full-tone CSI, and complete-linkage grouping",
    )
    for key in ("input", "window-map", "config", "profile", "out"):
        continuous_infer.add_argument("--" + key, type=Path, required=True)
    continuous_infer.add_argument("--devices", type=Path)
    continuous_evaluate = actions.add_parser(
        "evaluate-continuous", help="Evaluate every continuous inference variant against independent truth"
    )
    for key in ("predictions", "truth", "out"):
        continuous_evaluate.add_argument("--" + key, type=Path, required=True)
    csi_commands.add_commands(actions)
    for name, help_text in (
        ("fuse", "Combine two graph exports from a shared window map"),
        ("fuse-three", "Combine graph exports using experimental three-device fusion"),
    ):
        fuse = actions.add_parser(name, help=help_text)
        fuse.add_argument("--graphs", type=Path, nargs=2, required=True, metavar=("GRAPH_1", "GRAPH_2"))
        fuse.add_argument("--out", type=Path, required=True, help="Fusion predictions JSON")
    score = actions.add_parser("evaluate-fusion", help="Compare RSSI, CSI, AND and OR on the same trials")
    score.add_argument("--predictions", type=Path, nargs="+", required=True, help="One fusion JSON per trial")
    score.add_argument("--truth", type=Path, nargs="+", help="Independent JSON or JSONL labels, one file per labeled trial")
    score.add_argument("--out", type=Path, required=True, help="Comparison report JSON")
    return parser


def _synthesize(args) -> None:
    config = load_config(args.config, synthetic=True)
    observations, devices, poses, truth = generate_synthetic(config, args.seed)
    write_observations(args.out / "observations.jsonl", observations)
    for name, value in (("devices", devices), ("poses", poses), ("truth", truth)):
        write_json(args.out / f"{name}.json", value)
    trial_id = devices[0].trial_id
    write_json(args.out / "trial.json", Trial(trial_id=trial_id, source="synthetic", channel=6, notes="Illustrative toy model; no measured RF validation"))
    write_json(args.out / "config_used.json", config)
    write_json(args.out / "provenance.json", {"source": "synthetic", "random_seed": args.seed, "trial_id": trial_id})
    print(f"Generated {len(observations)} synthetic packets, {len(devices)} devices, {len(poses)} poses; seed={args.seed}.")
    print(f"Truth is separate: {args.out / 'truth.json'} (evaluation only).")


def _infer(args) -> None:
    config = load_config(args.config)
    quality_path = args.input.parent / "ingest_report.json"
    capture_quality = read_json(quality_path) if quality_path.exists() else None
    if capture_quality is not None:
        if not isinstance(capture_quality, dict):
            raise ValueError("ingest_report.json must contain a capture-quality object")
        if capture_quality.get("status") == "rejected":
            raise ValueError("capture ingestion was rejected; fix the inputs and rerun ingest-capture before infer")
    observations = load_observations(args.input, csi_errors={} if args.window_map else None)
    legacy_manifest = args.input.with_name("devices.json")
    device_path = windows.manifest_path(args.input, args.devices)
    if not args.window_map and args.devices is None and legacy_manifest.is_file():
        device_path = legacy_manifest
    if args.window_map or (device_path and device_path.suffix == ".jsonl"):
        devices = windows.devices_for(args.input, device_path)
    else:
        devices = load_devices(device_path) if device_path else None
    if args.window_map:
        all_ids = {d.device_id for d in devices}
        devices.extend(Device(trial_id=r.trial_id, device_id=d) for d,r in
                       {r.device_id:r for r in observations if r.device_id not in all_ids}.items())
        observations, mapping = windows.mapped(observations, args.input, args.window_map)

    excluded = reference_transmitter_ids(devices or [])
    if excluded:
        keys = {(device.trial_id, device.device_id) for device in devices}
        if len(keys) != len(devices):
            raise ValueError("duplicate device manifest key")
        trials = {trial for trial, _ in keys} | {row.trial_id for row in observations}
        if len(trials) != 1:
            raise ValueError("inference requires exactly one trial; check manifest and observation trial IDs")
        observations = [row for row in observations if row.device_id not in excluded]
        devices = [device for device in devices if device.device_id not in excluded]
        if not observations and not devices:
            raise ValueError("no measured devices remain after excluding reference transmitters")

    result = infer_observations(observations, config, devices)
    pose_path = args.input.parent / "poses.json"
    poses = load_poses(pose_path) if pose_path.exists() and not args.window_map else None
    if poses is not None:
        if any(pose.trial_id != result.trial_id for pose in poses):
            raise ValueError("pose manifest and observation trial IDs do not match")
        unknown = {row.pose_id for row in observations} - {pose.pose_id for pose in poses}
        if unknown:
            raise ValueError(f"observation pose IDs absent from poses.json: {sorted(unknown)}")
    group_export = {
        "trial_id": result.trial_id, "groups": result.groups,
        "baseline_groups": result.baseline_groups, "metadata": result.summary["grouping"],
    }
    if args.window_map and config["grouping"]["max_devices_per_group"] == 2:
        group_export.update(fusion.rssi_export(result, observations, config, mapping, args.window_map, devices))
    if excluded:
        group_export["excluded_reference_transmitters"] = sorted(excluded)
    write_json(args.out / "groups.json", group_export)
    write_json(args.out / "observations_summary.json", result.summary)
    write_json(args.out / "config_used.json", config)
    provenance = {"input_file": str(args.input), "devices_file": str(device_path) if devices is not None and device_path else None}
    if args.window_map:
        provenance.update(window_map_sha256=windows.digest(args.window_map), window_type=mapping["window_type"],
                          recording_sha256=mapping["recording_sha256"])
    source_provenance = args.input.parent / "provenance.json"
    if source_provenance.exists():
        provenance["input_provenance"] = read_json(source_provenance)
    if capture_quality is not None:
        write_json(args.out / "ingest_report.json", capture_quality)
    write_json(args.out / "provenance.json", provenance)
    with (args.out / "device_similarity.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["trial_id", "source_device_id", "target_device_id", "method", "score"])
        for method, scores in (("rwr", result.rwr_scores), ("pearson", result.pearson_scores)):
            for (source, target), score in sorted(scores.items()):
                writer.writerow([result.trial_id, source, target, method, repr(score)])
    if args.window_map:
        intervals = mapping["intervals"]
        save_inference_figures(result, args.out, window_type=mapping["window_type"],
                               window_order=sorted(intervals, key=intervals.get))
    else:
        save_inference_figures(result, args.out, poses)
    print(f"Predicted {len(result.groups)} groups from {len(result.devices)} devices: {result.groups}")
    for warning in result.summary["quality"]["warnings"]:
        print(f"Warning: {warning}")


def _fuse(args):
    experimental = args.command == "fuse-three"
    combine = fusion_three.combine if experimental else fusion.combine
    result = combine(*(read_json(path) for path in args.graphs))
    write_json(args.out, result, exclusive=experimental)
    for rule in fusion.RULES:
        method = result["methods"][rule]
        print(f"{rule.upper()} groups={method['groups']}, abstentions={method['abstentions']}")
        for conflict in method["conflicts"]:
            print(f"  Ambiguous devices {conflict['devices']}: {conflict['edges']}")


def _evaluate(args) -> None:
    predictions, raw_truth = read_json(args.predictions), read_json(args.truth)
    truth_rows = raw_truth.get("truth") if isinstance(raw_truth, dict) else raw_truth
    if not isinstance(truth_rows, list):
        raise ValueError("truth must be an array of {trial_id,device_id,group_id} records")
    truth = [Truth(**row) for row in truth_rows]
    if isinstance(predictions, dict):
        excluded = set(predictions.get("excluded_reference_transmitters", []))
        truth = [row for row in truth if row.device_id not in excluded]
    metrics = score_groups(predictions, truth)
    if isinstance(predictions, dict) and "baseline_groups" in predictions:
        baseline = score_groups({"groups": predictions["baseline_groups"], "trial_id": predictions.get("trial_id")}, truth)
        metrics["pearson_baseline"] = baseline
        difference = metrics["pairwise_f1"] - baseline["pairwise_f1"]
        metrics["graph_minus_baseline_pairwise_f1"] = difference
        metrics["graph_improved_pairwise_f1"] = difference > 0
        print(f"Pearson baseline F1={baseline['pairwise_f1']:.3f}; graph F1 {'improved' if difference > 0 else 'did not improve'}.")
    write_json(args.out, metrics)
    print(f"Pairwise F1={metrics['pairwise_f1']:.3f}; count absolute error={metrics['count_absolute_error']}.")


def _infer_continuous(args) -> None:
    config, profile = read_json(args.config), read_json(args.profile)
    continuous.validate(config)
    # The full-tone comparator has the same layout/channel constraint as the
    # CSI pipeline; do not silently compare incompatible CSI recordings.
    if profile.get("layout") != csi.LAYOUT or not profile.get("provenance"):
        raise ValueError("declare the supported 52-tone CSI layout and its provenance")
    channel = profile.get("channel")
    if isinstance(channel, bool) or not isinstance(channel, int) or not 1 <= channel <= 14:
        raise ValueError("continuous CSI profile channel must be an integer from 1 to 14")
    errors = {}
    raw = load_observations(args.input, csi_errors=errors)
    if any(row.channel != channel for row in raw):
        raise ValueError("recording channel differs from the declared profile")
    rows, mapping = windows.mapped(raw, args.input, args.window_map)
    manifest = windows.devices_for(args.input, args.devices)
    if any(d.trial_id != mapping["trial_id"] for d in manifest) or len({d.device_id for d in manifest}) != len(manifest):
        raise ValueError("duplicate device or incompatible trial in manifest")
    excluded = reference_transmitter_ids(manifest)
    devices = sorted(({d.device_id for d in manifest} | {row.device_id for row in raw}) - excluded)
    rows = [row for row in rows if row.device_id not in excluded]
    if not devices:
        raise ValueError("no measured devices remain after excluding reference transmitters")
    result = continuous.infer(rows, devices, mapping, config, errors)
    if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
        raise ValueError("choose a new or empty continuous output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    output = dict(
        trial_id=mapping["trial_id"], receiver_id=mapping["receiver_id"], devices=devices,
        methods=result["methods"], excluded_reference_transmitters=sorted(excluded),
        window_map_sha256=windows.digest(args.window_map),
    )
    write_json(args.out / "groups.json", output)
    write_json(args.out / "config_used.json", config)
    write_json(args.out / "profile_used.json", profile)
    write_json(args.out / "rssi_quality.json", result["quality"])
    write_json(args.out / "csi_coverage.json", result["coverage"])
    write_json(args.out / "provenance.json", dict(input=str(args.input), window_map=str(args.window_map),
               recording_sha256=mapping["recording_sha256"], rejected_csi=errors))
    with (args.out / "pair_scores.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["source_device_id", "target_device_id", "pearson", "spearman", "rssi_similarity", "csi_similarity", "fused_similarity"])
        for a, b in combinations(devices, 2):
            r, c, f = result["rssi_pairs"][a, b], result["csi_pairs"][a, b], result["fused_pairs"][a, b]
            writer.writerow([a, b, r.get("pearson"), r.get("spearman"), r.get("mean_similarity"), c.get("similarity"), f.get("similarity")])
    print("Continuous groups: " + "; ".join(f"{name}={method['groups']}" for name, method in result["methods"].items()))


def _evaluate_continuous(args) -> None:
    predictions, raw_truth = read_json(args.predictions), windows.records(args.truth)
    truth = raw_truth.get("truth") if isinstance(raw_truth, dict) else raw_truth
    if not isinstance(truth, list):
        raise ValueError("truth must be a list of independent label records")
    methods = predictions.get("methods")
    if not isinstance(methods, dict):
        raise ValueError("continuous predictions must contain methods")
    output = {name: score_groups({"trial_id": predictions.get("trial_id"), "groups": method["groups"]}, truth)
              for name, method in methods.items()}
    write_json(args.out, {"trial_id": predictions.get("trial_id"), "methods": output})
    for name, metrics in output.items():
        print(f"{name}: F1={metrics['pairwise_f1']:.3f}")


def _summarize_wisniff(args) -> None:
    observations = load_wisniff(args.input)
    if not observations:
        raise ValueError("WiSniff scan contains no observation records")
    counts = Counter(row.device_id for row in observations)
    summary = {
        "record_count": len(observations), "unique_mac_count": len(counts),
        "repeated_record_count": len(observations) - len(counts),
        "devices_with_repeated_records": sum(count > 1 for count in counts.values()),
        "records_per_scan_alias": dict(sorted(counts.items())),
        "rssi_min_dbm": min(row.rssi_dbm for row in observations),
        "rssi_max_dbm": max(row.rssi_dbm for row in observations),
        "channel_counts": dict(sorted(Counter(str(row.channel) for row in observations).items())),
        "limitations": ["No synchronized receiver poses or per-record timestamps", "No known ownership or colocation labels", "Observed MAC count is not a person count", "Aliases apply only within this scan; raw MAC strings are omitted"],
    }
    write_json(args.out / "summary.json", summary)
    plot_rssi_histogram(observations, args.out / "rssi_histogram.png")
    print(f"WiSniff: {len(observations)} records, {len(counts)} distinct observed MAC strings; no spatial inference.")


def _ingest_csi(args) -> None:
    observations = load_csi_csv(args.input, args.trial_id, args.receiver_id, args.device_id)
    write_observations(args.out, observations)
    print(f"Wrote {len(observations)} exploratory single-TX rows; pose_id remains null and spatial infer will reject them.")


def _ingest_capture(args) -> None:
    config = load_config(args.config)
    samples = parse_capture_samples(args.input, args.format, device_id=args.device_id, single_known_transmitter=args.single_known_transmitter)
    events = load_pose_events(args.events, trial_id=args.trial_id, receiver_id=args.receiver_id)
    poses = load_pose_manifest(args.poses, args.trial_id)
    observations, report = ingest_capture(samples, events, poses, args.trial_id, args.receiver_id, config, source_file=args.input)
    devices = [Device(trial_id=args.trial_id, device_id=device) for device in report["all_device_ids"]]
    # A pose can be revisited; scalar boundaries are recorded only for one window.
    by_pose = {pose.pose_id: [window for window in report["capture_windows"] if window["pose_id"] == pose.pose_id] for pose in poses}
    poses = [replace(pose, capture_start_ms=by_pose[pose.pose_id][0]["start_ms"], capture_end_ms=by_pose[pose.pose_id][0]["end_ms"]) if len(by_pose[pose.pose_id]) == 1 else pose for pose in poses]
    report.update({"status": "accepted", "input_format": args.format, "single_known_transmitter": args.single_known_transmitter})
    write_observations(args.out / "observations.jsonl", observations)
    write_json(args.out / "devices.json", devices)
    write_json(args.out / "poses.json", poses)
    write_json(args.out / "ingest_report.json", report)
    write_json(args.out / "trial.json", Trial(trial_id=args.trial_id, source="serial", channel=config["capture"]["expected_channel"]))
    write_json(args.out / "provenance.json", {"source": "serial", "samples_file": str(args.input), "events_file": str(args.events), "poses_file": str(args.poses), "clock_provenance": report["clock_provenance"]})
    print(f"Capture: {report['accepted_rows']}/{report['total_rows']} accepted; {report['excluded_rows']} excluded: {report['counts_by_reason']}")
    for warning in report["warnings"]:
        print(f"Warning: {warning}")


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    commands = {"synthesize": _synthesize, "infer": _infer, "evaluate": _evaluate, "infer-continuous": _infer_continuous, "evaluate-continuous": _evaluate_continuous, "summarize-wisniff": _summarize_wisniff, "ingest-csi": _ingest_csi, "ingest-capture": _ingest_capture}
    commands.update({"convert-merged-csi": legacy_csi.convert, "prepare-windows": windows.prepare, "infer-csi": csi_commands.run_inference,
                     "evaluate-csi": csi_commands.evaluate, "fuse": _fuse,
                     "fuse-three": _fuse, "evaluate-fusion": fusion_evaluate.run})
    paths_checked = False
    try:
        _check_output_paths(args)
        paths_checked = True
        commands[args.command](args)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        if args.command == "ingest-capture" and paths_checked:
            try:
                write_json(args.out / "ingest_report.json", {"status": "rejected", "trial_id": args.trial_id, "source_file": str(args.input), "error": str(exc), "counts_by_reason": {"invalid_input": 1}, "note": "Ingestion stopped at the first validation error; invalid_input counts failures, not sample rows."})
            except OSError:
                pass
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
