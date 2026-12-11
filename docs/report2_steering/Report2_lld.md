# Progress Report 2 — CSI colocation pipeline

**Low-level design | December 1, 2026**

## Objective

Can two transmitters be grouped because their Wi-Fi signals change in similar ways as the receiver moves? In Progress Report 1, we tested this idea in software using received signal strength (RSSI). RSSI gave us one number per packet. The ESP32 also recorded channel state information (CSI) for a reference transmitter. Each of those packets gave us a row of amplitudes across 52 subcarriers. A subcarrier is one frequency within the Wi-Fi channel. [Progress Report 1](../report1_steering/progress-report-1-v2.md)

For Report 2, we will compare the **shape** of those rows. For example, one part of the channel might be strong while another part is weak. We will describe that pattern at each receiver stop. We will compare devices across shared stops in two ways. One method uses the existing graph algorithm. The other compares the numbers directly. Both will output predicted groups, pair scores, and the evidence available for each decision.

This is an offline software milestone. The existing receiver exports full CSI for one designated transmitter. Other recognized devices produce RSSI-only records. A saved capture can therefore test real packet processing now. Measuring physical grouping accuracy will require a later trial with CSI from multiple labeled transmitters, verified stops, and independently recorded groups. [Receiver firmware](../wisniff/src/main.cpp)

## What the hardware team supplies

| Item | What the analysis needs |
|---|---|
| Recording | One trial ID, receiver ID, and clock epoch. Start a new trial after a clock reset. |
| Device identity | A transmitter label on each CSI packet. List expected devices in a separate manifest so a silent device remains visible. Keep the true group assignments in a separate evaluation file. |
| Packet | Receiver time in milliseconds, Wi-Fi channel, and an ordered vector of integer magnitudes. Preserve the source record. The current observation format also carries RSSI. Only magnitudes enter the CSI fingerprint. |
| Capture profile | Record the firmware version if known, the channel, and how the firmware ordered and encoded the amplitudes. For older data, record who supplied the layout and how they identified it. |
| Verified stops | Give each stop an ID and a start and end time on the receiver clock. Open the window after settling. Coordinates are optional. |

Version 1 supports the receiver's 52-value export. It writes indices −26 through −1 followed by +1 through +26. It skips the center carrier. The software will require this declared layout and one channel per trial. Matching vector lengths alone cannot establish the layout. The Pi's labeled `observations.csv` already has a field for the magnitude vector. [Firmware extraction](../wisniff/src/main.cpp) · [Pi collector](../wisniff/tools/csi_data.py) · [Capture adapter](../../implementation/colocation/capture.py)

**Two kinds of windows.** For a robot trial, use the existing pose join. Include a packet when `start ≤ packet time < end`. For exploration without verified stops, an operator can select fixed receiver-time windows. Start with one-second intervals numbered by `floor(receiver_ms / 1000)`. Record the width and mark every result as a time-window experiment. A time interval can contain motion. Keep records from different runs separate in both modes.

## From one packet to one fingerprint

A **fingerprint** is four numbers describing one transmitter at one window and receiver. The following are proposed starting settings. We can test them by hand and record them in the run configuration. Their physical accuracy still needs measurement.

1. **Check the packet.** Count RSSI-only records as missing CSI. Check the declared channel, vector length, and integer amplitudes (0–255 for this export). Count malformed packets and record their source line and reason. A packet with mean amplitude zero has no usable shape. An unknown layout or a mixed trial requires a corrected input.
2. **Normalize each packet.** Divide each of its 52 amplitudes by the mean of all 52. A value of 2 now means twice the packet average. Multiplying the entire packet by a positive gain gives the same shape, provided the recorded values scale exactly. Keep the original amplitudes and packet mean for inspection.
3. **Combine packets at the same window.** Take the median at each subcarrier across valid normalized packets from the same device and receiver. This gives 52 representative values. Apply this step within each window. Gaps, settling, and movement between stops do not connect two windows.
4. **Summarize four bands.** Take one median in each of these index ranges, in order. The bands are −26…−14, −13…−1, +1…+13, and +14…+26. Each contains 13 subcarriers. Keep all four medians as continuous values. A narrow dip can disappear in this step, so also save the 52-value window shape.

## Two ways to predict a group

Both methods start from the same fingerprints and use the same coverage rules. We will initially require **three valid packets per device per window, three usable windows per device, and three shared windows per pair**. These are software starting values. A shared window has the same trial, receiver, window type, and window ID for both devices. We give each usable window equal weight. A burst of packets at one stop still counts as one view of the device.

### Method 1 — Graph inference

