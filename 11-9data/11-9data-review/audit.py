"""Exploratory capture audit. Run from the repository root; never assigns poses.

Outputs are derived copies. Malformed records are excluded, never repaired.
Neighboring ESP timestamps describe file order, NOT synchronized Uno event times.
"""
import bisect
import collections
import csv
import hashlib
import json
import os
from pathlib import Path

OUT = Path(__file__).resolve().parent
os.environ.setdefault("MPLCONFIGDIR", str(OUT / "mpl-cache"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

DEVICES = ("ESP", "MOCK1", "MOCK2", "LAP1", "LAP2")
COLORS = dict(zip(DEVICES, ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00")))


def parse_rf(row):
    if any("\0" in field or "\ufffd" in field for field in row):
        raise ValueError("NUL or replacement character")
    if len(row) < 2 or row[0] != "ESP32" or row[1] not in ("CSI", "PKT"):
        raise ValueError("unrecognized source/record type")
    try:
        timestamp, rssi, channel = map(int, row[2:5])
        if timestamp < 0 or not -120 <= rssi <= 0 or not 1 <= channel <= 14:
            raise ValueError("RF metadata outside allowed range")
        if row[1] == "CSI":
            count = int(row[5])
            if count < 1 or len(row) != 7 + count:
                raise ValueError("CSI length mismatch")
            if any(int(v) < 0 for v in row[7:]):
                raise ValueError("negative CSI magnitude")
            device = row[6]
        else:
            if len(row) != 6:
                raise ValueError("PKT length mismatch")
            device = row[5]
        if device not in DEVICES:
            raise ValueError("unknown device label")
    except (IndexError, TypeError) as exc:
        raise ValueError("truncated row") from exc
    return timestamp, rssi, channel, device


def audit(path):
    samples, events, rejected = [], [], []
    with path.open(newline="", errors="replace") as stream:
        for line, row in enumerate(csv.reader(stream), 1):
            if len(row) == 5 and row[:2] == ["UNO", "STATE"]:
                try:
                    counter, time = map(int, row[3:5])
                    assert row[2] in ("STOPPED", "MOVING", "DONE") and counter >= 0 and time >= 0
                    events.append(dict(line=line, state=row[2], counter=counter, uno_ms=time))
                    continue
                except (ValueError, AssertionError):
                    pass
            try:
                timestamp, rssi, channel, device = parse_rf(row)
                samples.append(dict(line=line, esp_ms=timestamp, rssi_dbm=rssi,
                                    channel=channel, device_id=device, record_type=row[1]))
            except ValueError as exc:
                rejected.append(dict(line=line, reason=str(exc), preview=repr(",".join(row)[:180])))

    lines = [s["line"] for s in samples]
    sequence = 0
    previous_uno = None
    for event in events:
        if previous_uno is None or event["uno_ms"] < previous_uno:
            sequence += 1
        event["sequence_in_file"] = sequence
        previous_uno = event["uno_ms"]
        i = bisect.bisect_left(lines, event["line"])
        event["preceding_esp_ms"] = samples[i - 1]["esp_ms"] if i else None
        event["following_esp_ms"] = samples[i]["esp_ms"] if i < len(samples) else None

    timing = []
    for seq in range(1, sequence + 1):
        es = [e for e in events if e["sequence_in_file"] == seq]
        first = es[0]
        last = next((e for e in reversed(es) if e["state"] == "STOPPED"), es[-1])
        timing.append(dict(sequence=seq, first_event_line=first["line"], last_stop_line=last["line"],
                           uno_elapsed_s=(last["uno_ms"] - first["uno_ms"]) / 1000,
                           neighboring_esp_elapsed_s=(last["following_esp_ms"] - first["following_esp_ms"]) / 1000,
                           note="Neighboring ESP timestamps are file-order evidence, not event alignment."))

    by_device = {}
    for device in DEVICES:
        ss = [s for s in samples if s["device_id"] == device]
        if ss:
            values = np.array([s["rssi_dbm"] for s in ss])
            by_device[device] = dict(packets=len(ss), min_dbm=int(values.min()),
                                     median_dbm=float(np.median(values)), max_dbm=int(values.max()),
                                     distinct_rssi_values=len(np.unique(values)))

    filename = path.name
    with (OUT / (filename + ".valid_rf.csv")).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["line", "esp_ms", "rssi_dbm", "channel", "device_id", "record_type"])
        writer.writeheader(); writer.writerows(samples)
    with (OUT / (filename + ".robot_events.csv")).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["line", "state", "counter", "uno_ms", "sequence_in_file", "preceding_esp_ms", "following_esp_ms"])
        writer.writeheader(); writer.writerows(events)
    gaps = [dict(gap_ms=b["esp_ms"] - a["esp_ms"], preceding_line=a["line"], following_line=b["line"])
            for a, b in zip(samples, samples[1:]) if b["esp_ms"] - a["esp_ms"] > 1000]
    summary = dict(file=filename, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                   valid_rf_rows=len(samples), robot_rows=len(events), rejected_rows=len(rejected),
                   rejected_records=rejected, devices=by_device, robot_sequences=sequence,
                   channel_counts=dict(collections.Counter(s["channel"] for s in samples)),
                   rf_duration_s=(samples[-1]["esp_ms"] - samples[0]["esp_ms"]) / 1000,
                   rf_time_decreases=sum(b["esp_ms"] < a["esp_ms"] for a, b in zip(samples, samples[1:])),
                   rf_gaps_over_1s=gaps, event_timing=timing)
    return summary, samples, events


def main():
    files = [Path("11-9data") / name for name in (
        "merged_sensor_data.csv", "merged_sensor_data1.csv", "merged_sensor_data2.csv",
        "merged_sensor_data3.csv", "merged_sensor_data4.csv")]
    audited = [audit(path) for path in files]
    (OUT / "quality_report.json").write_text(json.dumps([s for s, _, _ in audited], indent=2) + "\n")
    fig, axes = plt.subplots(3, 1, figsize=(12, 10), constrained_layout=True)
    for ax, (summary, samples, events) in zip(axes, audited[:3]):
        start = samples[0]["esp_ms"]
        for device, color in COLORS.items():
            ss = [s for s in samples if s["device_id"] == device]
            if not ss:
                continue
            bins = collections.defaultdict(list)
            for s in ss:
                bins[(s["esp_ms"] - start) // 1000].append(s["rssi_dbm"])
            # NaNs keep unobserved seconds and long capture gaps visibly blank.
            x = np.arange(max(bins) + 1)
            y = [np.median(bins[i]) if i in bins else np.nan for i in x]
            ax.plot(x + .5, y, ".-", color=color, linewidth=1, markersize=3, label=device)
        ax.set(title=summary["file"], xlabel="ESP32 seconds since first valid RF row (not robot time)",
               ylabel="1-second median RSSI (dBm)", ylim=(-85, -20))
        ax.grid(alpha=.2); ax.legend(loc="upper right", ncols=5, fontsize=8)
    fig.suptitle("Raw RF trends — no stationary windows or poses assigned", fontsize=14)
    fig.savefig(OUT / "rssi_over_esp_time.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(14, 4), constrained_layout=True)
    for ax, (summary, samples, events) in zip(axes, audited[:3]):
        for sequence in range(1, summary["robot_sequences"] + 1):
            es = [e for e in events if e["sequence_in_file"] == sequence]
            x = [(e["uno_ms"] - es[0]["uno_ms"]) / 1000 for e in es]
            y = [(e["following_esp_ms"] - es[0]["following_esp_ms"]) / 1000 for e in es]
            ax.plot(x, y, "o-", label=f"Sequence {sequence}")
        ax.plot([0, 30], [0, 30], "--", color="gray", linewidth=1, label="Equal elapsed time")
        ax.set(title=summary["file"], xlabel="Uno elapsed seconds", ylabel="Neighboring ESP elapsed seconds")
        ax.grid(alpha=.2); ax.legend(fontsize=8)
    fig.suptitle("File interleaving does not establish synchronized acquisition times")
    fig.savefig(OUT / "clock_comparison.png", dpi=150)
    plt.close(fig)
    for s, _, _ in audited:
        print(json.dumps({k: s[k] for k in ("file", "valid_rf_rows", "robot_rows", "rejected_rows", "devices", "rf_duration_s", "rf_gaps_over_1s", "event_timing")}))


if __name__ == "__main__":
    main()
