#!/usr/bin/env python3
"""Separate follow-up for the frozen continuous RSSI-Pearson reference.

This script never edits the prior algorithm or experiment.  It rebuilds
scratch canonical Dec-7 inputs, uses the frozen preprocessing, and writes a
new investigation directory.  Run with PYTHONPATH=implementation.
"""
from __future__ import annotations
import argparse, csv, json, shutil, subprocess, tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from colocation.features import aggregate_by_pose
from colocation.evaluate import score_groups
from colocation import continuous
from colocation.storage import load_observations
from colocation.windows import devices_for, records
from colocation import windows
from types import SimpleNamespace
from colocation.models import reference_transmitter_ids

ROOT=Path(__file__).resolve().parents[2]
DEC7=("finalt1_square_20261207-204133","finalt1_20261207-205637","finalt1_20261207-210820","finalt1_10pose_20261207-211539")
DEC2=("dec2t3_20261202-225136","dec2t3_3poses_20261202-231304","dec2t3_6poses_20261202-230627","dec2t4_square_20261202-234934","dec2t5_square_20261203-000234")
GRID=(.55,.60,.65,.70,.75,.80,.85,.90)

def cfg(): return {"rssi":{"relative_bin_thresholds_db":[],"max_packets_weight":1,"min_packets_per_device_pose":3,"min_poses_per_device":3,"min_shared_poses":3},"rwr":{"restart_probability":.15,"tolerance":1e-10,"max_iterations":1},"grouping":{"max_devices_per_group":2,"min_directional_similarity":0},"capture":{"expected_channel":6}}
def pairs(gs): return {p for g in gs for p in combinations(g,2)}
def corr(x,y):
 x=np.asarray(x,float);y=np.asarray(y,float);x-=x.mean();y-=y.mean();d=np.linalg.norm(x)*np.linalg.norm(y);return None if not d else float(np.clip(x@y/d,-1,1))
def cells(rows,devices):
 d=defaultdict(dict); counts=defaultdict(dict)
 for r in rows:
  if r.eligible: d[r.device_id][r.pose_id]=r.rssi_relative_db; counts[r.device_id][r.pose_id]=r.packet_count
 out={}
 for a,b in combinations(devices,2):
  shared=sorted(d[a].keys()&d[b].keys()); p=corr([d[a][w] for w in shared],[d[b][w] for w in shared]) if len(shared)>=2 else None
  if p is None: euclid=change=None
  else:
   x=np.asarray([d[a][w] for w in shared]);y=np.asarray([d[b][w] for w in shared]);euclid=1/(1+float(np.sqrt(np.mean((x-y)**2))))
   change=corr(np.diff(x),np.diff(y)) if len(shared)>=3 else None
  similarity=None if p is None else (p+1)/2
  out[a,b]=out[b,a]={"shared":shared,"pearson":p,"similarity":similarity,"euclidean":euclid,"changes":None if change is None else (change+1)/2,"hybrid":None if euclid is None else .5*similarity+.5*euclid,"a":d[a],"b":d[b],"counts_a":counts[a],"counts_b":counts[b]}
 return out,d,counts
def complete(devices,sc,t): return continuous.complete_linkage(devices,{k:v["similarity"] for k,v in sc.items() if v["similarity"] is not None},t)
def components(devices,sc,t):
 adj={d:set() for d in devices}
 for (a,b),v in sc.items():
  if a<b and v["similarity"] is not None and v["similarity"]>=t: adj[a].add(b);adj[b].add(a)
 ans=[]
 while adj:
  seed=next(iter(adj)); seen={seed}; q=[seed]
  while q:
   x=q.pop()
   for y in adj[x]-seen: seen.add(y);q.append(y)
  for x in seen: adj.pop(x)
  ans.append(sorted(seen))
 return sorted(ans)
def score(base,gs): return score_groups({"groups":gs},base["truth"])
def loro(data, groupfn, min_shared=3):
 result={}
 for held,base in data.items():
  ranking=[]
  for t in GRID:
   ms=[]
   for name,other in data.items():
    if name==held: continue
    filt={k:v for k,v in other["scores"].items() if len(v["shared"])>=min_shared}
    ms.append(score(other,groupfn(other["devices"],filt,t)))
   ranking.append((np.mean([m["pairwise_f1"] for m in ms]),np.mean([m["pairwise_precision"] for m in ms]),-t,t))
  t=max(ranking)[3]; filt={k:v for k,v in base["scores"].items() if len(v["shared"])>=min_shared}; gs=groupfn(base["devices"],filt,t)
  result[held]={"threshold":t,"groups":gs,"metrics":score(base,gs)}
 return result
def pooled(rows):
 tp=sum(x["metrics"]["true_positive_pairs"] for x in rows.values());fp=sum(x["metrics"]["false_positive_pairs"] for x in rows.values());fn=sum(x["metrics"]["false_negative_pairs"] for x in rows.values());return dict(tp=tp,fp=fp,fn=fn,precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn),f1=2*tp/(2*tp+fp+fn))
