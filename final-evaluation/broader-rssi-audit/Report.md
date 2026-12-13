# Broader frozen-parameter RSSI audit

All non-development rows use frozen 0.60 cuts: no parameter tuning was performed on these recordings. Dec 7 development records remain in prior reports; this audit prioritizes previously unused Dec 1 and Dec 11 recordings.

| Cohort | Method | TP | FP | FN | F1 |
|---|---|---:|---:|---:|---:|
| development_dec2_3 | rwr | 5 | 9 | 10 | 0.345 |
| development_dec2_3 | pearson | 4 | 1 | 11 | 0.400 |
| development_dec2_3 | threshold_components | 8 | 6 | 7 | 0.552 |
| development_dec2_3 | frozen_complete | 6 | 3 | 9 | 0.500 |
| development_dec2_3 | stability_global | 3 | 1 | 12 | 0.316 |
| development_dec2_3 | weighted_complete | 3 | 2 | 12 | 0.300 |
| heldout_dec11_time_exploratory | rwr | 1 | 4 | 9 | 0.133 |
| heldout_dec11_time_exploratory | pearson | 2 | 3 | 8 | 0.267 |
| heldout_dec11_time_exploratory | threshold_components | 7 | 21 | 3 | 0.368 |
| heldout_dec11_time_exploratory | frozen_complete | 3 | 3 | 7 | 0.375 |
| heldout_dec11_time_exploratory | stability_global | 1 | 0 | 9 | 0.182 |
| heldout_dec11_time_exploratory | weighted_complete | 3 | 9 | 7 | 0.273 |
| heldout_dec11_verified | rwr | 4 | 4 | 11 | 0.348 |
| heldout_dec11_verified | pearson | 4 | 2 | 11 | 0.381 |
| heldout_dec11_verified | threshold_components | 15 | 48 | 0 | 0.385 |
| heldout_dec11_verified | frozen_complete | 9 | 6 | 6 | 0.600 |
| heldout_dec11_verified | stability_global | 7 | 9 | 8 | 0.452 |
| heldout_dec11_verified | weighted_complete | 6 | 13 | 9 | 0.353 |

## Scope and exclusions

The JSON contains per-recording metrics and exclusions. CSI-only December 6 is excluded from RSSI accuracy because placements are provisional. Reprocessed archive directories are deduplicated to their raw capture. Dec 11 3-ft and 7-ft time bins are reported separately because robot stop logs are absent.
