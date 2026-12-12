# Progress Report 2 — CSI colocation pipeline

**Low-level design | December 1, 2026**

## Objective

Can two transmitters be grouped because their Wi-Fi signals change in similar ways as the receiver moves? In Progress Report 1, we tested this idea in software using received signal strength (RSSI). RSSI gave us one number per packet. The ESP32 also recorded channel state information (CSI) for a reference transmitter. Each of those packets gave us a row of amplitudes across 52 subcarriers. A subcarrier is one frequency within the Wi-Fi channel. [Progress Report 1](../report1_steering/progress-report-1-v2.md)

For Report 2, we will compare the **shape** of those rows. For example, one part of the channel might be strong while another part is weak. We will describe that pattern at each receiver stop. We will compare devices across shared stops in two ways. One method uses the existing graph algorithm. The other compares the numbers directly. Both will output predicted groups, pair scores, and the evidence available for each decision.

This is an offline software milestone. The existing receiver exports full CSI for one designated transmitter. Other recognized devices produce RSSI-only records. A saved capture can therefore test real packet processing now. Measuring physical grouping accuracy will require a later trial with CSI from multiple labeled transmitters, verified stops, and independently recorded groups. [Receiver firmware](../wisniff/src/main.cpp)

## RSSI and CSI pipeline

