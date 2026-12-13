# Continuous Pearson follow-up investigation

## Fair baseline and ablation

| Variant | TP | FP | FN | F1 |
|---|---:|---:|---:|---:|
| complete_linkage | 9 | 7 | 7 | 0.562 |
| threshold_components | 8 | 15 | 8 | 0.410 |
| complete_min_shared_2 | 9 | 7 | 7 | 0.562 |
| complete_min_shared_3 | 9 | 7 | 7 | 0.562 |
| complete_min_shared_4 | 9 | 7 | 7 | 0.562 |
| complete_min_shared_5 | 9 | 7 | 7 | 0.562 |
| complete_fixed_0.60 | 9 | 7 | 7 | 0.562 |
| complete_euclidean | 0 | 0 | 16 | 0.000 |
| complete_changes | 3 | 2 | 13 | 0.286 |
| complete_hybrid | 1 | 0 | 15 | 0.118 |
| complete_variance_gate_1db2 | 9 | 7 | 7 | 0.562 |

## RSSI-only replication cohort

On the five December 2–3 trio recordings, the same LORO continuous-Pearson procedure produced TP/FP/FN = 6/3/9 and pooled F1 = 0.500. This is a separate RSSI-only cohort, not pooled with December 7 because its fixed trio/singleton layout and device population differ. Its CSI absence prevents a cross-modal replication.

## Failure evidence

The frozen LORO reference has 7 false-positive and 7 false-negative pair occurrences. Trace plots and per-pair shared-stop, correlation, variance, and packet-count diagnostics are saved beside this report. Every false positive passed its direct Pearson threshold; it is evidence of cross-group trajectory similarity, not complete-linkage transitivity. 2 false negatives passed the direct threshold but were separated by greedy complete-linkage choices; the remaining misses were below threshold or lacked enough shared stops.

## Limitations

Location sensitivity is exploratory because it resamples stops from recordings already used in method development. The available December 1–3 RSSI cohort has no usable personal-device CSI, so it cannot test CSI/fusion fairly. Per-device centering cannot change Pearson correlations (Pearson is shift-invariant), so normalization is useful for graph methods but redundant for this Pearson-only comparison. Singleton retention is likewise required for a complete partition and does not itself change pairwise scores; forcing singleton attachments would only add unvalidated links.

## Recommendation

Retain the frozen continuous Pearson + complete-linkage candidate for independent validation. Do not replace it with simple threshold components unless the fair baseline is at least as good in the table. The evidence supports correlation confusion and coverage as failure mechanisms; it does not establish a causal effect of device type or path geometry. The existing recordings lack a sufficiently independent external test, so all targeted alternatives remain exploratory.
