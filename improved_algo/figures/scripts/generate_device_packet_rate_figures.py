#!/usr/bin/env python3
"""Publication figures rendered only from device-packet-rate-analysis CSVs."""
from __future__ import annotations
import csv
import shutil
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / "final-evaluation/device-packet-rate-analysis"
OUTS = (RESULTS / "figures", Path(__file__).resolve().parents[1] / "device_packet_rate_analysis")
METHOD_COLORS = {"original_rssi_rwr":"#4C78A8", "original_pearson":"#7F7F7F", "frozen_pearson_complete":"#2A9D55", "calibrated_direct_three_layer":"#9C6ADE", "full_tone_heterogeneous_rwr":"#E76F51", "reduced_csi_heterogeneous_rwr":"#007C91"}
METHOD_LABELS = {"original_rssi_rwr":"RSSI RWwR", "original_pearson":"Pearson", "frozen_pearson_complete":"Frozen Pearson", "calibrated_direct_three_layer":"Direct fusion", "full_tone_heterogeneous_rwr":"Full-tone hRWR", "reduced_csi_heterogeneous_rwr":"Reduced hRWR"}
OUTCOME_COLORS = {"TP":"#2A9D55", "FP":"#D1495B", "FN":"#F4A261", "TN":"#4C78A8"}

def read(name):
    with (RESULTS / name).open() as f: return list(csv.DictReader(f))
def f(row, key):
    value = row.get(key); return np.nan if value in (None, "", "None") else float(value)
def style(ax, zero=False, ylim=None):
    ax.set_facecolor("white"); ax.grid(axis="y", color="#D8D8D8", linewidth=.65); ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False); ax.spines["left"].set_color("#444"); ax.spines["bottom"].set_color("#444")
    ax.tick_params(labelsize=8)
    if zero: ax.axhline(0, color="#333", linewidth=.9, zorder=2)
    if ylim is not None: ax.set_ylim(*ylim)
def save(fig, name):
    for directory in OUTS:
        directory.mkdir(parents=True, exist_ok=True)
        for extension, opts in (("png", {"dpi":300}), ("pdf", {}), ("svg", {})):
            fig.savefig(directory / f"{name}.{extension}", bbox_inches="tight", facecolor="white", **opts)
    plt.close(fig)
def annotate(ax, bars, digits=2):
    for bar in bars:
        h = bar.get_height(); offset, va = (3, "bottom") if h >= 0 else (-3, "top")
        ax.annotate(f"{h:.{digits}f}", (bar.get_x()+bar.get_width()/2, h), xytext=(0,offset), textcoords="offset points", ha="center", va=va, fontsize=6.5)
def group(rows, *keys):
    output = defaultdict(list)
    for row in rows: output[tuple(row[k] for k in keys)].append(row)
    return output

