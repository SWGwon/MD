#!/usr/bin/env python3
"""Exposure-aware scalar/waveform time diagnostics (absolute KST anchors)."""
import csv
import json
from pathlib import Path
import numpy as np

OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability')
BANDS=[(0,4000),(4000,10000),(10000,30000),(30000,60000),(60000,100000),(100000,1e9)]


def writecsv(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def main():
    rows=json.loads((OUT/'inventory.json').read_text()); minutes=[];five=[];hours=[]
    for ix,row in enumerate(rows):
        stem=Path(row['path']).stem
        with np.load(OUT/'cache'/f'{stem}_scalar.npz') as z:
            a={k:z[k] for k in z.files}
        t=(a['SyncTime_TTT'].astype('i8')-int(a['SyncTime_TTT'][0]))*8e-9
        q=np.stack([a[f'Charge_CH{c}'] for c in range(2)],axis=1)
        h=np.stack([a[f'PulseHeight_CH{c}'] for c in range(2)],axis=1)
        b=np.stack([a[f'Baseline_CH{c}'] for c in range(2)],axis=1)
        p=np.stack([a[f'PulseStart_T0_CH{c}'] for c in range(2)],axis=1)
        sat=(b-h<=1).any(axis=1)
        good=(q>0).all(axis=1)&~sat&(p>=220).all(axis=1)&(p+40<=2060).all(axis=1)&(abs(p[:,0]-p[:,1])<=20)
        veto=(a['PulseHeight_CH2']>=30)|(a['PulseHeight_CH3']>=30)
        total=q.sum(axis=1)
        masks=dict(all=np.ones(len(t),bool),good=good,tagged=veto,saturated=sat,
                   bad_timing=abs(p[:,0]-p[:,1])>20,clean=good&~veto,
                   short_gap=np.r_[False,np.diff(t)<5e-6])
        masks.update({f'q{lo}_{int(hi)}':good&~veto&(total>=lo)&(total<hi) for lo,hi in BANDS})
        wpath=OUT/'cache'/f'{stem}_wave.npz'
        w=None
        if wpath.exists():
            z=np.load(wpath);w={k:z[k] for k in z.files};z.close()
            assert np.array_equal(w['event_id'],a['EventID'])
        def summarize(lo,hi):
            l,r=np.searchsorted(t,[lo,hi]);r=len(t) if hi>=t[-1] else r
            s=slice(l,r);T=hi-lo
            res=dict(file=row['file'],file_index=ix,group=row['group'],start_unix=row['metadata']['acquisition_start_unix_time']+lo,
                     stop_unix=row['metadata']['acquisition_start_unix_time']+hi,exposure_s=T,entries=r-l)
            for name,mask in masks.items():res[name+'_n']=int(mask[s].sum())
            for c in range(4):
                base=a[f'Baseline_CH{c}'][s]
                res[f'baseline{c}_median']=float(np.median(base));res[f'baseline{c}_iqr']=float(np.subtract(*np.percentile(base,[75,25])))
            res['charge_clean_median']=float(np.median(total[s][masks['clean'][s]]))
            res['asymmetry_clean_median']=float(np.median(((q[:,0]-q[:,1])[s]/np.maximum(total[s],1))[masks['clean'][s]]))
            if w is not None:
                wg=w['good'][s]&~veto[s];res['wave_good_n']=int(w['good'][s].sum())
                res['wave_charge_median']=float(np.median(w['q60'][s].sum(axis=1)[wg]))
                for c in range(2):
                    res[f'rms{c}_median']=float(np.median(w['rms'][s,c]))
                    res[f'rms{c}_p99']=float(np.quantile(w['rms'][s,c],.99))
                    res[f'rms{c}_gt10_n']=int((w['rms'][s,c]>10).sum())
                    res[f'common_baseline{c}_median']=float(np.median(w['baseline'][s,c]))
                tail=1-w['q60'][s].sum(axis=1)/np.maximum(w['q220'][s].sum(axis=1),1)
                res['tail_clean_median']=float(np.median(tail[wg&w['good220'][s]]))
            return res
        for width,output in [(60,minutes),(300,five)]:
            for lo in np.arange(0,t[-1],width):output.append(summarize(lo,min(lo+width,t[-1])))
        hours.append(summarize(0,t[-1]))
        print(ix+1,row['file'],flush=True)
    for name,res in [('time_60s',minutes),('time_300s',five),('file_summary',hours)]:writecsv(OUT/f'{name}.csv',res)


if __name__=='__main__':main()
