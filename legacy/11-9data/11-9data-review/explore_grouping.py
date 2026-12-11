"""Exploratory shared-time RSSI correlations; does not create poses or truth."""
import csv
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
spec = importlib.util.spec_from_file_location("capture_audit", HERE / "audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

DEVICES = ["LAP1", "ESP", "MOCK1", "MOCK2"]
PAIRS = [(DEVICES[i], DEVICES[j]) for i in range(4) for j in range(i + 1, 4)]


def load(name):
    rows = []
    with (ROOT / "11-9data" / name).open(newline="", errors="replace") as stream:
        for line, raw in enumerate(csv.reader(stream), 1):
            try:
                time, rssi, channel, device = audit.parse_rf(raw)
            except ValueError:
                continue
            if device in DEVICES:
                rows.append(dict(line=line, time=time, rssi=rssi, device=device))
    return pd.DataFrame(rows)


def common_medians(df, width_ms):
    grouped = df.assign(bin=df.time // width_ms).groupby(["bin", "device"]).rssi
    medians = grouped.median().unstack().reindex(columns=DEVICES)
    counts = grouped.count().unstack().reindex(columns=DEVICES)
    return medians.where(counts >= 3).dropna()


def main():
    raw0, raw1, raw2 = [load(name) for name in (
        "merged_sensor_data.csv", "merged_sensor_data1.csv", "merged_sensor_data2.csv")]
    boundaries = raw1.loc[raw1.time.diff().gt(1000), "line"].tolist()
    if len(boundaries) != 1:
        raise ValueError("Expected one known gap separating the two confirmed data1 runs")
    boundary = boundaries[0]
    scopes = {
        "Unnumbered file (mixed trials; boundaries unknown)": raw0,
        "data1 first run": raw1[raw1.line < boundary],
        "data1 second run": raw1[raw1.line >= boundary],
        "data2": raw2,
    }
    results = []
    for scope, df in scopes.items():
        for width in (1000, 2000, 5000):
            shared = common_medians(df, width)
            record = dict(scope=scope, bin_seconds=width // 1000, common_bins=len(shared), correlations={})
            if len(shared) >= 3:
                corr = shared.corr()
                record["correlations"] = {f"{a}/{b}": float(corr.loc[a, b]) for a, b in PAIRS}
                assert np.isfinite(list(record["correlations"].values())).all()
            results.append(record)
    (HERE / "grouping_correlations.json").write_text(json.dumps(results, indent=2) + "\n")

    fig, axes = plt.subplots(2, 1, figsize=(11, 7), constrained_layout=True)
    for ax, (scope, df) in zip(axes, list(scopes.items())[:2]):
        shared = common_medians(df, 1000)
        centered = shared - shared.mean()
        centered = centered.reindex(range(int(shared.index.min()), int(shared.index.max()) + 1))
        for device in DEVICES:
            ax.plot(centered.index - centered.index.min(), centered[device], ".-",
                    label=device, color=audit.COLORS[device], linewidth=1)
        ax.set(title=f"{scope}: {len(shared)} shared one-second bins",
               xlabel="ESP seconds from first shared bin; gaps are unobserved",
               ylabel="RSSI minus device mean (dB)")
        ax.grid(alpha=.2); ax.legend(ncols=4)
    fig.suptitle("Exploratory RF trends: no verified stop windows; LAP2 excluded")
    fig.savefig(HERE / "exploratory_grouping.png", dpi=150)
    plt.close(fig)

    text = ["# Exploratory grouping — research update", "",
            "LAP2 is excluded following the experimenter's clarification. Target labels are LAP1, ESP, MOCK1, MOCK2. Physical pairing remains unverified. No ground-truth labels or poses were created.", "",
            "Method: reparse intact original RF rows; use receiver-clock bins anchored to uptime zero; take median RSSI per device per bin; require at least three packets for every device and use only bins containing all four. Compare Pearson correlations on the same shared bins. Widths of one, two and five seconds are sensitivity checks, not different robot positions. This is exploratory Pearson analysis, not a run of the position-based graph inference pipeline.", "",
            "data1 is split at its known 378.779-second RF gap into the two runs confirmed by the experimenter. The unnumbered file contains multiple appended trials with unknown boundaries; its pooled results cannot establish repeatability. Neither data1's second run nor data2 contains LAP1, so they cannot test a complete four-device partition.", "",
            "| Scope | Bin seconds | Shared bins | LAP1/ESP | LAP1/MOCK1 | LAP1/MOCK2 | ESP/MOCK1 | ESP/MOCK2 | MOCK1/MOCK2 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in results:
        values = [f"{r['correlations'][f'{a}/{b}']:+.2f}" if r["correlations"] else "—" for a, b in PAIRS]
        text.append(f"| {r['scope']} | {r['bin_seconds']} | {r['common_bins']} | " + " | ".join(values) + " |")
    text.extend(["", "## Interpretation", "",
                 "Positive correlations indicate shared rises and falls; negative correlations indicate opposing changes. Neither proves physical pairing. Small bin counts, sparse LAP1 traffic, time autocorrelation, and unknown motion/trial boundaries limit interpretation; no independent-sample confidence claim is made.", "",
                 "In data1's first run, LAP1/ESP is +0.65 across nine shared one-second bins, +0.35 across ten two-second bins, and -0.45 across six five-second bins. Its putative complementary pair MOCK1/MOCK2 is -0.07, +0.14, and +0.62 respectively. Thus the two-pair explanation is not stable under averaging. None of the three possible two-pair partitions has both correlations positive at the one-second setting in either eligible scope. These checks do not establish a reliable four-device grouping.", "",
                 "## Suggested research-update wording", "",
                 "> We collected RSSI from four target device labels using one mobile receiver. Preliminary analysis found partial co-fluctuation, including a possible LAP1–ESP association, but the association was sensitive to temporal averaging and a complete two-group partition was not established. Physical transmitter assignments and receiver/robot time alignment remain unverified. Results are exploratory; no ground-truth grouping accuracy or F1 is reported.", "",
                 "If a pairing is illustrated, label it an unverified hypothesis. Do not select physical truth from the same RSSI used for inference or force two pairs to match the expected layout. Recover independent device assignments when possible; otherwise validate on a future labeled capture.", "",
                 "Reproduce from the repository root: `implementation/.venv/bin/python legacy/11-9data/11-9data-review/explore_grouping.py`. Original captures and application code were unchanged."])
    (HERE / "exploratory_grouping.md").write_text("\n".join(text) + "\n")
    print("Saved exploratory_grouping.md, grouping_correlations.json, exploratory_grouping.png")


if __name__ == "__main__":
    main()
