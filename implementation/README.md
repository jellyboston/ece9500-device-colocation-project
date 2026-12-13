# Offline colocation analysis

## Report 2 RSSI and CSI quick start

From the repository root, run a December capture with the project's existing analysis virtual environment:

```sh
./run-csi t3
./run-rssi t3
./run-rssi t2
```

Use `./run-csi t2` for T2. You can also pass a recording folder such as `./run-csi t3dec1_20261201-092011`; use the folder when several captures share a test number. The command reads the canonical observations and stops, splits receiver-clock resets, runs inference, and evaluates when `truth.jsonl` is present. It prints the results directory under `docs/report2_steering/experiments/<test>_<run-date>/`. For each epoch, open `csi/coverage.json` for packet counts and `csi/groups.json` for pair decisions.

For labeled captures, both runners copy the canonical `truth.jsonl` into the printed run directory, alongside the `epoch_*` folders. This file contains the recorded device-to-group assignments for the whole trial. Each epoch is scored against that copy. Captures without labels still produce predictions.

Name new runs `run_<pipeline>_<timestamp>`, using `rssi`, `csi`, or `fusion` for a combined run. The RSSI and CSI commands apply this convention automatically. For RSSI, open `epoch_*/rssi/groups.json` for predicted groups, `rssi/device_similarity.csv` in the same epoch for scores, and `evaluation.json` for results on devices with ground truth. Unlabeled devices still participate in inference.

### Run individual stages

Run from `implementation/` with the analysis virtual environment active. For the December T3 recording, the following commands use the stop intervals supplied with the capture. Choose a new output directory for each inference. The example profile declares channel 6 and assumes the firmware order of 52 subcarriers. Confirm that order with the hardware team before interpreting the bands physically.

```sh
capture=../t3dec1_20261201-092011/canonical
result=outputs/t3_walkthrough
mkdir -p "$result"
if [ -f "$capture/truth.jsonl" ]; then cp "$capture/truth.jsonl" "$result/truth.jsonl"; fi
python -m colocation.cli prepare-windows --input "$capture/observations.jsonl" \
  --poses "$capture/poses.jsonl" --out "$result/windows.json"
python -m colocation.cli infer-csi --input "$capture/observations.jsonl" \
  --window-map "$result/windows.json" --profile config/csi_profile.example.json \
  --config config/report2_csi.json --out "$result/csi"
if [ -f "$result/truth.jsonl" ]; then
  python -m colocation.cli evaluate-csi --predictions "$result/csi/groups.json" \
    --truth "$result/truth.jsonl" --out "$result/evaluation.json"
fi
```

The window map records the input file hash and the assignment or exclusion for every original sample index. An RSSI run can consume the same file with `infer --window-map ...`. The native reader discovers a sibling `devices.jsonl` or `devices.json`. Use `--devices` to override it. For exploratory receiver-time windows, replace `--poses ...` with `--time-ms 1000`. A decreasing receiver timestamp requires splitting the recording into clock epochs. T2 contains two such decreases. For the older prefixed November CSV, use `convert-merged-csi --help` to produce native JSONL before assigning windows.

Read `coverage.json` for RSSI and CSI packet counts by device and window. Read `features.json` for the median subcarrier shape, four continuous band medians, and four categories (0 = low, 1 = medium, 2 = high). `packet_means.json` keeps the original scales by sample index. The original input retains the packet magnitudes and timestamps. `groups.json` contains the RWwR and direct predictions, including abstentions, ties, scores, ranks, nominations and shared windows for every pair. `device_similarity_graph.png` draws the accepted CSI RWwR matches and labels devices with tied top scores or insufficient CSI. `summary.json` records settings, exclusions and input provenance. Missing CSI counts toward RSSI coverage. Malformed CSI fields carry rejection reasons. A malformed packet identity, timestamp or invalid JSON stops ingestion with an error.

`csi_band_fingerprints.png` plots the four continuous band medians on a shared amplitude scale, with windows in receiver-clock order. A gap marks a device–window cell without enough valid CSI packets to form a fingerprint.

### Continuous alternative (graph-free)

