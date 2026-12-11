# Which signals recovered colocated devices?

Use **all four December 7 recordings** for the comparison slide. They captured RSSI and CSI for the same personal devices at the same stops, and the team confirmed the physical groups. Across those recordings, default RSSI Pearson recovered **4 of 16 true pair occurrences**, with **2 false matches**. Standalone RSSI graph walking recovered the same four-count total with six false matches. Three-device AND recovered two true pairs, and OR recovered none. **No method in the main comparison recovered Jake’s complete trio in any recording.** These results support a simple RSSI baseline for pair detection. Full group recovery remains open.

## What counts as a correct result?

The target is physical colocation of **personal devices**. The team identified Jake’s iPad, laptop, and phone as one group, Will’s laptop and phone as another, and `DM_IPD` as a singleton in the two recordings where it appeared. A trio contains three unordered pairs, so each recording has four true pairs. Across four recordings there are 16 positive pair occurrences out of 50 possible. A repeated pair in a second recording counts once in each recording. [Placement labels and device manifests](people-only/)

`TX1` and `TX2` were collection infrastructure. The original December 7 manifests had no device roles, so both transmitters could receive nominations and change the winners. For the main comparison I replayed the saved observations with both marked `reference_tx` before scoring and grouping. The implementation scores each personal transmitter’s own RSSI or CSI observations at the shared receiver stops. These pipelines do not use TX1/TX2 as a calibration signal for those scores. The recorded radio observations and stop assignments were preserved. Ground-truth groups were supplied to the evaluation separately. [Original recordings](../../wisniff/src/trials/) · [Replay decisions](people-only/) · [Runner](../../implementation/run_csi.py) · [CSI features](../../implementation/colocation/csi.py)

| Metric | What the audience should hear |
|---|---|
| Pairwise precision | Of the pairs we put together, what fraction really belonged together? TP / (TP + FP). |
| Pairwise recall | Of the true pairs, how many did we recover? TP / (TP + FN). A withheld true link is still missed. |
| Pairwise F1 | One headline number balancing precision and recall, calculated as 2TP / (2TP + FP + FN). Pool counts across the four recordings for the slide. Show individual trials beside it. |
| Exact trio recovery | How often did the system return exactly Jake’s three devices as a group? A correct pair from the trio earns pair credit only. |
| Coverage and abstention | Show how many pairs had a yes/no decision and how many devices were withheld at final grouping. All 50 pairs can receive decisions while a conflict still prevents a group. |

Score **final groups** for the headline. For example, grouping one Jake device with Will’s laptop adds a false positive even if the predicted number of groups happens to be correct. An unreported pair contributes no false positive, but missing a true pair hurts recall. If a method reports zero pairs, show precision as “—”. A Pearson correlation, a CSI similarity, and a random-walk score rank candidate devices inside a method. Their magnitudes do not measure correctness and their scales differ. [Evaluation definitions](../../implementation/colocation/fusion_evaluate.py)

## 1. RSSI results

**Use Pearson as the default comparison.** On December 7, Pearson’s positive mutual first-choice rule (maximum group size K=2) found four true pairs in six reported pairs. The default graph method, random walk with restart (RWwR, K=3), needed ten reported pairs to find four. At the same K=2, RWwR found only two true pairs in six reports. The difference therefore cannot be attributed entirely to the default group-size settings. Neither default exceeded 25% recall. [Per-trial groups and scores](trial-results.csv)

Use the **21:08 recording** for the RSSI slide. Pearson found Jake’s iPad–phone and Will’s laptop–phone, with zero false positives. Jake’s laptop remained a singleton, so this is 2/4 true pairs, precision 1.00 and recall 0.50. The trajectory gives the audience an intuitive picture of measurements at successive stops. The scorer uses aligned, centered values on shared usable stops. [21:08 RSSI decisions](people-only/finalt1_20261207-210820/rssi-groups.json)

![Measured RSSI by stop for the personal devices in the 21:08 recording](people-only/finalt1_20261207-210820/rssi_by_pose.png)

