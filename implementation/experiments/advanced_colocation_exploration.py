#!/usr/bin/env python3
"""Exploratory global-partition and adjusted-RSSI study (separate from production)."""
from __future__ import annotations
import argparse, json, shutil, subprocess, tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from colocation.features import aggregate_by_pose
from colocation.evaluate import score_groups
from colocation import continuous, windows
from colocation.storage import load_observations
from colocation.windows import devices_for, records
from colocation.models import reference_transmitter_ids

ROOT=Path(__file__).resolve().parents[2]
DEC7=("finalt1_square_20261207-204133","finalt1_20261207-205637","finalt1_20261207-210820","finalt1_10pose_20261207-211539")
DEC2=("dec2t3_20261202-225136","dec2t3_3poses_20261202-231304","dec2t3_6poses_20261202-230627","dec2t4_square_20261202-234934","dec2t5_square_20261203-000234")
GRID=(.50,.55,.60,.65,.70,.75)
def config(): return {"rssi":{"relative_bin_thresholds_db":[],"max_packets_weight":1,"min_packets_per_device_pose":3,"min_poses_per_device":3,"min_shared_poses":3},"rwr":{"restart_probability":.15,"tolerance":1e-10,"max_iterations":1},"grouping":{"max_devices_per_group":2,"min_directional_similarity":0},"capture":{"expected_channel":6}}
def cor(x,y,w=None):
 x=np.asarray(x,float);y=np.asarray(y,float)
 if w is None:w=np.ones(len(x))
 w=np.asarray(w,float); w=w/w.sum();x=x-(w*x).sum();y=y-(w*y).sum();d=np.sqrt((w*x*x).sum()*(w*y*y).sum());return None if d==0 else float(np.clip((w*x*y).sum()/d,-1,1))
def partitions(items):
 if not items:yield [];return
 first,*rest=items
 for p in partitions(rest):
  yield [[first]]+[g[:] for g in p]
  for i in range(len(p)):yield [g+[first] if j==i else g[:] for j,g in enumerate(p)]
def global_partition(devices,score,cut):
 # Correlation-clustering objective: each in-group edge contributes score-cut.
 # Singletons have zero objective; number/group sizes are never specified.
 best=None
 for part in partitions(list(devices)):
  val=sum(score.get(tuple(sorted((a,b))),0)-cut for g in part for a,b in combinations(g,2))
  key=(val, -sum(len(g)>1 for g in part), tuple(sorted(tuple(sorted(g)) for g in part)))
  if best is None or key>best[0]:best=(key,part)
 return sorted([sorted(g) for g in best[1]])
def complete(dev,score,cut):return continuous.complete_linkage(dev,{(a,b):v for (a,b),v in score.items() if v is not None},cut)
def component(dev,score,cut):
 adj={d:set() for d in dev}
 for (a,b),v in score.items():
  if a<b and v is not None and v>=cut:adj[a].add(b);adj[b].add(a)
 out=[]
 while adj:
  x=next(iter(adj));seen={x};todo=[x]
  while todo:
   z=todo.pop()
   for q in adj[z]-seen:seen.add(q);todo.append(q)
  for q in seen:adj.pop(q)
  out.append(sorted(seen))
 return sorted(out)
def pool(rows):
 t=sum(x['metrics']['true_positive_pairs'] for x in rows.values());f=sum(x['metrics']['false_positive_pairs'] for x in rows.values());n=sum(x['metrics']['false_negative_pairs'] for x in rows.values());return {'tp':t,'fp':f,'fn':n,'precision':t/(t+f) if t+f else None,'recall':t/(t+n),'f1':2*t/(2*t+f+n)}
def run_loro(data,field,solver):
 ans={}
 for held,b in data.items():
  rank=[]
  for cut in GRID:
   ms=[]
   for name,x in data.items():
    if name==held:continue
    gs=solver(x['devices'],x[field],cut);ms.append(score_groups({'groups':gs},x['truth']))
   rank.append((np.mean([m['pairwise_f1'] for m in ms]),np.mean([m['pairwise_precision'] for m in ms]),-cut,cut))
  cut=max(rank)[3];gs=solver(b['devices'],b[field],cut);ans[held]={'cut':cut,'groups':gs,'metrics':score_groups({'groups':gs},b['truth'])}
 return ans
