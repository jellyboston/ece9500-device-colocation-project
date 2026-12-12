# Report 2 low-level design — from a receiver capture to device groups

**Status:** Implemented. The team approved two clarifications during integration.

- **Epochs without stops.** When another epoch can be analyzed, keep the epoch number, write the packet count and reason in `epoch_N/SKIPPED.txt`, and continue. A trial with no assignable stops fails. The December RSSI baseline uses this convention.
- **Partial CSI ground truth.** If an assessed device lacks a label, retain the predictions, record the missing IDs in `epoch_N/evaluation.json`, and explain the skipped metrics in `summary.md`. Duplicate assignments and wrong-trial labels are errors.

An operator should be able to finish a walk, paste the path printed by the logger, and get device groups. For a live demo, the operator should be able to select a mode before the walk and get the same result automatically afterward. Both routes use one analysis command. The release criterion is agreement with the team's working manual sequence on the same inputs.

## Operator commands

Run these examples from the repository root with the analysis environment active. Replace `COM5` with the receiver's port and choose the pose CSV for the actual walk.

```sh
# Collect only. Copy the trial folder path from the final "saved to" line.
python wisniff/src/templogger.py --trial hallway --rx COM5 --poses wisniff/src/pose/poses.csv

# Analyze that recording. These are alternative runs on the same trial.
./run-inference trials/hallway_20261204-143000 --mode rssi
./run-inference trials/hallway_20261204-143000/raw_RX1.log --mode csi
./run-inference trials/hallway_20261204-143000 --mode fusion
./run-inference trials/hallway_20261204-143000 --mode rssi --out final-evaluation/rssi_experiments

# Live demo. Collect a new trial, then run both signals and fuse their decisions.
python wisniff/src/templogger.py --trial demo --rx COM5 --poses wisniff/src/pose/poses.csv --mode fusion
```

| Argument | Where | Meaning |
|---|---|---|
| `PATH` | Analysis | The trial folder printed by the logger, its `raw_RX1.log`, or its existing `canonical/` directory. A raw log path selects the enclosing trial. Keep its sibling files together when moving a recording. |
| `--mode rssi\|csi\|fusion` | Both | Required for standalone analysis. Optional for collection. Omitting it on the logger completes a collect-only run. Fusion runs both signals and reports both AND and OR. |
| `--trial`, `--rx`, `--poses` | Logger | Required trial name prefix, receiver serial port, and ordered pose CSV. |
| `--out DIR` | Logger | Parent of the raw trial folder. Defaults to `trials/` relative to the directory from which the logger was started. |
| `--out DIR` | Standalone analysis | Optional results root. Runs go under `DIR/<trial-name>/`. Without this flag, runs go under `<trial>/results/`. Relative paths are resolved from the current working directory. |

## Ownership and implementation

| File | Implementation responsibility |
|---|---|
| `run-inference` (new, repository root) | Follow the existing shell launchers. Locate the repository relative to the script, select `implementation/.venv/bin/python`, and forward quoted arguments to the Python entry point. |
| `implementation/run_inference.py` (new) | Parse `PATH`, `--mode`, and optional `--out`, resolve the trial and canonical inputs, invoke canonicalization when needed, allocate the results folder, dispatch analysis, and write the summary. This is also the entry point for Windows users running Python directly. |
| [templogger.py](../wisniff/src/templogger.py) | Add the optional mode choice. After the existing cleanup and final metadata write, dispatch only if `completed` is true and a mode was supplied. Use `subprocess.run([sys.executable, absolute_runner_path, str(d.resolve()), "--mode", mode], check=True)`. This uses the logger's environment on Windows and POSIX. Launching from inside `finally` would also catch interrupted walks. |
| [canonicalize.py](../wisniff/src/canonicalize.py) | Use its existing script interface and trial-local `canonical/` outputs. It owns record validation, clocks, guard intervals, and pose assignment. |
| [run_csi.py](../implementation/run_csi.py) | Make the smallest additive change in `analyze(capture, pipeline="csi", *, output=None)`: accept a caller-selected output path and dispatch fusion inside the existing epoch loop. The two legacy launchers can continue calling the function with their current arguments and output convention. |
| [colocation CLI](../implementation/colocation/cli.py) | Invoke the existing `prepare-windows`, `infer`, `infer-csi`, and `fuse` commands. Keep the algorithms, configuration files, and graph export formats owned by these stages. |

### 1. Resolve the saved trial

For the single-receiver walking experiment, the raw inputs are `meta.json`, `raw_RX1.log`, and `raw_UNO.log`. The last file contains the logger's pose cues in this setup. `coverage_live.jsonl` is operator feedback. The canonicalizer reads the metadata and the declared streams. A lone receiver log cannot reconstruct the pose windows.

