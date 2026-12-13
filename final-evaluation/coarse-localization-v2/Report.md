# Coarse localization

The U-path receiver coordinates are recoverable from `wisniff/src/pose/squarepose.csv`; the remaining Dec. 7 pose references cannot be resolved in this checkout. No room dimensions, device positions, group positions, or coarse-region labels are shipped. Thus Euclidean localization error, RMSE, tolerance accuracy, zones, RSSI fingerprint validation, and identifiable log-distance fitting are **unsupported** for real trials.

For the coordinate-supported U recording only, `individual-estimates.csv` contains strongest-RSSI-stop and power-relative RSSI-centroid estimates. Group estimates combine individually normalized device locations with support weighting; they never average raw dBm across devices. `oracle_truth` isolates group-combination potential from grouping errors, but cannot establish accuracy without location labels. The plot is a diagnostic, not a location-ground-truth comparison.
