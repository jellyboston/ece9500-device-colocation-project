#!/usr/bin/env python3
"""Exploratory matched-stop geometry study on the coordinate-supported U path."""
from __future__ import annotations
import argparse,json,time
from pathlib import Path
import numpy as np
from colocation import evaluation_extended as extended
from colocation.downstream import geometry_subsets,pairwise_spread
from experiments import comprehensive_colocation_evaluation as comprehensive
from experiments import downstream_common as common
from experiments.coarse_localization_evaluation import square_points


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);args=parser.parse_args();out=args.out.resolve()
    if out.exists() and any(out.iterdir()):raise SystemExit("output directory must be empty")
    started=time.perf_counter();data=common.dec7_data();calibrated,reduced=comprehensive.settings();pcas=comprehensive.pca_by_held(data)
    trial="finalt1_square_20261207-204133";state=data[trial];catalog=square_points()
    available={stop:catalog[stop] for stop in catalog if any(str(row.pose_id)==stop for row in state["rows"])}
    if len(available)<3: raise RuntimeError("square pose IDs do not match recoverable U-path coordinates")
    min_side=min(sum(y==0 for _,y in available.values()),sum(x==3.6 and y>0 for x,y in available.values()),sum(y==2.4 and x<3.6 for x,y in available.values()))
    subsets={"all_three_sides":[tuple(available)],"bottom_side":[tuple(k for k,p in available.items() if p[1]==0)],"right_side":[tuple(k for k,p in available.items() if p[0]==3.6)],"top_side":[tuple(k for k,p in available.items() if p[1]==2.4)]}
    matched=geometry_subsets(available,max(3,min_side),repeats=20)
    subsets.update({"matched_contiguous":matched["contiguous"],"matched_distributed":matched["distributed"]})
    rows=[]
    for kind,choices in subsets.items():
        for index,choice in enumerate(choices):
            chosen=set(choice); filtered=[row for row in state["rows"] if str(row.pose_id) in chosen]
            if len({row.pose_id for row in filtered})<3:continue
            local=comprehensive.state_from_rows(state,filtered)
            outputs=comprehensive.infer_trial(trial,local,data,calibrated,reduced,pcas)
            for method,(groups,scores) in outputs.items():
                metric=extended.pair_metrics(groups,local["truth"],local["devices"]); cluster=extended.clustering_metrics(groups,local["truth"],local["devices"])
                curve=extended.continuous_curves([int(pair in extended.pairs(extended.truth_groups(local["truth"]))) for pair in comprehensive.all_pairs(local["devices"])],[scores.get(pair) for pair in comprehensive.all_pairs(local["devices"])])
                rows.append({"subset_type":kind,"subset_index":index,"stop_ids":"--".join(choice),"stops":len(choice),"mean_pairwise_spread_m":pairwise_spread(available,choice),"method":method,**metric,"ari":cluster["ari"],"exact_partition":cluster["exact_partition_recovery"],"roc_auc":curve["roc_auc"],"average_precision":curve["average_precision"]})
    out.mkdir(parents=True);common.write_csv(out/"subset-results.csv",rows)
    summary=[]
    for key in sorted({(r["subset_type"],r["method"]) for r in rows}):
        selected=[r for r in rows if (r["subset_type"],r["method"])==key]
        summary.append({"subset_type":key[0],"method":key[1],"valid_subsets":len(selected),"mean_stops":float(np.mean([r["stops"] for r in selected])),"mean_spread_m":float(np.mean([r["mean_pairwise_spread_m"] for r in selected])),"mean_f1":float(np.mean([r["f1"] for r in selected])),"f1_sd":float(np.std([r["f1"] for r in selected],ddof=1)) if len(selected)>1 else 0.,"mean_ari":float(np.mean([r["ari"] for r in selected]))})
    common.write_csv(out/"geometry-summary.csv",summary);(out/"results.json").write_text(json.dumps({"available_stops":available,"min_side_stops":min_side,"rows":rows,"summary":summary,"elapsed_seconds":time.perf_counter()-started},indent=2)+"\n")
    (out/"Report.md").write_text("# Receiver collection geometry\n\n"
        "The square-named Dec. 7 capture follows a U-shaped path in its recoverable pose file: bottom, right, and top segments. All methods retain their saved held-out Dec. 7 settings and thresholds; no subset is recalibrated. The study compares whole sides, all available U stops, and matched-size contiguous versus spatially distributed subsets.\n\n"
        "This is one recording with repeated devices and incomplete device-location truth. It separates matched stop count from coordinate spread descriptively, but it cannot establish universal directional-collection benefits or localize devices. `subset-results.csv` includes pairwise, ranking, and clustering outcomes; `geometry-summary.csv` reports valid-subset variability.\n")

if __name__=="__main__":main()