`infer-continuous` is an optional, separate method; it does not change the historical RSSI, CSI, RWwR, Pearson, or fusion outputs. It retains median RSSI aggregation, per-device RSSI centering, receiver-clock windows, CSI packet validation, and reference-transmitter exclusion. It uses Pearson and Spearman on continuous shared RSSI traces, full normalized 52-tone CSI RMS similarity, a weighted score, and complete-linkage clustering. Every pair must pass the configured shared-window gate; below-threshold devices remain singletons.

```sh
python -m colocation.cli infer-continuous --input "$capture/observations.jsonl" \
  --window-map "$result/windows.json" --devices "$capture/devices.jsonl" \
  --config config/continuous.example.json --profile config/csi_profile.example.json \
  --out "$result/continuous"
python -m colocation.cli evaluate-continuous --predictions "$result/continuous/groups.json" \
  --truth "$result/truth.jsonl" --out "$result/continuous-evaluation.json"
```

The command emits all ablations (`rssi_pearson`, `rssi_spearman`, `rssi_mean`, `csi_full`, and `fused`) with pair scores and final groups. Do not choose the threshold or weights on the trial being reported. The supplied [nested leave-one-recording-out experiment](../final-evaluation/continuous-algorithm-experiment/Report.md) shows the required selection protocol and the December 7 results.

For the experimental December 7 follow-up, `config/continuous.rssi-pearson-loro.json` freezes the setting selected in every leave-one-out fold: RSSI-only Pearson, three shared usable stops, and similarity threshold 0.60. It is a candidate for an independent test, not a deployment default.

For a reproducible four-device run with independent truth, run `python -m pytest -q tests/test_csi_pipeline.py`. The integration test uses both the hand-calculated fixture and a seed-9500 trial with gain and noise. The December recordings supply usable CSI for the reference transmitter only. On T3 the pipeline produces twelve reference fingerprints and abstains on cross-device grouping. See the [CSI low-level design](../docs/report2_steering/Report2_csi_lld.md).

## Report 2 fusion quick start

Run these commands from `implementation/` with the analysis environment active. The seeded demo saves one recording, one window map, separate labels, both graph exports, the seed and settings, the fused predictions, and the comparison report. Choose an empty output directory.

```sh
python run_report2_fusion_demo.py --seed 9500 --out outputs/fusion_demo
```

In this control, A–B and C–D are true pairs. OR recovers C–D from RSSI and adds the false CSI pair E–F. Both rules accept the false pair G–H. The synthetic final pairwise F1 scores are RSSI 0.80, CSI 0.40, AND 0.50, and OR 0.67. The separate six-device hand example in the design is also an automated test. [Fusion low-level design](../docs/report2_steering/Report2_fusion_lld.md)

For a capture, run `prepare-windows` and `infer-csi` as in the CSI quick start. Use the same `capture`, `result`, and window map for RSSI. Fusion needs graph exports generated by the current commands and an RSSI group-size limit of two.

```sh
python -m colocation.cli infer --input "$capture/observations.jsonl" \
  --window-map "$result/windows.json" --config config/report1.json --out "$result/rssi"
python -m colocation.cli fuse --graphs "$result/rssi/groups.json" "$result/csi/groups.json" \
  --out "$result/fusion.json"
python -m colocation.cli evaluate-fusion --predictions "$result/fusion.json" \
  --out "$result/fusion_metrics.json" > "$result/fusion_table.md"
```

Read `pairs` in `fusion.json` to trace a decision. Each row gives both input decisions, scores in device order, ranks, reasons, shared window IDs, AND, and OR. Under `inputs`, look up the device ID for its nominations, ties, usable windows and packet counts. The RSSI adapter uses the original graph rankings and score threshold. It withholds pairs below the shared-window minimum and pairs involved in an exact first-place tie. Its pair table supplies the RSSI comparison in the report. The original RSSI groups are still available at the top of the RSSI export.

Read `methods.or.conflicts` for competing pairs and the signal supporting each edge. Both rules finalize isolated yes edges. A device in an overlap abstains with the whole component. For an unpaired device, one unresolved candidate is enough to withhold a singleton. An unpaired device with all pair decisions equal to no is reported as unmatched.