- **First analysis of raw data.** Resolve the trial path before starting a subprocess. Call the existing canonicalizer with the same Python interpreter and an argument list. For a new live trial, save the absolute path of the selected pose CSV in the logger's existing `meta.config.poses` field so a later process can find it. Supply that CSV to canonicalization for coordinates. For an older, moved trial with an unresolvable relative CSV path, report the missing coordinates and use the recorded pose events, which the canonicalizer already supports.
- **Previously converted trial.** Reuse a complete `<trial>/canonical/` for each mode. The canonicalizer opens its output files for writing and writes `truth.jsonl` only when given labels. Re-running it over an existing directory risks mixing old labels with new observations. Use the canonicalizer's standard files as the completion check for trial-local conversions, including its last-written, readable `capture_quality.jsonl`. An incomplete conversion should identify the missing or unreadable file. Recover by running the manual conversion on a fresh copy of the raw trial. Keep raw files and previously completed conversions intact.
- **Manual settings and labels.** The automatic path uses the canonicalizer defaults, including its 100 ms guard. An experiment that used a different guard or a device CSV can run the existing manual canonicalization once with those exact options and pass the resulting `canonical/` to the runner. Use the experimenter's device manifest when reproducing labeled runs. A repository example or the logger's list of expected transmitters cannot establish ground truth.

### 2. Run the selected mode

The coordinator gives `analyze` the canonical directory, mode, and a fresh results path. Let `analyze` create that path exclusively. Preserve the existing clock-epoch splitting, pose checks, device manifest discovery, and preparation of epoch-local observations. For each epoch with assignable stops, run `prepare-windows` **once**. The following dispatch uses that epoch's observations, device manifest and exact `windows.json` file.

| Mode | Existing stages, in execution order | File containing the device decisions |
|---|---|---|
| `rssi` | `infer --window-map … --config implementation/config/report1_k3.json` | `epoch_N/rssi/groups.json` |
| `csi` | `infer-csi --window-map …` with `implementation/config/report2_csi.json` and `implementation/config/csi_profile.example.json` | `epoch_N/csi/groups.json` |
| `fusion` | Run both calls with `implementation/config/report1.json` for RSSI, then `fuse --graphs <epoch>/rssi/groups.json <epoch>/csi/groups.json --out <epoch>/fusion.json` | `epoch_N/fusion.json`, with `methods.and` and `methods.or` |

