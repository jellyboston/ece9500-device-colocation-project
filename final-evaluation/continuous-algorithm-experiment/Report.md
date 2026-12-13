# Continuous algorithm experiment

## Protocol

All methods used the same four role-corrected December 7 captures, receiver-clock stop maps, personal-device manifests, and independently recorded truth labels. This is the repository's pre-existing matched RSSI/CSI benchmark; no December 7 recording was omitted. The runner re-canonicalized scratch copies of every raw capture, then re-ran RSSI RWwR (K=3), its historical Pearson baseline (K=2), direct CSI, and CSI RWwR.

The earlier December 1–3 cohorts are not included in this cross-modal table because their evaluated personal devices had no usable CSI at recorded stops. They cannot fairly test the proposed CSI score or weighted fusion; the primary four-capture comparison is retained rather than treating unavailable CSI as a negative similarity score.

The alternative keeps the existing three-packet median RSSI gate and per-device centering. It compares aligned continuous RSSI medians with Pearson and Spearman correlations, compares normalized full 52-tone CSI shapes with RMS distance, gates each modality on at least three shared usable stops, averages eligible modality scores, and cuts complete-linkage clusters at a similarity threshold. Missing or below-threshold links leave devices as singletons.

For each continuous row, the held-out recording was never used to select its threshold, Pearson/Spearman mix, or RSSI/CSI weight. The selector used mean F1 over the other three recordings, breaking ties by mean precision. The predeclared threshold grid was 0.55–0.90 in 0.05 steps; fusion weights were RSSI/CSI = 1/0, 0.75/0.25, 0.5/0.5, 0.25/0.75, or 0/1; Pearson weights were 0, 0.5, or 1. These are nested leave-one-recording-out estimates, not a final external test.

## Results

| Method | TP | FP | FN | Precision | Recall | Pooled F1 |
|---|---:|---:|---:|---:|---:|---:|
| rssi_rwr_k3 | 4 | 6 | 12 | 0.400 | 0.250 | 0.308 |
| rssi_pearson_k2 | 4 | 2 | 12 | 0.667 | 0.250 | 0.364 |
| csi_direct | 2 | 3 | 14 | 0.400 | 0.125 | 0.190 |
| csi_rwr | 2 | 5 | 14 | 0.286 | 0.125 | 0.174 |
| rssi_pearson | 9 | 7 | 7 | 0.562 | 0.562 | 0.562 |
| rssi_spearman | 7 | 6 | 9 | 0.538 | 0.438 | 0.483 |
| rssi_mean | 9 | 7 | 7 | 0.562 | 0.562 | 0.562 |
| csi_full | 13 | 29 | 3 | 0.310 | 0.812 | 0.448 |
| fused | 9 | 16 | 7 | 0.360 | 0.562 | 0.439 |

## What changed performance

Continuous RSSI Pearson with thresholded complete linkage had the strongest held-out result (9 TP, 7 FP, 7 FN; F1 0.562), compared with the historical Pearson mutual-top-1 baseline (4/2/12; F1 0.364) and RWwR (4/6/12; F1 0.308). The Pearson/Spearman mean selected Pearson weight 1.0 in every fold, so Spearman added no measured benefit. Full-tone CSI increased recall but produced 29 false pairs; weighted fusion reduced F1 to 0.439 and did not justify its additional complexity.

## Held-out failures: fused continuous method

- `finalt1_square_20261207-204133` — settings `{"csi_weight": 0.75, "pearson_weight": 1.0, "rssi_weight": 0.25, "threshold": 0.6}`; false positives: `[('JAKE_IPD', 'WILL_LAP')]`; false negatives: `[('JAKE_IPD', 'JAKE_LAP'), ('JAKE_IPD', 'JAKE_PH'), ('WILL_LAP', 'WILL_PH')]`.
- `finalt1_20261207-205637` — settings `{"csi_weight": 0.5, "pearson_weight": 1.0, "rssi_weight": 0.5, "threshold": 0.65}`; false positives: `[('JAKE_LAP', 'WILL_LAP')]`; false negatives: `[('JAKE_IPD', 'JAKE_LAP'), ('JAKE_LAP', 'JAKE_PH'), ('WILL_LAP', 'WILL_PH')]`.
- `finalt1_20261207-210820` — settings `{"csi_weight": 0.75, "pearson_weight": 0.5, "rssi_weight": 0.25, "threshold": 0.55}`; false positives: `[('DM_IPD', 'JAKE_IPD'), ('DM_IPD', 'JAKE_LAP'), ('DM_IPD', 'JAKE_PH'), ('DM_IPD', 'WILL_LAP'), ('DM_IPD', 'WILL_PH'), ('JAKE_IPD', 'WILL_LAP'), ('JAKE_IPD', 'WILL_PH'), ('JAKE_LAP', 'WILL_LAP'), ('JAKE_LAP', 'WILL_PH'), ('JAKE_PH', 'WILL_LAP'), ('JAKE_PH', 'WILL_PH')]`; false negatives: `[]`.
- `finalt1_10pose_20261207-211539` — settings `{"csi_weight": 0.75, "pearson_weight": 1.0, "rssi_weight": 0.25, "threshold": 0.6}`; false positives: `[('JAKE_IPD', 'WILL_LAP'), ('JAKE_LAP', 'WILL_LAP'), ('JAKE_PH', 'WILL_LAP')]`; false negatives: `[('WILL_LAP', 'WILL_PH')]`.

## Limitations and conclusion

Only four recordings (16 true pair occurrences) were available, and the same small set of devices and people recurs. Thus leave-one-recording-out prevents direct use of a recording's labels for its own threshold, but cannot establish generalization to new hardware, placements, channels, dwell times, or distances. Packet and stop coverage are uneven; notably, the fused 21:08 prediction grouped all six personal devices, showing that enough shared observations do not make CSI discriminative. Correlation identifies similar receiver trajectories, not ownership or a universal physical-distance threshold.

Within this cohort, the simplified continuous RSSI Pearson variant outperformed the repository's historical Pearson baseline and RWwR. The improvement is associated with the thresholded complete-linkage grouping rule, not Spearman, CSI, or weighted fusion. It is simpler than state discretization and random walks, but its 0.60 threshold should be frozen and tested on independently collected, differently arranged labeled recordings before deployment. For now, use continuous RSSI Pearson as the candidate follow-up; do not add CSI fusion or Spearman on the strength of these results.
