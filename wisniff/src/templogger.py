#!/usr/bin/env python3
"""
templogger.py - laptop-side logger + walking cues for a hand-moved RX (no Pi, no encoders).
Writes meta.json, raw_RX1.log, raw_UNO.log (what canonicalize.py reads) and coverage_live.jsonl.

  python templogger.py --trial line01 --rx COM5 --poses poses.csv
      --expect ESP LAP1 LAP2 MOCK1 MOCK2 --ref ESP [--arrive-key]
  python canonicalize.py trials/<trial_id> --devices devices.csv --poses poses.csv --guard-ms 500
  python device_table.py trials/<trial_id>/canonical --expect ESP LAP1 LAP2 MOCK1 MOCK2 --ref ESP

--expect labels must equal the labels the RX firmware prints, and the device_ids in devices.csv.
"""
import argparse, collections, csv, json, queue, statistics, sys, threading, time
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import serial

try:
    import winsound
    def beep(freq, ms): winsound.Beep(freq, ms)
except ImportError:
    def beep(freq, ms): print("\a", end="", flush=True)

now = time.perf_counter_ns


class Live:
    """Per-window counters fed by the reader thread. Arrival-time based: live feedback only;
    canonicalize.py does the real packet-to-pose assignment."""
    def __init__(self, ref):
        self.lock, self.ref, self.on = threading.Lock(), ref, False
        self.counts, self.ref_rssi = collections.Counter(), []

    def start(self):
        with self.lock:
            self.counts, self.ref_rssi, self.on = collections.Counter(), [], True

    def stop(self):
        with self.lock:
            self.on = False

    def add(self, label, rssi):
        with self.lock:
            if self.on:
                self.counts[label] += 1
                if label == self.ref:
                    self.ref_rssi.append(rssi)

    def snapshot(self):
        with self.lock:
            return collections.Counter(self.counts), list(self.ref_rssi)


def parse_live(line):
    """-> (label, rssi) or None. Loose parse; checksums are verified later by canonicalize.py."""
    s = line.strip()
    if s[-3:-2] == "*":
        s = s[:-3]
    p = s.split(",")
    try:
        if p[0] == "CSI" and len(p) > 6:
            return p[5], int(p[2])
        if p[0] == "PKT" and len(p) == 5:
            return p[4], int(p[2])
    except ValueError:
        pass
    return None


def reader(ser, path, stop, count, live):
    n = 0
    with open(path, "wb") as f:
        while not stop.is_set():
            raw = ser.readline()
            if not raw:
                continue
            t = now()
            if not raw.endswith(b"\n"):
                raw += b"\n"
            f.write(b"%d\t" % t + raw)
            n += 1
            count[0] = n
            r = parse_live(raw.decode("ascii", errors="ignore"))
            if r:
                live.add(*r)
            if n % 50 == 0:
                f.flush()
        f.flush()


def wait(sec):
    end = now() + int(sec * 1e9)
    while now() < end:
        time.sleep(0.01)


def wait_key(keys):
    while True:                          # timeout keeps Ctrl+C working on Windows
        try:
            return keys.get(timeout=0.2)
        except queue.Empty:
            pass


