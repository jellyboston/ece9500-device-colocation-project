#!/usr/bin/env python3
"""Final exploratory physical-feature study, deliberately separate from inference code."""
from __future__ import annotations
import argparse,json,shutil,subprocess,tempfile,sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'implementation/experiments'))
from advanced_colocation_exploration import config,complete,global_partition
from colocation.features import aggregate_by_pose
from colocation.evaluate import score_groups
from colocation.storage import load_observations
from colocation.windows import devices_for,records
from colocation.models import reference_transmitter_ids
from colocation import windows
DEC7=['finalt1_square_20261207-204133','finalt1_20261207-205637','finalt1_20261207-210820','finalt1_10pose_20261207-211539'];DEC2=['dec2t3_20261202-225136','dec2t3_3poses_20261202-231304','dec2t3_6poses_20261202-230627','dec2t4_square_20261202-234934','dec2t5_square_20261203-000234'];DEC11=['dec11_1ft_20261211-192128','dec11_4ft_20261211-191506','dec11_14ft_20261211-192759']
def corr(x,y):
 x=np.asarray(x,float);y=np.asarray(y,float);x-=x.mean();y-=y.mean();d=np.linalg.norm(x)*np.linalg.norm(y);return None if not d else float(x@y/d)
def auc(y,s):
 pos=[v for a,v in zip(y,s) if a];neg=[v for a,v in zip(y,s) if not a]
 return sum((p>n)+.5*(p==n) for p in pos for n in neg)/(len(pos)*len(neg))
