#!/usr/bin/env python3
"""Fixed-configuration Dec. 11 validation, including temporal-only runs."""
from __future__ import annotations
import argparse,json,time
from collections import defaultdict
from pathlib import Path
import numpy as np
from colocation import evaluation_extended as extended
from colocation.downstream import aggregate_population,population_metrics
from experiments import downstream_common as common


def pooled(metrics):
    total={k:sum(item[k] for item in metrics) for k in ("tp","fp","fn","tn")};p=total["tp"]/(total["tp"]+total["fp"]) if total["tp"]+total["fp"] else 0.;r=total["tp"]/(total["tp"]+total["fn"]) if total["tp"]+total["fn"] else 1.
    return {**total,"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0.}


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);args=parser.parse_args();out=args.out.resolve()
    if out.exists() and any(out.iterdir()):raise SystemExit("output directory must be empty")
    started=time.perf_counter();results=[];coverage=[];population=[];audit=[]
    for name in common.DEC11:
        state=common.dec11_state(name);outputs=common.dec11_outputs(state);truth_groups=extended.truth_groups(state["truth"])
        cohort="verified_stationary" if state["window_type"]=="pose" else "time_bin_exploratory"
        audit.append({"trial":name,"ground_truth":"independent device-group labels supplied","window_type":state["window_type"],"eligible_pairwise":True,"eligible_localization":False,"note":"receiver coordinates and target locations absent"})
        for device in state["devices"]:
            coverage.append({"trial":name,"cohort":cohort,"device":device,"windows":state["base"]["window_count"],"rssi_windows":sum(len(state["base"]["rssi_packets"][device][w])>=3 for w in state["base"]["windows"]),"csi_windows":sum(len(state["base"]["cells"][device][w])>=3 for w in state["base"]["windows"]),"rssi_packets":sum(len(state["base"]["rssi_packets"][device][w]) for w in state["base"]["windows"]),"csi_packets":sum(len(state["base"]["cells"][device][w]) for w in state["base"]["windows"])})
        for method,(groups,score) in outputs.items():
            pair=extended.pair_metrics(groups,state["truth"],state["devices"]);cluster=extended.clustering_metrics(groups,state["truth"],state["devices"]);curve=extended.continuous_curves([int(pair_id in extended.pairs(truth_groups)) for pair_id in [(a,b) for i,a in enumerate(state["devices"]) for b in state["devices"][i+1:]]],[score.get(pair_id) for pair_id in [(a,b) for i,a in enumerate(state["devices"]) for b in state["devices"][i+1:]]])
            results.append({"trial":name,"cohort":cohort,"method":method,**pair,**{k:cluster[k] for k in ("ari","ami","b_cubed_f1","exact_partition_recovery","incorrect_merges","incorrect_splits","predicted_group_count","true_group_count")},"roc_auc":curve["roc_auc"],"average_precision":curve["average_precision"]})
            population.append({"trial":name,"cohort":cohort,"method":method,"actual_person_count":None,"actual_count_source":"group-count proxy only",**population_metrics(groups,truth_groups,observed_devices=state["devices"])})
    summaries=[]
    for cohort in ("verified_stationary","time_bin_exploratory","all"):
        for method in common.METHODS:
            selected=[r for r in results if r["method"]==method and (cohort=="all" or r["cohort"]==cohort)]
            if selected:summaries.append({"cohort":cohort,"method":method,"recordings":len(selected),**pooled(selected),"macro_f1":float(np.mean([r["f1"] for r in selected])),"macro_ari":float(np.mean([r["ari"] for r in selected]))})
    pop_summary=[]
    for cohort in ("verified_stationary","time_bin_exploratory","all"):
        for method in common.METHODS:
            selected=[r for r in population if r["method"]==method and (cohort=="all" or r["cohort"]==cohort)]
            if selected:pop_summary.append({"cohort":cohort,"method":method,**aggregate_population(selected)})
    audit.append({"trial":"dec11_upose_20261211-193713","ground_truth":"no supplied placement/group truth","window_type":"verified poses in raw canonical cache","eligible_pairwise":False,"eligible_localization":False,"note":"not scored or used for calibration; no independent labels and no coordinates"})
    out.mkdir(parents=True);common.write_csv(out/"per-recording-metrics.csv",results);common.write_csv(out/"summary.csv",summaries);common.write_csv(out/"coverage.csv",coverage);common.write_csv(out/"population-proxy.csv",population);common.write_csv(out/"population-summary.csv",pop_summary);common.write_csv(out/"recording-audit.csv",audit)
    payload={"protocol":{"configuration":"frozen before this runner; no Dec. 11 threshold/parameter changes","frozen":common.FROZEN,"tx":"TX1/TX2 excluded (none appear in the supplied target manifests)","time_bins":"3ft and 7ft evaluated separately; no spatial claims"},"results":results,"summary":summaries,"coverage":coverage,"recording_audit":audit,"elapsed_seconds":time.perf_counter()-started}
    (out/"results.json").write_text(json.dumps(payload,indent=2)+"\n")
    (out/"Report.md").write_text("# December 11 fixed-configuration validation\n\n"
        "All six labelled recordings are processed with pre-December-11 fixed settings. The 1-, 4-, and 14-ft captures plus the U-patrol capture have verified stationary stop windows; 3- and 7-ft use pre-existing receiver-time bins and are reported separately as exploratory temporal inference. All seven personal target devices and all five labelled true pairs are scored in each recording. `TX1`/`TX2` are excluded completely. `dec11_upose` is audited but unscored because no supplied placement truth exists.\n\n"
        "No pose coordinates or device/group coordinates are supplied for these runs, so spatial localization and geometry metrics are unsupported. `coverage.csv` distinguishes RSSI/CSI support and missing-layer conditions; `population-proxy.csv` uses labelled device-group count rather than a person-count claim. The small, previously inspected Dec. 11 cohort supports descriptive replication only, not significance testing.\n")

if __name__=="__main__":main()
