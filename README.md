# ECE 9500 device colocation

Estimate which transmitters are colocated by walking a Wi-Fi receiver between marked stops. The laptop records packets and pose events. A single command converts the raw trial to canonical observations, builds a receiver-clock window map, and produces RSSI, CSI, or fused device groups.

## Set up

Run the examples from the repository root. The walking experiment uses a serial receiver running the compatible sniffer firmware. Use the project's Python environment for both capture and analysis.

```sh
python3.11 -m venv implementation/.venv
. implementation/.venv/bin/activate
python -m pip install -r implementation/requirements.txt
```

On Windows use `py -3.11 -m venv implementation/.venv` and activate with `implementation\.venv\Scripts\Activate.ps1` in PowerShell. See the [implementation guide](implementation/README.md#set-up-and-run) for other supported Python versions.

## Collect a walk

```sh
python wisniff/src/templogger.py --trial hallway --rx COM5 --poses wisniff/src/pose/poses.csv
```

Replace `COM5` with the receiver's serial port (for example `/dev/cu.usbserial-110` on macOS). Choose the ordered pose CSV that matches your physical marks. Follow the walk prompts. Copy the trial folder path from the logger's final **saved to** line.

| Argument | Purpose |
|---|---|
| `--trial NAME` | Required name prefix. The logger adds the capture date and time. |
| `--rx PORT` | Required receiver serial port. |
| `--poses CSV` | Required ordered list of stops for this walk. |
| `--out DIR` | Parent directory for captures. Defaults to `trials/` relative to where the logger starts. |
| `--mode rssi\|csi\|fusion` | Optional during collection. Select a mode to analyze the completed walk immediately. Omit it to collect only. Required for standalone analysis. |

Keep the trial folder together when moving it. It contains the receiver stream (`raw_RX1.log`), laptop-generated pose cues (`raw_UNO.log`), session information (`meta.json`), and live packet counts (`coverage_live.jsonl`). For timing, expected-device and preflight options, run `python wisniff/src/templogger.py --help`.

## Analyze a saved trial

Substitute the path printed by the logger. Choose one mode per run.

```sh
./run-inference trials/hallway_20261204-143000 --mode rssi
./run-inference trials/hallway_20261204-143000/raw_RX1.log --mode csi
./run-inference trials/hallway_20261204-143000 --mode fusion
```

For the experimental three-device mode, run `./run-inference CAPTURE --mode fusion-three --out RESULTS` on a saved capture. It accepts a trio when all three links are supported and saves separate predictions for comparison with pair-only fusion. [Three-device fusion design](docs/final_steering/three-device-fusion-lld.md)

Use `--out DIR` to organize standalone analysis results under `DIR/<trial-name>/<mode>_<timestamp>/`. Relative paths are resolved from your current directory. The runner takes the trial name from the capture folder and gives each rerun its own timestamp. With no `--out`, results go under `<trial>/results/`.

```sh
./run-inference trials/hallway_20261204-143000 --mode rssi --out final-evaluation/rssi_experiments
```

The first analysis converts raw logs using the canonicalizer's defaults. Later runs reuse the trial's completed `canonical/` folder. You can also pass that directory directly. On Windows, use `python implementation/run_inference.py PATH --mode fusion`.

CSI and fusion use the checked-in CSI profile for channel 6 and the firmware's 52-subcarrier layout. For a different recording channel, use the manual CSI stages with a matching profile. [Manual stages](implementation/README.md#run-individual-stages)

RSSI-only runs allow up to three devices per group. Fusion uses the two-device RSSI configuration. Mark reference transmitters with `device_kind=reference_tx` in the experimenter's device CSV before canonicalizing. The runner leaves them out of grouping and lists them in the summary. Their measurements remain in the canonical recording.

For experiments using a custom guard interval or an experimenter's labeled device CSV, run the [canonicalizer](wisniff/src/canonicalize.py) with those options on a fresh raw trial before analysis. A trial can produce predictions without labels.

### Collect and analyze for a live demo

```sh
python wisniff/src/templogger.py --trial demo --rx COM5 --poses wisniff/src/pose/poses.csv --mode fusion
```

A completed walk closes its logs and dispatches the same analysis as the standalone command. An interrupted walk retains its raw files.

## Read results

Open the `summary.md` path printed on success, for example `trials/hallway_20261204-143000/results/fusion_20261204-150212-123456/summary.md`. Each invocation creates a fresh folder. Each receiver-clock epoch has its own window map and decisions.

| Inference mode | Where to look within each epoch |
|---|---|
| RSSI | `rssi/groups.json` for groups, `rssi/device_similarity.csv` for scores, and `rssi/observations_summary.json` for coverage. |
| CSI | `csi/groups.json` for predictions and abstentions and `csi/coverage.json` for device counts per stop. An abstention means the method withheld a decision. |
| Fusion | `fusion.json` reports AND (support from both signals) and OR (support from either signal), plus conflicts and abstentions. The two signal subfolders preserve their own evidence. |
| Experimental three-device fusion | `fusion_three.json` reports the experimental RSSI, CSI, AND, and OR decisions. Run `evaluate-fusion` separately with a fresh metrics path for labeled scoring and exact trio counts. |

An epoch without assignable stops gets a `SKIPPED.txt` entry when another epoch can be analyzed. A trial with no assignable stops fails. If an assessed CSI device lacks ground truth, the summary lists the devices missing labels and links the predictions. The evaluation file records the reason metrics were skipped.

Labeled runs include the original `truth.jsonl` at the results root. Single-mode runs with suitable labels write `epoch_N/evaluation.json`. See the [manual stages and fusion scoring instructions](implementation/README.md) to reproduce a stage or evaluate fusion.

## Project references

- [ESP32 build, Raspberry Pi transport and Uno setup](wisniff/tools/RX_TCP_SETUP.md)
- [Pi integration tests](legacy/pi-tcp-tests/README.md) and [Pi service setup](wisniff/tools/systemd/README.md)
- [Report 1 experiments](docs/Report1_README.md) and [Report 2 pipeline design](docs/report2_steering/Report2_simplify_inference_lld.md)

ECE 9500, Fall 2026. Professor Tara Boroushaki. Project members: Jake Boston ('27), Cindy Mo ('27), Dixon Miller ('27), and William Flannigan ('27).
