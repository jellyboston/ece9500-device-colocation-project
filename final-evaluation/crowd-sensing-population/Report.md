# Crowd sensing and population-estimation evaluation

The primary outcome is **labelled colocated-device-group count**, not verified people. No independently documented person count ships with the Dec. 7 evidence, and colocation does not establish ownership. Raw personal-device detection is the naive baseline. Every method uses the same role-corrected population with `TX1`/`TX2` removed before inference.

`per-recording.csv` separates signed/absolute count error, group merges, and splits. `summary.csv` reports descriptive MAE, RMSE, MAPE, exact-count, and within-one rates. Packet/stop/CSI-layer dropout count outcomes are available by applying these metrics to the unchanged realizations in the comprehensive evaluation; no device becomes a hidden person merely because packet dropout makes it unobservable.