def preflight(live, secs, need, min_packets, keys):
    print(f"\nPREFLIGHT ({secs:g} s): stay on the first mark with every device active")
    live.start()
    wait(secs)
    live.stop()
    counts, _ = live.snapshot()
    for l in sorted(set(counts) | set(need)):
        print(f"  {l:8s} {counts[l]:6d} packets  ({counts[l] / secs:5.1f}/s)")
    missing = [l for l in need if counts[l] < min_packets]
    if missing:
        print(f"MISSING or too sparse: {', '.join(missing)}  (device awake? MAC in the RX table? channel?)")
        print("Enter = continue anyway, Ctrl+C = abort")
    else:
        print("All expected devices heard. Enter = begin")
    while not keys.empty():
        keys.get_nowait()
    wait_key(keys)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trial", required=True)
    ap.add_argument("--rx", required=True, help="serial port of the RX, e.g. COM5")
    ap.add_argument("--baud", type=int, default=921600)
    ap.add_argument("--poses", required=True)
    ap.add_argument("--walk", type=float, default=8, help="seconds allowed per leg (timed mode)")
    ap.add_argument("--settle", type=float, default=2)
    ap.add_argument("--capture", type=float, default=11, help="10 s usable after a 0.5 s guard per edge")
    ap.add_argument("--arrive-key", action="store_true", help="Enter = on the mark, instead of a fixed leg time")
    ap.add_argument("--expect", nargs="*", default=[], help="labels that must be heard at every stop")
    ap.add_argument("--ref", default="ESP", help="steady reference sender")
    ap.add_argument("--ref-rate", type=float, default=100)
    ap.add_argument("--min-packets", type=int, default=10)
    ap.add_argument("--extend", type=float, default=2, help="seconds added when a stop is short")
    ap.add_argument("--max-extend", type=float, default=10, help="max total extension per stop (0 = never)")
    ap.add_argument("--drift-db", type=float, default=3.0)
    ap.add_argument("--preflight", type=float, default=20, help="seconds of device check first (0 = skip)")
    ap.add_argument("--tail", type=float, default=2, help="keep logging this long after the last stop")
    ap.add_argument("--out", default="trials")
    ap.add_argument("--mode", choices=("rssi", "csi", "fusion"), help="Analyze a completed walk")
    a = ap.parse_args()
    a.poses = str(Path(a.poses).expanduser().resolve())

    need = sorted(set(a.expect))
    poses = [r["pose_id"] for r in csv.DictReader(open(a.poses))]
    tid = f"{a.trial}_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    d = Path(a.out) / tid
    d.mkdir(parents=True)                # fails if it exists: runs are never merged

    ser = serial.Serial(a.rx, a.baud, timeout=0.5)
    time.sleep(2)                        # opening the port can reset the board; let it boot
    ser.reset_input_buffer()

    meta = {"trial_id": tid, "mono_start_ns": now(),
            "utc_start": datetime.now(timezone.utc).isoformat(), "ntp_synchronized": None,
            "clock": "perf_counter_ns", "completed": False, "config": vars(a),
            "streams": {"RX1": {"kind": "rx", "port": a.rx},
                        "UNO": {"kind": "uno", "port": "templogger.py"}}}
    (d / "meta.json").write_text(json.dumps(meta, indent=1))

    live, stop, count = Live(a.ref), threading.Event(), [0]
    rt = threading.Thread(target=reader, args=(ser, d / "raw_RX1.log", stop, count, live), daemon=True)
    rt.start()
    keys = queue.Queue()
    threading.Thread(target=lambda: [keys.put(1) for _ in sys.stdin], daemon=True).start()
    ev, cov = open(d / "raw_UNO.log", "wb"), open(d / "coverage_live.jsonl", "w")

    def log_event(pose, phase):          # stamped before the cue, so the log never lags the beep
        ev.write(b"%d\t# POSE_EVENT,%s,%s,0\n" % (now(), pose.encode(), phase.encode()))
        ev.flush()

    def cue(msg, freq, ms):
        print(f"[{(now() - meta['mono_start_ns']) / 1e9:6.1f}s] {msg}   (RX lines: {count[0]})", flush=True)
        beep(freq, ms)

    completed, summary = False, []
    try:
        print(f"{len(poses)} poses. Put the RX on {poses[0]} and press Enter.")
        wait_key(keys)
        if a.preflight > 0:
            preflight(live, a.preflight, need, a.min_packets, keys)
        for i, pid in enumerate(poses):
            if i > 0:
                log_event(poses[i - 1], "MOVE_START")
                cue(f"WALK to {pid}", 880, 120)
                while not keys.empty():
                    keys.get_nowait()
                if a.arrive_key:
                    wait_key(keys)
                else:
                    wait(a.walk)
                log_event(pid, "MOVE_END")
            log_event(pid, "SETTLE_START")
            cue(f"STOP at {pid}: stand still", 440, 300)
            wait(a.settle)
            log_event(pid, "CAPTURE_START")
            live.start()
            cue(f"CAPTURE {pid} ({a.capture:g} s)", 1320, 200)
            wait(a.capture)
            extra = 0.0
            while a.max_extend > 0 and extra < a.max_extend:
                counts, _ = live.snapshot()
                short = [l for l in need if counts[l] < a.min_packets]
                if not short:
                    break
                cue(f"{pid}: short on {', '.join(short)}, extending {a.extend:g} s", 1000, 150)
                wait(a.extend)
                extra += a.extend
            live.stop()
            log_event(pid, "CAPTURE_END")

            counts, ref_rssi = live.snapshot()
            dur, warn = a.capture + extra, []
            low = [f"{l}={counts[l]}" for l in need if counts[l] < a.min_packets]
            if low:
                warn.append(f"below {a.min_packets} packets: " + ", ".join(low))
            if a.ref in need and counts[a.ref] < 0.7 * a.ref_rate * dur:
                warn.append(f"{a.ref} rate low ({counts[a.ref]} in {dur:g} s)")
            if len(ref_rssi) >= 20:
                h = len(ref_rssi) // 2
                dr = statistics.median(ref_rssi[h:]) - statistics.median(ref_rssi[:h])
                if abs(dr) > a.drift_db:
                    warn.append(f"{a.ref} RSSI drifted {dr:+.1f} dB (moving?)")
            rec = {"pose": pid, "capture_s": dur, "extended_s": extra,
                   "counts": dict(counts), "warnings": warn}
            cov.write(json.dumps(rec) + "\n")
            cov.flush()
            summary.append(rec)
            print("   " + "  ".join(f"{l}={counts[l]}" for l in sorted(set(counts) | set(need))))
            if warn:
                print("   WARNING: " + "; ".join(warn))
            cue(f"{pid} " + ("CHECK" if warn else "ok"), 300 if warn else 660, 400 if warn else 120)
        wait(a.tail)
        completed = True
        print("finished")
    except KeyboardInterrupt:
        print("aborted - the trial so far is on disk, marked completed=false")
    finally:
        live.stop()
        stop.set()
        rt.join(timeout=2)
        ev.close()
        cov.close()
        ser.close()
        meta["completed"], meta["mono_end_ns"] = completed, now()
        (d / "meta.json").write_text(json.dumps(meta, indent=1))
        flagged = [s["pose"] for s in summary if s["warnings"]]
        print(f"saved to {d}\nstops with warnings: {flagged or 'none'}", flush=True)

    if completed and a.mode:
        runner = Path(__file__).resolve().parents[2] / "implementation" / "run_inference.py"
        subprocess.run([sys.executable, str(runner), str(d.resolve()), "--mode", a.mode], check=True)


if __name__ == "__main__":
    main()
