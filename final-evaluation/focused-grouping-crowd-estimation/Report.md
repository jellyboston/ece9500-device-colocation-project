# Focused final device grouping and crowd estimation

This is a read-only final evaluation. It compares the same fixed algorithms and device populations within each cohort, treats group count as a population proxy, and retains `TX1`/`TX2` exclusion. Device association, clustering, and count metrics appear together in `per-recording-comparative-metrics.csv` and `cohort-comparative-metrics.csv`; count-only spectral estimates deliberately mark clustering metrics not applicable.

`generalization-diagnostics.csv` compares pre-RWR feature layers and RWR association distributions, ranking metrics, threshold crossings, coverage, and neighboring-tone redundancy. The two earlier Dec. 11 F1 values are reconciled by cohort: 0.160 was the first three verified-stop runs; 0.235 is the four-run verified cohort after adding U-patrol.

`frozen-robustness.csv` uses the actual fixed reduced-RWR configuration and Pearson configuration. Packet/stop dropout keeps the device population labelled so count error reflects grouping rather than invented person disappearance. CSI-layer loss invokes documented Pearson fallback only when both CSI layers are absent.