**An earlier cohort gives a check on the recommendation.** The five December 2–3 recordings all had the same four devices, with true trio LAP1–PH2–TB and singleton PH1. Across these five, default Pearson returned one pair per recording and was right four times (pooled precision 0.80, recall 0.27, F1 0.40). Default RWwR had five true and eight false pairs (pooled F1 0.36). It emitted three trios, each with an incorrect member. T4 square is an example where RWwR got the group count exactly right while recovering just one of the trio’s three true pairs. The 3-pose and 6-pose folder names correspond to **four and seven** recorded stops, including the initial stop. [Fixed RSSI runs](../rssi_experiments_fixed_dec8/) · [T4 square evaluation](../rssi_experiments_fixed_dec8/dec2t4_square_20261202-234934/rssi_20261208-031406-752791/epoch_1/evaluation.json)

![RSSI F1 for each labeled trio recording with Pearson and RWwR at matched group-size limits](rssi-f1-by-recording.png)

The bottom row is the **mean of five trial F1 scores**. Comparing columns within the same K separates the scoring method from the nomination limit. On this cohort, Pearson and RWwR nearly tie at K=3. The earlier pair-layout captures also supply a counterexample to a universal Pearson advantage. On December 1 T2, pair-only RWwR recovered one true pair in each of the first two epochs, while Pearson recovered one in the second epoch and made a false match in the first. Neither recovered a pair in the two-stop third epoch. On T3 both pair-only methods recovered one of two true pairs. These are two recordings, and T2’s clock epochs are dependent. [Epoch-level results](trial-results.csv)

## 2. CSI results

**Direct CSI is the more useful CSI baseline here.** It compares four continuous normalized frequency-band values at shared stops. CSI RWwR bins those values into states, walks a graph, and selects mutual partners. Both recovered 2/16 true pairs. Direct CSI made three false matches and RWwR made five. Direct CSI’s two successes both came from the square run. The default RWwR method paired Jake’s laptop with Will’s laptop **in all four runs**, a repeatable false match under the confirmed placement. All 50 personal-device pairs passed through to a yes/no decision under the default settings. Missing pair-level decisions cannot explain the low recall in this cohort. The repeated laptop match motivates checking device-type effects with different placements and hardware. Its cause is unverified. [Direct and RWwR decisions on the square run](people-only/finalt1_square_20261207-204133/csi-groups.json)

![CSI mutual RWwR matches on the December 7 square run](people-only/finalt1_square_20261207-204133/device_similarity_graph.png)

The graph on the square run shows one true link (Jake’s iPad–phone) and one false link (Jake’s laptop–Will’s laptop). Direct CSI recovered Jake’s iPad–phone and Will’s laptop–phone in this recording, both correct. For a technical audience, the four-band fingerprint plot can go in the appendix to show what the comparison used. [Square-run CSI band fingerprints](people-only/finalt1_square_20261207-204133/csi_band_fingerprints.png)

## 3. Fusion results

**If presenting the experimental three-device mode, favor AND.** On the four personal-device replays, AND reported four final pairs, two correct. OR had 22 candidate links across the four recordings, ten of them correct, yet only one final pair survived, and it was incorrect. AND withheld 3/22 device appearances and OR withheld 19/22. Both rules issued yes/no decisions on 50/50 pairs. The difference arose when those decisions were assembled into disjoint groups. [AND/OR evidence by recording](people-only/) · [Grouping rule](../../implementation/colocation/fusion_three.py)

Use the **20:41 square recording** to explain why. Three-device OR nominated all four true links, along with Jake’s iPad–Will’s laptop and Jake’s laptop–Will’s laptop. The two false links joined the true trio and pair into a five-device component. The rule accepts an isolated pair or a fully connected, isolated three-device group, so it withheld all five devices. AND retained a single, correct Jake laptop–phone link. This is a case where more candidate evidence produced fewer usable groups. [All ten pair decisions and conflict membership](people-only/finalt1_square_20261207-204133/fusion_three.json)

![Candidate and final pair counts for AND and OR on the four personal-device replays](fusion-candidates-and-final-pairs.png)

