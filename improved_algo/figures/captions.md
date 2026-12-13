# Figure captions

1. Pairwise TP, FP, and FN for the fixed, labelled populations in four cohorts: four December 7 development recordings (16 true pairs), four December 11 recordings with verified stops (20 true pairs), two December 11 time-bin replays (10 true pairs; exploratory), and four December 2–3 RSSI replication recordings (12 true pairs). The same population is used within each panel; bars originate at zero.

2. Historical recording-fold-selected and frozen development replays of heterogeneous RWR. The labels identify the protocol because these configurations, validation populations, and goals are not interchangeable. Hatched bars mean the archived replay did not retain that metric rather than a measured zero.

3. Within-cohort comparison of association, clustering, and group-count metrics using the same labelled population in each cohort. Pairwise F1, B-cubed F1, ARI, and group-count MAE are intentionally separated because their scales and interpretations differ. December 7 is a repeatedly used development cohort, not an untouched test set.

4. Device-group count as the crowd-estimation proxy across per-recording evaluations. The diagonal denotes exact count agreement. The right panel distinguishes under-counting from over-counting; it is not a claim about an independently observed people count.

5. Per-recording relationship between grouping quality and absolute device-group-count error. Red points have an exact group count but at least one incorrect merge or split, illustrating that a correct count can conceal wrong membership.

6. Continuous pair-score discrimination for December 7 development and December 11 verified-stop cohorts. The ROC curve uses pooled reduced-hRWR association scores, has valid 0–1 axes, and includes the random-classifier diagonal. The bar panels are descriptive score diagnostics, not re-calibration.

7. Frozen-config robustness under repeated packet and receiver-stop dropout. Points are mean per-recording values and error bars show variability across stored randomized realizations. B-cubed and ARI are not plotted because the archived dropout outputs do not retain partitions needed to calculate them.

8. Descriptive receiver-geometry archive: overlapping U-path subsets plotted against mean pairwise F1. These are not independent receiver-placement experiments and should not be interpreted as a causal geometry comparison.
