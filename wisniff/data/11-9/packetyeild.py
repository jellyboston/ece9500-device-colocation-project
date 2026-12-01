#!/usr/bin/env python3
"""
packet_rate_study.py - how often does each device show up, and how long must the
robot dwell at a pose to collect enough packets from it?

  python packetyeild.py merged_sensor_data.csv --expect ESP LAP1 LAP2 MOCK1 MOCK2
"""
import argparse, re
from collections import Counter
import numpy as np
import pandas as pd

N_SC = 52
WINDOWS_S = [0.25, 0.5, 1, 2, 3, 5, 10]    # candidate dwell times
STEP_MS = 100                              # sliding-window step
LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,15}$")


# ---------------------------------------------------------------- loading
def parse_line(line):
    """-> ((ts, rssi, label), None) or (None, reason). Strict: corrupt lines are rejected."""
    p = line.strip().split(",")
    if p[0] == "UNO":
        return None, "uno"
    o = 1 if p[0] == "ESP32" else 0
    if len(p) <= o:
        return None, "bad_fields"
    kind = p[o]
    try:
        if kind == "CSI":
            if len(p) != o + 6 + N_SC:
                return None, "bad_fields"
            ts, rssi, ch, n = int(p[o + 1]), int(p[o + 2]), int(p[o + 3]), int(p[o + 4])
            label = p[o + 5]
            if n != N_SC:
                return None, "bad_fields"
            mags = [int(x) for x in p[o + 6:]]
            if min(mags) < 0 or max(mags) > 255:
                return None, "bad_value"
        elif kind == "PKT":
            if len(p) != o + 5:
                return None, "bad_fields"
            ts, rssi, ch = int(p[o + 1]), int(p[o + 2]), int(p[o + 3])
            label = p[o + 4]
        else:
            return None, "other"                   # comments, blanks, etc.
    except ValueError:
        return None, "bad_value"
    if not (-110 <= rssi <= 0) or not (1 <= ch <= 14) or ts < 0:
        return None, "bad_value"
    if not LABEL_RE.match(label):
        return None, "bad_label"
    return (ts, rssi, label), None


def load(path):
    lines = open(path, "rb").read().split(b"\n")
    rows, rej, nul_at = [], Counter(), []
    for i, b in enumerate(lines, 1):
        if not b.strip(b" \r\t"):
            continue
        if b"\x00" in b:
            rej["nul_bytes"] += 1
            nul_at.append(i)
            continue
        res, why = parse_line(b.decode("utf-8", errors="replace"))
        if res is None:
            if why not in ("uno", "other"):
                rej[why] += 1
        else:
            rows.append(res)
    if nul_at:
        tail = nul_at[0] > 0.98 * len(lines)
        print(f"NUL bytes on {len(nul_at)} line(s) (first {nul_at[0]}, last {nul_at[-1]} of {len(lines)}): "
              + ("all at the very end -> looks like an unclean power-off"
                 if tail else "scattered -> serial line noise or ESP32 reboot garbage"))
    return pd.DataFrame(rows, columns=["ts", "rssi", "label"]), rej


def drop_ts_outliers(df, win=21, tol_ms=5000):
    """Rows whose timestamp is far from the rolling median of their neighbours (e.g. a
    dropped digit). A median over 21 rows is a majority vote, so real reboots survive."""
    med = df.ts.rolling(win, center=True, min_periods=1).median()
    bad = (df.ts - med).abs() > tol_ms
    return df[~bad].reset_index(drop=True), int(bad.sum())


def add_segments(df, min_s):
    """A big backwards jump in ts means the RX rebooted (millis() restarted)."""
    reset = np.r_[False, np.diff(df.ts.to_numpy()) < -1000]
    df["seg"] = np.cumsum(reset)
    span = df.groupby("seg").ts.agg(lambda s: (s.max() - s.min()) / 1000)
    keep = span[span >= min_s].index
    print(f"{len(span)} continuous segment(s); keeping {len(keep)} of >= {min_s:g} s "
          f"({span[keep].sum():.0f} s total)")
    return df[df.seg.isin(keep)].copy()