Figure 1 extends the Report 1 activity diagram. One recording supplies both paths. Assign each packet to a window once. RSSI and CSI then count their usable measurements separately. Each path produces a graph prediction and a direct comparison. [Original Report 1 diagram](../report1_steering/ECE9500_Report1_Low_Level_Spec_v2.md#5-component-diagram-plantuml)

Use PNG exports in the slide deck. A standalone CSI pipeline diagram is available for slides that focus on CSI. [CSI pipeline PNG](../uml-output/csi-colocation-pipeline.png) · [UML rendering guide](../uml/UML_STYLE_GUIDE.md#rendering)

```plantuml
@startuml
skinparam backgroundColor #FFFFFF
skinparam shadowing false
skinparam defaultFontName Arial
skinparam defaultFontSize 14
skinparam ArrowColor #64748B
skinparam ActivityBackgroundColor #FFFFFF
skinparam ActivityBorderColor #94A3B8
skinparam ActivityFontColor #172033
skinparam ActivityStartColor #2563EB
skinparam ActivityEndColor #2563EB
skinparam PartitionBorderColor #CBD5E1
skinparam PartitionFontColor #172033
skinparam PartitionFontSize 15

title ECE 9500 - Report 2\nRSSI and CSI Colocation Inference Pipeline
start
partition #EAF2FF "01  DATA SOURCES" {
  if (Input source?) then (ESP32 capture)
    :Read the native observations.jsonl recording;
  else (Software test)
    :Generate labeled samples with known windows;
  endif
  :Validate observations for one trial and receiver;
  :Assign windows once on the receiver clock\nusing verified stops or exploratory time intervals;
}
partition #EDF8F2 "02  MEASUREMENT PROCESSING" {
  fork
    :Count valid RSSI packets per device and window;
    :Take median RSSI in each usable window;
    :Center each device's values across windows;
  fork again
    :Check the 52 magnitudes and capture profile;
    :Count usable CSI packets per device and window;
    :Divide each packet by its mean;
    :Take the median at each subcarrier in the window;
    :Summarize four bands into one fingerprint;
  end fork
}
partition #F0EDFD "03  INFERENCE" {
  :Apply the following methods to each modality separately;
  fork
    :Graph method\nBin the RSSI value or the four CSI band values;
    :Connect devices to states at each window;
    :Run Random Walk with Restart for pair scores;
  fork again
    if (Selected measurement?) then (RSSI)
      :Direct method\nCompute Pearson correlation across shared windows;
    else (CSI)
      :Direct method\nAverage band differences across shared windows;
      :Convert distance to similarity;
    endif
  end fork
  :Group each method's scores independently\nusing mutual nominations;
  note right
    RSSI graph uses cliques up to size K.
    RSSI Pearson uses mutual top-1.
    Both CSI methods use mutual top-1.
    CSI checks shared coverage before ranking.
    A tied first choice withholds a nomination.
  end note
}
partition #FFF4E7 "04  OUTPUT AND EVALUATION" {
  :Save groups, pair scores, and coverage by method.\nFlag insufficient CSI and ambiguous matches;
  if (Independent ground truth available?) then (Yes)
    :Score each prediction against the recorded groups.\nFor CSI, report metrics and the fraction assessed;
  else (No)
    :Report predictions and coverage;
  endif
}
stop
@enduml
```

## What the hardware team supplies

| Item | What the analysis needs |
|---|---|
| Recording | One native `observations.jsonl` file per trial, receiver, and clock epoch. Each line is one packet. Start a new trial after a receiver clock reset. |
| Device identity | A transmitter label on each CSI packet. List expected devices in a separate manifest so a silent device remains visible. Keep the true group assignments in a separate evaluation file. |
| Packet | Preserve `trial_id`, `receiver_id`, `sample_index`, `device_id`, `pose_id`, `device_time_ms`, `host_time_utc`, `rssi_dbm`, `channel`, and `csi_magnitudes` as recorded. A null pose is valid at ingestion. Null magnitudes identify an RSSI-only packet. |
| Capture profile | Record the firmware version if known, the channel, and how the firmware ordered and encoded the amplitudes. For older data, record who supplied the layout and how they identified it. |
| Verified stops | Give each stop an ID and a start and end time on the receiver clock. Open the window after settling. Coordinates are optional. |

Read new recordings with the existing JSONL reader. Store capture metadata beside the file. Set the expected channel from the trial profile (channel 1 in the chair sample). Version 1 supports the firmware's declared order of −26 through −1 followed by +1 through +26. It skips the center carrier. A vector length of 52 is one validation check. The profile identifies the layout. Older CSV recordings use their existing format or an adapter before this common step. [Observation reader](../../implementation/colocation/storage.py) · [Firmware extraction](../wisniff/src/main.cpp)

**Assign windows once.** Make a derived window map keyed by `(trial_id, receiver_id, sample_index)`. Keep the original indices, including in excerpts. For verified stops, reuse the capture join's rule on receiver time: `start ≤ device_time_ms < end`. Record an exclusion reason for packets outside the stop intervals. Laptop-timed stop markers need a verified mapping to the receiver clock before this join. Preserve the host time for inspection. [Capture window join](../../implementation/colocation/capture.py)

Without verified stops, explicitly select exploratory time windows for both signals. The initial width is one second, anchored at receiver uptime zero. The window ID is `floor(device_time_ms / 1000)`. Keep the recorded `pose_id` intact. Save the derived window type, IDs, boundaries, and recording reference in the map. Pass this same map to RSSI and CSI before either filters packets. This keeps a given packet in the same window even when one signal has gaps.

**Count coverage separately.** For every expected device and window, record valid RSSI packets and usable CSI packets, including zeros. A valid RSSI packet with usable magnitudes contributes one count to each. A valid RSSI-only packet contributes one RSSI count and zero CSI counts. Track missing CSI separately from malformed vectors. Apply each signal's coverage rules to its own counts. Export its usable window IDs per device and its shared window IDs per pair.

## From one packet to one fingerprint

A **fingerprint** is four numbers describing one transmitter at one window and receiver. The following are proposed starting settings. We can test them by hand and record them in the run configuration. Their physical accuracy still needs measurement.

1. **Check the packet.** Count RSSI-only records as missing CSI. Check the declared channel, vector length, and integer amplitudes (0–255 for this export). Count malformed packets and record their source line and reason. A packet with mean amplitude zero has no usable shape. An unknown layout or a mixed trial requires a corrected input.
2. **Normalize each packet.** Divide each of its 52 amplitudes by the mean of all 52. A value of 2 now means twice the packet average. Multiplying the entire packet by a positive gain gives the same shape, provided the recorded values scale exactly. Keep the original amplitudes and packet mean for inspection.
3. **Combine packets at the same window.** Take the median at each subcarrier across valid normalized packets from the same device and receiver. This gives 52 representative values. Apply this step within each window. Gaps, settling, and movement between stops do not connect two windows.
4. **Summarize four bands.** Take one median in each of these index ranges, in order. The bands are −26…−14, −13…−1, +1…+13, and +14…+26. Each contains 13 subcarriers. Keep all four medians as continuous values. A narrow dip can disappear in this step, so also save the 52-value window shape.

### Worked example with the chair capture

Picture your teammate’s CSI capture as a spreadsheet. **Each row is one packet. Each column is one subcarrier.** A subcarrier is one of the closely spaced frequencies that Wi-Fi uses together to carry a packet. Each cell tells you the channel amplitude the ESP32 measured at that frequency for that packet.

Your sample has **16 CSI packets from `ESP`, each with 52 readings**. Here’s how those become four numbers.

**Step 2 — Read across one packet.** In sample 7, the 52 amplitudes add up to 601. Their average is `601 ÷ 52 ≈ 11.56`. The first subcarrier has amplitude `22`. We divide it by that packet’s average: `22 ÷ 11.56 ≈ 1.90`.

So **1.90 means the amplitude at this frequency was 1.90 times the average amplitude across the 52 frequencies in this particular packet**. A normalized value of `1` means exactly average. A value of `2` means twice average. We do this for every cell, and each packet uses its own average.

**Step 3 — Read down each column.** Now we want one representative value for each frequency during the window. Here’s a small example using three packets and just the first two columns. The numbers have already been normalized in step 2.

| | Subcarrier 1 | Subcarrier 2 |
|---|---:|---:|
| Packet 1 | 0.50 | 1.00 |
| Packet 2 | 0.75 | 0.75 |
| Packet 3 | 0.25 | 1.25 |
| **Median down the column** | **0.50** | **1.00** |

For subcarrier 1, sort its readings: `0.25, 0.50, 0.75`. The middle one is `0.50`. Repeat for every column. In your real sample, this step turns **16 rows of 52 readings into one row of 52 representative values** for `ESP` during that window.

**Step 4 — Read across that final row in four bands.** The firmware exports the subcarriers in frequency order. We divide the 52 columns into four neighboring sets of 13:

| Band | Columns in the final row | How we get its one number |
|---|---|---|
| 1 | 1–13 | Sort these 13 values and take the 7th |
| 2 | 14–26 | Sort these 13 values and take the 7th |
| 3 | 27–39 | Sort these 13 values and take the 7th |
| 4 | 40–52 | Sort these 13 values and take the 7th |

**That’s where the four medians come from: one median per frequency band.** For your sample, they were approximately **`[1.733, 0.695, 0.348, 1.211]`**. The first band was relatively strong and the third was relatively weak. Those four continuous numbers are the *fingerprint* for this device in this window. The graph’s low/medium/high binning comes afterward.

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

For example, suppose A gives B and C the same best score. Save both candidate IDs, their scores, and the tie tolerance. A withholds its nomination. Export A–B and A–C as `unknown` with reason `tied_best_score` for fusion. Keep A's other eligible, lower-ranked candidates as assessed nonmatches. If both endpoints have reasons for withholding a decision, retain both reasons. Renaming the devices must give the same result. See the [fusion decision table](Report2_fusion_lld.md#pair-decisions).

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

Add a CSI entry point beside the RSSI pipeline in `implementation/colocation/`. The shared preparation step loads the recording and creates the window map. Both branches can consume the prepared data in memory. For a standalone run, the planned CSI command takes the saved map alongside the source observations.

```sh
python -m colocation.cli infer-csi --input observations.jsonl --devices devices.json \
  --profile profile.json --config config/report2_csi.json --window-map windows.json --out outputs/csi_trial01
```

| Software boundary | Responsibility |
|---|---|
| Capture and windows | Supply both branches with the same keyed assignments or exclusions. Validate unique packet keys and preserve file and row context for errors. The RSSI adapter uses the derived window key for aggregation and carries the window type into its outputs. |
| CSI features | Turn validated packets into window fingerprints. Return band values, full window shapes, packet counts, and eligibility reasons. |
| Shared inference | Extract the state-association-to-graph step from the RSSI pipeline. Accept a modality and state key so CSI can supply four categories. Both CSI methods call the same score-to-group step after coverage and ambiguity checks. RSSI keeps its existing tie and grouping policy. |
| Evaluation | Give the existing partition scorer matching predicted and true device sets. Score the assessed subset and report its size alongside the metrics. A run with fewer than two assessed devices has insufficient evidence for grouping metrics. |

The current RSSI pipeline already separates its graph, walk, grouping, and evaluation functions. The refactor concerns how they are called. [Pipeline](../../implementation/colocation/pipeline.py) · [Grouping](../../implementation/colocation/grouping.py) · [Evaluation](../../implementation/colocation/evaluate.py)

Each CSI run should produce four inspectable results.

- **Window features.** Save the fingerprints, full window shapes, discrete states, and accepted packet counts. Plot normalized amplitude against subcarrier index for a selected device and window.
- **Pair evidence.** Save each method's directional scores, number of shared windows, candidate ranks, nominations, tie flags, and accepted edges. Plot one similarity matrix per method.
- **Predicted groups.** Save a group list, device statuses, and abstentions for each method. Carry trial, receiver, window source, device IDs, modality (`csi`), and method (`rwr` or `direct`) into the results. A later RSSI/CSI fusion feature can join the pair evidence on matching trials, devices, and windows.
- **Run summary.** Save the recording and window-map references, layout, settings, and rejection counts. Report RSSI and CSI packet counts side by side for each device and window. When independent truth exists, report pairwise precision, recall, F1, and group-count error on the assessed subset. Report the fraction assessed and list excluded devices. Keep the truth file outside inference.

## Verification for Report 2

| Check | Expected evidence |
|---|---|
| Hand calculation | Reproduce the table, the two direct scores, both group lists, and B's abstention when a stop is removed. Check the exact bin boundaries and a zero-mean packet separately. |
| Seeded synthetic trial | Generate ordered integer magnitudes with known shape changes across stops. Vary packet gain, noise, and missing packets. Store truth separately. Check the clean case against its known groups. Record outcomes under perturbations. Give all devices identical shapes in an ambiguity test. Reordering records within a window or renaming devices must preserve the corresponding decisions. |
| Native physical capture | Read the team's 17-row chair excerpt directly. Preserve indices 7–23, host times, and null poses. With one-second exploratory windows, all rows have window ID 13. Expect RSSI/CSI counts of 16/16 for ESP and 1/0 for LAP1. Under the stated 52-value profile, ESP's fingerprint rounds to [1.733, 0.695, 0.348, 1.211]. One window is insufficient for a group prediction. |
| Legacy physical capture | For the November CSV, retain the labeled magnitude vectors through conversion. Use the shared window step on the converted observations. Inspect the reference transmitter's shape plot and coverage. [Example source recording](../../legacy/11-9data/merged_sensor_data2.csv) |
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
