#!/usr/bin/env python3
"""
new_canonicalize.py - raw trial logs -> canonical JSONL including device side CSi + bluetooth (maybe)

  python3 canonicalize.py trials/t001_20261122-101500 --devices devices.csv --poses poses.csv
"""
import argparse, csv, json, re, statistics, sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np

PHASES = {"CAPTURE_START", "CAPTURE_END", "MOVE_START", "MOVE_END", "SETTLE_START"}
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,15}$")
POSE_RE = re.compile(r"^[A-Za-z0-9_]{1,16}$")
UNO_RE = re.compile(r"^# POSE_EVENT,([A-Za-z0-9_]{1,16}),([A-Z_]+),(\d+)\s*$")
RXID_RE = re.compile(r"^# RX id=([A-Za-z0-9_]+)")


class Quality:
    def __init__(self):
        self.total, self.acc = Counter(), Counter()
        self.reasons, self.unchecked = Counter(), Counter()
        self.warnings = []

    def bad(self, stream, why):
        self.reasons[f"{stream}:{why}"] += 1

    def warn(self, msg):
        self.warnings.append(msg)
        print("WARNING:", msg)


# ------------------------------------------------------------------ raw reading
def read_raw(path):
    """-> (mono_ns, text, reason). text is None when the line is unusable."""
    with open(path, "rb") as f:
        for b in f:
            t, _, payload = b.partition(b"\t")
            try:
                mono = int(t)
            except ValueError:
                yield None, None, "no_host_stamp"
                continue
            if b"\x00" in payload:
                yield mono, None, "nul_byte"
                continue
            try:
                yield mono, payload.decode("ascii").rstrip("\r\n"), None
            except UnicodeDecodeError:
                yield mono, None, "non_ascii"


def strip_checksum(s):
    """-> (body, 'ok'|'none'|'bad')"""
    if len(s) >= 3 and s[-3] == "*":
        try:
            want = int(s[-2:], 16)
        except ValueError:
            return None, "bad"
        got = 0
        for ch in s[:-3].encode("ascii"):
            got ^= ch
        return (s[:-3], "ok") if got == want else (None, "bad")
    return s, "none"


def parse_rx(path, name, args, q, mono0):
    rows, ids, csi_labels, sentinel = [], set(), set(), 0
    for mono, s, bad in read_raw(path):
        if bad:
            q.total[name] += 1
            q.bad(name, bad)
            continue
        if not s:
            continue
        if s.startswith("#"):
            m = RXID_RE.match(s)
            if m:
                ids.add(m.group(1))
            continue
        q.total[name] += 1
        if not s.startswith(("CSI,", "PKT,", "EVT,")):
            q.bad(name, "unparsed")
            continue
        body, st = strip_checksum(s)
        if st == "bad":
            q.bad(name, "checksum")
            continue
        if st == "none":
            q.unchecked[name] += 1
        p = body.split(",")
        try:
            kind = p[0]
            if kind == "CSI":
                ts, rssi, ch, n = (int(x) for x in p[1:5])
                dev = p[5]
                mags = [int(x) for x in p[6:]]
                if len(mags) != n:
                    q.bad(name, "csi_len_mismatch")
                    continue
                if mags and not (0 <= min(mags) and max(mags) <= 65535):
                    raise ValueError("range")
            elif kind == "PKT":
                if len(p) != 5:
                    raise ValueError("fields")
                ts, rssi, ch = (int(x) for x in p[1:4])
                dev, mags = p[4], None
            else:  # EVT
                if len(p) != 4:
                    raise ValueError("fields")
                ts, pose, phase = int(p[1]), p[2], p[3]
                if ts < 0 or not POSE_RE.match(pose) or phase not in PHASES:
                    raise ValueError("evt")
                rows.append(dict(kind="EVT", ts=ts, mono=mono, pose=pose, phase=phase))
                q.acc[name] += 1
                continue
        except (ValueError, IndexError):
            q.bad(name, "malformed")
            continue
        if not (-120 <= rssi <= 0 and 1 <= ch <= 233 and ts >= 0):
            q.bad(name, "out_of_range")
            continue
        if dev == "0":                      # legacy sentinel: no TX id on the wire
            if not args.device_id:
                q.bad(name, "missing_tx_id")
                continue
            dev, sentinel = args.device_id, sentinel + 1
        elif kind == "CSI":
            csi_labels.add(dev)
        if not ID_RE.match(dev):
            q.bad(name, "bad_device_id")
            continue
        q.acc[name] += 1
        rows.append(dict(kind=kind, ts=ts, mono=mono, rssi=rssi, ch=ch, dev=dev, mags=mags))
    return rows, ids, sentinel, csi_labels