For labeled trials, pass `--truth` to `evaluate-fusion`. Supply one independent label for every manifest device, including singletons. The command matches files by trial ID. Use the same settings on held-out trials. The command prints a Markdown table and saves full counts and diagnostics in JSON.

```sh
python -m colocation.cli evaluate-fusion \
  --predictions outputs/trial_a/fusion.json outputs/trial_b/fusion.json \
  --truth data/trial_a/truth.jsonl data/trial_b/truth.jsonl \
  --out outputs/comparison.json > outputs/comparison.md
```

In each trial, `views.full` includes every expected pair. `views.common` scores pairs that both signals assessed and keeps the original groups. Each view includes the four methods, candidate and final counts, coverage, conflict losses, and what OR added over AND. JSON uses `null` for an undefined ratio. The table displays N/A. `pooled_final_full` combines labeled counts with matching settings and window modes. `paired_final_differences` shows how the results vary by trial.

The T3 stop windows have CSI for ESP alone. CSI withholds all ten pair decisions. OR keeps LAP1–PH2 on RSSI evidence, and AND finalizes zero pairs. The supplied truth file labels four of the five manifest devices. Run the unlabeled command above to inspect T3 coverage and conflicts. Choosing between AND and OR still requires repeated labeled trials with CSI from multiple devices.

### Experimental three-device fusion

Run `./run-inference CAPTURE --mode fusion-three --out RESULTS` from the repository root. The mode uses the pair-only fusion run's signal settings and ranks up to two partners per device from the exported scores. A trio must have all three links. An open chain or a connected set of four or more devices is withheld as ambiguous.

Open `summary.md` and `epoch_N/fusion_three.json` in the new run directory. To evaluate it, pass that JSON and the independent truth file to `evaluate-fusion` using the command above and a fresh metrics path. Score it separately from the pair-only outputs. The report includes exact trio counts alongside pairwise metrics. [Low-level design](../docs/final_steering/three-device-fusion-lld.md)

## Report 1 RSSI analysis

This package implements the RSSI-only software deliverable in the [implementation spec](../docs/report1_steering/ECE9500_Report1_Low_Level_Spec_v2.md). The [teammate guide](../docs/Report1_README.md) describes the command flags and experiment settings. The original report environment uses Python **3.11**; Python **3.13** uses a separate NumPy pin for compatibility.

## Set up and run

From the repository root:

```bash
cd implementation
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q

python -m colocation.cli synthesize --config config/report1.json --seed 9500 --out data/processed/synth001
python -m colocation.cli infer --input data/processed/synth001/observations.jsonl --config config/report1.json --out outputs/synth001
python -m colocation.cli evaluate --predictions outputs/synth001/groups.json --truth data/processed/synth001/truth.json --out outputs/synth001/metrics.json
```

Windows PowerShell activation: `.venv\Scripts\Activate.ps1`. On Windows, `py -3.11 -m venv .venv` selects Python 3.11. Dependencies are pinned in `requirements.txt`: Python 3.11/3.12 selects NumPy 1.26.4, while Python 3.13 selects NumPy 2.2.6. Keep commands in `implementation/`; `python -m colocation.cli --help` and each subcommand's `--help` show the accepted flags. Generated outputs, local virtual environments, caches, and private raw captures are ignored by Git.

### Raspberry Pi 4: Debian 13, ARM64, Python 3.13

Install the OS tools in the Pi's SSH terminal:

```bash
sudo apt update
sudo apt install -y git python3-venv
```

