#!/usr/bin/env python3
"""Read-only final grouping/crowd investigation using fixed algorithms.

It does not change an inference implementation or tune on December 11 labels.
"""
from __future__ import annotations
import argparse, json, time, tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from colocation import evaluation_extended as extended, heterogeneous
from colocation.config import load_config
from colocation.downstream import aggregate_population, population_metrics, spectral_eigengap_count
from colocation.pipeline import infer_observations
from colocation import windows
from colocation.storage import load_observations
from experiments import comprehensive_colocation_evaluation as comprehensive
from experiments import downstream_common as common
from experiments import heterogeneous_rwr_dimred as dimred
from experiments import heterogeneous_rwr_exploration as full


def fixed_outputs(state, *, dropped=frozenset(), include_diagnostics=False):
    """Fixed frozen configurations; complete CSI loss invokes Pearson fallback."""
    devices, rows = state["devices"], state["rows"]
    original = infer_observations(rows, load_config(common.ROOT / "implementation/config/report1_k3.json"), state["device_models"])
    rwr, pearson = common.symmetric(original.rwr_scores, devices), common.symmetric(original.pearson_scores, devices, unit=True)
    feature = full.extract_features(rows, devices)[0]; full_sims, _ = full.layer_similarities(feature, devices)
    direct_sims = {layer: ({pair: None for pair in values} if layer in dropped else values) for layer, values in full_sims.items()}
    direct, _ = heterogeneous.direct_association(devices, direct_sims, **{k: common.FROZEN["direct"][k] for k in ("weights", "transform")})
    full_score, _, _ = heterogeneous.rwr_association(devices, direct_sims, **{k: common.FROZEN["full_rwr"][k] for k in ("restart_probability", "cross_layer_probability", "top_k", "transform")})
    rep = common.FROZEN["reduced_rwr"]["representation"]
    amp = dimred.similarities(*dimred.features(state["base"], rep, {}), devices); sims, evidence = dimred.merge_layers(amp, amp)
    active = set(common.FROZEN["reduced_rwr"]["layers"]) - set(dropped)
    if not {"csi_amplitude", "csi_iqr"} & active:
        reduced_groups, reduced_score, reduced_label = heterogeneous.complete_linkage(devices, pearson, common.FROZEN["frozen_pearson_threshold"]), pearson, "reduced_rwr_fallback_frozen_pearson"
    else:
        reduced_score, _, _ = heterogeneous.rwr_association(devices, dimred.rwr_masks(sims, active), **{k: common.FROZEN["reduced_rwr"][k] for k in ("restart_probability", "cross_layer_probability", "top_k", "transform")})
        reduced_groups, reduced_label = heterogeneous.complete_linkage(devices, reduced_score, common.FROZEN["reduced_rwr"]["threshold"]), "reduced_csi_heterogeneous_rwr"
    result = {"original_rssi_rwr": (original.groups, rwr), "original_pearson": (original.baseline_groups, pearson),
        "frozen_pearson_complete": (heterogeneous.complete_linkage(devices, pearson, common.FROZEN["frozen_pearson_threshold"]), pearson),
        "calibrated_direct_three_layer": (heterogeneous.complete_linkage(devices, direct, common.FROZEN["direct"]["threshold"]), direct),
        "full_tone_heterogeneous_rwr": (heterogeneous.complete_linkage(devices, full_score, common.FROZEN["full_rwr"]["threshold"]), full_score),
        reduced_label: (reduced_groups, reduced_score)}
    if include_diagnostics: return result, sims, evidence, reduced_score
    return result


