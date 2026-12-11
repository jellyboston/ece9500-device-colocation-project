# November 9 physical capture review

The original files in `11-9data` were not changed. This review examines their
structure and RF trends; it does not infer receiver stops, device groups, or F1.
Device labels are the firmware's labels, not verified physical identities.

## Main findings

The files contain RF observations interleaved with Uno state messages. They are
not yet position-labeled observations. No row contains a joined `pose_id`, a
shared Pi receipt timestamp, or a verified cross-controller clock mapping.
One receiver is sufficient for the current offline RSSI pipeline.

| File | Structurally valid RF rows | Uno rows | Excluded malformed rows | Observed device labels |
|---|---:|---:|---:|---|
| merged_sensor_data.csv | 21,199 | 8 | 257 | ESP, MOCK1, MOCK2, LAP1, LAP2 |
| merged_sensor_data1.csv | 11,404 | 16 | 1 | ESP, MOCK1, MOCK2, LAP1 |
| merged_sensor_data2.csv | 1,997 | 8 | 2 | ESP, MOCK1, MOCK2 |

Counts use conservative whole-record validation, including CSI array lengths,
numeric magnitudes and metadata, known labels, and rejection of NUL characters.
They describe the entire files, including observations outside any experiment
window. They are not per-pose coverage counts. All accepted RF rows use channel 1.
Malformed records are listed with source line numbers in `quality_report.json`.

The folder also contains data3 and data4; the audit includes their counts and
events, but the figures focus on the three files requested.

## Reading the rows

Example from the first file:

```text
ESP32,CSI,93050,-46,1,52,ESP,16,...
```

`ESP32` identifies the input source. `CSI` identifies the record type.
`93050` is receiver uptime in milliseconds, recorded with `millis()` by the RF
callback in `wisniff/src/main.cpp`. `-46` is RSSI in dBm. `1` is Wi-Fi channel.
`52` is the number of CSI magnitudes following the transmitter label `ESP`.
Those magnitudes are not additional RSSI samples. This row supplies one RSSI
observation and a separate CSI vector.

```text
ESP32,PKT,93076,-56,1,MOCK2
```

This is an RSSI-only observation of transmitter label MOCK2 at receiver uptime
93076 ms, RSSI -56 dBm, channel 1. It has no CSI array.
Both CSI and PKT records can supply RSSI to the RSSI-only pipeline.
The ESP32 source prefix is not the transmitting device's identity.

```text
UNO,STATE,STOPPED,1,171337
UNO,STATE,MOVING,2,181342
```

These indicate robot state, a counter, and an apparent Uno timestamp in ms.
The Uno sketch is absent from the checked repository history, so the precise
counter and timestamp semantics still require confirmation. Interpreting the
final field as Uno time, the reported stationary interval here is 10.005 s.
STOPPED is a controller report; physical settling still requires a guard period.

## Timing prevents a reliable position join today

At Uno events, compare the receiver timestamps of adjacent valid RF rows. The
following elapsed times span the initial STOPPED event to the final STOPPED event:

| File / event sequence | Uno elapsed seconds | Adjacent RF elapsed seconds |
|---|---:|---:|
| data, sequence 1 | 29.033 | 14.037 |
| data1, sequence 1 | 29.027 | 10.193 |
| data1, sequence 2 | 29.019 | 13.399 |
| data2, sequence 1 | 29.032 | 9.850 |

Different uptime origins are normal; these differences in elapsed time cannot
be fixed with one constant offset. Adjacent RF timestamps are NOT bounds on the
true event time when independent streams may have buffered data or when the
merge procedure is unknown. The files alone do not identify the cause.
Do not rescale the ESP clock or linearly interpolate Uno times without validating
the acquisition/merge process independently.

The user confirmed data1 intentionally contains two robot runs. There is an Uno
clock reset between sequences and a 378.779-second gap between valid RF samples.
Keep them separate as trials; do not combine them as one spatial trajectory.

The Uno sequence has STOPPED counters 0, 1, 2, 3. Confirm which were intended
measurement positions. Initial stop 0 lasts approximately three Uno seconds;
intermediate stops 1 and 2 each last approximately ten Uno seconds total. If the
first two seconds are settling, those intermediate windows provide approximately
eight recording seconds, not ten. DONE immediately follows stop 3, so DONE itself
does not establish a final ten-second capture window. data2 has only about
0.44 seconds of RF uptime after the final stop message's neighboring RF row.

## Device coverage and group interpretation

| Label | data packets | data1 packets | data2 packets |
|---|---:|---:|---:|
| ESP | 13,179 | 6,800 | 1,197 |
| MOCK1 | 492 | 2,288 | 404 |
| MOCK2 | 4,404 | 2,264 | 396 |
| LAP1 | 2,070 | 52 | 0 |
| LAP2 | 1,054 | 0 | 0 |

