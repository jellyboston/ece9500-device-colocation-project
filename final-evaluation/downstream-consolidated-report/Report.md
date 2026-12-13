# Downstream crowd-sensing, geometry, and validation report

## Scope and protocol

This stage preserves all prior algorithms and archives. `improved_algo/` is now a top-level snapshot directory. Every new loader removes `TX1` and `TX2` before packet cells, feature extraction, normalization, graph construction, calibration, population counting, and scoring. No supplemental-transmitter RSSI, CSI, or context is used.

The principal development cohort is the four role-corrected, independently labelled December 7 recordings. It has repeatedly informed development, includes repeated devices/placements, and is therefore not an untouched test set. Threshold fitting in the constrained selection is recording-level leave-one-recording-out. December 11 uses a configuration frozen before that replay; no thresholds or graph parameters were changed after inspection. Results are descriptive: recordings—not packets, tones, or pairs—are the relevant dependent unit, and there are too few recordings for a defensible significance test.

## Answers to the ten questions

1. **Which algorithm best identifies colocated devices?** On the repeatedly-used Dec. 7 development cohort, the constrained all-layer heterogeneous RWR candidate using packet-first median pooling into 13 adjacent frequency groups and robust-log packet normalization obtained 13 TP, 3 FP, and 3 FN (F1 0.813) in recording-fold evaluation. The selection is exploratory. On the fixed December 11 verified-stop cohort, frozen continuous Pearson with complete linkage was better: 11 TP, 6 FP, 9 FN, F1 0.595, versus the frozen reduced RWR's F1 0.235. The defensible operational conclusion is to retain frozen Pearson as a required fallback, not to claim a universal RWR replacement.

2. **Which algorithm best estimates people/groups?** There is no separately documented person count, so the evaluated target is labelled colocated-device-group count, not people. In Dec. 7, original RSSI RWwR and frozen Pearson tie for the smallest group-count MAE (0.75 groups); reduced RWR has MAE 1.0 and the naive detected-device count has MAE 3.0. This shows that pairwise F1 and group-count error need not agree.

3. **Does grouping improve coarse RSSI localization?** The code computes strongest-RSSI-stop and per-device power-relative RSSI centroids, then combines normalized device estimates with support weights. Oracle-group estimates are included. But no device/group position labels are shipped, so an improvement cannot be measured. Raw RSSI values are never averaged across devices.

4. **How accurately can groups be localized?** No real-capture Euclidean error, RMSE, tolerance rate, region accuracy, or identifiable path-loss fit can be reported. The Dec. 7 U capture has receiver coordinates recovered from its named pose file, but it lacks device/group locations, room dimensions, and region labels. December 11 coordinates are null. The plotted estimates are diagnostics only.

5. **Does U-shaped/spatially diverse collection improve inference?** The square-named Dec. 7 run maps by recorded order to an 11-stop U path. Matched three-stop subsets do not give a consistent benefit: for reduced RWR, mean F1 is 0.365 for contiguous and 0.298 for spatially distributed subsets; for frozen Pearson it is 0.297 and 0.267 respectively. The complete U result is higher for some methods, but it also has more stops. One path cannot establish a general multi-direction claim.

6. **Does heterogeneous RWR help over direct fusion with identical features?** In the constrained Dec. 7 screen, all-layer pool-13 robust-log RWR (F1 0.813) exceeds direct fusion with the same representation/layers (F1 0.474). The result reverses in the external-in-protocol Dec. 11 verified-stop replay: direct fusion F1 0.375 and RWR F1 0.160. The graph benefit is therefore development-cohort-specific evidence, not a reliable deployment conclusion.

7. **Which configuration is frozen?** `final-multimodal-selection/frozen-configuration.json` freezes pool-13 packet-first median pooling, robust-log normalization, RSSI + amplitude + IQR layers, restart 0.20, cross-layer probability 0.10, all graph neighbors, above-chance transformation, and complete-linkage threshold 0.1213643. It also freezes packet/shared-stop gates inherited from the feature runner (three each), missing-layer exclusion within the RWR layer map, and frozen Pearson (0.60) as RSSI-only fallback. The direct/full-tone comparison configurations are also recorded there.

8. **How well does it perform on December 11?** On the four verified-stop recordings (including the U-patrol replay), the frozen reduced RWR is 4 TP / 10 FP / 16 FN (F1 0.235); frozen Pearson is 11 / 6 / 9 (F1 0.595). The 3-ft and 7-ft recordings use receiver-time bins without verified poses and are reported separately: reduced RWR is F1 0.421, frozen Pearson F1 0.375. `dec11_upose` has verified stops but no supplied placement truth, so it is audited but not scored. These recordings support temporal colocation exploration, not spatial or stationary-position claims.

9. **How robust is it?** The earlier comprehensive evaluation supplies matched packet (0%, 25%, 50%), stop (0%, 25%, 50%), and CSI-layer-dropout realizations under saved adaptive Dec. 7 settings. This stage preserves those results and does not silently recalibrate cutoffs under dropout. The new population tables explicitly distinguish a grouping-count error from a missing/unobservable device; no independent person is created or removed by packet dropout. A full independent robustness sweep of the final frozen configuration is future work because the available Dec. 7 recordings have already been used to choose it.

10. **Limitations and supported conclusions.** Dec. 6 target CSI remains unscored: its supplied device sheet is provisional and no independent recording-specific placement confirmation was located. Real-capture localization lacks target positions. December 11 target geometry/location labels are absent, and 3/7-ft stops are not verified. Only four related Dec. 7 recordings support selection. The supported conclusion is that device-group inference can substantially reduce naive detected-device over-counting on these labelled captures, but practical person counting and validated spatial localization need independent person counts, device locations, room maps, and a held-out collection campaign.

## Deliverables and reproduction

| Deliverable | Contents |
|---|---|
| [`crowd-sensing-population`](../crowd-sensing-population/) | Per-recording group-count proxy, MAE/RMSE, merge/split counts, plot, and JSON. |
| [`coarse-localization-v2`](../coarse-localization-v2/) | Receiver-coordinate audit, individual/group diagnostic estimates, U-path plot, and explicit unsupported metrics. |
| [`receiver-collection-geometry`](../receiver-collection-geometry/) | U-trajectory subset results, matched spatial-spread comparison, and summary. |
| [`final-multimodal-selection`](../final-multimodal-selection/) | Fold results, layer/reduction comparison, frozen configuration, and runtime. |
| [`dec11-final-validation-v2`](../dec11-final-validation-v2/) | Six-run coverage, pair/clustering/population-proxy metrics, verified/time-bin cohorts, an audit of unlabelled `dec11_upose`, and runtime. |

Run from `implementation/` with `./.venv/bin/python -m experiments.<module> --out ../final-evaluation/<directory>`. The exact modules are `crowd_sensing_evaluation`, `coarse_localization_evaluation`, `receiver_geometry_evaluation`, `final_multimodal_selection`, and `dec11_final_validation`.

The complete regression suite passed: **273 passed** (14 pre-existing matplotlib/PyParsing warnings).