def parse_ble(path, name, q, min_rssi=-85):
    """Auto-discover in-room BLE advertisers as BLE_<mac6> without manual MAC tables."""
    rows = []
    for mono, s, bad in read_raw(path):
        if bad:
            q.total[name] += 1
            q.bad(name, bad)
            continue
        if not s or s.startswith("#"):
            continue
        q.total[name] += 1
        if s.startswith(("BSTAT,", "BMARK_DEV,")):
            q.acc[name] += 1
            continue
        if not s.startswith("BADV,"):
            q.bad(name, "unparsed")
            continue
        p = s.split(",")
        try:
            if len(p) != 9:
                raise ValueError("fields")
            ts_ms = int(p[1]) // 1000
            mac = p[3].lower()
            rssi = int(p[4])
            ch = int(p[5])
        except (ValueError, IndexError):
            q.bad(name, "malformed")
            continue
        if not (-120 <= rssi <= 0 and 37 <= ch <= 39 and ts_ms >= 0):
            q.bad(name, "out_of_range")
            continue
        if rssi < min_rssi:
            q.bad(name, "ble_out_of_room")
            continue
        dev = f"BLE_{mac[-6:]}"  # Valid ID_RE: e.g. BLE_a1b2c3
        q.acc[name] += 1
        rows.append(dict(kind="BLE", ts=ts_ms, mono=mono, rssi=rssi, ch=ch, dev=dev, mags=None))
    return rows

def parse_uno(path, q, mono0):
    ev = []
    for mono, s, bad in read_raw(path):
        if bad:
            q.total["UNO"] += 1
            q.bad("UNO", bad)
            continue
        if not s or not s.startswith("# POSE_EVENT"):
            continue
        q.total["UNO"] += 1
        m = UNO_RE.match(s)
        if not m or m.group(2) not in PHASES:
            q.bad("UNO", "bad_event")
            continue
        q.acc["UNO"] += 1
        ev.append(((mono - mono0) / 1e6, m.group(1), m.group(2), int(m.group(3))))
    return ev


# ------------------------------------------------------------------ clocks
def split_segments(rows):
    """Receiver reboot = uptime drops by > 1 s and stays down (a lone bad row is not a reset)."""
    seg = 0
    for i, r in enumerate(rows):
        if i:
            ref = statistics.median(x["ts"] for x in rows[max(0, i - 5):i])
            nxt = rows[i + 1]["ts"] if i + 1 < len(rows) else r["ts"]
            if r["ts"] < ref - 1000 and nxt < ref - 1000:
                seg += 1
        r["seg"] = seg
    return seg + 1