# ---------------------------------------------------------------- analysis
def window_counts(t, lo, hi, D_ms):
    """Packets inside [s, s+D) for window starts s sliding across [lo, hi]."""
    starts = np.arange(lo, hi - D_ms, STEP_MS)
    if len(starts) == 0:
        return np.array([], int)
    return np.searchsorted(t, starts + D_ms) - np.searchsorted(t, starts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--need", type=int, default=10, help="packets wanted per pose per device")
    ap.add_argument("--conf", type=float, default=0.9, help="required P(window has >= need packets)")
    ap.add_argument("--min-seg", type=float, default=10, help="drop segments shorter than this (s)")
    ap.add_argument("--min-packets", type=int, default=50,
                    help="labels with fewer valid rows are treated as corruption")
    ap.add_argument("--ts-tol", type=float, default=5000, help="timestamp outlier tolerance (ms)")
    ap.add_argument("--segment-wide", action="store_true",
                    help="measure over the whole segment instead of each device's own first..last span")
    ap.add_argument("--raster-s", type=float, default=30)
    ap.add_argument("--expect", nargs="*", default=[], help="labels that should appear")
    ap.add_argument("--out", default="packet_rate")
    a = ap.parse_args()

    df, rej = load(a.csv)
    total = len(df) + sum(rej.values())
    print(f"{len(df)} valid rows of {total} data lines; rejected: {dict(rej) or 'none'}")
    if df.empty:
        raise SystemExit("no valid CSI/PKT rows found")

    df, n_out = drop_ts_outliers(df, tol_ms=a.ts_tol)
    if n_out:
        print(f"dropped {n_out} row(s) with outlier timestamps")

    counts = df.label.value_counts()
    small = counts[counts < a.min_packets]
    if len(small):
        print(f"ignoring labels with < {a.min_packets} rows (likely corruption): {small.to_dict()}")
    df = df[df.label.isin(counts[counts >= a.min_packets].index)].copy()

    df = add_segments(df, a.min_seg)
    if df.empty:
        raise SystemExit("no segment long enough")

    labels = sorted(df.label.unique())
    for l in a.expect:
        if l not in labels:
            print(f"NOT SEEN: {l}")

    gaps = {l: [] for l in labels}
    cnt = {l: {D: [] for D in WINDOWS_S} for l in labels}
    bins1 = {l: [] for l in labels}
    span_s = {l: 0.0 for l in labels}
    cov = []

    for sid, g in df.groupby("seg"):
        t0, t1 = g.ts.min(), g.ts.max()
        for l, gl in g.groupby("label"):
            t = np.sort(gl.ts.to_numpy())
            lo, hi = (t0, t1) if a.segment_wide else (t[0], t[-1])
            cov.append(dict(seg=sid, label=l, packets=len(t), seg_s=(t1 - t0) / 1000,
                            first_s=(t[0] - t0) / 1000, last_s=(t[-1] - t0) / 1000,
                            active_s=(t[-1] - t[0]) / 1000))
            if hi - lo < 1000:
                continue
            span_s[l] += (hi - lo) / 1000
            gaps[l].append(np.diff(t))
            for D in WINDOWS_S:
                cnt[l][D].append(window_counts(t, lo, hi, D * 1000))
            edges = np.arange(lo, hi + 1, 1000)
            if len(edges) > 2:
                bins1[l].append(np.histogram(t, edges)[0])

    pd.set_option("display.width", 220)
    print("\n=== coverage: when was each device heard within each segment? ===")
    print(pd.DataFrame(cov).round(1).to_string(index=False))

    # ---- per-device summary
    rows = []
    for l in labels:
        gl = np.concatenate(gaps[l]) if gaps[l] else np.array([])
        n = int((df.label == l).sum())
        r = df[df.label == l].rssi
        mu, sd = (gl.mean(), gl.std()) if len(gl) else (np.nan, np.nan)
        b1 = np.concatenate(bins1[l]) if bins1[l] else np.array([])
        rows.append(dict(
            label=l, packets=n, active_s=span_s[l],
            rate_hz=n / span_s[l] if span_s[l] else np.nan,
            gap_med_ms=np.median(gl) if len(gl) else np.nan,
            gap_p90_ms=np.percentile(gl, 90) if len(gl) else np.nan,
            gap_p99_ms=np.percentile(gl, 99) if len(gl) else np.nan,
            gap_max_ms=gl.max() if len(gl) else np.nan,
            same_ms_frac=(gl == 0).mean() if len(gl) else np.nan,
            burstiness=(sd - mu) / (sd + mu) if len(gl) and sd + mu > 0 else np.nan,
            fano_1s=b1.var() / b1.mean() if len(b1) and b1.mean() > 0 else np.nan,
            idle_gt1s=gl[gl > 1000].sum() / (span_s[l] * 1000) if span_s[l] else np.nan,
            rssi_med=r.median(), rssi_std=r.std()))
    summ = pd.DataFrame(rows).set_index("label")
    print("\n=== per-device summary ===")
    print(summ.round(3).to_string())

    # ---- dwell table
    P = pd.DataFrame(index=labels, columns=WINDOWS_S, dtype=float)
    for l in labels:
        for D in WINDOWS_S:
            c = np.concatenate(cnt[l][D]) if cnt[l][D] else np.array([])
            P.loc[l, D] = (c >= a.need).mean() if len(c) else np.nan
    print(f"\n=== P(>= {a.need} packets in a dwell of D seconds) ===")
    print(P.round(2).to_string())

    print(f"\n=== shortest dwell with P >= {a.conf:g} ===")
    for l in labels:
        ok = [D for D in WINDOWS_S if P.loc[l, D] >= a.conf]
        print(f"{l:8s} {('%g s' % ok[0]) if ok else '> %g s' % WINDOWS_S[-1]}")

    summ.to_csv(a.out + "_summary.csv")
    P.to_csv(a.out + "_dwell.csv")
    pd.DataFrame(cov).to_csv(a.out + "_coverage.csv", index=False)

    # ---- plots
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 3, figsize=(17, 4.5))

    seg = df.groupby("seg").ts.agg(lambda s: s.max() - s.min()).idxmax()
    g = df[df.seg == seg]
    t0 = g.ts.min()
    for i, l in enumerate(labels):
        x = (g[g.label == l].ts.to_numpy() - t0) / 1000
        ax[0].eventplot(x[x <= a.raster_s], lineoffsets=i, linelengths=0.8)
    ax[0].set_yticks(range(len(labels)), labels)
    ax[0].set_xlabel("time in longest segment (s)")
    ax[0].set_title("packet arrivals")

    bins = np.logspace(0, 4.5, 40)
    for l in labels:
        gl = np.concatenate(gaps[l]) if gaps[l] else np.array([])
        gl = gl[gl > 0]
        if len(gl):
            ax[1].hist(gl, bins=bins, histtype="step", label=l)
    ax[1].set_xscale("log")
    ax[1].set_yscale("log")
    ax[1].set_xlabel("inter-arrival gap (ms)")
    ax[1].set_title("gap distribution")
    ax[1].legend()

    for l in labels:
        ax[2].plot(WINDOWS_S, P.loc[l], marker="o", label=l)
    ax[2].axhline(a.conf, ls="--", c="gray")
    ax[2].set_xscale("log")
    ax[2].set_xlabel("dwell time D (s)")
    ax[2].set_ylabel(f"P(>= {a.need} packets)")
    ax[2].set_title("dwell needed")
    ax[2].legend()

    plt.tight_layout()
    plt.savefig(a.out + ".png", dpi=150)
    print("saved", a.out + ".png")


if __name__ == "__main__":
    main()