def feats(agg,dev):
 v=defaultdict(dict)
 for r in agg:
  if r.eligible:v[r.device_id][r.pose_id]=r.rssi_relative_db
 out={}
 for a,b in combinations(dev,2):
  w=sorted(v[a].keys()&v[b].keys());x=np.array([v[a][p] for p in w]);y=np.array([v[b][p] for p in w]);r=corr(x,y) if len(w)>=3 else None;diff=x-y
  slope=np.polyfit(x,y,1)[0] if len(w)>=3 and np.std(x)>0 else np.nan
  local=[corr(x[:len(x)//2],y[:len(y)//2]),corr(x[len(x)//2:],y[len(y)//2:])] if len(w)>=6 else []
  out[a,b]=out[b,a]={'pearson':None if r is None else (r+1)/2,'diff_sd':float(np.std(diff)) if len(w) else np.nan,'diff_mad':float(np.median(np.abs(diff-np.median(diff)))) if len(w) else np.nan,'slope_error':abs(slope-1) if np.isfinite(slope) else np.nan,'local_min':None if not local or any(z is None for z in local) else (min(local)+1)/2,'shared':len(w)}
 return out
def load_dec7(tmp):
 out={}
 for n in DEC7:
  t=tmp/n;t.mkdir();s=ROOT/'wisniff/src/trials'/n
  for f in ('meta.json','raw_RX1.log','raw_UNO.log'):shutil.copy2(s/f,t/f)
  subprocess.run([str(ROOT/'implementation/.venv/bin/python'),str(ROOT/'wisniff/src/canonicalize.py'),str(t)],check=True,stdout=subprocess.DEVNULL);c=t/'canonical';e=ROOT/'final-evaluation/results-analysis/people-only'/n
  for f in ('devices.jsonl','truth.jsonl'):shutil.copy2(e/f,c/f)
  src=c/'observations.jsonl';mp=t/'w.json';windows.prepare(SimpleNamespace(input=src,poses=c/'poses.jsonl',time_ms=None,out=mp));man=devices_for(src,c/'devices.jsonl');ex=reference_transmitter_ids(man);rows,_=windows.mapped(load_observations(src),src,mp);dev=sorted({d.device_id for d in man}-ex);agg,_=aggregate_by_pose([r for r in rows if r.device_id not in ex],config());out[n]={'cohort':'dec7','devices':dev,'truth':records(c/'truth.jsonl'),'f':feats(agg,dev)}
 return out
def load_other():
 out={}
 for cohort,names in [('dec2_3',DEC2),('dec11',DEC11)]:
  for n in names:
   base=(ROOT/'wisniff/src/trials'/n/'canonical') if cohort=='dec2_3' else (ROOT/'final-evaluation/dec11_breaking_point_tests/inputs'/n/'canonical');src=base/'observations.jsonl';man=devices_for(src,base/'devices.jsonl');ex=reference_transmitter_ids(man);rows=load_observations(src);tr=records(base/'truth.jsonl') if cohort=='dec2_3' else records(base.parent/'truth.json');
   if cohort=='dec11':rows,_=windows.mapped(rows,src,base.parent/'windows.json')
   tr=tr['truth'] if isinstance(tr,dict) else tr;dev=sorted({d.device_id for d in man}-ex);agg,_=aggregate_by_pose([r for r in rows if r.pose_id and r.device_id not in ex],config());out[n]={'cohort':cohort,'devices':dev,'truth':tr,'f':feats(agg,dev)}
 return out
def groups(d,field,cut,alpha=0):
 s={}
 for p,x in d['f'].items():
  z=x['pearson']-alpha*x['diff_sd'] if field=='pearson_penalty' and x['pearson'] is not None else (None if field=='pearson_penalty' else x[field])
  s[p]=z
 return complete(d['devices'],s,cut)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);a=ap.parse_args();o=a.out.resolve();o.mkdir(parents=True,exist_ok=True)
 if any(o.iterdir()):raise SystemExit('out nonempty')
 with tempfile.TemporaryDirectory(prefix='physical-') as t:data=load_dec7(Path(t))
 data.update(load_other());rows=[];features=['pearson','diff_sd','diff_mad','slope_error','local_min']
 for n,d in data.items():
  truth={tuple(sorted(p)) for g in defaultdict(list,{}).values() for p in combinations(g,2)};gg=defaultdict(list)
  for r in d['truth']:gg[r['group_id']].append(r['device_id'])
  truth={p for g in gg.values() for p in combinations(sorted(g),2)}
  for p,x in d['f'].items():
   if p[0]<p[1]:rows.append({'recording':n,'cohort':d['cohort'],'pair':p,'positive':p in truth,**x})
 valid=lambda value:isinstance(value,(int,float,np.floating)) and np.isfinite(value)
 aucs={c:{f:auc([r['positive'] for r in rows if r['cohort']==c and valid(r[f])],[(-r[f] if f in ('diff_sd','diff_mad','slope_error') else r[f]) for r in rows if r['cohort']==c and valid(r[f])]) for f in features} for c in set(r['cohort'] for r in rows)}
 # Fixed, interpretable difference-penalty grid selected leave-one-cohort-out.
 methods={}
 for alpha in (0,.05,.1,.2):
  allm=[]
  for n,d in data.items():
   gs=groups(d,'pearson_penalty',.60,alpha);m=score_groups({'groups':gs},d['truth']);allm.append((m['true_positive_pairs'],m['false_positive_pairs'],m['false_negative_pairs']))
  t=sum(x[0] for x in allm);f=sum(x[1] for x in allm);q=sum(x[2] for x in allm);methods[f'pearson_minus_{alpha}_diffsd']={'tp':t,'fp':f,'fn':q,'f1':2*t/(2*t+f+q)}
 json.dump({'feature_rows':rows,'auc':aucs,'fixed_penalty_sweep':methods},open(o/'results.json','w'),indent=2)
 lines=['# Physical RSSI feature exploration','', 'Pairwise difference standard deviation is exactly the RMS residual after fitting a constant power offset; it is therefore distinct from the earlier normalized Euclidean score only in explicitly modeling that offset. The linear slope and local-correlation features were tested as diagnostics.','','## Feature separability (ROC AUC)','']
 for c,x in aucs.items():lines+=['### '+c,'', '| Feature | AUC |','|---|---:|']+[f'| {k} | {v:.3f} |' for k,v in x.items()]+['']
 lines+=['## Fixed-score sweep','','| Score | TP | FP | FN | F1 |','|---|---:|---:|---:|---:|']+[f"| {k} | {v['tp']} | {v['fp']} | {v['fn']} | {v['f1']:.3f} |" for k,v in methods.items()]+['','No learned classifier was fit: there are too few independent recordings and repeated devices would make a recording-level training result unstable. Receiver coordinates are incomplete for December 7, so device-position/path-loss fitting is unsupported. These results are exploratory; retain the frozen method unless an independently collected cohort confirms a consistent gain.']
 (o/'Report.md').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':main()
