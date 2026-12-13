# Physical RSSI feature exploration

Pairwise difference standard deviation is exactly the RMS residual after fitting a constant power offset; it is therefore distinct from the earlier normalized Euclidean score only in explicitly modeling that offset. The linear slope and local-correlation features were tested as diagnostics.

## Feature separability (ROC AUC)

### dec11

| Feature | AUC |
|---|---:|
| pearson | 0.785 |
| diff_sd | 0.678 |
| diff_mad | 0.760 |
| slope_error | 0.732 |
| local_min | 0.635 |

### dec7

| Feature | AUC |
|---|---:|
| pearson | 0.739 |
| diff_sd | 0.660 |
| diff_mad | 0.553 |
| slope_error | 0.715 |
| local_min | 0.694 |

### dec2_3

| Feature | AUC |
|---|---:|
| pearson | 0.673 |
| diff_sd | 0.516 |
| diff_mad | 0.384 |
| slope_error | 0.667 |
| local_min | 0.549 |

## Fixed-score sweep

| Score | TP | FP | FN | F1 |
|---|---:|---:|---:|---:|
| pearson_minus_0_diffsd | 24 | 16 | 22 | 0.558 |
| pearson_minus_0.05_diffsd | 9 | 5 | 37 | 0.300 |
| pearson_minus_0.1_diffsd | 2 | 0 | 44 | 0.083 |
| pearson_minus_0.2_diffsd | 0 | 0 | 46 | 0.000 |

No learned classifier was fit: there are too few independent recordings and repeated devices would make a recording-level training result unstable. Receiver coordinates are incomplete for December 7, so device-position/path-loss fitting is unsupported. These results are exploratory; retain the frozen method unless an independently collected cohort confirms a consistent gain.