def load_dec7(tmp):
 data={}
 for name in DEC7:
  src=ROOT/"wisniff/src/trials"/name; trial=tmp/name;trial.mkdir()
  for f in ("meta.json","raw_RX1.log","raw_UNO.log"):shutil.copy2(src/f,trial/f)
  subprocess.run([str(ROOT/"implementation/.venv/bin/python"),str(ROOT/"wisniff/src/canonicalize.py"),str(trial)],check=True,stdout=subprocess.DEVNULL)
  canon=trial/"canonical"; evidence=ROOT/"final-evaluation/results-analysis/people-only"/name
  for f in ("devices.jsonl","truth.jsonl"):shutil.copy2(evidence/f,canon/f)
  source=canon/"observations.jsonl"; manifest=devices_for(source,canon/"devices.jsonl"); excluded=reference_transmitter_ids(manifest)
  map_path=trial/"windows.json"; windows.prepare(SimpleNamespace(input=source,poses=canon/"poses.jsonl",time_ms=None,out=map_path))
  raw,_=windows.mapped(load_observations(source),source,map_path); raw=[r for r in raw if r.device_id not in excluded]
  agg,_=aggregate_by_pose(raw,cfg()); dev=sorted({d.device_id for d in manifest}-excluded); s,d,c=cells(agg,dev)
  data[name]={"devices":dev,"truth":records(canon/"truth.jsonl"),"scores":s,"values":d,"counts":c}
 return data
def load_dec2():
 data={}
 for name in DEC2:
  canon=ROOT/"wisniff/src/trials"/name/"canonical"; source=canon/"observations.jsonl"; manifest=devices_for(source,canon/"devices.jsonl"); excluded=reference_transmitter_ids(manifest)
  raw=[r for r in load_observations(source) if r.device_id not in excluded and r.pose_id is not None]; agg,_=aggregate_by_pose(raw,cfg());dev=sorted({d.device_id for d in manifest}-excluded);s,d,c=cells(agg,dev)
  data[name]={"devices":dev,"truth":records(canon/"truth.jsonl"),"scores":s,"values":d,"counts":c}
 return data
