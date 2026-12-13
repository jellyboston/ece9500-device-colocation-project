# Focused final device grouping and crowd estimation

This is a read-only final evaluation. It compares the same fixed algorithms and device populations within each cohort, treats group count as a population proxy, and retains `TX1`/`TX2` exclusion. Device association, clustering, and count metrics appear together in `per-recording-comparative-metrics.csv` and `cohort-comparative-metrics.csv`; count-only spectral estimates deliberately mark clustering metrics not applicable.

`generalization-diagnostics.csv` compares pre-RWR feature layers and RWR association distributions, ranking metrics, threshold crossings, coverage, and neighboring-tone redundancy. The two earlier Dec. 11 F1 values are reconciled by cohort: 0.160 was the first three verified-stop runs; 0.235 is the four-run verified cohort after adding U-patrol.

`frozen-robustness.csv` uses the actual fixed reduced-RWR configuration and Pearson configuration. Packet/stop dropout keeps the device population labelled so count error reflects grouping rather than invented person disappearance. CSI-layer loss invokes documented Pearson fallback only when both CSI layers are absent.

## Findings

On the repeatedly used Dec. 7 development recordings, the frozen reduced RWR is strongest (15 TP, 3 FP, 1 FN; pooled F1 0.882; macro ARI 0.808) and has zero group-count MAE. On the four verified-stop Dec. 11 recordings, it falls to 4 TP, 10 FP, 16 FN (F1 0.235; macro ARI 0.050; group-count MAE 1.5). Frozen Pearson is the more reliable external-in-protocol choice there (F1 0.595; macro ARI 0.462; group-count MAE 1.0).

The score diagnostics point chiefly to **CSI-IQR discrimination and subsequent graph propagation**, rather than RSSI coverage: average RSSI ROC-AUC rises from 0.713 on Dec. 7 to 0.844 on verified Dec. 11, while CSI-IQR ROC-AUC falls from 0.756 to 0.441 and RWR association ROC-AUC falls from 0.800 to 0.569. The fixed RWR threshold therefore acts on substantially less-separated propagated scores. It was applied correctly; the 0.160 previously reported was the three-recording verified subset, whereas the 0.235 value here adds U-patrol as a fourth verified recording. These are descriptive cohort shifts, not statistical proof of cause.

The exploratory spectral eigengap count-only control consistently predicts one group in these cohorts and is worse than counting inferred groups; its clustering metrics are intentionally not applicable. Low count error can conceal membership errors: inspect rows with zero absolute count error but nonzero incorrect merges and splits in `per-recording-comparative-metrics.csv`. The Dec. 2–3 RSSI replication is reported separately and only for algorithms with compatible RSSI measurements; CSI methods are not fabricated for it.

Figures are generated from these saved CSVs by [`generate_focused_figures.py`](../../improved_algo/figures/scripts/generate_focused_figures.py) into [`improved_algo/figures`](../../improved_algo/figures/).
