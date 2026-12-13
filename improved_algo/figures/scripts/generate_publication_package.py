#!/usr/bin/env python3
"""Publication-quality renderings from immutable evaluation CSVs only."""
from __future__ import annotations
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT=Path(__file__).resolve().parents[3]; RES=ROOT/'final-evaluation/focused-grouping-crowd-estimation-v2'; FIG=Path(__file__).resolve().parents[1]
TP,FP,FN='#2A9D55','#D1495B','#F4A261'; PALETTE=['#4C78A8','#7F7F7F','#2A9D55','#9C6ADE','#E76F51','#007C91']
def read(p):
    with Path(p).open() as f:return list(csv.DictReader(f))
def v(r,k):
    x=r.get(k);return np.nan if x in ('',None,'None','unavailable') else float(x)
def lab(m):return {'original_rssi_rwr':'RSSI\nRWwR','original_pearson':'Pearson','frozen_pearson_complete':'Frozen\nPearson','calibrated_direct_three_layer':'Direct\nfusion','full_tone_heterogeneous_rwr':'Full-tone\nhRWR','reduced_csi_heterogeneous_rwr':'Reduced\nhRWR','naive_detected_devices_count_only':'Naive\ndevices'}.get(m,m)
def style(ax,zero=False,ylim=None):
    ax.set_facecolor('white');ax.grid(axis='y',color='#D9D9D9',lw=.6);ax.set_axisbelow(True);ax.spines[['top','right']].set_visible(False);ax.spines['left'].set_color('#444');ax.spines['bottom'].set_color('#444');ax.tick_params(labelsize=8)
    if zero:ax.axhline(0,color='#333',lw=.9,zorder=2)
    if ylim:ax.set_ylim(*ylim)
def ann(ax,bars,d=0,values=None):
    for i,b in enumerate(bars):
        if values is not None and not np.isfinite(values[i]):
            continue
        h=b.get_height();off,va=(3,'bottom') if h>=0 else (-3,'top');ax.annotate(f'{h:.{d}f}',(b.get_x()+b.get_width()/2,h),xytext=(0,off),textcoords='offset points',ha='center',va=va,fontsize=7,clip_on=False)
def save(fig,n):
    for ext,k in [('png',{'dpi':300}),('pdf',{}),('svg',{})]:fig.savefig(FIG/f'{n}.{ext}',bbox_inches='tight',facecolor='white',**k)
    plt.close(fig)