For fusion, both inference calls complete before `fuse`. Both use the canonical device manifest, including when epoch files live in a separate directory. The inference stages filter devices marked `reference_tx` and their packets after applying the window map, before scoring and grouping. The summary lists the excluded IDs. The canonical recording retains those packets. Fusion checks trial, receiver, recording, window-map identity, and matching exclusions. RSSI-only runs allow up to three devices per group. Fusion uses a two-device cap. The CSI profile must match the recording channel and hardware layout. [Fusion design](Report2_fusion_lld.md) · [Manual stage commands](../implementation/README.md#run-individual-stages)

Keep existing single-mode evaluation when truth is present. Fusion inference ends with the two fused decisions. The existing `evaluate-fusion` command remains available for separate scoring with suitable labels. Partial or absent truth must allow the operator to see predictions. The current manual window preparation is the reference for all modes, including its treatment of capture edges. Changes to clock handling, guards, RSSI/CSI scoring, or fusion rules belong in later work.

### 3. Publish one result per invocation

Use the capture timestamp to identify the experiment and a second timestamp to identify the analysis. A proposed fusion run looks like this:

```text
trials/hallway_20261204-143000/
├── meta.json, raw_RX1.log, raw_UNO.log, coverage_live.jsonl
├── canonical/                         # reusable refinement of this capture
└── results/
    └── fusion_20261204-150212-123456/  # <mode>_<date>-<time>-<microseconds>
        ├── summary.md
        └── epoch_1/
            ├── windows.json
            ├── rssi/groups.json
            ├── csi/groups.json
            └── fusion.json
```

With `--out DIR`, write each run to `DIR/<trial-name>/<mode>_<timestamp>/`, using the capture folder name and creating parent directories as needed. Canonicalization still uses the trial's `canonical/` folder. Single-mode runs use an `rssi_` or `csi_` prefix and their own stage outputs. Preserve the rest of each stage's files alongside the decisions. In `summary.md`, identify the capture, mode and epoch. Read the groups directly from `groups` for RSSI, `methods.rwr` for CSI, and `methods.and` and `methods.or` for fusion. Show reported abstentions or conflicts where available and link to each decision file. Keep separate epoch results for a receiver that restarted. Print the absolute summary path as the last successful line.

If a stage fails, propagate a nonzero status, name the stage, and print the trial and any partial results path. Write the summary only after all epochs succeed. The capture remains available for a standalone retry in a new results folder. To avoid two first-time conversions writing the same JSONL files, have the first converter reserve the canonical directory with exclusive creation before invoking the script. Another invocation encountering a partial directory should report that conversion is in progress or incomplete.

## Stage flow in PlantUML

Copy the block into a PlantUML sequence diagram. Each message with a command name corresponds to an existing stage boundary or to the proposed runner entry point.

```plantuml
@startuml
title From receiver capture to device groups
actor Operator
participant "templogger.py" as Logger
participant "run-inference\nPython entry point" as Runner
participant "canonicalize.py" as Canon
participant "run_csi.py\nanalyze" as Driver
participant "colocation.cli" as CLI

alt Collect a new trial
  Operator -> Logger : Start walk with optional --mode
  Logger -> Logger : Record receiver lines and pose events
  Logger -> Logger : Close logs and serial port, save completion status
  break Interrupted or mode omitted
    Logger --> Operator : Print saved trial path and finish
  end
  Logger -> Runner : Completed trial directory and mode
else Analyze a saved trial
  Operator -> Runner : Trial directory, raw_RX1.log or canonical/, --mode, optional --out
end
Runner -> Runner : Resolve trial and canonical paths
opt First conversion from raw logs
  Runner -> Canon : Trial directory and available pose CSV
  Canon --> Runner : canonical/ JSONL files
end
Runner -> Driver : Canonical directory, mode, new results path
loop Each receiver clock epoch with assignable stops
  Driver -> CLI : prepare-windows
  opt RSSI or fusion
    Driver -> CLI : infer with epoch window map
    CLI --> Driver : rssi/groups.json
  end
  opt CSI or fusion
    Driver -> CLI : infer-csi with same epoch window map
    CLI --> Driver : csi/groups.json
  end
  opt Fusion
    Driver -> CLI : fuse the two graph exports
    CLI --> Driver : fusion.json with AND and OR
  end
end
Driver --> Runner : Completed epoch outputs
Runner --> Operator : Print summary.md path
@enduml
```

## Top-level README changes for delivery

The [top-level README](../README.md) currently opens with Raspberry Pi access information and ESP32 setup. Reorganize it around the first task a teammate needs to complete. Put the project purpose, supported walking experiment, Python environment setup, and a tested repository-root quick start first. Reuse the dependency installation instructions from the [implementation guide](../implementation/README.md#set-up-and-run).

1. **Collect data.** Show the collect-only command, how to choose the port and poses, the logger's `saved to` line, and the four trial files. Explain that the raw directory is relative to the launch directory and that moving a trial means copying the folder.
2. **Run a saved trial or a live demo.** Put the three mode examples together, followed by the one-invocation demo. Define every argument used in the examples, defaults and when it is required. Include the Python entry point for a Windows laptop. Point advanced logger options to `--help` and manual processing options to the implementation guide.
3. **Read results.** Show a concrete timestamped path, which file to open first, where to find groups and coverage, and how to interpret separate epochs, abstentions and the two fusion rules.
4. **Clean up outdated material.** Remove embedded credentials and machine-specific login details. Move specialized Pi/TCP and firmware procedures behind descriptive links to their maintained guides. Keep useful historical Report 1 material under further reading. Align any older combined-run naming examples with `fusion`, verify file paths and commands, and replace stale filenames such as the logger docstring's `walk_session.py` in user-facing examples. Use relative links and keep one authoritative home for each detailed procedure.

## Acceptance checks

| Check | Evidence to collect before the demo |
|---|---|
| Raw handoff | Start with a fresh copy of a completed raw trial. Run canonicalization manually on a second copy with identical flags and manifests. Compare observations, poses, device IDs and quality counts. Repeat analysis by passing the raw log path and the trial path. |
| Manual parity for every mode | On identical canonical data and configs, compare the new outputs with `run-rssi`, `run-csi` and the documented manual fusion sequence. Compare per-epoch window assignments, device groups, pair decisions and abstentions. Paths and run timestamps may differ. Use T3 for limited CSI coverage and T2 for clock resets if those local recordings are available. |
| Live and saved parity | Complete a hardware walk with `--mode fusion`. Confirm capture files close before the runner starts. Re-run standalone fusion on that saved trial and compare both rules' decisions. Omit the flag for a collect-only walk and interrupt a separate walk to exercise both early exits. |
| Failure and retry | Try an isolated receiver log, a missing pose-event stream declared by metadata, and an incompatible CSI recording. Check the named failure and source path. Re-run a valid trial twice and verify distinct results folders and intact raw files. |
| Operator walkthrough | Have a teammate start from the top-level README, choose a mode, run one command against saved data and locate the predicted groups without consulting source code. |
