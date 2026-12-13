# TX-free CSI dimensionality and normalization investigation

## Scope and validation

Every experiment removes `TX1` and `TX2` before target packets are accumulated. They are absent from normalization, PCA, coverage, reliability, pair scores, grouping, and calibration. The primary cohort is the four matched December 7 recordings. Each outer fold fits PCA from only the other three recordings, ranks reductions from those recordings, and calibrates weights, reliability, transformations, and complete-linkage threshold there before scoring its held-out recording.

The screen covers full 52 tones, every second/fourth subsampling offset, adjacent pooling of 2, 4, and 13 tones with mean and median operators, both packet-first and stop-first pooling, six normalizations, and 13/26-component fold-trained PCA. Pooling never crosses the missing DC: width four has fourteen output groups (including a two-tone remainder on each side), rather than an invalid global 13-band pool. Subsampling before versus after stop aggregation is omitted because coordinate selection commutes exactly with componentwise median and IQR.

The descriptive median same-side neighboring-tone correlation is 0.925 without normalization and 0.921 after packet-mean normalization. This supports frequency redundancy descriptively, not an independent statistical test. The fixed-screen all-layer F1 ranges across all offsets and normalizations are 0.343–0.667 for every-second sampling and 0.324–0.667 for every-fourth sampling; starting offset is therefore material on this small cohort.

## Main held-out results

| Method | TP | FP | FN | Precision | Recall | F1 | Mean trial F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| historical_rssi_rwr_k3 | 4 | 6 | 12 | 0.4 | 0.250 | 0.308 | 0.312 |
| frozen_continuous_pearson_complete | 9 | 7 | 7 | 0.5625 | 0.562 | 0.562 | 0.517 |
| calibrated_heterogeneous_rwr | 10 | 13 | 6 | 0.43478260869565216 | 0.625 | 0.513 | 0.469 |
| calibrated_direct_three_layer | 8 | 4 | 8 | 0.6666666666666666 | 0.500 | 0.571 | 0.533 |
| dimred_direct | 7 | 10 | 9 | 0.4117647058823529 | 0.438 | 0.424 | 0.374 |
| dimred_heterogeneous_rwr | 9 | 3 | 7 | 0.75 | 0.562 | 0.643 | 0.600 |

## Fold selections and coverage

| Held-out recording | Direct representation(s), weights, reliability | RWR representation(s), active layers |
|---|---|---|
| finalt1_square_20261207-204133 | sub4_o0__mean / pool4_median_packet__robust_log; csi_double; support | pool13_median_packet__robust_log / pool13_median_packet__robust_log; all |
| finalt1_20261207-205637 | pool13_median_stop__mean / pool13_median_packet__robust_log; existing_1_2_1; support | pool13_median_packet__robust_log / pool13_median_packet__robust_log; all |
| finalt1_20261207-210820 | pca26__none / pca26__none; existing_1_2_1; support | sub2_o0__none / sub2_o0__none; rssi_amplitude |
| finalt1_10pose_20261207-211539 | pool13_mean_packet__mean / pool13_mean_packet__mean; existing_1_2_1; support | sub2_o0__none / sub2_o0__none; rssi_iqr |

All December 7 personal-device pairs retained at least three shared RSSI and CSI stops, so the missing-layer count is zero in this cohort. Packet support still varies and the selected direct model chose support-aware weighting in every fold. The full 52-tone mean-normalized 1:2:1 control is included in the screen, while the calibrated pre-existing direct result is retained separately in the main table. PCA is feasible numerically because training folds contain many packets, but those packets are correlated within recording/device; it is evaluated only as a fold-trained exploratory transform, not as independent evidence.

The complete run took 195.6 seconds; fold-level candidate counts and timings are in `results.json`. Direct fusion selected varying reductions and fell below its pre-existing full-tone calibrated control, so it supplies no generalizable improvement. RWR improved the four-recording held-out aggregate but selected different reductions/layer masks across folds; that instability is evidence against claiming a single robust replacement.

## Cohort limits

December 6 target-device CSI was audited but excluded from calibration and scores: the checked-in device sheet is explicitly provisional and no recording-specific confirmed truth ships with the captures. December 11 3-ft and 7-ft runs remain excluded because their fixed receiver-time bins do not verify stationary positions; the stated supplemental-TX hardware issue also precludes a reference-based analysis, which this investigation does not attempt.

## Evidence

`representation-summary.csv` gives held-out outcomes for every fixed representation and layer screen, including subsampling starts. `neighbor-redundancy.csv` reports descriptive same-side adjacent-tone correlations. `results.json` preserves fold choices, cohort coverage, missing-data status, candidate counts, PCA protocol, parameter sensitivity, and computational timings. Results are exploratory: the same four recordings support method development and evaluation, so apparent improvements need independent labeled placement recordings.
