# Advanced colocation exploration

Exact global partitioning enumerates all set partitions (Bell(6)=203), maximizing the sum of in-group similarity minus a learned cut. It permits arbitrary singleton groups and neither knows group count nor group size. Common-mode scores use leave-pair-out stop trends; weighted scores use stop variability and pair packet support; margin scores penalize non-distinct neighbors; stability uses worst leave-one-stop-out correlation.

| Method | TP | FP | FN | F1 |
|---|---:|---:|---:|---:|
| frozen_complete | 9 | 7 | 7 | 0.562 |
| threshold_components | 8 | 19 | 8 | 0.372 |
| global_partition | 9 | 8 | 7 | 0.545 |
| common_median_complete | 8 | 7 | 8 | 0.516 |
| common_mean_complete | 9 | 8 | 7 | 0.545 |
| weighted_complete | 8 | 5 | 8 | 0.552 |
| margin_global | 5 | 2 | 11 | 0.435 |
| stability_global | 9 | 5 | 7 | 0.600 |
| common_median_global | 16 | 25 | 0 | 0.561 |

RSSI-only Dec 2–3 global partition replication: 11/8/4, F1 0.647. It is separate, with a different fixed trio layout and no CSI.

## Interpretation

This is exploratory nested validation, not independent confirmation: all methods were developed after inspecting this limited collection. A higher score only motivates an external labeled placement test. The recordings lack reliable coordinates for every December 7 path, so path-loss fitting/PCA spatial inference was not attempted; it would require unsupported geometry and power assumptions.
