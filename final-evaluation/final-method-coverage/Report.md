# Final method-coverage supplement

## End-to-end methods added here

| Method | TP | FP | FN | F1 |
|---|---:|---:|---:|---:|
| local | 11 | 8 | 35 | 0.338 |
| local_pearson | 12 | 7 | 34 | 0.369 |
| slope_pearson | 18 | 12 | 28 | 0.474 |

## Coverage status

| Requested family | Status | Finding / justification |
|---|---|---|
| Pairwise difference SD, MAD, constant-offset residual, slope | Tested | Difference residual equals constant-offset path-loss residual; penalties hurt pooled F1 in the physical-feature report. |
| Physics-inspired position/path-loss fit | Unsupported | Coordinates are incomplete for key December 7 walks and transmitter powers/propagation are unidentifiable. |
| Local/multi-scale correlation | Tested | `local` is the minimum correlation in two contiguous route halves; `local_pearson` combines it with global Pearson. |
| Contextual margins / mutual-nearest evidence | Tested previously | Margin-based global partition was evaluated in the advanced exploration and underperformed frozen complete linkage. |
| Packet-level IQR/Wasserstein/distribution matching | Statistically unjustifiable | Packets from different transmitters are not synchronized; their distribution differences confound transmit power/hardware with proximity. Packet count was already used as a reliability weight. |
| Consensus clustering | Statistically unjustifiable | With only 3–11 spatially dependent stops, stop bootstrap resamples do not create independent evidence; leave-one-stop-out stability was the conservative tested substitute. |
| Multi-feature classifier | Statistically unjustifiable | Few independent recordings and repeated devices make recording-level training unstable; pair-level splitting would leak. |
| Complementary score combinations | Tested | Pearson+local and Pearson+slope are reported above; prior Pearson+difference and Pearson+CSI combinations were worse. |

The only remaining untested ideas require unsupported synchronization, geometry, or independent training data. No new candidate is recommended from this supplement.