def record_rows(cohort, name, state, outputs):
    truth_groups = extended.truth_groups(state["truth"]); rows=[]; scores=[]
    pairs = [tuple(pair) for pair in combinations(state["devices"],2)]
    labels = [int(pair in extended.pairs(truth_groups)) for pair in pairs]
    for method,(groups,score) in outputs.items():
        pair, cluster = extended.pair_metrics(groups,state["truth"],state["devices"]), extended.clustering_metrics(groups,state["truth"],state["devices"])
        curve=extended.continuous_curves(labels,[score.get(pair) for pair in pairs])
        count=population_metrics(groups,truth_groups,observed_devices=state["devices"])
        rows.append({"cohort":cohort,"trial":name,"method":method,**pair,**cluster,"roc_auc":curve["roc_auc"],"average_precision":curve["average_precision"],**count})
        scores += [{"cohort":cohort,"trial":name,"method":method,"pair":"--".join(pair),"truth":label,"score":score.get(pair)} for pair,label in zip(pairs,labels)]
    naive=len(state["devices"]); actual=len(truth_groups)
    rows.append({"cohort":cohort,"trial":name,"method":"naive_detected_devices_count_only","tp":None,"fp":None,"fn":None,"tn":None,"precision":None,"recall":None,"f1":None,"mcc":None,"ari":None,"ami":None,"b_cubed_precision":None,"b_cubed_recall":None,"b_cubed_f1":None,"exact_true_group_recovery":None,"exact_partition_recovery":None,"incorrect_merges":None,"incorrect_splits":None,"roc_auc":None,"average_precision":None,"actual_group_count":actual,"predicted_group_count":naive,"detected_personal_device_count":naive,"signed_error":naive-actual,"absolute_error":abs(naive-actual),"percentage_error":abs(naive-actual)/actual*100})
    return rows,scores


def summary(rows):
    result=[]
    for cohort in sorted({r["cohort"] for r in rows}):
        subset=[r for r in rows if r["cohort"]==cohort]; naive=aggregate_population([r for r in subset if r["method"]=="naive_detected_devices_count_only"])["mae"]
        for method in sorted({r["method"] for r in subset}):
            values=[r for r in subset if r["method"]==method]; counts=aggregate_population(values)
            evaluable=[r for r in values if r["f1"] is not None]
            if evaluable:
                total={k:sum(r[k] for r in evaluable) for k in ("tp","fp","fn","tn")}; p=total["tp"]/(total["tp"]+total["fp"]) if total["tp"]+total["fp"] else 0.;rec=total["tp"]/(total["tp"]+total["fn"]) if total["tp"]+total["fn"] else 1.
                extra={**total,"pooled_precision":p,"pooled_recall":rec,"pooled_f1":2*p*rec/(p+rec) if p+rec else 0.,"macro_f1":float(np.mean([r["f1"] for r in evaluable])),"f1_sd":float(np.std([r["f1"] for r in evaluable],ddof=1)) if len(evaluable)>1 else 0.,"macro_mcc":float(np.mean([r["mcc"] for r in evaluable])),"macro_roc_auc":float(np.mean([r["roc_auc"] for r in evaluable if r["roc_auc"] is not None])),"macro_average_precision":float(np.mean([r["average_precision"] for r in evaluable if r["average_precision"] is not None])),"macro_ari":float(np.mean([r["ari"] for r in evaluable])),"macro_ami":float(np.mean([r["ami"] for r in evaluable])),"macro_b3_f1":float(np.mean([r["b_cubed_f1"] for r in evaluable])),"exact_partition_rate":float(np.mean([r["exact_partition_recovery"] for r in evaluable]))}
            else: extra={key:None for key in ("tp","fp","fn","tn","pooled_precision","pooled_recall","pooled_f1","macro_f1","f1_sd","macro_mcc","macro_roc_auc","macro_average_precision","macro_ari","macro_ami","macro_b3_f1","exact_partition_rate")}
            result.append({"cohort":cohort,"method":method,**extra,**counts,"count_error_reduction_vs_naive_pct":None if not naive else (naive-counts["mae"])/naive*100})
    return result