The user tentatively recalls MOCK1/LAP1 and MOCK2/LAP2 as the two physical pairs.
These are unconfirmed hypotheses, not evaluation ground truth. ESP's physical
role is also unconfirmed. Missing laptops in data2 mean it cannot test both
laptop/mock pairs. Whole-file counts do not establish coverage at each stop.

Do not rank candidate pairings by their fit and then use that pairing as truth.
Confirm identities from firmware labels/MAC mappings and experimental notes.

## RSSI stability and missing coordinates

Stable RSSI is not a reliable ground-truth stop detector. Static receivers can
observe fluctuating RSSI; moving receivers can observe unchanged integer RSSI.
RSSI is affected by multipath, interference, and noise, as described by
[Espressif](https://github.com/espressif/esp-csi/blob/master/docs/en/Wireless-indicators-CSI-and-RSSI.md).
Never compare alternating devices' packet values as though they are one signal.
Low-variance windows may be exploratory candidates, but require independent
validation. Using the same RSSI signal to select favorable windows and evaluate
group similarity risks bias.

Known stop identities and accurate coordinates are separate requirements. The
existing Pose model and pose manifest accept unknown x/y coordinates. Independently
verified sequential stops can be called P01, P02, P03 with blank coordinates.
Three usable poses per device meets the default minimum; results with only three
spatial samples remain weak evidence, especially Pearson correlations.

## Repository provenance check

Recent feix1n commits were inspected:

- `069cc86`: adds merged_sensor_data.csv; no collector source change.
- `d21e7e2`: adds data1 through data4; changes `wisniff/src/logger.py` output
  filename only, plus RF firmware and a laptop traffic script.
- `5531f3a`: introduces that debug logger. It reads one serial port, writes the
  tokens directly, has no Uno reader or ESP32/UNO prefixing, and records no Pi
  receipt times. It cannot by itself explain these merged files.

No Python/Uno sketch in the available Git history contains the merged filename
or the literal UNO,STATE/STATE,STOPPED protocol. The actual merging script and
Uno sketch are still needed, possibly from the Pi or a teammate's working copy.
The existing `wisniff/tools/csi_data.py` is a separate collector with Pi receipt
timestamps; these merged files do not use its capture.csv format. Its Uno parser
currently accepts START/STOP or ROBOT,sequence,millis,event, not these STATE rows.

## Next steps

1. Recover the collector/merge script and Uno sketch; confirm timestamp semantics,
   buffering, and whether any common-clock sidecar or recording/video survived.
2. Confirm physical device identities, pair memberships, ESP's role, and the stop
   counter meaning. Preserve the two runs in data1 as separate trials.
3. Use independently validated robot timing to define windows after settling and
   before movement. Unknown coordinates are acceptable; unverified timing is not.
4. Convert intact RF records to the required observed-csv schema and create
   explicit same-clock capture events. The present adapter cannot ingest these
   heterogeneous merged rows directly. Do not relabel Uno milliseconds as ESP time.
5. Check per-device/per-stop coverage (default >=3 packets at >=3 poses), then
   aggregate medians, normalize, infer groups, and evaluate against confirmed truth.
6. If acquisition timing cannot be recovered, retain these captures for exploratory
   RSSI/transport analysis. Do not claim validated pose-based colocation or F1.

For another capture, use one session ID per run, original controller timestamps,
and a common Pi monotonic receipt timestamp for both independently drained input
streams. Receipt timing is approximate and must be checked for backlog. Prefer
explicit synchronized capture markers when practical. Log malformed data
separately; use twelve-second stops for two-second settling plus ten-second
recording; continue logging through the final capture window.

## Outputs and reproduction

- `rssi_over_esp_time.png`: one-second median RSSI per device, using ESP uptime,
  with missing seconds left blank. No pose boundaries are asserted.
- `clock_comparison.png`: elapsed Uno versus neighboring RF times; illustrates
  why interleaving alone does not establish acquisition synchronization.
- `quality_report.json`: counts, source hashes, rejected rows, events, timing.
- `*.valid_rf.csv`: derived RSSI metadata with original file line numbers; no poses.
- `*.robot_events.csv`: separate Uno events and adjacent RF times; no clock mapping.

From the repository root:

```sh
implementation/.venv/bin/python legacy/11-9data/11-9data-review/audit.py
```

These outputs live alongside the scripts in `11-9data/11-9data-review/`. The local
`mpl-cache/` directory is ignored by Git. No source capture or application code was changed by the audit.