Transfer the updated project source to the Pi, then run from its `implementation/` directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pytest -q
```

Create this environment on the Pi; do not copy a Mac `.venv`. Keep dependencies inside the virtual environment. The conditional NumPy requirement is selected automatically, so the system Python does not need to be replaced. All 207 tests passed locally under Python 3.13 with NumPy 2.2.6, and dependencies resolved to Linux ARM64 wheels. These are compatibility checks; run the tests above on the actual Pi to verify its environment. The original report evidence remains associated with its recorded Python/NumPy versions.

To reproduce the full documented CLI workflow, generalization scenarios, and tracked figures:

```bash
python run_report1.py
```

This writes a fresh acceptance summary and anonymized figures under `implementation/report1_evidence/` (relative to the repository root). The saved [acceptance summary](experiments/four_device_rssi/synthetic_tests/report1_evidence/acceptance_summary.json) and [evidence notes](experiments/four_device_rssi/synthetic_tests/report1_evidence/README.md) are stored separately under `experiments/four_device_rssi/synthetic_tests/report1_evidence/`. It does not perform a hardware capture.

## Data flow

```mermaid
flowchart TD
    A[Seeded synthetic RSSI generator] --> C[Validated canonical observations and manifests]
    B[Controlled samples plus same-recording pose events] --> I[Strict ingestion and stationary window join]
    I --> C
    C --> D[Per-pose medians and coverage gates]
    D --> E[Per-device centering and configurable RSSI bins]
    E --> F[Weighted device-state graph]
    F --> G[Random Walk with Restart]
    G --> H[Mutual candidates and disjoint maximal cliques]
    D --> J[Pearson mutual-top-1 baseline]
    H --> K[Predicted groups, diagnostics, and figures]
    J --> K
    A --> T[Separate truth file]
    T --> V[Independent evaluation]
    K --> V
    W[Ambient WiSniff JSON] --> S[Anonymous RSSI summary and histogram]
```

Inference accepts the same JSONL `Observation` schema for synthetic and controlled captures. It does not inspect group truth, generator geometry, or data source to decide groups. `devices.json` is read automatically beside the observations, or selected with `infer --devices ...`; known devices without usable samples remain singletons. Without a manifest, fully unseen transmitters cannot be discovered.

The per-device center is the mean of retained per-pose RSSI medians. It is subtracted before assigning bins; thresholds are left-closed/right-open, so a value equal to a threshold enters the upper bin. Shared state keys include trial, receiver, pose, and bin. Raw count weights are capped by configuration, normalized per device, and reused in both directions before row-normalizing random-walk transitions.

Mutual graph candidates use at most `K−1` other devices, require positive scores in both directions, and honor the configured minimum. Maximal cliques are selected by descending size, then summed mutual score, then lexical IDs; overlapping candidates are skipped and unmatched devices become singletons. The Pearson comparator uses shared receiver/pose observations and **mutual top-1**, even for `K=3`. Its result is a simple pair baseline. A graph-versus-baseline difference for triples therefore also reflects their unequal allowed group sizes.

## Synthetic assumptions

The toy propagation model uses a one-dimensional receiver path, uniform device offsets within `±group_spread_m`, persistent Gaussian transmitter offsets, Gaussian packet noise, and independent packet dropout. The approved defaults include:

- `reference_rssi_dbm = -40.0` at 1 m.
- `shared_environment_sd_db = 1.0`, drawn once per true group and pose and shared by its devices.
- A 0.5 m distance floor in the path-loss calculation.

Generated uptime windows are explicitly simulated. Configurations producing samples outside −120…0 dBm fail instead of clipping measurements. The seed and effective configuration are recorded; changing parameters is an experimental change and should be reported.

## Exercise capture ingestion without hardware

The committed fixtures are invented headerless CSI data from one labeled transmitter, with three stationary poses and movement/settling samples:

```bash
python -m colocation.cli ingest-capture \
  --input tests/fixtures/capture_samples.csv \
  --events tests/fixtures/pose_events.csv \
  --poses tests/fixtures/poses.csv \
  --format csi-legacy --trial-id fixture001 --receiver-id RX1 \
  --single-known-transmitter --device-id T1 \
  --config config/report1.json --out data/processed/fixture001

python -m colocation.cli infer \
  --input data/processed/fixture001/observations.jsonl \
  --config config/report1.json --out outputs/fixture001