Convert each band median into a category. A value below 0.75 is **low**. A value from 0.75 up to 1.25 is **medium**. A value of 1.25 or greater is **high**. These fixed boundaries are expressed relative to the packet mean. No training step is required.

The four categories form a **state**, such as `low / medium / high / low`. Create a state node keyed by CSI, layout, trial, receiver, window type, window ID, and the four categories. Attach the transmitting device to that node. Two devices with the same categories at the same stop share a node. The same categories at the next stop create a new node.

Use the existing graph weight normalization and Random Walk with Restart (RWwR). Start one walk at each eligible device. Use the Report 1 restart probability of 0.15. Record how much of the walk ends up at each other device after the scores settle. A higher score means a stronger connection through shared states. The score can differ by direction. [Graph construction](../../implementation/colocation/graph.py) · [Random walk](../../implementation/colocation/rwr.py)

### Method 2 — Direct comparison

Compare the four continuous numbers before assigning categories. At each shared window, subtract corresponding band values, take their absolute differences, and average the four differences. Average that distance over the pair's shared windows. Call the result `d`. Rank candidates by `1 / (1 + d)`. Identical fingerprints score 1. Larger differences give lower scores. Both directions have the same score.

This method lets us inspect the cost of binning. Two band values of 0.74 and 0.76 are close numerically. They fall on opposite sides of a graph boundary. Save both methods' rankings so we can trace a disagreement back to particular windows.

### Making a decision

Start with a maximum group size of two for both methods. Exclude under-covered pairs before ranking, even if a graph path connects them through a third device. Each device nominates its highest positive-scoring eligible partner. Accept a pair only when the nominations are mutual. If multiple partners tie for first within an absolute score difference of `1e-9`, withhold that nomination and flag the ambiguity.

The initial comparison uses relative rank. A device with only one eligible partner can make a direct nomination even for a large distance. Record the candidate count and score. These scores express similarity on each method's own scale. Use labeled trials to evaluate whether a minimum score is needed.

Give each expected or observed device a result for each method. Use **insufficient CSI** when device coverage fails or no peer has enough shared windows. Keep these devices in an abstention list. Use **ambiguous** for a tied best choice. Use **unmatched** for an assessed device with no supported mutual match. A paired device carries its partner's ID. Preserve assessed singletons and their reasons in the output.

## Worked example

Suppose four test transmitters send three packets each at each of three stops. For easy arithmetic, use eight subcarriers in this example and two values per band. The full-size test can use 13 copies of each band value. At the first stop, each transmitter repeats the packet shown below three times.

| Device | Packet amplitudes | Packet mean | Four normalized band medians | State |
|---|---|---:|---|---|
| A | 1, 1, 2, 2, 4, 4, 1, 1 | 2 | 0.5, 1, 2, 0.5 | L M H L |
| B | 2, 2, 4, 4, 8, 8, 2, 2 | 4 | 0.5, 1, 2, 0.5 | L M H L |
| C | 4, 4, 2, 2, 1, 1, 1, 1 | 2 | 2, 1, 0.5, 0.5 | H M L L |
| D | 8, 8, 4, 4, 2, 2, 2, 2 | 4 | 2, 1, 0.5, 0.5 | H M L L |

For this exercise, repeat the table at stops two and three. A and B share one graph state at every stop. C and D share a different state at every stop. A's walk can reach B. It has no path to C or D. The graph therefore predicts **{A, B} and {C, D}**.

For the direct method, the A–B distance is zero. The A–C distance is `(1.5 + 0 + 1.5 + 0) / 4 = 0.75` at each stop. A–B scores 1 and A–C scores about 0.57. B also prefers A. The direct method produces the same two pairs. Now remove B's packets at stop three. B has only two usable windows. Both methods must mark B **insufficient CSI**. Its manifest entry explains why the prediction changed.

## Software interfaces and outputs

Add a CSI entry point beside the RSSI pipeline in `implementation/colocation/`. Keep RSSI callers on their existing entry point. The proposed CSI command reads canonical observations from the capture adapter. A run also supplies the capture profile, a CSI configuration, the window mode, and an output directory. The device manifest can accompany the observations. For example, this is the planned command from `implementation/` after pose ingestion.

```sh
python -m colocation.cli infer-csi --input observations.jsonl --devices devices.json \
  --profile profile.json --config config/report2_csi.json --windows pose --out outputs/csi_trial01
```

