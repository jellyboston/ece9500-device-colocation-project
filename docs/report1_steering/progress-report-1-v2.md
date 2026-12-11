# Crowd Counting by way of Wireless Colocation of Internet-Connected Devices

**Progress Report #1**

Cindy Mo, Jake Boston, Dixon Miller, William Flanigan  
Prof. Tara Boroushaki  
ECE 9500

> **Conversion note (editorial; not part of the submitted report):** Revised text-first conversion of the [Main tab of the Google Doc](https://docs.google.com/document/d/1DtmwRCx4mRsTSO_NPItWDMtXttGa1MPLf-Sqk7OCiPY/edit?tab=t.vy7cnkopcufz), checked against `Progress Report 1.pdf` (9 PDF pages, including cover). The original report prose, numerical claims, and schedule are preserved. Equations 1.1, 1.2, and 2 are transcribed from the PDF; figures are described in text and Gantt cell colors are recorded explicitly. PDF page references below count the cover as page 1. Figure descriptions and the final repository-context appendix are editorial additions, not new experimental findings. This is a historical milestone, not a statement of current code or hardware readiness. No content from the other Google Doc tabs has been merged into the report.

> **Cover photograph (PDF page 1; editorial description):** Top-down photograph of the assembled wheeled sensing robot, showing the chassis, mounted electronics, wiring, and a display. The photograph documents the prototype, not an accuracy result.

## Technical Details

### The Problem

Crowd sensing and counting using wifi-connected devices is a promising technology due to its non-intrusive nature and low infrastructure requirements. However, overcounting is a perennial issue with this technology as the number of internet connected devices does not accurately map to the overall crowd population; many users have 2 or more enabled wireless devices on their person in a public space. Therefore, a direct aggregation of radio identities is likely to produce a severe overcount. Our objective is to disambiguate individuals by forming ‘constellations’ of collocated devices that are expected to belong to a single individual.

### Difficulties

#### Variable Transmission Characteristics

While an individual user's devices are all expected to be colocated in close geographic proximity, these devices produce a variable transmission power such that RSSI readings from a single location are insufficient to cluster by distance from the receiver.

#### Multipath Propagation of Signals

Additional variability in RF RSSI readings is introduced by multipath propagation of radio signals. Even a comparison of two devices with identical transmission characteristics may not be sufficient to determine relative distance as amplitude differences may be the result of constructive or destructive interference rather than position.

#### MAC Address Scrambling

Many modern devices implement periodic MAC address scrambling to protect user privacy. Therefore, any crowd counting device cannot use MAC addresses as a static identifier for an extended period and must instead infer device associations through RF indicators rather than a direct identifier.

### Our Solution

#### Intuition: Algorithmic Colocation by Relative Change Over Receiver Motion

The aforementioned difficulties with inference from absolute RSSI data led us to conclude that this was not a viable solution to the problem of colocation. Instead, our solution is to colocate based on shared spatial variations in RSSI and CSI, a synthetic aperture WI-FI sensing approach.

#### Implementation: Mobile Sensor Unit

Our solution attaches the receiving sensor to a wheeled robotic chassis, allowing it to move around in space. As the chassis moves, colocated devices will experience similar relative changes despite varying initial amplitudes and multipath effects. Using our inference pipeline, these relative changes as the sensor moves across space will be used to colocate the devices. For real world applications, this configuration is ideal as it would allow a single mobile sensor to perform crowd counting by moving around a public space.

#### Mobile Sensing Unit Architecture

The mobile sensing unit consists of the following fundamental components: The Raspberry PI responsible for colocation itself and wireless control of the robot, the Espressif ESP32 responsible for wireless sensing, an Atmega 328P-based Arduino responsible for the motion state machine and position tracking, and the robot chassis itself that contains motor control MOSFETs and motor encoders. All components communicate with the Raspberry PI via serial.

The robot's location in time is tracked from its origin point using encoders on the drive motors, and these timestamped position packets are sent to the Raspberry PI to be combined with the concurrent ESP32 WI-FI readings as inputs to the colocation pipeline. The robot controller operates as a state machine, and updates the Raspberry PI on its status such that noisy data during movement is discarded.

The logic of the ESP is split into three different roles: the transmitter which provides as steady stream of CSI/RSSI data, mock stations (MOCKs) which mimic active user device traffic bursts, and the receiver which continuously scans the channel for CSI information from the transmitter as well as the network for traffic from user devices. The transmitter is configured as a dedicated beacon and transmits signals in 10 ms intervals to match the sampling frequency of 100 Hz in the Wi-Cal paper. MOCKs send intermittent signals between 10ms ≤ Δt_mock ≤ 50ms to mimic traffic activity of an in-use mobile device. The receiver intercepts orthogonal frequency-division (OFDM) frames which match the target transmitter’s MAC address and extracts the raw CSI matrix from 52 subcarriers and computes the magnitude as defined in Equation 1, excluding the DC carrier which carries no signal. This is then outputted to the serial of the receiver.

**Equation 1.**

Equation 1.1 represents the subcarrier indices collected. Equation 1.2 describes how the amplitude vector is calculated.

**Equation 1.1 — Subcarrier index set (PDF page 3):**

$$
K = \{k \in \mathbb{Z} \mid -26 \le k \le 26,\ k \ne 0\}
$$

**Equation 1.2 — CSI magnitude (PDF page 3):**

$$
e_{mag,k} = \sqrt{I_k^2 + Q_k^2}
$$

> Editorial interpretation: `K = {-26, ..., -1, 1, ..., 26}` (52 indices); `e_mag[k] = sqrt(I[k]**2 + Q[k]**2)`, where `I` and `Q` are the in-phase and quadrature components. The index set is not a specification of firmware byte ordering. The symbol `K` is reused later for maximum constellation size, a different quantity.

### Colocation Algorithm

#### Function

Timestamped position and wireless data is fed into a colocation algorithm to produce the results. See Figure 1 below for a graphical overview of algorithm functionality.

#### Preprocessing: Relative RSSI Normalization

To correct for variance in transmission power, the algorithm takes the median RSSI at a pose and centers it at the mean of medians at all poses. This is shown below.

**Equation 2.**

$$
z_{p,d} = m_{p,d} - |P_d|^{-1}\sum_{q \in P_d} m_{d,q}
$$

> Editorial interpretation (PDF page 3): For device `d`, subtract the mean of its pose medians from its median at pose `p`. In consistent array notation: `z[d,p] = m[d,p] - mean(m[d,q] for q in P[d])`. The PDF switches the index order of `m` between terms; the displayed transcription preserves that notation. Consult the implementation for exact missing-pose and receiver-specific handling.

#### Preprocessing: Bin Classification

Devices are grouped into bins based on the resulting normalized RSSI delta. Bin classification converts our noisy RSSI measurements into a clean, discrete variable. It also allows us to use the underlying framework of GraphTrack by making the RSSI variable a discrete state shared among the devices to be represented as a graph.

#### Graphing and Weighing

The bipartite graph contains our observed devices and their bin classifications indexed by position. Devices are at the same state node when they occupy the same bin classification at the same pose (position) of the mobile sensor.

We examine the resulting graph using the Random Walk with Restart (RWwR) procedure, which measures the similarity of nodes by evaluating the closeness of their connections within the context of the overall network. RWwR functions by considering the randomized motion of a ‘runner’ between nodes, where with probability ⍺ the motion restarts at its origin point, and with probability 1-⍺ moves to a random connected node with edge weight probability. Edge weights vary based on the number of packets received at that pose, with an arbitrary cap (10) to prevent the dominance of certain well-sampled poses over others. As the procedure is run repeatedly, the probability of a runner beginning on a node being on every other node will stabilize, representing a degree of connectedness.

RWwR was implemented by GraphTrack because, in contrast with using the direct connections between nodes, it considers broader context within the network. Graphtrack demonstrated that this configuration can achieve a high level of effectiveness for grouping objects within a network structured like ours.

The method works because, when we connect device nodes to their pose-indexed RSSI bins, two devices held by the same person will be expected to share many pose-indexed bins, resulting in a high probability of the runner ending up at the connected nodes. The restart probability ⍺, for which we use 0.15, results in a very low probability for nodes that are distantly connected due to sharing few pose-indexed bins.

**Figure 1.**

> Editorial transcription of Figure 1, PDF page 4: **ECE 9500 - Report 1 RSSI Colocation Inference Pipeline.** The diagram contains four stages:

1. **Data sources:** For synthetic input, generate RSSI samples for configurable devices and positions (testing software correctness). For real ESP32 input, collect timestamped RSSI packets and pose-change events, join packets to stationary pose windows, and reject ambiguous device IDs, positions, and timestamps. Both paths validate the shared input schema and write `observations.jsonl`.
2. **RSSI preprocessing:** Aggregate RSSI by `(device ID, receiver ID, pose ID)`; normalize each device's spatial RSSI trajectory; assign configurable RSSI bins to form `(pose, RSSI-state)` labels.
3. **Graph inference:** Build a weighted bipartite graph (devices and RF states); run Random Walk with Restart from every device; compute directed device-to-device similarity scores; apply mutual top-`(K-1)` matching and a minimum similarity threshold; find maximal cliques, resolve overlaps, and retain singletons.
4. **Output and evaluation:** Export predicted groups, similarity scores, and diagnostics. If independent ground truth exists, evaluate pairwise precision, recall, F1, and inferred person-count error. Otherwise, report predictions with quality warnings.

> Figure 1 footnote: Inference reads observations only. Ground-truth owner labels are used only for evaluation. WiSniff records without pose information are analyzed separately, not used for colocation inference.

#### Constellation Extraction

After the RWwR procedure has completed, we consider the K-1 top scoring candidates, wherein the score is the probability produced by the RWwR algorithm, and K is the assumed maximum number of devices per constellation (person). If two devices both have each other among their top candidates, they are grouped into the same constellation of devices. Unmatched or low-coverage devices remain ungrouped and are assumed not to be a part of any constellation, preventing undercounting of users with a single device in a real-world scenario.

## Experimental Evaluation

**Figure 2.**

> Editorial description of Figure 2 (PDF page 5): The illustrated experimental layout shows a robot moving along a straight track from the start to Pose 1, Pose 2, and Pose 3 (end). Each of the three track segments is 1.5 m long, and each pose has a 10 s pause. Ground Truth Constellations A and B each depict a laptop and an ESP device, placed 1 m perpendicular to the track. A is shown between Poses 1 and 2, B near Pose 3. This is the illustrated setup, not proof of a successfully validated physical run.

### Experimental Setup and Test Environment

For an experiment we use two laptops, a transceiver, and two mock devices using ESPs to mimic a real world setup where supplemental data from neighboring devices are used as transceivers. All laptops are connected to a 2.4 Ghz hotspot, whose MAC addresses are listed in addition to the mock ESP32 to label the ground truth during validation only. We collect RSSI from the transceiver as well as RSSI from packets from traffic activity captured from the laptops and mock devices. Per-subcarrier amplitude is collected richer observation against multipath, but is not implemented in the current iteration. Additionally, for a simple test all devices were locked to a single channel for ease of testing. In this case, all ESP32s were locked onto the hotspot's channel, Channel 1. The Raspberry Pi acts as an orchestrator and runs a script reading serial input from both the Arduino via an ACM usb serial and the ESP via direct transmitter/receiver to the Raspberry Pi's UART pins.

### Synthetic Examination of the Algorithm

The development of the algorithm outpaced the development of our mobile sensor platform. We determined that the best way to fully evaluate our software before introducing real-world experimental factors, was to perform a series of tests simulating the result of our Espressif ESP32 sensor.

#### synth001 Testing Regime

We developed a controlled synthetic dataset, synth001, representing four devices in two groups observed by a single receiver at ten poses spaced 1 m apart, spanning positions from 0 to 9 m. We generated ten RSSI observations per device at each pose, yielding 400 observations. The groups were centered at 2 m and 8 m, with individual device positions randomly offset by up to ±0.2 m. RSSI was generated using a log-distance path-loss model with exponent 2 and persistent randomized power offsets to represent hardware differences. Additional Gaussian terms represented environmental effects shared by devices within each group at each pose and independent packet-level noise. A fixed random seed of 9500 ensured reproducibility

Figure 3 displays a simulated sample of raw RSSI results following a synthetic test.

**Figure 3.**

> Editorial description of Figure 3 (PDF page 6): Line plot titled "RSSI trajectory by receiver pose" with four synthetic device trajectories (D1, D2, M1, M2). The horizontal axis is receiver pose (manifest order when available); the vertical axis is median RSSI in dBm. D1/M1 peak near the earlier poses and then decline; D2/M2 rise toward later poses before declining. Absolute signal levels differ within pairs. This is visual evidence from the synthetic scenario, not measured RF data. Exact plotted samples have not been digitized.

These results were input to the algorithm to produce the bipartite graph shown below in Figure 4. The graph is then analyzed using the RWwR algorithm to produce the probability values reflected in Figure 5. A visual examination of Figure 5 easily reveals the device groupings based on the mutual high probabilities shared between M1, D1 and M2, D2, and indeed the algorithm was able to produce the correct constellations in our tests.

**Figure 4.**

> Editorial description of Figure 4 (PDF page 6): The bipartite graph shows four blue device nodes on the left and pose-indexed RSSI-state nodes on the right, connected by edges representing observed states. It visualizes the graph input to RWwR, not a final partition.

**Figure 5.**

> Editorial description of Figure 5 (PDF page 6): A 4-by-4 heatmap titled "Directional RWwR probability at device nodes" has restart/source device on rows and target device on columns (D1, D2, M1, M2). The color scale represents stationary probability (unitless); diagonal cells are blank. The brightest off-diagonal cells correspond to D1/M1 and D2/M2 in both directions. The reported correct groups are `{M1, D1}` and `{M2, D2}`. Exact cell values have not been digitized.

### Physical Examination of the Algorithm

We attempted a physical evaluation by collecting RSSI from controlled transmitters using a robot-mounted ESP32 receiver. The objective was to compare device RSSI trajectories across stationary receiver positions and assess whether the algorithm recovered the physical groups. However, Arduino Uno movement events and ESP32 measurements lacked verified timestamp alignment, preventing reliable assignment of packets to stationary poses. Device assignments were also mixed up, some trials were appended together, and laptop observations disappeared in later recordings. Consequently, these captures could not support a ground-truth evaluation of colocation accuracy for RSSI measurements.

Although the experiment demonstrated a proof of concept of our collection method, reliable physical grouping remains unvalidated. Our next experiment will continue to solve these issues. We will document transmitter identities and groups, save trials separately, verify clock alignment, and confirm coverage of all four devices at 6–10 labeled stops. Each stop will include two seconds of settling followed by ten seconds of recording. We will further test with varying device count and constellation size, establishing robustness for RSSI before proceeding to AoA collection.

### Autopsy of System Limitations

This section evaluates the sensing and data-collection architecture using two recordings: a setup recording with a stationary receiver, and an official trial with the receiver moving along a straight track past devices placed in a line about three feet away.

#### Data integrity

234 of roughly 21463 logged rows (~1.1%) were rejected as corrupted, appearing as truncated or merged lines. A probable cause are UART errors at 921600 baud on the Pi’s GPIO port or a reader that falls behind. Next steps are to verify the UART configuration and to evaluate TCP transport, which avoids the serial path but consumes airtime on the sensing channel.

#### Effect of motion

RSSI spread rose from 0.8 dB (MOCK2) and 1.7 dB (reference TX) when stationary to 6.8 dB and 5.3 dB while moving, so receiver motion produces variation well above the stationary level. The stationary figures are an estimate of within-position noise, not a measurement of it, because devices were much closer to the receiver during setup. Within-pose spread will be measured from the trial’s dwell windows once pose data is joined.

#### Device traffic and dwell time

Laptop traffic was bursty. LAP1 and LAP2 spent 49% and 39% of the time in silences longer than 1 s, and LAP2’s longest silence was 28.7 s. 31-45% of laptop inter-arrival gaps were 0 ms, so the number of independent samples is lower than the packet count. This is realistic but unsuited to validation, since it can’t be controlled. The 10s dwell was chosen arbitrarily, before any packet-rate data. As reflected in Fig 6. The dwell needed to collect 10 packets with 90% probability was 0.5 s for the reference TX and MOCK1, 1 s for MOCK2, and 3 s for LAP1, while LAP2 reached only 86% at 10 s. Therefore, laptop traffic sets the minimum dwell time. Uncontrolled device traffic cannot guarantee coverage at every pose, so the colocation algorithm must tolerate devices missing at some poses, or dwell must adapt per device. Future trials should use scripted traffic generators for repeatability.

**Figure 6.**

> Editorial description of Figure 6 (PDF page 7): The plot titled "dwell needed" shows probability of collecting at least 10 packets versus dwell time in seconds (logarithmic x-axis), with a dashed 0.90 reference line. Curves are labeled ESP, LAP1, LAP2, MOCK1, and MOCK2. The ESP and mock curves saturate much sooner than the laptop curves. LAP2 remains below 0.90 through 10 s. The table below transcribes the report's prose, not digitized plot points; use original capture data for exact probabilities.
>
> | Device | Dwell to collect 10 packets with 90% probability |
> | --- | --- |
> | Reference TX | 0.5 s |
> | MOCK1 | 0.5 s |
> | MOCK2 | 1 s |
> | LAP1 | 3 s |
> | LAP2 | Not reached at 10 s (86% at 10 s) |

## Overview and Gantt Chart

### Updated Project Overview

> Editorial description of the hardware diagram (PDF page 8): Arduino microcontroller connects by UART to the Raspberry Pi compute unit and the robot control board; the robot control board connects to the wheeled chassis via a link labeled "12V PWM". The Pi connects to one ESP board via a link labeled "USB 3.0"; a dotted branch to a second ESP board is labeled "Future Expansion of Scope". The diagram's USB label differs from the experimental prose's GPIO UART description; the report does not resolve this difference. Verify actual wiring before using either as an implementation contract.

### Updated Gantt Chart

| To be completed week of | 10/19 | 10/26 | 11/2 | 11/9 | 11/16 | 11/23 | 11/30 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ESP32 Sniffer | C (green) | | | | | | |
| RPI Data Ingestion and Wireless Control | | C (green) | | | | | |
| Graph and Clustering Algorithm | | J (green) | J (green) | | | | |
| Robot Operation and Arduino | | DW (green) | | | | | |
| Algorithm Synthetic Testing | | | J (green) | | | | |
| Robot and Data Retrieval Testing | | | CJDW (green) | | | | |
| IMU Integration | | | | DW (yellow) | | | |
| Wiring Cleanup and Reliability | | | | DW (yellow) | | | |
| ESP32 Sniffer #2 Addition | | | | CW (yellow) | CW (yellow) | | |
| Test Battery and Fine Tuning | | | | | CJDW (yellow) | CJDW (yellow) | |
| Final Deliverables | | | | | | CJDW (yellow) | CJDW (yellow) |
| Presentation and Demonstration | | | | | | CJDW (yellow) | CJDW (yellow) |

> Editorial note: The table immediately above preserves the schedule and colored cell assignments from PDF page 8. Green/yellow are the source cell colors, not independently verified completion statuses. The initials are reproduced as written. No explicit color legend is supplied.

## Cindy Thesis Update

> Editorial note: This subsection is a separate thesis update included in the original report, not an implementation requirement for the course colocation project. Its claims refer to the author's own test devices.

While the project for this class focuses on using CSI/RSSI data, my senior thesis orthogonally analyzes the other packets filtered out in this project. Additionally, while testing for our current colocation project includes the use of mock devices, testing for the thesis uses my phone and tablet as a test device instead. Of the 21 WiFi features targeted, 12 (marked in green) are achievable with basic parsing, and another 8 (marked in yellow) are achieved with a bit more analysis. Similar to the colocation project, all data was collected on a single channel, so per-channel analysis is not possible at the time of writing. These preliminary results are sufficient to demonstrate that MAC address derandomization and tracking devices across such a change is possible. This could prove useful in the colocation project as a means of tracking a singular device across time.

Using packet timing and physical layer metadata flags, I show that the behavior of an idle versus an unlocked mobile device is distinguishable. I collect data across five interaction states: double-tap to wake screen (DT), fingerprint to unlock device (FP), idle unused device (IDLE), power button to wake device (PB), and PIN to unlock device (PIN). Across 50 trials evaluated via 5-fold cross-validation, the classifier achieves 49.6% accuracy within the symmetric 8-second observation windows. The cross-validated confusion matrix reveals that actions which simply wake the screen without modifying device authentication state, such as double-tapping or pressing the power button, generate identical power-save transitions and spatial-mode footprints, making them indistinguishable in upstream WiFi traffic and heavily degrading overall classification performance. On the other hand, across 10 cross-validation folds, fingerprint and PIN unlocks were accurately classified 60% and 80% of the time respectively due to distinct traffic bursts and downlink payload lengths, while the baseline idle state achieved a 70% classification accuracy.

To summarize, my thesis focuses on tracking and fingerprinting devices based on information element and behavior state tracking, while the colocation project for this class focuses on classifying groups of devices. An interesting combination of the two projects would be to build a pipeline which allows one to classify the amount of people, their device clusters, as well as which devices they were using though complete orchestration of such a pipeline would be quite complex.


> Editorial description of the two unnumbered thesis figures (PDF page 9): The left figure is an out-of-fold confusion matrix with five classes (DT, FP, IDLE, PB, PIN). The right figure is a color-coded table of 21 targeted Wi-Fi features. The thesis prose reports 12 green and 8 yellow features. These visuals belong to the thesis rather than the course colocation experiment; they do not establish colocation accuracy.

---

## Appendix — Repository and agent context (editorial, added November 30, 2026)

This appendix is **not part of the submitted Progress Report #1**. It records the context of the repository inspection on November 30, 2026, to help a coding agent interpret the report without confusing the historical milestone with later development. No repository refactor has been adopted. Paths below are relative to the repository root and were observed on the `main` branch at commit `08a2857b79e8d43ea5d891057b2d927ba1508630`; verify them against the checkout before editing.

### Source hierarchy

- `report1_steering/ECE9500_PROJECT_CONTEXT.md`: contains the submitted full proposal, earlier abstract, literature summaries, and supplementary discussion. The full proposal is the original agreed scope; the abstract and exploratory discussion are not controlling requirements.
- `report1_steering/ECE9500_Report1_Low_Level_Spec_v2.md`: detailed Report #1 offline RSSI implementation specification. Treat milestone-specific exclusions as historical scope, not a permanent prohibition on later work.
- This Progress Report #1: evidence of what was implemented, measured, or planned at the milestone. The PDF is authoritative for the original wording and figure/equation details.
- The October 13 deep research report: exploratory background, not approved implementation requirements.
- The current source code, configuration, tests, and later team decisions establish current behavior and priorities. Inspect them rather than inferring current behavior from historical prose.

### Existing repository entry points

| Path | Relevance |
| --- | --- |
| `README.md` | Project onboarding and Pi integration instructions. |
| `Report1_README.md` | Report #1 CLI and experiment walkthroughs. |
| `analysis/README.md` | Offline analysis developer guide, schemas, and tests. |
| `analysis/colocation/` | Python inference package: capture ingestion, preprocessing, RF-state graph construction, RWwR, grouping, baseline, and evaluation. |
| `analysis/config/report1.json` | Report #1 algorithm configuration. |
| `analysis/run_report1.py` | Software evidence reproduction workflow. |
| `analysis/tests/` | Automated analysis tests; artificial fixtures are not measured RF data. |
| `analysis/report1_evidence/README.md` | Historical software evidence, validation results and limits. |
| `analysis/report1_evidence/acceptance_summary.json` | Machine-readable software acceptance results. |
| `analysis/report1_evidence/synth001/` | Synthetic evidence including `rssi_by_pose.png`, `rssistate_graph.png`, `similarity_heatmap.png`, `device_similarity.csv`, `groups.json`, and `metrics.json`. |
| `wisniff/src/main.cpp` | ESP32 firmware entry point. |
| `wisniff/platformio.ini` | Firmware build/board configuration. |
| `wisniff/tools/csi_data.py` | Pi/host serial and TCP collector. |
| `wisniff/tools/TCP_PROTOCOL.md` | Collector record format, clock rules, and firmware handoff. |
| `wisniff/tools/systemd/README.md` | Unattended Pi collector operation. |
| `pi-tcp-tests/` | Loopback TCP collector integration tests. |
| `device_amplification/` | Controlled-device traffic helper. |
| `11-9data/` | Historical captures; do not assume they support ground-truth evaluation. |

### Distinguish milestone findings from later implementation

| Topic | Report #1 / repository context |
| --- | --- |
| RSSI inference | Report #1 documents the GraphTrack-inspired offline RSSI pipeline and successful controlled synthetic grouping. The synthetic generator deliberately includes group-correlated environmental variation, so this does not establish real-world discriminability. |
| Physical validation | Report #1 explicitly states that reliable physical grouping remained unvalidated because device attribution, pose/timestamp alignment, trial separation and coverage were insufficient. Do not claim an end-to-end physical success from the report. |
| CSI | Per-subcarrier amplitudes were collected/described, but the report states that CSI was not implemented in the inference iteration. Verify current code before claiming CSI-based grouping. |
| TCP collector | The later repository documentation describes serial and TCP collection, session/pose-event records and software integration tests. Legacy CSI rows do not provide transmitter IDs; the TCP protocol guide labels the transmitter-ID extension as proposed. Check current firmware and protocol support before assuming attributed multi-device collection. |
| Receiver setup | Report #1's physical test used Channel 1. Later Pi integration instructions describe Channel 6. These are different documented setups, not a contradiction to resolve by guessing. Likewise, verify board model, receiver count, and physical wiring from current hardware/configuration. |
| Future work | Second sniffer, IMU, wiring reliability, broader physical validation, CSI-based inference and AoA are planned or discussed in the report, not demonstrated results. Later work may change this status. |

### Interpretation rules for subsequent implementation

- Use controlled, consented devices and experiment-specific pseudonymous IDs. Do not confuse physical proximity with proof of common ownership or treat the separate thesis as a class-project requirement.
- Ground-truth grouping labels are reserved for evaluation, never inference. Do not fabricate transmitter identity, pose windows, clock alignment, or missing samples. Report insufficient coverage and reject ambiguous joins.
- Preserve synthetic and physical evidence as separate categories; loopback TCP or parser tests do not establish RF accuracy. Keep raw captures and credentials out of new commits.
- Check current configuration and tests for exact thresholds, graph normalization, coverage rules and clique policy. The report's diagram is a high-level description, not a complete software API contract.
- Preserve historical findings; record subsequent results in a new dated report or separate clearly labeled update rather than retroactively rewriting Report #1.
