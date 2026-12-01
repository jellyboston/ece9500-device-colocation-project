# Progress Report 2 — Combining RSSI and CSI predictions

## Success criteria

| Check | What the team should be able to demonstrate |
|---|---|
| 1. Predict the result by hand | For every row of the decision table below, the software returns the stated AND and OR results. For the six-device example, it reproduces the four rows of counts and scores. Each fused pair points back to both input decisions. Swapping the order of the signals, device IDs within a pair, or file rows gives the same result. |
| 2. Explain a conflict or a missing measurement | If RSSI predicts A–B and CSI predicts A–C, OR saves both candidate edges, flags A, B, and C as ambiguous, and finalizes neither edge. An unrelated accepted pair still passes. Removing B's CSI records gives a missing-coverage reason for A–B. Creating tied first choices preserves their scores and gives a tie reason. Mixing trials or incompatible window definitions produces an input error. |
| 3. Run both software pipelines together | Prepare one seeded JSONL recording and one window map. Feed both graph pipelines those assignments and pass their exported decisions into fusion. Verify the packet counts for each signal separately. Exercise a correct extra pair, an incorrect extra pair, and a shared mistake across cases. Change a valid CSI vector to null and verify that its RSSI count and window ID stay the same. Keep truth separate. Save the seed, settings, input predictions, and both fusion outputs. |
| 4. Measure physical performance | On repeated trials, collect CSI and RSSI from multiple identified devices in the same layout. Record their true physical groups independently. Freeze the settings and decision criterion before scoring held-out trials. Compare RSSI, CSI, AND, and OR using the report table below. Report how many trials were usable and where outcomes differed. This check awaits suitable hardware data. |

The first three checks establish software behavior. The fourth determines which rule, if either, improves the physical experiment.

## Shared recording and coverage

