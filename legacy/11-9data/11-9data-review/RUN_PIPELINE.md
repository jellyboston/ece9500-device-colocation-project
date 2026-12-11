# Run the merged CSV experiment

The raw CSV is parsed by code, not converted by hand. One command runs validation,
conversion, time-window aggregation, the existing RSSI/RWwR algorithm, the Pearson
baseline, and all four plots.

From `implementation/`, with its virtual environment active:

```sh
python ../legacy/11-9data/11-9data-review/predict_time_windows.py \
  --input ../legacy/11-9data/merged_sensor_data.csv \
  --window-seconds 1 \
  --out outputs/nov9-time-windows-1s
```

For two- or five-second windows, change both `--window-seconds` and the output
directory suffix. The source capture is unchanged.

The runner automatically:

1. Reads the ESP32-prefixed CSI and PKT records and validates their fields.
2. Excludes LAP2 and logs malformed-record reasons; Uno events are counted but
   are not used to guess clock alignment.
3. Assigns receiver-clock time-window aggregation keys, using ESP, MOCK1, MOCK2,
   and LAP1. Original RSSI and timestamps are preserved.
4. Saves `experimental_observations.jsonl`, configuration, device manifest and
   provenance, then runs the existing inference algorithm.
5. Writes `groups.json`, the similarity CSV, coverage summary and all four figures:
   `rssi_by_pose.png`, `rssistate_graph.png`, `similarity_heatmap.png`, and
   `device_similarity_graph.png`.

`rssi_by_pose.png` retains the standard filename, but its axis is explicitly
labeled as time windows. No stationary robot positions or group truth are
fabricated. Predictions can contain unmatched devices.

## Normal position-based ingestion

For captures with verified same-receiver-clock position events, the main CLI
already supports `ingest-capture`, which reads its supported CSV schema and
writes position-labeled `observations.jsonl`. The `infer` command then reads
that JSONL and generates predictions and plots. It does not read heterogeneous
merged ESP32/Uno CSVs directly.

Making a verified physical-capture flow automatic still requires a supported
merged-record adapter and valid robot/receiver clock alignment. Formatting CSV
as JSONL by itself does not establish where or when the robot was stationary.
