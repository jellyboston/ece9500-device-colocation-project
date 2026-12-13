# Calibrated heterogeneous RWR experiment

## Protocol

The prior preliminary output is unchanged. This run re-canonicalized scratch copies of all four eligible December 7 captures, used their recorded stationary receiver-clock windows, and excluded `TX1`/`TX2` before inference. Every layer requires three packets in a device-stop cell and every pair requires three shared stops. RSSI uses a median trajectory; CSI amplitude and CSI IQR retain all 52 normalized subcarrier values and compare their position trajectories.

For each held-out recording, the other three recordings selected every heterogeneous-RWR setting and its complete-linkage threshold by pooled pairwise F1. Ties use precision, recall, then a higher threshold. Direct three-layer fusion uses exactly the same fold procedure. Therefore a held-out recording's labels do not select its cutoff, layer weights, or transformation.

## Held-out aggregate

| Method | TP | FP | FN | Precision | Recall | Pooled F1 | Mean trial F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| heterogeneous_rwr | 10 | 13 | 6 | 0.435 | 0.625 | 0.513 | 0.469 |
| direct_multimodal | 8 | 4 | 8 | 0.667 | 0.500 | 0.571 | 0.533 |

## Evidence

`fold-selection.csv` records the selected settings and training/held-out counts for each outer fold. `pair-scores.csv` records every held-out association and threshold. `results.json` preserves all candidate training summaries, groups, coverage, raw layer evidence, selected sparse graph edges, and directional RWR scores.

## Limits

This is nested validation on the same small, previously inspected four-recording December 7 cohort, not an independent deployment test. A selected setting may differ by fold. These results compare physical placement labels only; they do not establish an ownership rule or a general distance threshold.