| Software boundary | Responsibility |
|---|---|
| Capture and windows | Reuse the observation model, magnitude field, and pose join. Supply a receiver-time window adapter for exploratory runs. Capture errors retain file and row context. |
| CSI features | Turn validated packets into window fingerprints. Return band values, full window shapes, packet counts, and eligibility reasons. |
| Shared inference | Extract the state-association-to-graph step from the RSSI pipeline. Accept a modality and state key so CSI can supply four categories. Both CSI methods call the same score-to-group step after coverage and ambiguity checks. RSSI keeps its existing tie and grouping policy. |
| Evaluation | Give the existing partition scorer matching predicted and true device sets. Score the assessed subset and report its size alongside the metrics. A run with fewer than two assessed devices has insufficient evidence for grouping metrics. |

The current RSSI pipeline already separates its graph, walk, grouping, and evaluation functions. The refactor concerns how they are called. [Pipeline](../../implementation/colocation/pipeline.py) · [Grouping](../../implementation/colocation/grouping.py) · [Evaluation](../../implementation/colocation/evaluate.py)

Each CSI run should produce four inspectable results.

- **Window features.** Save the fingerprints, full window shapes, discrete states, and accepted packet counts. Plot normalized amplitude against subcarrier index for a selected device and window.
- **Pair evidence.** Save each method's directional scores, number of shared windows, candidate ranks, nominations, tie flags, and accepted edges. Plot one similarity matrix per method.
- **Predicted groups.** Save a group list, device statuses, and abstentions for each method. Carry trial, receiver, window source, device IDs, modality (`csi`), and method (`rwr` or `direct`) into the results. A later RSSI/CSI fusion feature can join the pair evidence on matching trials, devices, and windows.
- **Run summary.** Save the input source, layout, effective settings, rejection counts, and coverage. When independent truth exists, report pairwise precision, recall, F1, and group-count error on the assessed subset. Report the fraction assessed and list excluded devices. Keep the truth file outside inference.

## Verification for Report 2

| Check | Expected evidence |
|---|---|
| Hand calculation | Reproduce the table, the two direct scores, both group lists, and B's abstention when a stop is removed. Check the exact bin boundaries and a zero-mean packet separately. |
| Seeded synthetic trial | Generate ordered integer magnitudes with known shape changes across stops. Vary packet gain, noise, and missing packets. Store truth separately. Check the clean case against its known groups. Record outcomes under perturbations. Give all devices identical shapes in an ambiguity test. Reordering records within a window or renaming devices must preserve the corresponding decisions. |
| Physical capture | Read intact labeled CSI rows from the original November capture, preserving their magnitude vectors. Count RSSI-only rows and record malformed rows. Use one receiver clock epoch and explicit time windows. Inspect the reference transmitter's shape plot and coverage. With CSI from only that transmitter, expect a processing result and an insufficient-evidence grouping status. [Example source recording](../../legacy/11-9data/merged_sensor_data2.csv) |
| RSSI regression | Run the existing analysis tests after extracting shared functions. The default RSSI fixture must produce its documented groups and metrics. [Analysis tests](../../implementation/tests) |

The November file mixes ESP32 and Uno rows. Its physical check needs a small reader for the prefixed CSI format before the canonical input step. Use a confirmed profile or record the assumed firmware profile for exploratory inspection. The original rows retain the vector. The derived RSSI review files omit it. [Capture review](../../legacy/11-9data/11-9data-review/README.md)

## Decisions to revisit after testing

| Initial choice | What to inspect if results are weak | Next experiment |
|---|---|---|
| Four band medians | Distinct dips visible in the full shape disappear in the four numbers. | Compare full normalized window vectors on the same trials. |
| Shape within each window | Devices have similar median shapes but different packet-to-packet spread. | Add a temporal variability feature after checking packet times and counts. |
| Divide by packet mean | Most shape differences disappear while the saved packet means vary across stops. | Compare shape alone against shape plus a separate scale feature. |
| Fixed low, medium, and high bins | Neighbors straddle boundaries, or most windows occupy one state. | Compare direct distances first. Then try learned representative fingerprints using k-means. |
| Fixed transformations | Full vectors show repeatable patterns across many subcarriers and calibration trials are available. | Try PCA to learn a smaller set of shape features. Fit on separate calibration trials and freeze the transformation before evaluation. |
| Graph plus direct comparison | Errors occur in only one method. | Trace the same pair through continuous distance, state sharing, and mutual nominations. Compare rankings using the same eligible devices. |
| Abstain on weak coverage | Many expected devices lack packets at the same stops. | Check capture and window timing first. Test longer windows or controlled traffic. Consider interpolation separately if gaps persist. |

Change one decision at a time. Save the old settings and rerun both methods on the same inputs. Report 2 can then distinguish a software result we can reproduce today from a physical claim we can test when the robot is available.