def diagnostic(cohort, name, state):
    outputs,sims,evidence,rwr=fixed_outputs(state,include_diagnostics=True); truth=extended.pairs(extended.truth_groups(state["truth"])); rows=[]
    pairs=list(combinations(state["devices"],2))
    for label, scores in {**sims,"rwr_association":rwr}.items():
        values=[scores.get(pair) for pair in pairs]; curve=extended.continuous_curves([int(pair in truth) for pair in pairs],values)
        good=[v for pair,v in zip(pairs,values) if pair in truth and v is not None]; bad=[v for pair,v in zip(pairs,values) if pair not in truth and v is not None]
        rows.append({"cohort":cohort,"trial":name,"score_type":label,"eligible_pairs":len(good)+len(bad),"within_mean":float(np.mean(good)) if good else None,"between_mean":float(np.mean(bad)) if bad else None,"within_median":float(np.median(good)) if good else None,"between_median":float(np.median(bad)) if bad else None,"roc_auc":curve["roc_auc"],"average_precision":curve["average_precision"],"above_frozen_threshold_true":sum(v>=common.FROZEN["reduced_rwr"]["threshold"] for v in good),"above_frozen_threshold_false":sum(v>=common.FROZEN["reduced_rwr"]["threshold"] for v in bad)})
    cov=dimred.coverage(state["base"]); redundancy=dimred.neighbor_redundancy({name:state["base"]})
    return rows,{"cohort":cohort,"trial":name,"coverage":cov,"neighbor_redundancy":redundancy,"rwr_groups":outputs["reduced_csi_heterogeneous_rwr"][0]}


def robustness(data):
    rows=[]
    for kind in ("packet","stop"):
        for level in (0.,.25,.50):
            for repeat in range(3):
                for index,(name,state) in enumerate(data.items()):
                    kept=comprehensive.dropout_rows(state,kind=kind,level=level,seed=12000+repeat*97+index)
                    local=comprehensive.state_from_rows(state,kept); outputs=fixed_outputs(local)
                    for method in ("frozen_pearson_complete","reduced_csi_heterogeneous_rwr"):
                        groups,_=outputs[method]; pair=extended.pair_metrics(groups,local["truth"],local["devices"]);count=population_metrics(groups,extended.truth_groups(local["truth"]),observed_devices=local["devices"])
                        rows.append({"condition":f"{kind}_dropout","level":level,"repeat":repeat,"trial":name,"method":method,**pair,**count})
    for dropped in (frozenset(("csi_amplitude",)),frozenset(("csi_iqr",)),frozenset(("csi_amplitude","csi_iqr"))):
        for name,state in data.items():
            outputs=fixed_outputs(state,dropped=dropped)
            for method,(groups,_) in outputs.items():
                if method not in ("frozen_pearson_complete","reduced_csi_heterogeneous_rwr","reduced_rwr_fallback_frozen_pearson"):continue
                pair=extended.pair_metrics(groups,state["truth"],state["devices"]);count=population_metrics(groups,extended.truth_groups(state["truth"]),observed_devices=state["devices"])
                rows.append({"condition":"csi_layer_dropout","level":"+".join(sorted(dropped)),"repeat":0,"trial":name,"method":method,**pair,**count})
    return rows


def count_only(cohort,name,state):
    outputs,_,_,rwr=fixed_outputs(state,include_diagnostics=True); actual=len(extended.truth_groups(state["truth"])); estimate=spectral_eigengap_count(state["devices"],rwr)
    # A threshold range reports uncertainty; it is not tuned against this trial.
    counts=[]
    for factor in (.8,1.,1.2): counts.append(len(heterogeneous.complete_linkage(state["devices"],rwr,common.FROZEN["reduced_rwr"]["threshold"]*factor)))
    return {"cohort":cohort,"trial":name,"method":"spectral_eigengap_count_only","actual_group_count":actual,"predicted_group_count":estimate,"signed_error":estimate-actual,"absolute_error":abs(estimate-actual),"count_range_low":min(counts),"count_range_high":max(counts),"clustering_metrics":"not_applicable_count_only"}


def legacy_rssi_state(name, temporary):
    canonical=common.ROOT/"wisniff/src/trials"/name/"canonical"; source=canonical/"observations.jsonl"; mapping=temporary/f"{name}.windows.json"
    windows.prepare(SimpleNamespace(input=source,poses=canonical/"poses.jsonl",time_ms=None,out=mapping))
    rows,mapped=windows.mapped(load_observations(source,csi_errors={}),source,mapping); models=windows.devices_for(source,canonical/"devices.jsonl"); truth=windows.records(canonical/"truth.jsonl")
    target={item["device_id"] for item in truth};models=[item for item in models if item.device_id in target]; rows=[row for row in rows if row.device_id in target]
    return {"rows":rows,"devices":sorted(target),"device_models":models,"truth":truth,"mapping":mapped}


