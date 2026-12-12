"""Run pose-based inference from a saved walking trial or its canonical directory."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys

from run_csi import FUSION_OUTPUTS, INFERENCE_MODES, ROOT, analyze


def trial_directory(path):
    path = path.expanduser().resolve(strict=True)
    if not path.is_dir():
        if path.name != "raw_RX1.log" or not path.is_file():
            raise ValueError(f"Expected a trial directory, canonical directory, or raw_RX1.log: {path}")
        return path.parent
    return path.parent if path.name == "canonical" else path


def canonical_capture(trial):
    capture = trial / "canonical"
    if not capture.exists():
        meta = json.loads((trial / "meta.json").read_text())
        for name in ("raw_RX1.log", "raw_UNO.log"):
            if not (trial / name).is_file():
                raise ValueError(f"Missing capture input: {trial / name}")

        command = [sys.executable, str(ROOT / "wisniff/src/canonicalize.py"), str(trial)]
        pose_file = meta.get("config", {}).get("poses")
        if pose_file:
            poses = trial / pose_file
            if poses.is_file():
                command.extend(["--poses", str(poses)])
            else:
                print(f"Pose CSV unavailable ({poses}). Using recorded pose events without coordinates.")

        try:
            capture.mkdir()
        except FileExistsError:
            # Another process owns the conversion. Check its completion marker below.
            pass
        else:
            subprocess.run(command, check=True)

    for name in ("capture_quality", "trial", "devices", "poses", "position_events", "observations"):
        path = capture / f"{name}.jsonl"
        try:
            with path.open(encoding="utf-8") as stream:
                if name == "capture_quality":
                    quality = json.load(stream)
                    if not isinstance(quality, dict) or not quality.get("trial_id"):
                        raise ValueError("expected a capture quality record with a trial ID")
                else:
                    for line in stream:
                        if line.strip():
                            json.loads(line)
        except (OSError, ValueError) as exc:
            raise ValueError(
                f"Canonical conversion in progress or incomplete: {path} ({exc}). "
                "If conversion failed, retry on a fresh copy of the raw trial."
            ) from exc
    return capture


def write_summary(trial, output, mode):
    heading = "Experimental three-device fusion" if mode == "fusion-three" else f"{mode.upper()} inference"
    lines = [f"# {trial.name} — {heading}", "", f"Capture: `{trial}`"]
    if (output / "truth.jsonl").is_file():
        lines.extend(["", "[Recorded ground truth](truth.jsonl)"])
    for epoch in sorted(output.glob("epoch_*"), key=lambda p: int(p.name.split("_")[1])):
        lines.extend(["", f"## Epoch {epoch.name.split('_')[1]}", ""])
        skipped = epoch / "SKIPPED.txt"
        if skipped.is_file():
            lines.append(f"[Skipped]({epoch.name}/SKIPPED.txt): {skipped.read_text().strip()}")
            continue
        decision = epoch / FUSION_OUTPUTS.get(mode, f"{mode}/groups.json")
        data = json.loads(decision.read_text())
        if mode == "fusion":
            methods = [(rule.upper(), data["methods"][rule]) for rule in ("and", "or")]
        elif mode == "fusion-three":
            methods = [(label, data["methods"][key]) for key, label in (
                ("rssi", "RSSI three-device comparison"), ("csi", "CSI three-device comparison"),
                ("and", "AND"), ("or", "OR"),
            )]
        elif mode == "csi":
            methods = [("CSI (RWwR)", data["methods"]["rwr"])]
        else:
            methods = [("RSSI", data)]
        for label, method in methods:
            groups = ", ".join("[" + ", ".join(group) + "]" for group in method["groups"])
            lines.append(f"- **{label} groups**: {groups or 'none'}")
            for field in ("abstentions", "conflicts"):
                if method.get(field):
                    lines.append(f"  - {field.capitalize()}: {json.dumps(method[field])}")
        if mode == "rssi":
            abstentions = data.get("methods", {}).get("rwr", {}).get("abstentions", [])
            if abstentions:
                lines.append("- Pair evidence unavailable for: " + ", ".join(abstentions))
        excluded = data.get("excluded_reference_transmitters", [])
        if excluded:
            lines.append("- Reference transmitters excluded from grouping: " + ", ".join(excluded))
        lines.extend(["", f"[Device decisions]({decision.relative_to(output).as_posix()})"])
        evaluation = epoch / "evaluation.json"
        if evaluation.is_file():
            metrics = json.loads(evaluation.read_text())
            if metrics.get("status") == "skipped":
                lines.append(f"Evaluation skipped: {metrics['reason']}.")
            else:
                lines.append(f"[Evaluation]({epoch.name}/evaluation.json)")
        elif mode not in FUSION_OUTPUTS:
            lines.append("Evaluation unavailable: no ground truth supplied.")
    summary = output / "summary.md"
    summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Trial folder, raw_RX1.log, or canonical folder")
    parser.add_argument("--mode", required=True, choices=INFERENCE_MODES)
    parser.add_argument("--out", type=Path, metavar="DIR",
                        help="Write results under DIR/<trial-name>/ (default: <trial>/results)")
    args = parser.parse_args(argv)
    trial = args.path
    output = None
    stage = "resolve capture"
    try:
        trial = trial_directory(args.path)
        results = trial / "results"
        if args.out is not None:
            results = args.out.expanduser().resolve() / trial.name
        stage = "canonicalization"
        capture = canonical_capture(trial)
        stage = f"{args.mode} analysis"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output = results / f"{args.mode}_{stamp}"
        analyze(capture, args.mode, output=output)
        stage = "write summary"
        print(write_summary(trial, output, args.mode))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError, SystemExit) as exc:
        partial = f"\nResults: {output}" if output and output.exists() else ""
        print(f"{stage} failed for {trial}: {exc}{partial}", file=sys.stderr)
        return exc.code if isinstance(exc, SystemExit) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