The RSSI and CSI pipelines use one native `observations.jsonl` recording for a trial. A shared preparation step assigns windows once on receiver time. Both branches use the same packet keys, window boundaries, and exclusion decisions. Verified stop windows and exploratory time windows are separate run modes. See the [capture and window rules](Report2_csi_lld.md#what-the-hardware-team-supplies).

Fusion reads the two exported graph decision tables. Each export identifies the source recording and shared window map. Verify that these references, trial, receiver, device mapping, and window mode agree before combining decisions. For each pair, retain the usable window IDs shared by its devices **within RSSI** and **within CSI**. Keep each signal's per-device, per-window packet counts available alongside that decision. Eligible windows may differ because magnitudes can be missing even when RSSI is present.

The chair excerpt gives a physical ingestion check. All 17 packets fall in one exploratory window. ESP contributes 16 RSSI and 16 CSI measurements. LAP1 contributes one RSSI and zero CSI measurements. Keep both devices in the pair table. RSSI lacks enough shared windows and CSI also lacks LAP1 magnitudes. For ESP–LAP1, both decisions are `unknown`, so AND and OR each return `unknown`. These outcomes apply to the excerpt.

## Pair decisions

GraphTrack builds a device similarity graph for each source, combines the accepted edges, then extracts groups. We will use the same order. Each input is the prediction from one graph method, after mutual nominations and before final grouping. Each trial produces an AND result and an OR result. The paper uses browsing data. Our comparison uses the RSSI and CSI measurements of controlled devices. [GraphTrack, §4.2.5](https://par.nsf.gov/servlets/purl/10397271#page=6)

- **Yes** means both devices nominated each other and the signal supports this pair.
- **No** means the signal assessed the pair and its matching rule declined it. Another eligible partner may have ranked higher.
- **Unknown** means the method withheld a decision. Record the cause, such as insufficient shared stops or a tied best score. A missing row in an incomplete export is an input error. Export an explicit decision for every expected pair.

| RSSI | CSI | AND | OR |
|---|---|---|---|
| Yes | Yes | Yes | Yes |
| Yes | No | No | Yes |
| Yes | Unknown | Unknown | Yes |
| No | Yes | No | Yes |
| No | No | No | No |
| No | Unknown | No | Unknown |
| Unknown | Yes | Unknown | Yes |
| Unknown | No | No | Unknown |
| Unknown | Unknown | Unknown | Unknown |

Use one row per unordered pair in the trial manifest, including pairs with an RSSI-only device. For each signal, export its decision, reason, scores, and any tied nominations. The RSSI adapter marks a choice that depended on the existing device-name tie-break as unknown for fusion and records all affected tied pairs. The CSI tie policy is defined in the [CSI design](Report2_csi_lld.md#making-a-decision).

Save the decisions on candidate edges first. Then apply the same two-device limit to each fusion result. Finalize an isolated yes edge. If yes edges overlap, retain the whole connected set of competing edges and withhold its groups. List the affected device IDs, every competing pair, and which signal supported each edge. Keep separate counts for input ties, missing coverage, and fusion conflicts. Record abstentions explicitly. An assessed device with no supported match can be reported as unmatched.

## Metrics for the report

**Use final-group pairwise F1 as the primary comparison.** A true pair consists of two devices in the same independently recorded physical group. A predicted pair consists of two devices placed in the same final group by the method. Also score the candidate edges before conflict resolution. The difference shows how many proposed links were lost while making groups.

| Measure | How to calculate it | Question it answers |
|---|---|---|
| Correct pairs (TP) | Predicted pairs that appear in truth | How many real associations did we recover? |
| False merges (FP) | Predicted pairs absent from truth | How many unrelated pairs did we put together? |
| Missed pairs (FN) | True pairs absent from the predictions | How many physical associations went unrecovered? On the full trial this includes true pairs lost to abstention. |
| Precision | TP / (TP + FP) | Of the pairs we reported, what fraction were correct? |
| Recall | TP / (TP + FN) | Of the true pairs, what fraction did we recover? |
| Pairwise F1 | 2TP / (2TP + FP + FN) | How well did the method balance false merges and missed pairs? |
| Pair decision coverage | Pairs with a yes or no decision / all expected pairs | How often did the method have a definite answer before grouping? Include all unordered pairs once. |
| Conflict loss | Count candidate yes edges withheld due to overlap. With truth, split this into correct and incorrect edges. | What did we give up to produce disjoint groups? |
| Device abstentions | Number of distinct devices withheld, by reason, over the manifest size | How much of the setup could each method assess? Count each device once in the total. |

Use a separate line for each trial, method, and stage (candidate or final). Display raw counts beside percentages. Mark a zero denominator as N/A in the report and show the counts. The existing partition scorer uses special empty-set conventions. For fusion comparisons, calculate the displayed ratios from the pair counts using the conventions above. If there is no independent truth, report coverage, agreements, and conflicts only.

**Use two views of each trial.** The main table includes every expected pair. An unknown stays unknown in the decision log. A true pair without a final prediction still counts as missed in full-trial recall. The second table uses only pairs that both input signals assessed as yes or no. Apply this same filter to truth and to all four sets of predictions after inference. Keep the original grouping decisions. Comparing the tables shows whether a gain comes from combining two signals or from one signal covering a gap in the other.

**Count what OR adds.** At the candidate stage, take the edges accepted by OR but absent from AND. Report how many are correct and how many are false. Break those counts down by whether the other signal said no or unknown. At the final stage compare the actual groups again. Report the change in TP, FP, FN, and F1. A candidate can disappear during conflict resolution.

## Worked report table

This is a hand-calculation fixture. Six devices give 15 unordered pairs. A–B and C–D are physically colocated. E and F are each alone. RSSI predicts A–B and C–D. CSI predicts A–B and E–F. Both signals explicitly decline every other pair. Every pair was assessed and there are no overlaps, so the candidate and final tables coincide.

| Method | Final pairs | TP | FP | FN | Precision | Recall | F1 | Pair decision coverage |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| RSSI | A–B, C–D | 2 | 0 | 0 | 100% | 100% | 1.00 | 15/15 |
| CSI | A–B, E–F | 1 | 1 | 1 | 50% | 50% | 0.50 | 15/15 |
| AND | A–B | 1 | 0 | 1 | 100% | 50% | 0.67 | 15/15 |
| OR | A–B, C–D, E–F | 2 | 1 | 0 | 67% | 100% | 0.80 | 15/15 |

OR recovered one more true pair than AND and introduced one false merge. Its F1 rose by about 0.13. RSSI alone recovered both pairs without a false merge. The example shows why both single-signal baselines belong in the report.

## Choosing a rule after physical testing

Treat false merges and missed pairs as equally important for the initial F1 comparison. If the team needs a maximum false-merge rate, agree on its denominator and limit before viewing evaluation labels. For example, a limit expressed per predicted pair is a precision requirement. Record any minimum coverage requirement at the same time.

1. On the same held-out trials, pool TP, FP, and FN for each method and calculate final full-trial F1. Publish per-trial counts and paired OR-minus-AND F1 differences as well. A large trial can dominate a pooled result.
2. Favor the method with higher final F1 if it satisfies the team's preset requirements. Check whether the result holds across layouts and whether either fusion method improves on the stronger single signal. Report disagreement between trials. With few trials or a small, unstable difference, keep both rules available and report the evidence as inconclusive.
3. If neither method performs well, inspect the added-edge and conflict counts first. Compare direct-method fusion if both graph methods make similar mistakes. Consider calibrated score fusion when near-misses often carry useful evidence. A unified RSSI/CSI state graph is a later experiment if separate pair decisions discard important cross-signal structure.
