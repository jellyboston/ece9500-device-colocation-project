import sys
import json
import numpy as np
import pandas as pd
from pathlib import Path

def load_jsonl(path):
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return pd.DataFrame(records)

def assign_poses_if_needed(obs_df, trial_dir):
    # If pose_id is already populated for a substantial portion of rows, use it directly
    if "pose_id" in obs_df.columns and obs_df["pose_id"].notna().any():
        df = obs_df[obs_df["pose_id"].notna()].copy()
        df["pose_id"] = df["pose_id"].astype(str)
        return df

    poses_path = trial_dir / "poses.jsonl"
    if not poses_path.exists():
        raise FileNotFoundError(f"pose_id is null in observations and {poses_path} was not found.")

    poses_df = load_jsonl(poses_path)
    obs_df = obs_df.copy()
    obs_df["pose_id"] = None

    for _, row in poses_df.iterrows():
        t0, t1 = row["capture_start_ms"], row["capture_end_ms"]
        mask = (obs_df["device_time_ms"] >= t0) & (obs_df["device_time_ms"] <= t1)
        obs_df.loc[mask, "pose_id"] = str(row["pose_id"])

    return obs_df[obs_df["pose_id"].notna()].copy()

def analyze_trial(obs_path):
    obs_path = Path(obs_path)
    trial_dir = obs_path.parent
    print(f"\n==================== {trial_dir.name}/{obs_path.name} ====================")

    obs_df = load_jsonl(obs_path)
    df = assign_poses_if_needed(obs_df, trial_dir)

    if df.empty:
        print("No observations matched any pose window.")
        return

    # 1. Within-Pose RSSI Spread (only cells with >= 10 packets, matching graph rule)
    stats = []
    for (dev, pose), g in df.groupby(["device_id", "pose_id"]):
        if len(g) < 10:
            continue
        rssi = g["rssi_dbm"].dropna().to_numpy(dtype=float)
        std = np.std(rssi, ddof=1)
        iqr = np.percentile(rssi, 75) - np.percentile(rssi, 25)
        p90_10 = np.percentile(rssi, 90) - np.percentile(rssi, 10)

        # 1-second active bin occupancy using host_time_utc (or device_time_ms fallback)
        if "host_time_utc" in g.columns and g["host_time_utc"].notna().all():
            t_sec = pd.to_datetime(g["host_time_utc"]).astype("int64") / 1e9
        else:
            t_sec = g["device_time_ms"].to_numpy(dtype=float) / 1e3

        dur_s = max(1.0, float(t_sec.max() - t_sec.min()))
        rel_sec = np.floor(t_sec - t_sec.min()).astype(int)
        active_1s_pct = (len(set(rel_sec)) / max(1, int(round(dur_s)))) * 100

        stats.append({
            "device": dev,
            "pose": pose,
            "n": len(g),
            "std_db": std,
            "iqr_db": iqr,
            "p90_10_db": p90_10,
            "active_1s_pct": active_1s_pct
        })

    if not stats:
        print("No valid device-pose cells found (>= 10 packets).")
        return

    res = pd.DataFrame(stats)
    print("\n=== WITHIN-POSE RSSI SPREAD (dB) [Cells >= 10 pkts] ===")
    summary = res.groupby("device").agg(
        valid_poses=("pose", "count"),
        median_std_db=("std_db", "median"),
        median_iqr_db=("iqr_db", "median"),
        median_p90_10_db=("p90_10_db", "median"),
        median_active_1s_pct=("active_1s_pct", "median")
    )
    print(summary.round(2).to_string())

    # 2. Within-Pose CSI Subcarrier Spread (where csi_magnitudes is present)
    csi_df = df[df["csi_magnitudes"].notna()].copy()
    if not csi_df.empty:
        print("\n=== WITHIN-POSE CSI AMPLITUDE SPREAD ===")
        csi_stats = []
        for (dev, pose), g in csi_df.groupby(["device_id", "pose_id"]):
            if len(g) < 10:
                continue
            mat = np.vstack(g["csi_magnitudes"].to_numpy())  # shape: (N_pkts, 52)
            sc_std = np.mean(np.std(mat, axis=0, ddof=1))
            sc_cv = np.mean(np.std(mat, axis=0, ddof=1) / (np.mean(mat, axis=0) + 1e-6)) * 100
            csi_stats.append({"device": dev, "pose": pose, "sc_std": sc_std, "sc_cv": sc_cv})

        if csi_stats:
            cdf = pd.DataFrame(csi_stats)
            csi_summary = cdf.groupby("device").agg(
                valid_poses=("pose", "count"),
                median_sc_std=("sc_std", "median"),
                median_sc_cv_pct=("sc_cv", "median")
            )
            print(csi_summary.round(2).to_string())

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python analyze_spread.py <path/to/observation.jsonl> [path/to/observation2.jsonl ...]")
        sys.exit(1)

    for arg in sys.argv[1:]:
        p = Path(arg)
        if p.is_dir():
            # Check for observation.jsonl or observations.jsonl inside directory
            for name in ("observation.jsonl", "observations.jsonl"):
                if (p / name).exists():
                    analyze_trial(p / name)
                    break
        else:
            analyze_trial(p)
