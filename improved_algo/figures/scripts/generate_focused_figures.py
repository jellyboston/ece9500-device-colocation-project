#!/usr/bin/env python3
"""Generate figures only from saved focused-evaluation CSV result values."""
from __future__ import annotations
import csv
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT=Path(__file__).resolve().parents[3]
RESULT=ROOT/"final-evaluation/focused-grouping-crowd-estimation-v2"
OUT=Path(__file__).resolve().parents[1]

def read(name):
    with (RESULT/name).open() as stream:return list(csv.DictReader(stream))

def number(value): return None if value in (None,"", "None") else float(value)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    summary=read("cohort-comparative-metrics.csv")
    cohorts=["dec7_development","dec11_verified","dec11_time_bin_exploratory"]
    methods=["frozen_pearson_complete","reduced_csi_heterogeneous_rwr","calibrated_direct_three_layer","naive_detected_devices_count_only"]
    fig,axes=plt.subplots(1,2,figsize=(12,4))
    for axis,field,title in zip(axes,("pooled_f1","mae"),("Device grouping: pooled F1","Crowd proxy: group-count MAE")):
        x=np.arange(len(cohorts));width=.18
        for i,method in enumerate(methods):
            vals=[]
            for cohort in cohorts:
                row=next((r for r in summary if r["cohort"]==cohort and r["method"]==method),None);vals.append(number(row[field]) if row else None)
            axis.bar(x+(i-1.5)*width,[np.nan if v is None else v for v in vals],width,label=method)
        axis.set(title=title,xticks=x,xticklabels=[c.replace("_", "\n") for c in cohorts]);axis.legend(fontsize=6)
    fig.tight_layout();fig.savefig(OUT/"cohort_grouping_and_counting.png",dpi=180);plt.close(fig)
    diagnostic=read("generalization-diagnostics.csv");fig,axes=plt.subplots(1,2,figsize=(10,4))
    for cohort in ("dec7_development","dec11_verified"):
        rows=[r for r in diagnostic if r["cohort"]==cohort and r["score_type"]=="rwr_association"]
        axes[0].bar([cohort+" true",cohort+" false"],[np.nanmean([number(r["within_mean"]) for r in rows]),np.nanmean([number(r["between_mean"]) for r in rows])])
        axes[1].scatter([cohort]*len(rows),[number(r["roc_auc"]) for r in rows],label=cohort)
    axes[0].set(title="RWR association: true vs false pair score",ylabel="mean score");axes[0].tick_params(axis="x",rotation=25)
    axes[1].set(title="RWR score discrimination by recording",ylabel="ROC-AUC",ylim=(0,1));fig.tight_layout();fig.savefig(OUT/"dec7_dec11_generalization_shift.png",dpi=180);plt.close(fig)
    robust=read("frozen-robustness.csv");fig,ax=plt.subplots(figsize=(7,4))
    for method in ("frozen_pearson_complete","reduced_csi_heterogeneous_rwr"):
        for condition in ("packet_dropout","stop_dropout"):
            rows=[r for r in robust if r["method"]==method and r["condition"]==condition]
            levels=sorted({float(r["level"]) for r in rows});ax.plot(levels,[np.mean([number(r["f1"]) for r in rows if float(r["level"])==level]) for level in levels],marker="o",label=f"{method}: {condition}")
    ax.set(title="Frozen robustness: pairwise F1",xlabel="dropout fraction",ylabel="mean recording F1",ylim=(0,1));ax.legend(fontsize=6);fig.tight_layout();fig.savefig(OUT/"frozen_robustness.png",dpi=180);plt.close(fig)
    geometry_path=ROOT/"final-evaluation/receiver-collection-geometry/geometry-summary.csv"
    if geometry_path.exists():
        with geometry_path.open() as stream:geometry=list(csv.DictReader(stream))
        fig,ax=plt.subplots(figsize=(7,4))
        for method in ("frozen_pearson_complete","reduced_csi_heterogeneous_rwr"):
            rows=[r for r in geometry if r["method"]==method and r["subset_type"] in ("matched_contiguous","matched_distributed")]
            ax.bar([f"{method}\n{r['subset_type'].replace('matched_','')}" for r in rows],[float(r["mean_f1"]) for r in rows])
        ax.set(title="Matched three-stop geometry comparison",ylabel="mean F1",ylim=(0,1));ax.tick_params(axis="x",labelsize=7);fig.tight_layout();fig.savefig(OUT/"geometry_matched_subsets.png",dpi=180);plt.close(fig)

if __name__=="__main__":main()
