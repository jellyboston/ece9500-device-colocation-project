#!/usr/bin/env python3
"""Broader, frozen-parameter RSSI audit; does not alter prior experiments."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'implementation/experiments'))
from advanced_colocation_exploration import config,scores,complete,component,global_partition
from colocation.features import aggregate_by_pose
from colocation.pipeline import infer_observations
from colocation.config import load_config
from colocation.evaluate import score_groups
from colocation.storage import load_observations
from colocation.windows import devices_for,records
from colocation.models import reference_transmitter_ids
from colocation import windows

DEC2=['dec2t3_20261202-225136','dec2t3_3poses_20261202-231304','dec2t3_6poses_20261202-230627','dec2t4_square_20261202-234934','dec2t5_square_20261203-000234']
DEC1=['t2dec1_20261201-085348','t2nov30_20261201-012839','t3dec1_20261201-092011']
DEC11=['dec11_1ft_20261211-192128','dec11_3ft_20261211-190604','dec11_4ft_20261211-191506','dec11_7ft_real_20261211-185550','dec11_14ft_20261211-192759']
def truth(path):
 x=records(path);return x['truth'] if isinstance(x,dict) else x
def pool(rows):
 t=sum(x['tp'] for x in rows);f=sum(x['fp'] for x in rows);n=sum(x['fn'] for x in rows);return {'tp':t,'fp':f,'fn':n,'precision':t/(t+f) if t+f else None,'recall':t/(t+n),'f1':2*t/(2*t+f+n)}
def metric(gs,tr):
 m=score_groups({'groups':gs},tr);return {'tp':m['true_positive_pairs'],'fp':m['false_positive_pairs'],'fn':m['false_negative_pairs'],'precision':m['pairwise_precision'],'recall':m['pairwise_recall'],'f1':m['pairwise_f1']}
def one(name,canon,tr,window=None):
 src=canon/'observations.jsonl';man=devices_for(src,canon/'devices.jsonl');ex=reference_transmitter_ids(man);rows=load_observations(src)
 if window:
  rows,_=windows.mapped(rows,src,window)
 rows=[r for r in rows if r.pose_id is not None and r.device_id not in ex];dev=[d for d in man if d.device_id not in ex];ids=sorted(d.device_id for d in dev);agg,_=aggregate_by_pose(rows,config());field=scores(agg,ids)
 old=infer_observations(rows,load_config(ROOT/'implementation/config/report1_k3.json'),dev)
 return {'rwr':metric(old.groups,tr),'pearson':metric(old.baseline_groups,tr),'threshold_components':metric(component(ids,field['pearson'],.60),tr),'frozen_complete':metric(complete(ids,field['pearson'],.60),tr),'stability_global':metric(global_partition(ids,field['stability'],.60),tr),'weighted_complete':metric(complete(ids,field['weighted'],.60),tr)}
def main():
 p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();o=a.out.resolve();o.mkdir(parents=True,exist_ok=True)
 if any(o.iterdir()):raise SystemExit('out must be empty')
 runs=[];excluded=[]
 for cohort,names in [('development_dec2_3',DEC2),('heldout_dec1',DEC1)]:
  for n in names:
   c=ROOT/'wisniff/src/trials'/n/'canonical'
   try:r=one(n,c,truth(c/'truth.jsonl'));runs.append({'cohort':cohort,'recording':n,'window':'pose','methods':r})
   except Exception as e:excluded.append({'recording':n,'reason':str(e)})
 for n in DEC11:
  base=ROOT/'final-evaluation/dec11_breaking_point_tests/inputs'/n;c=base/'canonical';w=base/'windows.json';
  try:r=one(n,c,truth(base/'truth.json'),w);runs.append({'cohort':'heldout_dec11_verified' if '3ft' not in n and '7ft' not in n else 'heldout_dec11_time_exploratory','recording':n,'window':'pose' if '3ft' not in n and '7ft' not in n else 'time','methods':r})
  except Exception as e:excluded.append({'recording':n,'reason':str(e)})
 methods=next(iter(runs))['methods'];summ={}
 for cohort in sorted(set(r['cohort'] for r in runs)):
  summ[cohort]={m:pool([r['methods'][m] for r in runs if r['cohort']==cohort]) for m in methods}
 payload={'runs':runs,'cohort_summary':summ,'excluded':excluded,'inventory_exclusions':[{'recording':'dec6_*','reason':'RSSI placement truth not verified; device sheet is provisional'},{'recording':'u_patrol04_dec11_longer_stops','reason':'no supplied placement truth'},{'recording':'final_trials_dec8/rssi archives','reason':'reprocessings of raw Dec 7 or Dec 2–3 captures; not unique recordings'}]};json.dump(payload,open(o/'results.json','w'),indent=2)
 lines=['# Broader frozen-parameter RSSI audit','','All non-development rows use frozen 0.60 cuts: no parameter tuning was performed on these recordings. Dec 7 development records remain in prior reports; this audit prioritizes previously unused Dec 1 and Dec 11 recordings.','','| Cohort | Method | TP | FP | FN | F1 |','|---|---|---:|---:|---:|---:|']
 for c,ms in summ.items():
  for m,x in ms.items():lines.append(f"| {c} | {m} | {x['tp']} | {x['fp']} | {x['fn']} | {x['f1']:.3f} |")
 lines+=['','## Scope and exclusions','', 'The JSON contains per-recording metrics and exclusions. CSI-only December 6 is excluded from RSSI accuracy because placements are provisional. Reprocessed archive directories are deduplicated to their raw capture. Dec 11 3-ft and 7-ft time bins are reported separately because robot stop logs are absent.']
 (o/'Report.md').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':main()