def main():
    FIG.mkdir(parents=True,exist_ok=True);plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'legend.frameon':False,'axes.titleweight':'semibold'})
    s=read(RES/'cohort-comparative-metrics.csv');p=read(RES/'per-recording-comparative-metrics.csv');d=read(RES/'generalization-diagnostics.csv');scores=read(RES/'continuous-pair-scores.csv');rob=read(RES/'frozen-robustness.csv');geo=read(ROOT/'final-evaluation/receiver-collection-geometry/geometry-summary.csv')
    methods=['original_rssi_rwr','original_pearson','frozen_pearson_complete','calibrated_direct_three_layer','full_tone_heterogeneous_rwr','reduced_csi_heterogeneous_rwr']; cohorts=[('dec7_development','Dec. 7 development\n4 recordings; 16 true pairs'),('dec11_verified','Dec. 11 verified stops\n4 recordings; 20 true pairs'),('dec11_time_bin_exploratory','Dec. 11 time bins\n2 recordings; 10 true pairs'),('dec2_3_rssi_replication','Dec. 2–3 RSSI replication\n4 recordings; 12 true pairs')]
    # 1
    fig,axs=plt.subplots(2,2,figsize=(12.4,7.2),sharey=True,constrained_layout=True)
    for ax,(c,title) in zip(axs.flat,cohorts):
        rows=[r for r in s if r['cohort']==c and r['method'] in methods];x=np.arange(len(rows));w=.24;y=max([v(r,k) for r in rows for k in ['tp','fp','fn']]+[1])
        for off,k,col,name in [(-w,'tp',TP,'TP'),(0,'fp',FP,'FP'),(w,'fn',FN,'FN')]:ann(ax,ax.bar(x+off,[v(r,k) for r in rows],w,color=col,label=name,zorder=3))
        ax.set(title=title,xticks=x,xticklabels=[lab(r['method']) for r in rows],ylabel='Pair count',ylim=(0,max(20,y*1.18)));style(ax);ax.legend(loc='upper left',ncol=3,fontsize=8)
    fig.suptitle('Figure 1. Pairwise confusion counts by evaluation cohort',fontsize=12,fontweight='bold');save(fig,'figure1_pairwise_confusion_counts')
    # 2
    evo=[('Original RSSI\nRWwR',.308,.649,.087,.75),('Full-tone hRWR\n(frozen replay)',.652,.789,.353,.5),('Calibrated hRWR\n(LORO)',.513,np.nan,np.nan,np.nan),('Adaptive reduced\nhRWR (LORO)',.643,np.nan,np.nan,1.),('Constrained reduced\nhRWR (LORO)',.813,np.nan,np.nan,np.nan),('Frozen reduced\nhRWR: Dec. 7',.882,.937,.808,0.),('Frozen reduced\nhRWR: Dec. 11',.235,.632,.05,1.5)]
    fig,axs=plt.subplots(2,2,figsize=(12.8,7.4),constrained_layout=True)
    for ax,i,title,ylim in zip(axs.flat,[1,2,3,4],['Pairwise F1 ↑','B³ F1 ↑','ARI ↑','Group-count MAE ↓'],[(0,1),(0,1),(-.1,1),(0,2)]):
        vals=np.array([r[i] for r in evo]);bars=ax.bar(range(7),np.nan_to_num(vals),color=PALETTE[:5]+['#007C91','#D1495B'],zorder=3)
        for b,x in zip(bars,vals):
            if not np.isfinite(x):b.set_facecolor('white');b.set_edgecolor('#999');b.set_hatch('//')
        ann(ax,bars,2,vals);ax.set(title=title,xticks=range(7),xticklabels=[r[0] for r in evo],ylim=ylim);ax.tick_params(axis='x',rotation=25,labelsize=7);style(ax,zero=i==3)
    fig.suptitle('Figure 2. RWR evolution; protocols are not interchangeable',fontsize=12,fontweight='bold');save(fig,'figure2_rwr_evolution')
    # 3
    fig,axs=plt.subplots(2,2,figsize=(13.2,7.8),constrained_layout=True)
    for ax,(field,title,ylim) in zip(axs.flat,[('pooled_f1','Pairwise F1 ↑',(0,1)),('macro_b3_f1','B³ F1 ↑',(0,1)),('macro_ari','ARI ↑',(-.1,1)),('mae','Group-count MAE ↓',(0,3.5))]):
        x=np.arange(len(methods));w=.18
        for i,(c,ct) in enumerate(cohorts):
            vals=[v(next((r for r in s if r['cohort']==c and r['method']==m),{}),field) for m in methods]
            ann(ax,ax.bar(x+(i-1.5)*w,np.nan_to_num(vals),w,label=ct.split('\n')[0],zorder=3),2,vals)
        ax.set(title=title,xticks=x,xticklabels=[lab(m) for m in methods],ylim=ylim);ax.tick_params(axis='x',labelsize=7);style(ax,zero=field=='macro_ari');ax.legend(loc='upper left',fontsize=6)
    fig.suptitle('Figure 3. Algorithm comparison within cohorts',fontsize=12,fontweight='bold');save(fig,'figure3_complete_algorithm_comparison')
    # 4 and 5
    fig,axs=plt.subplots(1,2,figsize=(10.5,4.1),constrained_layout=True)
    for m,col in zip(methods+['naive_detected_devices_count_only'],PALETTE+['#B7B7B7']):
        rows=[r for r in p if r['method']==m];axs[0].scatter([v(r,'actual_group_count') for r in rows],[v(r,'predicted_group_count') for r in rows],s=32,color=col,label=lab(m));axs[1].scatter([v(r,'signed_error') for r in rows],[v(r,'absolute_error') for r in rows],s=32,color=col)
    axs[0].plot([1,7],[1,7],'--',color='#444');axs[0].set(xlabel='Actual labelled device-group count',ylabel='Predicted group count',xlim=(1,7),ylim=(1,7),title='Count calibration');axs[1].axvline(0,color='#444');axs[1].set(xlabel='Under-count ← signed error → over-count',ylabel='Absolute error',xlim=(-4,4),ylim=(0,4),title='Error direction')
    for ax in axs:style(ax)
    axs[0].legend(loc='upper left',bbox_to_anchor=(1.02,1),fontsize=6);fig.suptitle('Figure 4. Crowd estimation uses device-group count as a proxy',fontsize=12,fontweight='bold');save(fig,'figure4_crowd_estimation')
    fig,axs=plt.subplots(1,3,figsize=(13.2,4.1),constrained_layout=True)
    for ax,k,t in zip(axs,['f1','ari','b_cubed_f1'],['Pairwise F1','ARI','B³ F1']):
        rows=[r for r in p if r['method'] in methods];bad=[v(r,'absolute_error')==0 and (v(r,'incorrect_merges')>0 or v(r,'incorrect_splits')>0) for r in rows];ax.scatter([v(r,k) for r in rows],[v(r,'absolute_error') for r in rows],s=32,c=['#D1495B' if q else '#4C78A8' for q in bad],zorder=3);ax.set(xlabel=t,ylabel='Group-count absolute error',xlim=(-.1,1.05),ylim=(-.10,3.5),title=f'{t} versus count error');style(ax,zero=True);ax.text(.02,.96,'red: count correct, membership wrong',transform=ax.transAxes,va='top',fontsize=6)
    fig.suptitle('Figure 5. Grouping quality versus crowd-count error',fontsize=12,fontweight='bold');save(fig,'figure5_grouping_vs_counting')
    # 6
    fig,axs=plt.subplots(2,2,figsize=(10.2,7.1),constrained_layout=True);types=['rssi','csi_amplitude','csi_iqr','rwr_association'];names=['RSSI','CSI amp.','CSI IQR','RWR score']
    for i,c in enumerate(['dec7_development','dec11_verified']):
        rows=[r for r in d if r['cohort']==c];x=np.arange(4)+(i-.5)*.34
        for ax,k in zip([axs[0,0],axs[0,1],axs[1,0]],['roc_auc','average_precision','sep']):
            vals=[np.nanmean([v(r,'within_mean')-v(r,'between_mean') if k=='sep' else v(r,k) for r in rows if r['score_type']==t]) for t in types]
            ann(ax,ax.bar(x,vals,.34,label='Dec. 7' if i==0 else 'Dec. 11',zorder=3),2,vals)
    for ax,t,yl in zip([axs[0,0],axs[0,1],axs[1,0]],['ROC-AUC','Average precision','Within − between score'],[(0,1),(0,1),(-.05,.3)]):ax.set(title=t,xticks=np.arange(4),xticklabels=names,ylim=yl);style(ax,zero=t.endswith('score'));ax.legend(loc='upper left',fontsize=7)
    roc=axs[1,1]
    for c,name,col in [('dec7_development','Dec. 7','#4C78A8'),('dec11_verified','Dec. 11','#E76F51')]:
        rows=[r for r in scores if r['cohort']==c and r['method']=='reduced_csi_heterogeneous_rwr']
        pairs=sorted([(int(r['truth']),v(r,'score')) for r in rows],key=lambda z:z[1],reverse=True);pos=sum(y for y,_ in pairs);neg=len(pairs)-pos;tp=fp=0;xs=[0.];ys=[0.]
        for y,_ in pairs:
            tp+=y;fp+=1-y;xs.append(fp/neg if neg else 0.);ys.append(tp/pos if pos else 0.)
        roc.plot(xs,ys,color=col,lw=1.8,label=name)
    roc.plot([0,1],[0,1],'--',color='#666',lw=1,label='Random classifier');roc.set(title='RWR association ROC',xlabel='False-positive rate',ylabel='True-positive rate',xlim=(0,1),ylim=(0,1));style(roc);roc.legend(loc='lower right',fontsize=7)
    fig.suptitle('Figure 6. Dec. 7 to Dec. 11 discrimination shift',fontsize=12,fontweight='bold');save(fig,'figure6_multimodal_generalization_failure')
    # 7
    fig,axs=plt.subplots(1,2,figsize=(11.5,4.2),constrained_layout=True)
    for m,col in [('frozen_pearson_complete','#2A9D55'),('reduced_csi_heterogeneous_rwr','#007C91')]:
        for cond,mark in [('packet_dropout','o'),('stop_dropout','s')]:
            rows=[r for r in rob if r['method']==m and r['condition']==cond];levels=sorted(set(v(r,'level') for r in rows))
            for ax,k in zip(axs,['f1','absolute_error']):
                mean=[np.mean([v(r,k) for r in rows if v(r,'level')==z]) for z in levels];sd=[np.std([v(r,k) for r in rows if v(r,'level')==z]) for z in levels];ax.errorbar(levels,mean,yerr=sd,marker=mark,color=col,lw=1.6,capsize=3,label=f'{lab(m)} — {cond.replace("_"," ")}')
    axs[0].set(title='Pairwise F1',xlabel='Dropout fraction',ylabel='Mean recording F1',xlim=(-.03,.53),ylim=(0,1));axs[1].set(title='Group-count error',xlabel='Dropout fraction',ylabel='Mean absolute error',xlim=(-.03,.53),ylim=(0,3))
    for ax in axs:style(ax)
    handles,labels=axs[0].get_legend_handles_labels();fig.legend(handles,labels,fontsize=6,ncol=2,loc='lower center',bbox_to_anchor=(.5,-.035))
    fig.suptitle('Figure 7. Frozen robustness; error bars show realization variability',fontsize=12,fontweight='bold');save(fig,'figure7_measurement_robustness')
    # 8
    fig,axs=plt.subplots(1,2,figsize=(10.8,4.1),constrained_layout=True)
    for m,col in [('frozen_pearson_complete','#2A9D55'),('reduced_csi_heterogeneous_rwr','#007C91')]:
        rows=[r for r in geo if r['method']==m];axs[0].scatter([v(r,'mean_stops') for r in rows],[v(r,'mean_f1') for r in rows],s=40,color=col,label=lab(m));axs[1].scatter([v(r,'mean_spread_m') for r in rows],[v(r,'mean_f1') for r in rows],s=40,color=col,label=lab(m))
    axs[0].set(title='Measurement quantity',xlabel='Receiver-stop count',ylabel='Mean pairwise F1',xlim=(2.5,11.5),ylim=(0,1));axs[1].set(title='Spatial distribution',xlabel='Mean stop separation (m)',ylabel='Mean pairwise F1',xlim=(0,3.4),ylim=(0,1))
    for ax in axs:style(ax)
    handles,labels=axs[0].get_legend_handles_labels();fig.legend(handles,labels,fontsize=7,ncol=2,loc='lower center',bbox_to_anchor=(.5,-.035))
    fig.suptitle('Figure 8. U-path geometry: overlapping subsets, descriptive only',fontsize=12,fontweight='bold');save(fig,'figure8_receiver_geometry')
if __name__=='__main__':main()