def fit_clock(host_ms, rx_ms):
    """offset = host - rx is true offset + latency (latency >= 0). Fit a line through the
    per-2s minima: gives offset and drift. Returns slope, intercept, residuals (= latency jitter)."""
    h, r = np.asarray(host_ms, float), np.asarray(rx_ms, float)
    off = h - r
    if len(h) < 20:
        return 0.0, float(off.min()), off - off.min()
    b = ((h - h[0]) // 2000).astype(int)
    xs, ys = [], []
    for k in np.unique(b):
        idx = np.where(b == k)[0]
        j = idx[np.argmin(off[idx])]
        xs.append(h[j])
        ys.append(off[j])
    xs, ys = np.array(xs), np.array(ys)
    if len(xs) < 4:
        return 0.0, float(ys.min()), off - ys.min()
    a, c = np.polyfit(xs, ys, 1)
    for _ in range(2):                      # drop outlier bins and refit
        keep = np.abs(ys - (a * xs + c)) < 50
        if keep.all() or keep.sum() < 4:
            break
        a, c = np.polyfit(xs[keep], ys[keep], 1)
    return float(a), float(c), off - (a * h + c)


def to_rx_ms(segs, host_ms):
    for s in segs:
        if s["lo"] - 1000 <= host_ms <= s["hi"] + 1000:
            return s["id"], int(round(host_ms - (s["a"] * host_ms + s["c"])))
    return None


def build_windows(events, rid, q):
    """Only a matched CAPTURE_START/CAPTURE_END pair defines an assignable window."""
    wins, open_ = [], None
    for seg, t, pose, ph in events:
        if ph == "CAPTURE_START":
            if open_:
                q.warn(f"{rid}: CAPTURE_START {pose} while {open_[2]} still open; dropped {open_[2]}")
            open_ = (seg, t, pose)
        elif ph == "CAPTURE_END":
            if open_ and open_[2] == pose and open_[0] == seg and t > open_[1]:
                wins.append((seg, open_[1], t, pose))
            else:
                q.warn(f"{rid}: unmatched CAPTURE_END {pose}")
            open_ = None
    if open_:
        q.warn(f"{rid}: CAPTURE_START {open_[2]} never ended")
    return wins


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trial_dir")
    ap.add_argument("--devices", help="CSV: device_id,device_kind,group_id")
    ap.add_argument("--poses", help="CSV: pose_id,x_m,y_m (measured positions only)")
    ap.add_argument("--guard-ms", type=int, default=100, help="trim each window edge by this much")
    ap.add_argument("--min-per-pose", type=int, default=10)
    ap.add_argument("--device-id", help="legacy rows with sentinel 0 only")
    ap.add_argument("--confirm-single-tx", action="store_true")
    ap.add_argument("--notes")
    a = ap.parse_args()
    if a.device_id and not a.confirm_single_tx:
        sys.exit("--device-id requires --confirm-single-tx (exactly one controlled TX was active)")

    d = Path(a.trial_dir)
    meta = json.loads((d / "meta.json").read_text())
    tid, mono0 = meta["trial_id"], meta["mono_start_ns"]
    utc0 = datetime.fromisoformat(meta["utc_start"])
    if meta.get("ntp_synchronized") != "yes":
        print("note: Pi clock was not NTP-synchronized; host_time_utc is approximate "
              "(alignment uses the monotonic clock and is unaffected)")
    q = Quality()
    rx_names = [n for n, s in meta["streams"].items() if s["kind"] == "rx"]
    uno_ev = parse_uno(d / "raw_UNO.log", q, mono0) if "UNO" in meta["streams"] else []

    all_rows, wins_by_rx, events_out = {}, {}, {}
    ble_names = [n for n, s in meta["streams"].items() if s["kind"] == "ble_rx"]

    for rid in rx_names + ble_names:
        if rid in ble_names:
            rows = parse_ble(d / f"raw_{rid}.log", rid, q)
            ids, sentinel, csi_labels = set(), 0, set()
        else:
            rows, ids, sentinel, csi_labels = parse_rx(d / f"raw_{rid}.log", rid, a, q, mono0)
        if ids and rid not in ids:
            sys.exit(f"stream {rid} announces RX id(s) {sorted(ids)}: cable/port mix-up")
        if sentinel and csi_labels:
            sys.exit(f"{rid}: sentinel rows and labelled CSI rows are mixed; global --device-id not allowed")
        if sentinel:
            q.warn(f"{rid}: {sentinel} CSI rows had no TX id; '{a.device_id}' assigned manually "
                   f"(experimenter confirmed exactly one controlled TX)")
        if q.unchecked[rid]:
            q.warn(f"{rid}: {q.unchecked[rid]} rows had no checksum; only structural checks applied")
        if not rows:
            q.warn(f"{rid}: no usable rows")
            continue
        nseg = split_segments(rows)
        if nseg > 1:
            q.warn(f"{rid}: receiver uptime reset {nseg - 1} time(s); segments handled separately")
        segs = []
        for sid in range(nseg):
            r = [x for x in rows if x["seg"] == sid]
            h = [(x["mono"] - mono0) / 1e6 for x in r]
            slope, icpt, res = fit_clock(h, [x["ts"] for x in r])
            p50, p95 = np.percentile(res, [50, 95])
            segs.append(dict(id=sid, a=slope, c=icpt, lo=h[0], hi=h[-1]))
            print(f"{rid} seg{sid}: {len(r)} rows over {(h[-1] - h[0]) / 1000:.0f} s, "
                  f"drift {slope * 1e6:+.0f} ppm, latency jitter p50/p95 {p50:.1f}/{p95:.1f} ms")

        echo = [(x["seg"], x["ts"], x["pose"], x["phase"]) for x in rows if x["kind"] == "EVT"]
        mapped = []
        for host_ms, pose, ph, payload in uno_ev:
            m = to_rx_ms(segs, host_ms)
            if m is None:
                q.warn(f"{rid}: event {pose} {ph} falls outside this receiver's data; skipped")
            else:
                mapped.append((m[0], m[1], pose, ph, payload))
        if mapped:
            diff = [pl - t for _, t, _, _, pl in mapped]
            print(f"{rid}: Uno payload minus host-mapped receiver time: median {statistics.median(diff):.0f} ms, "
                  f"spread {np.std(diff):.0f} ms")
        if echo:
            events = echo
            if mapped and len(mapped) == len(echo):
                dd = [e[1] - m[1] for e, m in zip(echo, mapped)]
                print(f"{rid}: echo vs host-mapped: median {statistics.median(dd):.0f} ms, "
                      f"max |diff| {max(abs(x) for x in dd):.0f} ms")
        else:
            events = [m[:4] for m in mapped]
        if not events:
            q.warn(f"{rid}: no pose events; every observation will have pose_id null")
        wins_by_rx[rid] = build_windows(events, rid, q)
        events_out[rid] = events
        all_rows[rid] = rows
    

    # ---- poses
    coords = {}
    if a.poses:
        for r in csv.DictReader(open(a.poses)):
            f = lambda k: float(r[k]) if r.get(k) else None
            coords[r["pose_id"]] = (f("x_m"), f("y_m"))
    pose_order = []
    for rid in all_rows:
        for w in wins_by_rx[rid]:
            if w[3] not in pose_order:
                pose_order.append(w[3])
        names = [w[3] for w in wins_by_rx[rid]]
        for p in set(names):
            if names.count(p) > 1:
                q.warn(f"{rid}: pose {p} has {names.count(p)} capture windows (appended trial?)")
    pose_recs = []
    for i, pid in enumerate(pose_order):
        cs = ce = None
        if len(all_rows) == 1:               # a single clock only
            w = next(w for w in wins_by_rx[next(iter(all_rows))] if w[3] == pid)
            cs, ce = w[1], w[2]
        x, y = coords.get(pid, (None, None))
        pose_recs.append(dict(trial_id=tid, pose_id=pid, pose_index=i, x_m=x, y_m=y,
                              capture_start_ms=cs, capture_end_ms=ce))

    # ---- observations
    obs, per_pose, matrix, chans, devs = [], Counter(), Counter(), set(), set()
    for rid, rows in all_rows.items():
        wins = defaultdict(list)
        for seg, lo, hi, pose in wins_by_rx[rid]:
            if hi - lo > 2 * a.guard_ms:
                wins[seg].append((lo + a.guard_ms, hi - a.guard_ms, pose))
        i = 0
        for x in rows:
            if x["kind"] == "EVT":
                continue
            pose = next((p for lo, hi, p in wins[x["seg"]] if lo <= x["ts"] <= hi), None)
            iso = (utc0 + timedelta(microseconds=(x["mono"] - mono0) / 1000)
                   ).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            obs.append({"trial_id": tid, "receiver_id": rid, "sample_index": i,
                        "device_id": x["dev"], "pose_id": pose, "device_time_ms": x["ts"],
                        "host_time_utc": iso, "rssi_dbm": float(x["rssi"]),
                        "channel": x["ch"], "csi_magnitudes": x["mags"]})
            i += 1
            chans.add(x["ch"])
            devs.add(x["dev"])
            if pose:
                per_pose[pose] += 1
                matrix[(pose, x["dev"])] += 1

    # ---- devices / truth (from the experimenter's file; never inferred from labels)
    kinds, truth = {}, []
    if a.devices:
        for r in csv.DictReader(open(a.devices)):
            kinds[r["device_id"]] = r.get("device_kind") or None
            if r.get("group_id"):
                truth.append(dict(trial_id=tid, device_id=r["device_id"], group_id=r["group_id"]))
        for dv in sorted(set(kinds) - devs):
            q.warn(f"device {dv} is in {a.devices} but was never observed")
        for dv in sorted(devs - set(kinds)):
            if not dv.startswith("BLE_"):
                q.warn(f"device {dv} was observed but is not in {a.devices}")
    dev_recs = [dict(trial_id=tid, device_id=dv, mac=None,
                     device_kind=kinds.get(dv) or ("ble_adv" if dv.startswith("BLE_") else None))
                for dv in sorted(devs | set(kinds))]

    # ---- coverage report (the "all devices at every stop" check)
    if matrix:
        import pandas as pd
        df = pd.Series(matrix).unstack(fill_value=0).reindex(
            index=pose_order, columns=sorted(devs), fill_value=0)
        print("\nobservations per pose x device:\n", df.to_string())
        for pose in pose_order:
            for dv in sorted(devs):
                if df.loc[pose, dv] < a.min_per_pose:
                    q.warn(f"{dv} has {int(df.loc[pose, dv])} packets at {pose} (< {a.min_per_pose})")

    tot, acc = sum(q.total.values()), sum(q.acc.values())
    if tot and (tot - acc) / tot > 0.02:
        q.warn(f"{100 * (tot - acc) / tot:.1f}% of data rows were rejected; check the serial link")
    if len(set(len(o["csi_magnitudes"]) for o in obs if o["csi_magnitudes"])) > 1:
        q.warn("CSI rows have more than one subcarrier count")

    # ---- trial
    wifi_chans = {c for c in chans if c <= 14}
    channel = None
    if len(wifi_chans) == 1:
        channel = next(iter(wifi_chans))
    elif len(wifi_chans) > 1:
        q.warn(f"multiple Wi-Fi channels observed {sorted(wifi_chans)}; Trial.channel left null")
    trial = dict(trial_id=tid, source="serial", channel=channel, notes=a.notes)

    quality = dict(trial_id=tid, source_file=",".join(f"raw_{n}.log" for n in meta["streams"]),
                   total_rows=tot, accepted_rows=acc, excluded_rows=tot - acc,
                   counts_by_reason=dict(q.reasons), per_pose_counts=dict(per_pose),
                   warnings=q.warnings)

    out = d / "canonical"
    out.mkdir(exist_ok=True)

    def dump(name, recs):
        with open(out / name, "w") as f:
            for r in recs:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")

    dump("trial.jsonl", [trial])
    dump("devices.jsonl", dev_recs)
    dump("poses.jsonl", pose_recs)
    dump("observations.jsonl", obs)
    dump("position_events.jsonl",
         [dict(trial_id=tid, receiver_id=rid, event_index=i, device_time_ms=t, pose_id=p, phase=ph)
          for rid, evs in events_out.items() for i, (_, t, p, ph) in enumerate(evs)])
    if truth:
        dump("truth.jsonl", truth)
    dump("capture_quality.jsonl", [quality])
    print(f"\n{len(obs)} observations, {len(pose_recs)} poses, {len(q.warnings)} warnings -> {out}")


if __name__ == "__main__":
    main()