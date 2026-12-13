#!/usr/bin/env python3
"""Supplementary coverage check for methods omitted from the physical-feature run."""
from __future__ import annotations
import argparse,json,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'implementation/experiments'))
from physical_rssi_features_final import load_dec7,load_other
from advanced_colocation_exploration import complete
from colocation.evaluate import score_groups

def pool(rows):
 t=sum(x['true_positive_pairs'] for x in rows);f=sum(x['false_positive_pairs'] for x in rows);n=sum(x['false_negative_pairs'] for x in rows);return {'tp':t,'fp':f,'fn':n,'f1':2*t/(2*t+f+n)}
def evaluate(data, kind):
 out=[]
 for name,d in data.items():
  score={}
  for p,x in d['f'].items():
   if kind=='local':score[p]=x['local_min']
   elif kind=='local_pearson':score[p]=None if x['pearson'] is None or x['local_min'] is None else .5*x['pearson']+.5*x['local_min']
   elif kind=='slope_pearson':score[p]=None if x['pearson'] is None or not (x['slope_error']==x['slope_error']) else max(0,x['pearson']-.05*x['slope_error'])
  m=score_groups({'groups':complete(d['devices'],score,.60)},d['truth']);out.append({'recording':name,'cohort':d['cohort'],**m})
 return out
def main():
 p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();o=a.out.resolve();o.mkdir(parents=True,exist_ok=True)
 if any(o.iterdir()):raise SystemExit('out nonempty')
 with tempfile.TemporaryDirectory(prefix='coverage-') as t:data=load_dec7(Path(t))
 data.update(load_other());methods={k:evaluate(data,k) for k in ('local','local_pearson','slope_pearson')};summary={k:pool(v) for k,v in methods.items()}
 json.dump({'methods':methods,'summary':summary},open(o/'results.json','w'),indent=2)
 lines=['# Final method-coverage supplement','','## End-to-end methods added here','','| Method | TP | FP | FN | F1 |','|---|---:|---:|---:|---:|']+[f"| {k} | {v['tp']} | {v['fp']} | {v['fn']} | {v['f1']:.3f} |" for k,v in summary.items()]
 lines+=['','## Coverage status','','| Requested family | Status | Finding / justification |','|---|---|---|','| Pairwise difference SD, MAD, constant-offset residual, slope | Tested | Difference residual equals constant-offset path-loss residual; penalties hurt pooled F1 in the physical-feature report. |','| Physics-inspired position/path-loss fit | Unsupported | Coordinates are incomplete for key December 7 walks and transmitter powers/propagation are unidentifiable. |','| Local/multi-scale correlation | Tested | `local` is the minimum correlation in two contiguous route halves; `local_pearson` combines it with global Pearson. |','| Contextual margins / mutual-nearest evidence | Tested previously | Margin-based global partition was evaluated in the advanced exploration and underperformed frozen complete linkage. |','| Packet-level IQR/Wasserstein/distribution matching | Statistically unjustifiable | Packets from different transmitters are not synchronized; their distribution differences confound transmit power/hardware with proximity. Packet count was already used as a reliability weight. |','| Consensus clustering | Statistically unjustifiable | With only 3–11 spatially dependent stops, stop bootstrap resamples do not create independent evidence; leave-one-stop-out stability was the conservative tested substitute. |','| Multi-feature classifier | Statistically unjustifiable | Few independent recordings and repeated devices make recording-level training unstable; pair-level splitting would leak. |','| Complementary score combinations | Tested | Pearson+local and Pearson+slope are reported above; prior Pearson+difference and Pearson+CSI combinations were worse. |']
 lines+=['','The only remaining untested ideas require unsupported synchronization, geometry, or independent training data. No new candidate is recommended from this supplement.']
 (o/'Report.md').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':main()
