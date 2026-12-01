"""Read the ESP32-prefixed November CSV. Receiver uptime remains the clock."""

import csv
from pathlib import Path

from .models import Observation
from .storage import write_observations, write_json


def convert(args):
    rows, rejected = [], []
    with args.input.open(errors="replace", newline="") as stream:
        for line, fields in enumerate(csv.reader(stream), 1):
            if fields[:1] == ["UNO"]:
                continue
            try:
                if fields[:2] not in (["ESP32", "CSI"], ["ESP32", "PKT"]):
                    raise ValueError("unknown record type")
                if any("\x00" in f or "\ufffd" in f for f in fields):
                    raise ValueError("damaged record")
                if fields[1] == "CSI":
                    if len(fields) < 8 or int(fields[5]) != len(fields) - 7:
                        raise ValueError("invalid CSI length")
                    device, values = fields[6], list(map(int, fields[7:]))
                else:
                    if len(fields) != 6:
                        raise ValueError("invalid PKT length")
                    device, values = fields[5], None
                rows.append(
                    Observation(
                        trial_id=args.trial_id,
                        receiver_id=args.receiver_id,
                        sample_index=line,
                        device_id=device,
                        rssi_dbm=float(fields[3]),
                        device_time_ms=int(fields[2]),
                        channel=int(fields[4]),
                        csi_magnitudes=values,
                    )
                )
            except ValueError as exc:
                rejected.append(dict(source_line=line, reason=str(exc)))
    if not rows:
        raise ValueError("no valid RF records")
    args.out.mkdir(parents=True, exist_ok=False)
    write_observations(args.out / "observations.jsonl", rows)
    write_json(
        args.out / "conversion.json", dict(source=str(args.input), rejected=rejected, accepted=len(rows))
    )