def plot_failures(out,data,reference):
 diagnostics=[]
 for trial,x in reference.items():
  base=data[trial]; pred=pairs(x["groups"]); groups=defaultdict(list)
  for r in base["truth"]:groups[r["group_id"]].append(r["device_id"])
  truth=pairs(groups.values()); interesting=sorted((pred^truth)| (pred&truth))
  fig,axes=plt.subplots(max(1,len(interesting)),1,figsize=(9,max(3,2.1*len(interesting))),squeeze=False)
  for ax,p in zip(axes[:,0],interesting):
   v=base["scores"][p]; label="TP" if p in pred&truth else "FP" if p in pred else "FN"; ws=v["shared"]
   ax.plot(ws,[v["a"][w] for w in ws],"o-",label=p[0]);ax.plot(ws,[v["b"][w] for w in ws],"o-",label=p[1]);ax.set_title(f"{label} {p}; r={v['pearson']:.3f}; shared={len(ws)}");ax.set_ylabel("centered median RSSI");ax.legend(ncol=2,fontsize=8)
   diagnostics.append(dict(trial=trial,pair="--".join(p),outcome=label,shared_stops=len(ws),pearson=v["pearson"],variance_a=float(np.var(list(v["a"].values()))),variance_b=float(np.var(list(v["b"].values()))),mean_packets_a=float(np.mean(list(v["counts_a"].values()))),mean_packets_b=float(np.mean(list(v["counts_b"].values()))),direct_threshold_pass=bool(v["similarity"]>=x["threshold"])))
  fig.tight_layout();fig.savefig(out/f"traces-{trial}.png",dpi=160);plt.close(fig)
 with (out/"pair-diagnostics.csv").open("w",newline="") as f:
  w=csv.DictWriter(f,fieldnames=diagnostics[0]);w.writeheader();w.writerows(diagnostics)
 return diagnostics
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
 if any(out.iterdir()):raise SystemExit("output must be empty")
 with tempfile.TemporaryDirectory(prefix="followup-") as temp:data=load_dec7(Path(temp))
 dec2=load_dec2()
 reference=loro(data,complete); simple=loro(data,components)
 ablations={"complete_linkage":reference,"threshold_components":simple}
 for n in (2,3,4,5): ablations[f"complete_min_shared_{n}"]=loro(data,complete,n)
 # Fixed threshold shows the effect of tuning separately from grouping.
 fixed={name:{"threshold":.60,"groups":complete(base["devices"],base["scores"],.60),"metrics":score(base,complete(base["devices"],base["scores"],.60))} for name,base in data.items()};ablations["complete_fixed_0.60"]=fixed
 # Predeclared complementary RSSI scores, each with the same threshold grid and LORO selector.
 for field in ("euclidean","changes","hybrid"):
  altered={}
  for name,base in data.items():
   altered[name]={**base,"scores":{key:{**value,"similarity":value[field]} for key,value in base["scores"].items()}}
  ablations[f"complete_{field}"]=loro(altered,complete)
 # Low-variance gate is deliberately a fixed diagnostic, not a selected new method.
 gated={}
 for name,base in data.items():
  gated[name]={**base,"scores":{key:{**value,"similarity":(value["similarity"] if min(np.var(list(value["a"].values())),np.var(list(value["b"].values())))>=1 else None)} for key,value in base["scores"].items()}}
 ablations["complete_variance_gate_1db2"]=loro(gated,complete)
 diags=plot_failures(out,data,reference)
 # Receiver-location sensitivity is exploratory: frozen 0.60 rule and 30 deterministic subsets per k.
 rng=np.random.default_rng(9500); loc=[]
 for k in range(3,11):
  ms=[]
  for _ in range(30):
   trial=DEC7[int(rng.integers(len(DEC7)))];base=data[trial]; allw=sorted({w for d in base["values"].values() for w in d});
   if k>len(allw):continue
   keep=set(rng.choice(allw,k,replace=False)); sc={q:{**v,"shared":[w for w in v["shared"] if w in keep]} for q,v in base["scores"].items()}; gs=complete(base["devices"],{q:v for q,v in sc.items() if len(v["shared"])>=3},.60);ms.append(score(base,gs)["pairwise_f1"])
  if ms:loc.append(dict(locations=k,mean_f1=float(np.mean(ms)),min_f1=float(np.min(ms)),max_f1=float(np.max(ms))))
 with (out/"location-sensitivity.csv").open("w",newline="") as f:w=csv.DictWriter(f,fieldnames=loc[0]);w.writeheader();w.writerows(loc)
 fig,ax=plt.subplots();ax.plot([r['locations'] for r in loc],[r['mean_f1'] for r in loc],"o-");ax.fill_between([r['locations'] for r in loc],[r['min_f1'] for r in loc],[r['max_f1'] for r in loc],alpha=.2);ax.set(xlabel="Randomly retained receiver locations",ylabel="F1 (frozen rule)",title="Exploratory location sensitivity");fig.tight_layout();fig.savefig(out/"location-sensitivity.png",dpi=160);plt.close(fig)
 summary={k:pooled(v) for k,v in ablations.items()};json.dump({"protocol":"nested LORO Dec-7; frozen reference untouched","ablations":ablations,"summary":summary,"diagnostic_count":len(diags)},open(out/"results.json","w"),indent=2)
 dec2_loro=loro(dec2,complete); dec2_summary=pooled(dec2_loro)
 with (out/"rssi-only-dec2-3.json").open("w") as f: json.dump({"trials":dec2_loro,"pooled":dec2_summary},f,indent=2)
 lines=["# Continuous Pearson follow-up investigation","","## Fair baseline and ablation","","| Variant | TP | FP | FN | F1 |","|---|---:|---:|---:|---:|"]
 for k,v in summary.items():lines.append(f"| {k} | {v['tp']} | {v['fp']} | {v['fn']} | {v['f1']:.3f} |")
 fp=sum(d['outcome']=='FP' for d in diags);fn=sum(d['outcome']=='FN' for d in diags);blocked=sum(d['outcome']=='FN' and d['direct_threshold_pass'] for d in diags)
 lines += ["","## RSSI-only replication cohort","",f"On the five December 2–3 trio recordings, the same LORO continuous-Pearson procedure produced TP/FP/FN = {dec2_summary['tp']}/{dec2_summary['fp']}/{dec2_summary['fn']} and pooled F1 = {dec2_summary['f1']:.3f}. This is a separate RSSI-only cohort, not pooled with December 7 because its fixed trio/singleton layout and device population differ. Its CSI absence prevents a cross-modal replication.","","## Failure evidence","",f"The frozen LORO reference has {fp} false-positive and {fn} false-negative pair occurrences. Trace plots and per-pair shared-stop, correlation, variance, and packet-count diagnostics are saved beside this report. Every false positive passed its direct Pearson threshold; it is evidence of cross-group trajectory similarity, not complete-linkage transitivity. {blocked} false negatives passed the direct threshold but were separated by greedy complete-linkage choices; the remaining misses were below threshold or lacked enough shared stops.","","## Limitations","","Location sensitivity is exploratory because it resamples stops from recordings already used in method development. The available December 1–3 RSSI cohort has no usable personal-device CSI, so it cannot test CSI/fusion fairly. Per-device centering cannot change Pearson correlations (Pearson is shift-invariant), so normalization is useful for graph methods but redundant for this Pearson-only comparison. Singleton retention is likewise required for a complete partition and does not itself change pairwise scores; forcing singleton attachments would only add unvalidated links.","","## Recommendation","","Retain the frozen continuous Pearson + complete-linkage candidate for independent validation. Do not replace it with simple threshold components unless the fair baseline is at least as good in the table. The evidence supports correlation confusion and coverage as failure mechanisms; it does not establish a causal effect of device type or path geometry. The existing recordings lack a sufficiently independent external test, so all targeted alternatives remain exploratory."]
 (out/"Report.md").write_text("\n".join(lines)+"\n")
if __name__=="__main__":main()
