# Wireless colocation results

We tested whether a moving Wi-Fi receiver could identify which personal devices were physically together. At each stop, the receiver measured the signals it heard from nearby devices. We compared the groups inferred from those measurements with the groups the team had placed together.

## How we measured recovery

A **true pair** is two devices in the same recorded physical group. Jake’s iPad, laptop, and phone form three true pairs. Will’s laptop and phone add one. The extra iPad was on its own in the two runs where it appeared. We used the same four December 7 recordings for each method: the **20:41 square run**, the **20:56 eleven-stop run**, the **21:08 eleven-stop run**, and the **21:15 ten-stop run**. This gives four true pairs per recording and 16 across the comparison. The dedicated transmitters TX1 and TX2 provided a steady stream during collection. We excluded them from the set of devices eligible for grouping. [Trial labels and replay outputs](people-only/)

- **Precision** is the fraction of reported pairs that were correct.
- **Recall** is the fraction of true pairs that appeared in the final groups. A true pair that the system withheld still counts as missed.
- **F1** balances precision and recall. We calculate it from the total counts across the four recordings, with 1 representing perfect pair recovery.
- **Exact trio recovery** checks whether the system returned all three of Jake’s devices as one group. Finding two of them earns credit for one pair.

## 1. RSSI results

RSSI measures received signal strength. We looked for devices whose signal strengths rose and fell together as the robot changed position. **Pearson correlation** measures how closely two strength traces move together at shared stops. **Graph walking** first puts each device’s relative strength into ranges, then follows shared stop-and-strength patterns through a graph to rank similar devices.

Both methods recovered **4 of 16 true pairs** across December 7. Pearson made **2 false matches**, compared with **6** for graph walking. The 21:08 run shows what a good result looked like: Pearson recovered Jake’s iPad–phone pair and Will’s laptop–phone pair without a false match, while Jake’s laptop remained separate. [RSSI decisions for the 21:08 run](people-only/finalt1_20261207-210820/rssi-groups.json)

![RSSI traces for personal devices during the December 7 21:08 run](people-only/finalt1_20261207-210820/rssi_by_pose.png)

*Figure 1. Median received signal strength at successive stops on the 21:08 run. Pearson compares how the traces change across shared stops.*

## 2. CSI results

Channel state information (CSI) describes how the radio path affects different parts of the Wi-Fi signal. **Direct comparison** compares four frequency-band measurements at shared stops. **Graph walking** groups those measurements into ranges and uses shared patterns to rank devices. Each method recovered **2 of 16 true pairs** on December 7. Direct comparison made **3 false matches**, while graph walking made **5**. Graph walking paired Jake’s laptop with Will’s laptop in all four runs. [December 7 groups and scores](trial-results.csv)

![CSI graph-walking matches on the December 7 square run](people-only/finalt1_square_20261207-204133/device_similarity_graph.png)

*Figure 2. CSI graph walking on the square run. Jake’s iPad–phone match was correct. The Jake–Will laptop match crossed physical groups.*

**December 6 case study.** In the **16:35 run**, CSI graph walking correctly matched Danielle’s laptop and phone. Direct comparison missed that pair. In the **16:40 run**, both methods missed it, even though the two devices again shared eight usable stops. A change in receiver or device height could affect the radio paths. The recorded setup does not isolate height, so this remains a hypothesis. [16:35 decisions](../csi-eval/dec6_t1_9poses_20261206-163525/csi_20261206-173911-443057/epoch_1/csi/groups.json) · [16:40 decisions](../csi-eval/dec6_t1_Lposes_20261206-164052/csi_20261206-174121-526272/epoch_1/csi/groups.json)

## 3. Fusion results

Fusion combines the pair suggestions from the RSSI and CSI graph methods. **AND** requires both signals to support a pair. **OR** accepts support from either signal. The experimental three-device mode reports an isolated pair or a trio with all three internal links. It withholds competing groups that overlap.

The **December 7 square run** shows the effect. OR accepted all four true pairs as candidates, but two false links joined Jake’s and Will’s devices into one five-device set. The grouping rule withheld all five. AND kept one correct pair. Across the four runs, AND recovered **two true pairs** and OR recovered **zero**. [Square-run fusion decisions](people-only/finalt1_square_20261207-204133/fusion_three.json)

![Candidate pairs and pairs in final groups for AND and OR across four runs](fusion-candidates-and-final-pairs.png)

*Figure 3. Open circles count candidate pairs. Filled dots count pairs that appeared in final groups. The gap shows how many candidate pairs were withheld during grouping.*

## 4. Overall comparison

![Overall comparison of pooled pairwise F1, precision, recall, and correct pairs for seven methods](../../docs/uml-output/colocation-overall-comparison.png)

*Figure 4. Metrics pool final pair counts across the four trials. K is the maximum group size. The highlighted row has the highest pooled F1 observed across the tested configurations.*

**\* Configuration replay on the same trials.** Allowing Pearson to form groups of up to three devices recovered 5 of 16 true pairs and made 3 false matches (pooled F1 0.42). Graph walking already used K=3 in the default comparison.

**RSSI Pearson at K=3 achieved the highest observed pooled F1 (0.42).** Compared with Pearson at K=2, it recovered one more true pair and made one more false match. Pearson at K=2 led the default settings (0.36). For CSI alone, direct comparison gave the better pooled result. For three-device fusion, AND performed better than OR. Pearson at K=3 still missed 11 of 16 true pair occurrences, and none of the tested configurations recovered Jake’s full trio. The K=3 improvement was measured on the same four recordings and needs independent validation. [Detailed evaluation and settings](Analysis.md) · [Per-recording F1 figure](dec7-f1-by-recording.png)
