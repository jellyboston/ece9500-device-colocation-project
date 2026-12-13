#!/usr/bin/env python3
"""RSSI localization audit and coordinate-supported diagnostic estimates."""
from __future__ import annotations
import argparse,csv,json,time
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from colocation.downstream import combine_locations,strongest_rssi_position,weighted_rssi_centroid
from colocation import evaluation_extended as extended
from experiments import downstream_common as common


def square_points():
    path=common.ROOT/"wisniff/src/pose/squarepose.csv"; result={}
    with path.open() as stream:
        # The capture metadata names this file, while canonicalization labels
        # the ordered events P1..P11 rather than retaining numeric CSV IDs.
        # Preserve the documented order; do not infer coordinates from RSSI.
        for index,row in enumerate(csv.DictReader(stream),start=1): result[f"P{index}"]=(float(row["x_m"]),float(row["y_m"]))
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);args=parser.parse_args();out=args.out.resolve()
    if out.exists() and any(out.iterdir()):raise SystemExit("output directory must be empty")
    started=time.perf_counter(); data=common.dec7_data();outputs=common.dec7_outputs(data);points=square_points();trial="finalt1_square_20261207-204133";state=data[trial]
    cells=defaultdict(lambda:defaultdict(list))
    for row in state["rows"]:
        if row.pose_id in points: cells[row.device_id][row.pose_id].append(row.rssi_dbm)
    individual=[]; estimates={}
    for device,by_stop in cells.items():
        samples=[(points[stop],np.median(values)) for stop,values in by_stop.items()]
        estimates[device]=weighted_rssi_centroid(samples)
        individual.append({"trial":trial,"device":device,"samples":len(samples),"strongest_x_m":strongest_rssi_position(samples)[0],"strongest_y_m":strongest_rssi_position(samples)[1],"centroid_x_m":estimates[device][0],"centroid_y_m":estimates[device][1]})
    group_rows=[]
    controls={"oracle_truth":extended.truth_groups(state["truth"]),**{m:g for m,(g,_) in outputs[trial].items()}}
    for method,groups in controls.items():
        for index,group in enumerate(groups):
            loc=combine_locations([estimates.get(d) for d in group],[len(cells[d]) for d in group])
            group_rows.append({"method":method,"group_index":index,"devices":"--".join(group),"devices_with_estimate":sum(d in estimates for d in group),"x_m":None if loc is None else loc[0],"y_m":None if loc is None else loc[1],"matching_status":"no device/group location truth shipped; unavailable coordinate join is retained"})
    out.mkdir(parents=True);common.write_csv(out/"individual-estimates.csv",individual);common.write_csv(out/"group-estimates.csv",group_rows)
    fig,ax=plt.subplots(figsize=(6,5));xy=np.array(list(points.values()));ax.plot(xy[:,0],xy[:,1],"k-o",label="receiver stops")
    for row in individual:ax.scatter(row["centroid_x_m"],row["centroid_y_m"],label=row["device"]);ax.annotate(row["device"],(row["centroid_x_m"],row["centroid_y_m"]),fontsize=7)
    ax.set(aspect="equal",xlabel="x (m)",ylabel="y (m)",title="U-path RSSI centroid diagnostics (not error-validated)");ax.legend(fontsize=6,ncol=2);fig.tight_layout();fig.savefig(out/"u_path_localization_diagnostic.png",dpi=180);plt.close(fig)
    audit=[]
    for name,s in data.items():audit.append({"trial":name,"receiver_coordinates":name==trial,"device_or_group_coordinates":False,"spatial_error_supported":False,"reason":"only squarepose.csv has recoverable receiver coordinates; no device/group position or room-region truth is shipped"})
    common.write_csv(out/"support-audit.csv",audit)
    (out/"results.json").write_text(json.dumps({"support_audit":audit,"individual":individual,"groups":group_rows,"elapsed_seconds":time.perf_counter()-started},indent=2)+"\n")
    (out/"Report.md").write_text("# Coarse localization\n\n"
        "The U-path receiver coordinates are recoverable from `wisniff/src/pose/squarepose.csv`; the remaining Dec. 7 pose references cannot be resolved in this checkout. No room dimensions, device positions, group positions, or coarse-region labels are shipped. Thus Euclidean localization error, RMSE, tolerance accuracy, zones, RSSI fingerprint validation, and identifiable log-distance fitting are **unsupported** for real trials.\n\n"
        "For the coordinate-supported U recording only, `individual-estimates.csv` contains strongest-RSSI-stop and power-relative RSSI-centroid estimates. Group estimates combine individually normalized device locations with support weighting; they never average raw dBm across devices. `oracle_truth` isolates group-combination potential from grouping errors, but cannot establish accuracy without location labels. The plot is a diagnostic, not a location-ground-truth comparison.\n")

if __name__=="__main__":main()
