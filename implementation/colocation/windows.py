"""Shared receiver-clock window assignments for RSSI and CSI."""

import hashlib
import json
from bisect import bisect_right
from dataclasses import replace

from .models import Device, Pose, integer
from .storage import load_observations, read_json, write_json


def records(path):
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return read_json(path)


def manifest_path(source, explicit=None):
    return explicit or next(
        (source.with_name(n) for n in ("devices.jsonl", "devices.json") if source.with_name(n).is_file()),
        None,
    )


def devices_for(source, explicit=None):
    path = manifest_path(source, explicit)
    return [Device(**item) for item in records(path)] if path else []


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_recording(rows):
    if not rows or len({(r.trial_id, r.receiver_id) for r in rows}) != 1:
        raise ValueError("expected a nonempty recording from one trial and receiver")
    previous = -1
    seen = set()
    # Original sample indices retain acquisition order if JSONL rows are reordered.
    for r in sorted(rows, key=lambda obs: obs.sample_index):
        if r.device_time_ms is None or r.device_time_ms < previous:
            raise ValueError(
                f"sample {r.sample_index}: missing or decreasing receiver time; split clock epochs"
            )
        if r.sample_index in seen:
            raise ValueError(f"duplicate sample index {r.sample_index}")
        seen.add(r.sample_index)
        previous = r.device_time_ms


def prepare(args):
    rows = load_observations(args.input, csi_errors={})
    check_recording(rows)
    trial, receiver = rows[0].trial_id, rows[0].receiver_id
    intervals = {}
    starts = []
    ordered = []
    if args.poses:
        for item in records(args.poses):
            p = Pose(**item)
            if p.trial_id != trial or p.capture_start_ms is None or p.pose_id in intervals:
                raise ValueError(
                    "pose manifest needs unique stops and receiver-clock intervals from this trial"
                )
            intervals[p.pose_id] = [p.capture_start_ms, p.capture_end_ms]
        ordered = sorted(intervals, key=intervals.get)
        starts = [intervals[k][0] for k in ordered]
        if not ordered or any(intervals[a][1] > intervals[b][0] for a, b in zip(ordered, ordered[1:])):
            raise ValueError("empty or overlapping pose intervals")
    else:
        integer(args.time_ms, "time window width", 1)
    assigned = {}
    for r in rows:
        t = r.device_time_ms
        if args.poses:
            i = bisect_right(starts, t) - 1
            key = ordered[i] if i >= 0 and t < intervals[ordered[i]][1] else None
            if r.pose_id is not None and key != r.pose_id:
                raise ValueError(f"pose label conflicts with interval at sample {r.sample_index}")
        else:
            k = t // args.time_ms
            key = f"TW{k:08d}"
            intervals[key] = [k * args.time_ms, (k + 1) * args.time_ms]
        assigned[str(r.sample_index)] = key
    write_json(
        args.out,
        dict(
            trial_id=trial,
            receiver_id=receiver,
            recording_sha256=digest(args.input),
            window_type="pose" if args.poses else "time",
            width_ms=args.time_ms,
            intervals=intervals,
            assignments=assigned,
            null_reason="outside_stationary_window",
        ),
    )


def mapped(rows, source, path):
    check_recording(rows)
    m = read_json(path)
    if (
        m["recording_sha256"] != digest(source)
        or m["trial_id"] != rows[0].trial_id
        or m["receiver_id"] != rows[0].receiver_id
        or m["window_type"] not in ("time", "pose")
    ):
        raise ValueError("window map does not match the recording")
    a = m["assignments"]
    if set(a) != {str(r.sample_index) for r in rows}:
        raise ValueError("window map does not cover the recording keys")
    selected = []
    for r in rows:
        w = a[str(r.sample_index)]
        if w is None:
            continue
        bounds = m["intervals"].get(w)
        if not bounds or not bounds[0] <= r.device_time_ms < bounds[1]:
            raise ValueError(f"invalid window assignment at sample {r.sample_index}")
        selected.append(replace(r, pose_id=w))
    return selected, m