def main():
    plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":9, "legend.frameon":False, "axes.titleweight":"semibold"})
    packets = read("per-device-packet-statistics.csv"); perf = read("per-device-grouping-metrics.csv"); pairs = read("per-pair-measurement-imbalance.csv"); csi = read("csi-iqr-packet-support.csv"); crowd = read("recording-packet-and-crowd-summary.csv"); distance = read("distance-grouping-metrics.csv")
    # 1. Per-device observed reception rate, means and across-recording SD.
    cohorts = [("dec7_development", "Dec. 7 development"), ("dec11_verified", "Dec. 11 verified stops")]
    fig, axes = plt.subplots(1, 2, figsize=(8.3, 3.8), constrained_layout=True)
    rate_ylim = 1.2 * max(f(r, "mean_packets_per_s") for r in packets)
    for ax, (cohort, title) in zip(axes, cohorts):
        grouped = group([r for r in packets if r["cohort"] == cohort], "device")
        device_keys = sorted(grouped); devices = [key[0] for key in device_keys]; means = [np.mean([f(r,"mean_packets_per_s") for r in grouped[d]]) for d in device_keys]; sd = [np.std([f(r,"mean_packets_per_s") for r in grouped[d]]) for d in device_keys]
        bars = ax.bar(range(len(devices)), means, yerr=sd, capsize=3, color="#4C78A8", edgecolor="none", zorder=3); annotate(ax,bars)
        ax.set(title=title, xticks=range(len(devices)), xticklabels=devices, ylabel="Observed packets / s", ylim=(0, rate_ylim)); ax.tick_params(axis="x", rotation=35, labelsize=7); style(ax)
    fig.suptitle("Figure 1. Observed packet reception rate by device", fontsize=12, fontweight="bold"); save(fig,"figure1_packet_rate_by_device")
    # 2. Category distribution and Dec. 7/Dec. 11 comparison, logarithmic rate scale.
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 3.8), constrained_layout=True)
    categories = sorted({r["device_type"] for r in packets})
    values = [[max(f(r,"mean_packets_per_s"), .01) for r in packets if r["device_type"] == category] for category in categories]
    axes[0].boxplot(values, tick_labels=categories, patch_artist=True, boxprops={"facecolor":"#A8C5E5"}, medianprops={"color":"#222"})
    for i, vals in enumerate(values): axes[0].scatter(np.full(len(vals),i+1),vals,color="#4C78A8",s=14,zorder=3)
    axes[0].set(title="By documented / ID-label category", ylabel="Observed packets / s (log scale)", yscale="log"); axes[0].tick_params(axis="x",rotation=20,labelsize=7); style(axes[0])
    compare = [("dec7_development", "Dec. 7", "#4C78A8"), ("dec11_verified", "Dec. 11 verified", "#E76F51")]
    values = [[max(f(r,"mean_packets_per_s"),.01) for r in packets if r["cohort"] == cohort] for cohort,_,_ in compare]
    boxes = axes[1].boxplot(values, tick_labels=[label for _,label,_ in compare], patch_artist=True, medianprops={"color":"#222"})
    for patch,(_,_,color) in zip(boxes["boxes"],compare): patch.set_facecolor(color); patch.set_alpha(.65)
    for i,(vals,(_,_,color)) in enumerate(zip(values,compare)): axes[1].scatter(np.full(len(vals),i+1),vals,color=color,s=14,zorder=3)
    axes[1].set(title="Development versus external-in-protocol", ylabel="Observed packets / s (log scale)", yscale="log"); style(axes[1])
    fig.suptitle("Figure 2. Packet-rate distributions include zero-packet seconds", fontsize=12, fontweight="bold"); save(fig,"figure2_packet_rate_distributions")
    # 3. Per-device grouping relation: all fixed principal algorithms, observational only.
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), constrained_layout=True)
    joined = {(r["cohort"],r["trial"],r["device"]):r for r in packets}
    selected = [r for r in perf if r["cohort"] in {"dec7_development","dec11_verified"}]
    for method in METHOD_COLORS:
        rows = [r for r in selected if r["method"] == method]; color = METHOD_COLORS[method]
        rate = [f(joined[r["cohort"],r["trial"],r["device"]],"mean_packets_per_s") for r in rows]; b3 = [f(r,"b_cubed_f1") for r in rows]; recall=[f(r,"recall") for r in rows]; rssi=[f(joined[r["cohort"],r["trial"],r["device"]],"mean_rssi_dbm") for r in rows]
        axes[0].scatter(rate,b3,s=17,color=color,label=METHOD_LABELS[method],alpha=.75); axes[1].scatter(rate,recall,s=17,color=color,alpha=.75); axes[2].scatter(rssi,b3,s=17,color=color,alpha=.75)
    for ax,title,xlabel,ylabel in zip(axes,["Packet rate and B³ F1","Packet rate and association recall","RSSI and B³ F1"],["Observed packets / s (log scale)","Observed packets / s (log scale)","Mean RSSI (dBm)"],["Per-device B³ F1","Per-device association recall","Per-device B³ F1"]): ax.set(title=title,xlabel=xlabel,ylabel=ylabel,ylim=(0,1)); style(ax)
    axes[0].set_xscale("log");axes[1].set_xscale("log"); handles,labels=axes[0].get_legend_handles_labels();fig.legend(handles,labels,ncol=3,fontsize=6.5,loc="lower center",bbox_to_anchor=(.5,-.10))
    fig.suptitle("Figure 3. Observability relationships are descriptive and dependent",fontsize=12,fontweight="bold");save(fig,"figure3_observability_vs_grouping")
    # 4. Pairwise imbalance across TP/FP/FN/TN for frozen baselines.
    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.8), constrained_layout=True)
    for ax,method in zip(axes,["frozen_pearson_complete","reduced_csi_heterogeneous_rwr"]):
        lists = [[max(f(r,"packet_rate_ratio"),1) for r in pairs if r["method"] == method and r["outcome"] == outcome] for outcome in ("TP","FP","FN","TN")]
        boxes=ax.boxplot(lists,tick_labels=["TP","FP","FN","TN"],patch_artist=True,medianprops={"color":"#222"})
        for patch,outcome in zip(boxes["boxes"],("TP","FP","FN","TN")): patch.set_facecolor(OUTCOME_COLORS[outcome]);patch.set_alpha(.70)
        ax.set(title=METHOD_LABELS[method],ylabel="Packet-rate ratio (log scale)",yscale="log");style(ax)
    fig.suptitle("Figure 4. Pairwise packet-rate imbalance by decision outcome",fontsize=12,fontweight="bold");save(fig,"figure4_pair_rate_imbalance")
    # 5. CSI support and IQR similarity (each dot is a dependent pair).
    fig, axes=plt.subplots(1,2,figsize=(9.4,3.8),sharey=True,constrained_layout=True)
    for ax,(cohort,title) in zip(axes,[("dec7_development","Dec. 7 development"),("dec11_verified","Dec. 11 verified stops")]):
        rows=[r for r in csi if r["cohort"]==cohort]
        for truth,color,label in (("1","#2A9D55","Colocated"),("0","#D1495B","Not colocated")):
            vals=[r for r in rows if r["truth_colocated"]==truth];ax.scatter([f(r,"mean_shared_valid_csi_packets")+.5 for r in vals],[f(r,"csi_iqr_similarity") for r in vals],s=20,color=color,label=label,alpha=.75)
        ax.set(title=title,xlabel="Mean shared valid CSI packets + 0.5 (log scale)",xscale="log",ylabel="CSI-IQR similarity",ylim=(0,1));style(ax)
    axes[0].legend(fontsize=7,loc="lower right");fig.suptitle("Figure 5. CSI-IQR similarity versus packet support",fontsize=12,fontweight="bold");save(fig,"figure5_csi_iqr_support")
    # 6. Packet availability and population-count error, fixed outputs only.
    fig, axes=plt.subplots(1,2,figsize=(9.4,3.8),constrained_layout=True)
    rows=[r for r in crowd if r["cohort"] in {"dec7_development","dec11_verified"}]
    for method in METHOD_COLORS:
        vals=[r for r in rows if r["method"]==method]; axes[0].scatter([f(r,"min_packet_rate") for r in vals],[f(r,"absolute_error") for r in vals],s=26,color=METHOD_COLORS[method],label=METHOD_LABELS[method]); axes[1].scatter([f(r,"mean_stop_coverage_pct") for r in vals],[f(r,"absolute_error") for r in vals],s=26,color=METHOD_COLORS[method])
    axes[0].set(title="Minimum device rate",xlabel="Minimum observed packets / s (log scale)",ylabel="Group-count absolute error",xscale="log",ylim=(-.1,4.1));axes[1].set(title="Stationary-window coverage",xlabel="Mean observed-window coverage (%)",ylabel="Group-count absolute error",ylim=(-.1,4.1))
    for ax in axes: style(ax,zero=True)
    handles,labels=axes[0].get_legend_handles_labels();fig.legend(handles,labels,ncol=3,fontsize=6.5,loc="lower center",bbox_to_anchor=(.5,-.10));fig.suptitle("Figure 6. Packet availability versus crowd-estimation error",fontsize=12,fontweight="bold");save(fig,"figure6_packet_availability_crowd_error")
    # 7. Distance-label archive, verified-stop recordings only.
    metrics=[("false_positive_rate","False-positive rate",(0,1)),("f1","Pairwise F1",(0,1)),("ari","ARI",(-.3,1)),("b_cubed_f1","B³ F1",(0,1)),("absolute_count_error","Group-count absolute error",(0,4.2))]
    fig, axes=plt.subplots(2,3,figsize=(12,6.6),constrained_layout=True); methods=sorted({r["method"] for r in distance})
    for ax,(field,title,ylim) in zip(axes.flat,metrics):
        for index,method in enumerate(methods):
            vals=sorted([r for r in distance if r["method"]==method],key=lambda r:f(r,"distance_label_ft")); color=plt.cm.tab10(index)
            verified=[r for r in vals if r["window_protocol"]=="verified_stops"]
            ax.plot([f(r,"distance_label_ft") for r in vals],[f(r,field) for r in vals],color=color,lw=1.2,label=vals[0]["method_label"])
            ax.scatter([f(r,"distance_label_ft") for r in verified],[f(r,field) for r in verified],color=color,s=24,zorder=3)
        ax.set(title=title,xlabel="Capture distance label (ft)",xticks=[1,4,14],ylim=ylim);style(ax,zero=field=="ari")
    axes.flat[-1].axis("off");handles,labels=axes.flat[0].get_legend_handles_labels();axes.flat[-1].legend(handles,labels,loc="center",fontsize=7);axes.flat[-1].text(.5,.15,"All points: verified stops\n3-ft and 7-ft captures excluded\nLabels are not validated separations",ha="center",va="center",fontsize=8)
    fig.suptitle("Figure 7. December 11 distance-labelled recordings: verified stops only",fontsize=12,fontweight="bold");save(fig,"figure7_distance_labelled_grouping")
    captions = """# Packet-rate and distance figure captions

1. Mean observed packet reception rate per device; error bars are the standard deviation across recordings in each cohort.
2. Device-category and cohort packet-rate distributions. Rates are receiver observations, and logarithmic axes accommodate their skew.
3. Per-device frozen-output grouping metrics against packet rate and RSSI. Device-recording points are dependent and descriptive.
4. Pairwise packet-rate ratio by decision outcome. The corresponding all-method values are in the CSV tables.
5. CSI-IQR similarity versus shared valid CSI support; a point is a pair, not an independent replicate.
6. Frozen group-count error against observed packet availability. Count error can reflect grouping errors even when every device was observed.
7. Original December 11 distance-labelled archive restricted to the three captures with verified stops (1/4/14 ft). The 3-ft and 7-ft captures are excluded because they lack pose events. Labels do not establish a physical threshold.
"""
    for directory in OUTS: (directory / "captions.md").write_text(captions)

if __name__ == "__main__": main()