Open circles show candidate links and solid dots show links in final groups. A dot inside a circle means all candidates survived. The pair-only fusion baseline gives a different ordering: AND had 0 TP and 1 FP, while OR had 1 TP and 2 FP. Qualify the recommendation as **three-device AND under the current conflict rule**. The two fusion modes use different nomination and grouping policies. [Pair-only and three-device results](trial-results.csv)

## 4. Comparison slide

**Suggested title — RSSI Pearson gave the cleanest default pair predictions, but most true links were missed.** Use the table for the headline and the heatmap to answer whether one recording drove the result. Counts and pooled metrics below use the same four captures, personal-device population, stop maps and ground truth. “Reported” counts unordered pairs in the final groups.

| Method | Reported | TP / FP / FN | Precision | Recall | Pooled F1 |
|---|---:|---:|---:|---:|---:|
| RSSI Pearson, K=2 | 6 | 4 / 2 / 12 | 0.67 | 0.25 | **0.36** |
| RSSI RWwR, K=3 | 10 | 4 / 6 / 12 | 0.40 | 0.25 | 0.31 |
| CSI direct | 5 | 2 / 3 / 14 | 0.40 | 0.13 | 0.19 |
| CSI RWwR | 7 | 2 / 5 / 14 | 0.29 | 0.13 | 0.17 |
| Three-device fusion AND | 4 | 2 / 2 / 14 | 0.50 | 0.13 | 0.20 |
| Three-device fusion OR | 1 | 0 / 1 / 16 | 0.00 | 0.00 | 0.00 |

**Slide footnote:** 4 recordings, 5–6 personal devices per recording, 16 true pair occurrences. Exact trios recovered: **0/4 for every row**. Pair-only methods cannot recover a trio by construction. Abstentions remain in the recall denominator. Precision and recall are rounded for display.

![Per-recording and pooled F1 for the six methods in the comparison slide](dec7-f1-by-recording.png)

The 20:41 square and 21:08 runs work well as illustrations because the audience can trace both a success and a failure back to named pairs. Retain 20:56 and the 21:15 ten-stop run in every aggregate. For example, default Pearson’s only prediction at 20:56 was the false laptop–laptop pair. For an optional chance reference, holding each trial’s predicted group sizes fixed and randomly permuting the device names gives an expected pooled F1 of 0.18 for default Pearson and 0.25 for default RSSI RWwR. For each trial, expected TP equals reported pairs × true pairs / possible pairs. These descriptive references depend on output density and are not significance tests. [Per-trial counts and memberships](trial-results.csv)

## Which configuration changes merit another test?

These are **exploratory, paired replays**. Each row compares settings on the same observations. The experiment provides evidence of sensitivity, with four related recordings and no independent final test for choosing an optimum.

| Change tested | Outcome on the four December 7 recordings | Interpretation |
|---|---|---|
| Remove infrastructure before ranking | Original predictions scored only on personal pairs gave pooled F1 of 0.32 for default Pearson, 0.27 for default RSSI RWwR, 0.00 for CSI RWwR and 0.11 for three-device AND. The role-corrected replays gave 0.36, 0.31, 0.17 and 0.20. | Define the candidate population from the experimental setup in advance. Dropping infrastructure links at evaluation cannot recover a displaced nomination. |
| RSSI nomination limit K=2 → 3, with identical per-pair scores | Pearson F1 **0.36 → 0.42** (4 TP/2 FP → 5 TP/3 FP). RWwR **0.18 → 0.31** (2 TP/4 FP → 4 TP/6 FP). | Pearson K=3 is worth validating. It gained one true and one false pair, and still recovered zero exact trios. The earlier five-trial mean moved in the opposite direction for Pearson, 0.40 → 0.37. |
| CSI minimum shared stops 3 → 5 | RWwR F1 stayed 0.17, direct stayed 0.19. Each returned a yes/no decision for 48/50 pairs, down from 50/50. | Requiring more shared stops reduced coverage without improving the final pair results. |
| CSI normalized band thresholds [0.75, 1.25] → [0.90, 1.10] | RWwR stayed at 2 TP, dropped from 5 to 2 FP, and rose from F1 0.17 to 0.20. Decided pairs fell to 44/50. Direct CSI decisions were identical. | Binning can change graph nominations and ties. Show coverage alongside the apparent improvement. Direct CSI uses continuous bands. |
| Pair-only → three-device fusion policy | AND F1 0.00 → 0.20. OR F1 0.11 → 0.00. Neither policy recovered an exact trio. | Allowing two nominations per device changes the evidence graph as well as the group limit. More links can create larger conflicts. |

