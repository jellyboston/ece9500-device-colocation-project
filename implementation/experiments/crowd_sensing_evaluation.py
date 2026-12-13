#!/usr/bin/env python3
"""Estimate labelled device-group count from fixed colocation outputs."""
from __future__ import annotations
import argparse, json, time
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from colocation import evaluation_extended as extended
from colocation.downstream import aggregate_population, population_metrics
from experiments import downstream_common as common


def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--out",type=Path,required=True); args=parser.parse_args(); out=args.out.resolve()
    if out.exists() and any(out.iterdir()): raise SystemExit("output directory must be empty")
    started=time.perf_counter(); data=common.dec7_data(); outputs=common.dec7_outputs(data); rows=[]
    for name,state in data.items():
        truth=extended.truth_groups(state["truth"])
        for method,(groups,_) in outputs[name].items():
            rows.append({"trial":name,"method":method,"actual_person_count":None,"actual_count_source":"not independently documented; labelled device-group proxy", **population_metrics(groups,truth,observed_devices=state["devices"])})
        rows.append({"trial":name,"method":"naive_detected_personal_devices","actual_person_count":None,"actual_count_source":"not independently documented; labelled device-group proxy",
                     "actual_group_count":len(truth),"predicted_group_count":len(state["devices"]),"detected_personal_device_count":len(state["devices"]),"signed_error":len(state["devices"])-len(truth),"absolute_error":len(state["devices"])-len(truth),"percentage_error":(len(state["devices"])-len(truth))/len(truth)*100,"incorrect_merges":None,"incorrect_splits":None})
    summary=[]
    for method in dict.fromkeys(row["method"] for row in rows): summary.append({"method":method,**aggregate_population([row for row in rows if row["method"]==method])})
    out.mkdir(parents=True); common.write_csv(out/"per-recording.csv",rows); common.write_csv(out/"summary.csv",summary)
    fig,ax=plt.subplots(figsize=(8,4)); names=list(dict.fromkeys(r["trial"] for r in rows)); methods=list(dict.fromkeys(r["method"] for r in rows));
    for i,m in enumerate(methods): ax.scatter([j+i*.07 for j in range(len(names))],[r["predicted_group_count"] for r in rows if r["method"]==m],s=18,label=m)
    ax.set(xticks=range(len(names)),xticklabels=[n.replace("finalt1_","") for n in names],ylabel="inferred device groups",title="Population proxy: inferred group count"); ax.legend(fontsize=6,ncol=2); fig.tight_layout();fig.savefig(out/"group-counts.png",dpi=170);plt.close(fig)
    (out/"results.json").write_text(json.dumps({"protocol":{"cohort":"four matched Dec. 7 labelled personal-device recordings","actual_person_count":"unavailable; group-count proxy only","tx":"TX1/TX2 excluded"},"rows":rows,"summary":summary,"elapsed_seconds":time.perf_counter()-started},indent=2)+"\n")
    (out/"Report.md").write_text("# Crowd sensing and population-estimation evaluation\n\n"
        "The primary outcome is **labelled colocated-device-group count**, not verified people. No independently documented person count ships with the Dec. 7 evidence, and colocation does not establish ownership. Raw personal-device detection is the naive baseline. Every method uses the same role-corrected population with `TX1`/`TX2` removed before inference.\n\n"
        "`per-recording.csv` separates signed/absolute count error, group merges, and splits. `summary.csv` reports descriptive MAE, RMSE, MAPE, exact-count, and within-one rates. Packet/stop/CSI-layer dropout count outcomes are available by applying these metrics to the unchanged realizations in the comprehensive evaluation; no device becomes a hidden person merely because packet dropout makes it unobservable.\n")

if __name__=="__main__": main()