def legacy_outputs(state):
    original=infer_observations(state["rows"],load_config(common.ROOT/"implementation/config/report1_k3.json"),state["device_models"]);devices=state["devices"]
    rwr,pearson=common.symmetric(original.rwr_scores,devices),common.symmetric(original.pearson_scores,devices,unit=True)
    return {"original_rssi_rwr":(original.groups,rwr),"original_pearson":(original.baseline_groups,pearson),"frozen_pearson_complete":(heterogeneous.complete_linkage(devices,pearson,common.FROZEN["frozen_pearson_threshold"]),pearson)}


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);args=parser.parse_args();out=args.out.resolve()
    if out.exists() and any(out.iterdir()):raise SystemExit("output directory must be empty")
    started=time.perf_counter();dec7=common.dec7_data();all_rows=[];score_rows=[];diag=[];audit=[];count_rows=[]
    for name,state in dec7.items():
        outputs=fixed_outputs(state); rows,scores=record_rows("dec7_development",name,state,outputs);all_rows+=rows;score_rows+=scores;diag_rows,a=diagnostic("dec7_development",name,state);diag+=diag_rows;audit.append(a);count_rows.append(count_only("dec7_development",name,state))
    for name in common.DEC11:
        state=common.dec11_state(name);outputs=fixed_outputs(state); cohort="dec11_verified" if state["window_type"]=="pose" else "dec11_time_bin_exploratory";rows,scores=record_rows(cohort,name,state,outputs);all_rows+=rows;score_rows+=scores;diag_rows,a=diagnostic(cohort,name,state);diag+=diag_rows;audit.append(a);count_rows.append(count_only(cohort,name,state))
    with tempfile.TemporaryDirectory(prefix="focused-legacy-rssi-") as directory:
        for name in ("dec2t3_3poses_20261202-231304","dec2t3_6poses_20261202-230627","dec2t4_square_20261202-234934","dec2t5_square_20261203-000234"):
            state=legacy_rssi_state(name,Path(directory));rows,scores=record_rows("dec2_3_rssi_replication",name,state,legacy_outputs(state));all_rows+=rows;score_rows+=scores
    robust=robustness(dec7);summaries=summary(all_rows)
    out.mkdir(parents=True);common.write_csv(out/"per-recording-comparative-metrics.csv",all_rows);common.write_csv(out/"cohort-comparative-metrics.csv",summaries);common.write_csv(out/"continuous-pair-scores.csv",score_rows);common.write_csv(out/"generalization-diagnostics.csv",diag);common.write_csv(out/"crowd-count-only-controls.csv",count_rows);common.write_csv(out/"frozen-robustness.csv",robust)
    payload={"protocol":{"tx":"TX1/TX2 excluded before all calculations","dec7":"development cohort repeatedly used for method development","dec11":"frozen settings, no label-based tuning","count_truth":"device-group count proxy; no independent person count"},"summary":summaries,"audit":audit,"elapsed_seconds":time.perf_counter()-started}
    (out/"results.json").write_text(json.dumps(payload,indent=2)+"\n")
    (out/"Report.md").write_text("# Focused final device grouping and crowd estimation\n\n"
        "This is a read-only final evaluation. It compares the same fixed algorithms and device populations within each cohort, treats group count as a population proxy, and retains `TX1`/`TX2` exclusion. Device association, clustering, and count metrics appear together in `per-recording-comparative-metrics.csv` and `cohort-comparative-metrics.csv`; count-only spectral estimates deliberately mark clustering metrics not applicable.\n\n"
        "`generalization-diagnostics.csv` compares pre-RWR feature layers and RWR association distributions, ranking metrics, threshold crossings, coverage, and neighboring-tone redundancy. The two earlier Dec. 11 F1 values are reconciled by cohort: 0.160 was the first three verified-stop runs; 0.235 is the four-run verified cohort after adding U-patrol.\n\n"
        "`frozen-robustness.csv` uses the actual fixed reduced-RWR configuration and Pearson configuration. Packet/stop dropout keeps the device population labelled so count error reflects grouping rather than invented person disappearance. CSI-layer loss invokes documented Pearson fallback only when both CSI layers are absent.\n")


if __name__=="__main__":main()