K=3 Pearson is an analysis variant built by applying the repository’s grouping functions to exported Pearson scores. The shipped Pearson baseline uses K=2. All other changes in the CSI rows varied one setting at a time, with the default replay checked against the archived decision export. Fusion consumes RSSI and CSI **graph** evidence. It does not currently fuse Pearson with direct CSI. [Sensitivity counts](dec7-sensitivity.csv) · [Grouping implementation](../../implementation/colocation/grouping.py) · [Shipped RSSI baseline](../../implementation/colocation/pipeline.py)

**Validation plan with the available collection**

1. Freeze the target population, stop windows, ground truth, and primary metric. Keep four December 7 trial rows, the earlier trio cohort, and the earlier pair-layout cohort identifiable. Compare settings within each recording. Keep all epochs of one recording together.
2. Start with the settings above because they changed measured outcomes. For RSSI compare both scorers at each K. For CSI retain direct CSI as a control while changing the bins or shared-stop gate. For fusion compare AND/OR inside each policy, and record candidate TP, candidate FP, final TP, final FP and withheld devices. A blind reduction in abstentions could simply add false groups.
3. If a setting must be selected now, use three recordings to choose from a small, predeclared grid and score the fourth once. Rotate the held-out recording and report all four outcomes. Select on training-trial mean F1, with a fixed tie-break such as higher precision then the default setting. This is a within-collection sensitivity check. The team has already inspected these recordings and the same people and devices recur.
4. To claim a generally better configuration, evaluate a frozen choice on independently labeled **placements or sessions with different device arrangements**, ideally including matched and cross-person laptop models, trios, pairs and singletons. Random packet or stop splits reuse the same placement and overstate independence. Given the collection deadline, present observed differences and missed links directly and reserve any claim of optimal settings for a future study.

## Trial selection and audit trail

| Available recordings | Role in the analysis |
|---|---|
| Four December 7 `finalt1*` recordings | Primary comparison. All modes use the same RX1 stop assignments. Five personal devices were present on the square and 20:56 runs, six on 21:08 and 21:15. |
| Five December 2–3 `dec2t3*`, `dec2t4*`, `dec2t5*` recordings | Labeled RSSI replication with a trio and singleton. The unrefactored, refactored and fixed directories are re-analyses of the same captures. Use one result per recording. |
| December 1 `t2dec1` and `t3dec1` | Labeled two-pair contrast. T2 has three usable clock epochs. On these and the five trio captures, the replay found **zero usable CSI packets on the evaluated personal devices** at the recorded stops. OR can fall back to RSSI here, and AND cannot corroborate a pair. These captures cannot establish the accuracy benefit of adding CSI. |
| December 6 `163525` and `164052`, plus `161451` in `csi-eval` | Two saved CSI result sets and one additional raw capture. The December 6 device sheet is a lead for future scoring: it names ESP1/ESP2 while recordings use TX1/TX2. Verify the physical placements and trial mapping before assigning independent truth. |
| `t1nov30`, `t1dec1`, `t2nov30` | The two T1 captures have no canonical labels in the collection. T2 has labels but an empty canonical stop manifest. Excluded from the matched pose-based comparison. |

The [per-epoch result table](trial-results.csv) contains final memberships, denominators and counts. `dec7_people` identifies the four role-corrected replays. `dec7_original` preserves the original all-device output counts, with full-manifest accuracy fields blank. The [sensitivity table](dec7-sensitivity.csv) separately scores the original predictions on personal pairs only and records excluded links. The [replay evidence folders](people-only/) contain the trial-specific manifests, truth, raw similarity scores for RSSI, and method decisions. The square recording’s embedded trial ID is `finalt1_20261207-204133` even though its folder contains `square`. [Original trial collection](../../wisniff/src/trials/) · [December 6 device sheet](../../wisniff/src/devices_dec6.csv)
