# Final targeted investigation

## Competition-aware global partition

Each candidate in-group edge uses Pearson similarity minus β times its strongest endpoint alternative above its own score. This is negative evidence from competing associations, unlike the prior average-margin score. Exact partition search still assumes no group count or size.

| β | TP | FP | FN | F1 |
|---:|---:|---:|---:|---:|
| 0 | 27 | 28 | 19 | 0.535 |
| 0.1 | 25 | 27 | 21 | 0.510 |
| 0.2 | 25 | 27 | 21 | 0.510 |
| 0.3 | 23 | 21 | 23 | 0.511 |

## Information weighting

Not rerun: the requested shared-change-dominance stop weight is a reparameterization of the previously tested cross-device stop-variability/common-mode weighting. It would not be a genuinely distinct experiment without an independent spatial model.

## Offset-invariant packet distributions

Not evaluated as a candidate: empirical within-stop distributions are available, but packets are asynchronously sampled and dominated by transmitter hardware/rate behavior. A distribution-shape comparison would require an independently selected hardware-calibration protocol; tuning it on these repeated devices would not be statistically defensible. This is a limitation, not evidence that the feature is useless.

## Conclusion

No complexity is recommended from this targeted check. Retain frozen continuous Pearson with complete linkage unless a future independently collected, hardware-balanced cohort validates packet-distribution or information-weighted evidence.
