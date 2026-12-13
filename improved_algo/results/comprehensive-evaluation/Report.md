# Comprehensive device-colocation evaluation

## Methodology

This is a read-only evaluation. All methods receive the same four role-corrected December 7 recordings, personal-device populations, stationary stop maps, and independent placement labels. `TX1` and `TX2` are removed before every inference and dropout realization. The original RSSI RWwR and Pearson use their saved fixed configuration; frozen Pearson uses the saved 0.60 complete-linkage cutoff; calibrated direct, full-tone heterogeneous RWR, and reduced-CSI RWR use their already-saved recording-fold-selected settings. No algorithm or setting is optimized here.

Pair metrics score pairs implied by **final groups**. Continuous ROC/PR metrics use pre-clustering scores where the method exposes them and should not be compared as calibrated probabilities across methods. Clustering scores are recording-level partition comparisons. There are only four related recordings with repeated devices and development reuse: macro means, standard deviations, and randomized-dropout ranges are descriptive; no p-values or packet/pair-level significance claims are reported.

## Pooled pairwise and macro clustering metrics

| Method | TP | FP | FN | TN | Precision | Recall | F1 | Specificity | MCC | Macro ARI | Macro AMI | B-cubed F1 | Exact partition rate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| original_rssi_rwr | 4 | 6 | 12 | 28 | 0.400 | 0.250 | 0.308 | 0.824 | 0.086 | 0.087 | 0.103 | 0.649 | 0.000 |
| original_pearson | 4 | 2 | 12 | 32 | 0.667 | 0.250 | 0.364 | 0.941 | 0.274 | 0.206 | 0.236 | 0.702 | 0.000 |
| frozen_pearson_complete | 9 | 7 | 7 | 27 | 0.562 | 0.562 | 0.562 | 0.794 | 0.357 | 0.325 | 0.337 | 0.736 | 0.000 |
| calibrated_direct_three_layer | 8 | 4 | 8 | 30 | 0.667 | 0.500 | 0.571 | 0.882 | 0.418 | 0.383 | 0.421 | 0.767 | 0.000 |
| full_tone_heterogeneous_rwr | 10 | 13 | 6 | 21 | 0.435 | 0.625 | 0.513 | 0.618 | 0.227 | 0.129 | 0.150 | 0.718 | 0.000 |
| reduced_csi_heterogeneous_rwr | 9 | 3 | 7 | 31 | 0.750 | 0.562 | 0.643 | 0.912 | 0.518 | 0.472 | 0.478 | 0.816 | 0.250 |

## Robustness and error analysis

Packet and stop dropout use ten deterministic seeds at 0%, 25%, and 50%; a realization is shared across methods. Stop removal preserves at least three stops, so severe-stop-dropout results are conditional on remaining measurable positions. CSI-layer dropout is reported separately for the multimodal methods and preserves their saved cutoffs/settings while making the specified layer unavailable. `error-analysis.csv` identifies repeated false links and missed true links; `pair-support.csv` connects outcomes to shared-stop and target-packet support. Reduced RWR can be compared directly with full-tone RWR there to determine whether its lower false-positive count also produces better complete partitions.

## Unsupported cohorts

December 6 has usable target CSI but only a provisional device sheet, so it is not scored. December 11 3-ft and 7-ft recordings have receiver-time bins rather than verified stationary stops; treating them as position-aware trajectories would invent pose information. They are therefore excluded from this evaluation.

## Files

`summary.csv` and `results.json` contain per-recording, pooled, macro, confusion-matrix, and clustering metrics. `continuous-pair-scores.csv`, `roc-curves.png`, `pr-curves.png`, and `threshold-sensitivity.csv` document continuous-score discrimination. `parameter-sensitivity.csv` changes one frozen RWR parameter or direct-fusion weight at a time without recalibration; `csi-representation-sensitivity.csv` is the prior fold-local all-representation screen. `robustness.csv`, `layer-dropout.csv`, `pair-support.csv`, and `error-analysis.csv` document stress tests and failure modes.