def scores(agg,dev):
 vals=defaultdict(dict);pack=defaultdict(dict)
 for r in agg:
  if r.eligible:vals[r.device_id][r.pose_id]=r.rssi_relative_db;pack[r.device_id][r.pose_id]=r.packet_count
 fields={k:{} for k in ('pearson','median_residual','mean_residual','weighted','margin','stability')}
 for a,b in combinations(dev,2):
  shared=sorted(vals[a].keys()&vals[b].keys()); x=np.array([vals[a][p] for p in shared]);y=np.array([vals[b][p] for p in shared]);base=cor(x,y) if len(shared)>=3 else None
  def put(k,v):fields[k][a,b]=fields[k][b,a]=None if v is None else (v+1)/2
  put('pearson',base)
  # Leave-pair-out common mode: avoids using either member to explain itself.
  med=[];mean=[]
  for p in shared:
   others=[vals[d][p] for d in dev if d not in (a,b) and p in vals[d]]
   med.append(np.median(others) if others else np.nan);mean.append(np.mean(others) if others else np.nan)
  ok=~np.isnan(med);put('median_residual',cor(x[ok]-np.array(med)[ok],y[ok]-np.array(med)[ok]) if ok.sum()>=3 else None)
  ok=~np.isnan(mean);put('mean_residual',cor(x[ok]-np.array(mean)[ok],y[ok]-np.array(mean)[ok]) if ok.sum()>=3 else None)
  # Inference-only stop reliability: cross-device spread times packet support.
  w=np.array([np.var([vals[d][p] for d in dev if p in vals[d]])*np.mean([pack[d][p] for d in (a,b)]) for p in shared]);put('weighted',cor(x,y,w) if len(shared)>=3 and w.sum()>0 else None)
  # Stability is conservative leave-one-stop-out correlation.
  loo=[cor(np.delete(x,i),np.delete(y,i)) for i in range(len(shared))] if len(shared)>=4 else []
  put('stability',min(loo) if loo and all(v is not None for v in loo) else None)
 # Pair distinctiveness: similarity relative to each endpoint's best alternative.
 for a,b in combinations(dev,2):
  s=fields['pearson'][a,b]
  if s is None:put('margin',None);continue
  oa=max([fields['pearson'].get((a,d)) or 0 for d in dev if d not in (a,b)],default=0);ob=max([fields['pearson'].get((b,d)) or 0 for d in dev if d not in (a,b)],default=0)
  # Map a bounded margin back to [0,1], retaining an interpretable cut grid.
  fields['margin'][a,b]=fields['margin'][b,a]=max(0,min(1,.5+(s-(oa+ob)/2)))
 # justified combinations
 for name,left,right in (('median_global','median_residual','median_residual'),('stability_global','stability','stability'),('margin_global','margin','margin')):fields[name]=fields[left]
 return fields
def load_dec7(tmp):
 out={}
 for n in DEC7:
  s=ROOT/'wisniff/src/trials'/n;t=tmp/n;t.mkdir()
  for f in ('meta.json','raw_RX1.log','raw_UNO.log'):shutil.copy2(s/f,t/f)
  subprocess.run([str(ROOT/'implementation/.venv/bin/python'),str(ROOT/'wisniff/src/canonicalize.py'),str(t)],check=True,stdout=subprocess.DEVNULL)
  c=t/'canonical';e=ROOT/'final-evaluation/results-analysis/people-only'/n
  for f in ('devices.jsonl','truth.jsonl'):shutil.copy2(e/f,c/f)
  src=c/'observations.jsonl';mp=t/'w.json';windows.prepare(SimpleNamespace(input=src,poses=c/'poses.jsonl',time_ms=None,out=mp));man=devices_for(src,c/'devices.jsonl');ex=reference_transmitter_ids(man);rows,_=windows.mapped(load_observations(src),src,mp);agg,_=aggregate_by_pose([r for r in rows if r.device_id not in ex],config());dev=sorted({d.device_id for d in man}-ex);out[n]={'devices':dev,'truth':records(c/'truth.jsonl'),**scores(agg,dev)}
 return out
def load_dec2():
 out={}
 for n in DEC2:
  c=ROOT/'wisniff/src/trials'/n/'canonical';src=c/'observations.jsonl';man=devices_for(src,c/'devices.jsonl');ex=reference_transmitter_ids(man);agg,_=aggregate_by_pose([r for r in load_observations(src) if r.pose_id and r.device_id not in ex],config());dev=sorted({d.device_id for d in man}-ex);out[n]={'devices':dev,'truth':records(c/'truth.jsonl'),**scores(agg,dev)}
 return out
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);a=ap.parse_args();o=a.out.resolve();o.mkdir(parents=True,exist_ok=True)
 if any(o.iterdir()):raise SystemExit('out must be empty')
 with tempfile.TemporaryDirectory(prefix='advanced-coloc-') as t:d7=load_dec7(Path(t))
 methods={'frozen_complete':('pearson',complete),'threshold_components':('pearson',component),'global_partition':('pearson',global_partition),'common_median_complete':('median_residual',complete),'common_mean_complete':('mean_residual',complete),'weighted_complete':('weighted',complete),'margin_global':('margin',global_partition),'stability_global':('stability',global_partition),'common_median_global':('median_residual',global_partition)}
 result={k:run_loro(d7,*v) for k,v in methods.items()};summary={k:pool(v) for k,v in result.items()}
 d2=load_dec2();d2r=run_loro(d2,'pearson',global_partition)
 json.dump({'protocol':'nested LORO; small predeclared grid; exploratory repeated development','methods':result,'summary':summary,'dec2_3_global_partition':{'results':d2r,'pooled':pool(d2r)}},open(o/'results.json','w'),indent=2)
 lines=['# Advanced colocation exploration','', 'Exact global partitioning enumerates all set partitions (Bell(6)=203), maximizing the sum of in-group similarity minus a learned cut. It permits arbitrary singleton groups and neither knows group count nor group size. Common-mode scores use leave-pair-out stop trends; weighted scores use stop variability and pair packet support; margin scores penalize non-distinct neighbors; stability uses worst leave-one-stop-out correlation.','','| Method | TP | FP | FN | F1 |','|---|---:|---:|---:|---:|']
 for k,v in summary.items():lines.append(f"| {k} | {v['tp']} | {v['fp']} | {v['fn']} | {v['f1']:.3f} |")
 q=pool(d2r);lines += ['',f'RSSI-only Dec 2–3 global partition replication: {q["tp"]}/{q["fp"]}/{q["fn"]}, F1 {q["f1"]:.3f}. It is separate, with a different fixed trio layout and no CSI.', '', '## Interpretation', '', 'This is exploratory nested validation, not independent confirmation: all methods were developed after inspecting this limited collection. A higher score only motivates an external labeled placement test. The recordings lack reliable coordinates for every December 7 path, so path-loss fitting/PCA spatial inference was not attempted; it would require unsupported geometry and power assumptions.']
 (o/'Report.md').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':main()
