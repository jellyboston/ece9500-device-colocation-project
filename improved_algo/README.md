# Improved heterogeneous-RWR snapshot

This directory is a non-executable archival copy of the current experimental
heterogeneous-RWR work. It leaves the implementation and original evidence in
their existing locations unchanged.

- `implementation/rwr.py`, `graph.py`, `pipeline.py`, `grouping.py`, and
  `baseline.py` — the original RSSI RWwR/Pearson implementation and its
  grouping components; `report1_k3.json` is its December 7 graph setting.
- `implementation/heterogeneous.py` — three-replica continuous RWR and
  complete-linkage grouping.
- `implementation/csi_reduction.py` — TX-free CSI normalization and
  frequency-contiguous reduction helpers.
- `implementation/heterogeneous_rwr_exploration.py` — calibrated full-tone
  experiment.
- `implementation/heterogeneous_rwr_dimred.py` — reduction/normalization
  experiment.
- `implementation/test_*.py` — focused tests copied with the implementation.
- `results/` — role-corrected December 7 benchmark evidence, preliminary,
  calibrated full-tone, version-2 TX-free dimensionality/normalization, and
  comprehensive-evaluation evidence.

The source of truth for executable code remains `implementation/`; this is a
snapshot requested for review and sharing. Both saved investigations exclude
`TX1` and `TX2` from their personal-device evaluation populations.
