#!/usr/bin/env python3
"""Exploratory competition-aware partition check; isolated from frozen inference."""
from __future__ import annotations
import argparse,sys,tempfile,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'implementation/experiments'))
from physical_rssi_features_final import load_dec7,load_other
from advanced_colocation_exploration import global_partition
from colocation.evaluate import score_groups
def pool(ms):
 t=sum(x['true_positive_pairs'] for x in ms);f=sum(x['false_positive_pairs'] for x in ms);n=sum(x['false_negative_pairs'] for x in ms);return dict(tp=t,fp=f,fn=n,f1=2*t/(2*t+f+n))
def main():
 p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();o=a.out.resolve();o.mkdir(parents=True,exist_ok=True)
 if any(o.iterdir()):raise SystemExit('out nonempty')
 with tempfile.TemporaryDirectory(prefix='targeted-') as t:d=load_dec7(Path(t))
 d.update(load_other());out={}
 for beta in (0,.10,.20,.30):
  ms=[]
  for name,x in d.items():
   s={}
   for pair,v in x['f'].items():
    a,b=pair;p0=v['pearson']
    rivals=[z['pearson'] for q,z in x['f'].items() if (a in q or b in q) and q!=pair and z['pearson'] is not None]
    s[pair]=None if p0 is None else p0-beta*(max(rivals,default=0)-p0 if rivals else 0)
   gs=global_partition(x['devices'],s,.60);ms.append({'recording':name,'cohort':x['cohort'],**score_groups({'groups':gs},x['truth'])})
  out[str(beta)]={'pooled':pool(ms),'per_recording':ms}
 json.dump(out,open(o/'results.json','w'),indent=2)
 lines=['# Final targeted investigation','', '## Competition-aware global partition','', 'Each candidate in-group edge uses Pearson similarity minus β times its strongest endpoint alternative above its own score. This is negative evidence from competing associations, unlike the prior average-margin score. Exact partition search still assumes no group count or size.','','| β | TP | FP | FN | F1 |','|---:|---:|---:|---:|---:|']+[f"| {k} | {v['pooled']['tp']} | {v['pooled']['fp']} | {v['pooled']['fn']} | {v['pooled']['f1']:.3f} |" for k,v in out.items()]
 lines+=['','## Information weighting','', 'Not rerun: the requested shared-change-dominance stop weight is a reparameterization of the previously tested cross-device stop-variability/common-mode weighting. It would not be a genuinely distinct experiment without an independent spatial model.','','## Offset-invariant packet distributions','', 'Not evaluated as a candidate: empirical within-stop distributions are available, but packets are asynchronously sampled and dominated by transmitter hardware/rate behavior. A distribution-shape comparison would require an independently selected hardware-calibration protocol; tuning it on these repeated devices would not be statistically defensible. This is a limitation, not evidence that the feature is useless.','','## Conclusion','', 'No complexity is recommended from this targeted check. Retain frozen continuous Pearson with complete linkage unless a future independently collected, hardware-balanced cohort validates packet-distribution or information-weighted evidence.']
 (o/'Report.md').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':main()
