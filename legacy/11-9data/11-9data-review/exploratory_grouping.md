# Exploratory grouping — research update

LAP2 is excluded following the experimenter's clarification. Target labels are LAP1, ESP, MOCK1, MOCK2. Physical pairing remains unverified. No ground-truth labels or poses were created.

Method: reparse intact original RF rows; use receiver-clock bins anchored to uptime zero; take median RSSI per device per bin; require at least three packets for every device and use only bins containing all four. Compare Pearson correlations on the same shared bins. Widths of one, two and five seconds are sensitivity checks, not different robot positions. This is exploratory Pearson analysis, not a run of the position-based graph inference pipeline.

data1 is split at its known 378.779-second RF gap into the two runs confirmed by the experimenter. The unnumbered file contains multiple appended trials with unknown boundaries; its pooled results cannot establish repeatability. Neither data1's second run nor data2 contains LAP1, so they cannot test a complete four-device partition.

| Scope | Bin seconds | Shared bins | LAP1/ESP | LAP1/MOCK1 | LAP1/MOCK2 | ESP/MOCK1 | ESP/MOCK2 | MOCK1/MOCK2 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Unnumbered file (mixed trials; boundaries unknown) | 1 | 11 | -0.16 | -0.10 | +0.24 | -0.14 | +0.42 | -0.63 |
| Unnumbered file (mixed trials; boundaries unknown) | 2 | 8 | -0.36 | -0.25 | +0.04 | -0.19 | +0.50 | -0.86 |
| Unnumbered file (mixed trials; boundaries unknown) | 5 | 4 | +0.56 | -0.29 | +0.17 | -0.92 | +0.87 | -0.99 |
| data1 first run | 1 | 9 | +0.65 | -0.21 | -0.48 | -0.46 | -0.78 | -0.07 |
| data1 first run | 2 | 10 | +0.35 | -0.48 | -0.43 | -0.66 | -0.40 | +0.14 |
| data1 first run | 5 | 6 | -0.45 | -0.77 | -0.61 | +0.21 | +0.85 | +0.62 |
| data1 second run | 1 | 0 | — | — | — | — | — | — |
| data1 second run | 2 | 0 | — | — | — | — | — | — |
| data1 second run | 5 | 0 | — | — | — | — | — | — |
| data2 | 1 | 0 | — | — |  | — | — | — 
| data2 | 2 | 0 | — | — | — | — | — | — |
| data2 | 5 | 0 | — | — | — | — | — | — |

## Interpretation

Positive correlations indicate shared rises and falls; negative correlations indicate opposing changes. Neither proves physical pairing. Small bin counts, sparse LAP1 traffic, time autocorrelation, and unknown motion/trial boundaries limit interpretation; no independent-sample confidence claim is made.

In data1's first run, LAP1/ESP is +0.65 across nine shared one-second bins, +0.35 across ten two-second bins, and -0.45 across six five-second bins. Its putative complementary pair MOCK1/MOCK2 is -0.07, +0.14, and +0.62 respectively. Thus the two-pair explanation is not stable under averaging. None of the three possible two-pair partitions has both correlations positive at the one-second setting in either eligible scope. These checks do not establish a reliable four-device grouping.

## Suggested research-update wording

> We collected RSSI from four target device labels using one mobile receiver. Preliminary analysis found partial co-fluctuation, including a possible LAP1–ESP association, but the association was sensitive to temporal averaging and a complete two-group partition was not established. Physical transmitter assignments and receiver/robot time alignment remain unverified. Results are exploratory; no ground-truth grouping accuracy or F1 is reported.

If a pairing is illustrated, label it an unverified hypothesis. Do not select physical truth from the same RSSI used for inference or force two pairs to match the expected layout. Recover independent device assignments when possible; otherwise validate on a future labeled capture.

Reproduce from the repository root: `implementation/.venv/bin/python legacy/11-9data/11-9data-review/explore_grouping.py`. Original captures and application code were unchanged.