```

The fixture produces **9 accepted** stationary samples and **6 excluded** movement/settling/gap samples. Its inference result is the one transmitter as a singleton. This verifies file handling and diagnostics rather than colocation.

For actual captures, provide sample, event, and independently recorded pose-manifest CSVs as described in the teammate guide. Header names are strict; column order may vary. Observed CSVs require `device_id` per sample. Legacy CSI requires both `--single-known-transmitter` and `--device-id`; its sentinel is separate from its magnitude vector. The exploratory `ingest-csi` command accepts a manually asserted single-transmitter label but leaves poses unknown, so its output cannot pass spatial inference.

Sample/event files must come from **the same ESP32 recording**. The tool checks nondecreasing uptime, strictly increasing event indices, one receiver's metadata, known poses, and complete nonoverlapping `[start,end)` windows. It cannot prove recording provenance when unrelated sessions happen to have overlapping uptime ranges. No clock alignment is guessed. Timestamps equal to a capture end are excluded unless another complete capture starts there.

Read `ingest_report.json`: it records accepted/excluded counts, movement/settling/gap exclusions, per-device/pose coverage, and clock-provenance limits. Devices seen only outside stationary windows remain in the device manifest. Malformed metadata or no positioned samples produces a nonzero command result; the CLI writes a rejected-status report. A sparse cell may be retained in canonical observations but excluded by inference's configured packet/pose quality gates.

Pose-event emission, LED cues, logger event persistence, flashing, and physical collection are deferred. Existing firmware and `wisniff/tools/csi_data.py` are unchanged by this offline package.

## Outputs and evaluation

`synthesize` writes observations, device/pose manifests, `trial.json`, separate truth, `config_used.json`, and `provenance.json` with `source`, `trial_id`, and `random_seed`. Capture ingestion also writes `trial.json` and recording provenance. `infer` writes:

- `groups.json`: an object with `trial_id`, `groups`, `baseline_groups`, and `metadata`.
- `device_similarity.csv`, `similarity_heatmap.png`, and `device_similarity_graph.png`.
- `rssi_by_pose.png`, `rssistate_graph.png`, and `observations_summary.json`.
- `config_used.json`, `provenance.json`, and the ingestion report when available beside the input.

Groups are deterministic sorted lists and partition every observed/manifest-listed device exactly once. Under-covered devices receive singleton diagnostics. Fewer than two eligible devices yields insufficient-grouping-evidence diagnostics. A single transmitter can demonstrate a trajectory but cannot evaluate colocation.

`evaluate` reads independent truth and rejects mismatched trial IDs, device sets, or duplicate group assignments. Its main metrics are `pairwise_precision`, `pairwise_recall`, `pairwise_f1`, and `count_absolute_error`, with `predicted_group_count`, `true_group_count`, `device_count`, `true_positive_pairs`, `false_positive_pairs`, and `false_negative_pairs` for interpretation. When baseline predictions are present, `pearson_baseline` contains the same metric fields; `graph_minus_baseline_pairwise_f1` records the F1 difference and `graph_improved_pairwise_f1` is true only for a strictly positive difference.

For empty positive-pair sets, precision is 1 only when **both** predicted and true pair sets are empty; otherwise an empty prediction set has precision 0. Recall is 1 whenever truth contains no positive pairs. F1 follows the harmonic mean, with 0 when precision plus recall is 0. Identical singleton-only partitions therefore score F1 1. Count error is the absolute difference in group counts.

`summarize-wisniff` writes an RSSI histogram and anonymous summary; it does not infer groups. The supplied scan has 40 records and 18 source-MAC strings, which are represented only by scan-local aliases in parsed observations. Those counts do not measure people or ownership.

## Evidence and limits

The tracked [`experiments/four_device_rssi/synthetic_tests/report1_evidence/`](experiments/four_device_rssi/synthetic_tests/report1_evidence/) artifacts contain anonymized software results and figures, with configuration and seeds. Full reproducible runs live in ignored `outputs/` and `data/processed/`. Tests cover schema failures, the supplied exploratory captures, exact bin boundaries, graph normalization and convergence, pairing/clique policy, arbitrary IDs/counts, missing coverage, negative controls, and source equivalence.

Successful synthetic grouping demonstrates this implementation on a designed model. Controlled hardware measurements are still required to test RF colocation. Physical proximity does not establish common ownership, and observable device groups do not establish total crowd size.
