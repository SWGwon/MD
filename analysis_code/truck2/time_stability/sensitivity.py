#!/usr/bin/env python3
"""Re-use IBD PairEvaluator for declared waveform/selection sensitivity profiles.

Counts use equal-width 1,2,5,10 ms shifted controls, full segment context and
same 60 s blocks. Equal-window subtraction is a diagnostic; no efficiency claim.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

BASE=Path('/home/sgwon/MD');OUT=BASE/'results/truck2/20261002_time_stability'
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.contracts import DatasetManifest,AnalysisConfig,ColumnBatch,SCALAR_DTYPES
from ibd_analysis.features import FeatureBuilder,AcquisitionSettings
from ibd_analysis.selection import prepare_batch
from ibd_analysis.selection.pairs import PairEvaluator
from ibd_analysis.background.core import pair_indices,finish_graph
from ibd_analysis.background.artifacts import prepared_columns
from ibd_analysis.selection.veto import tag_codes

SHIFTS=[0,1000000,2000000,5000000,10000000]
PROFILES=[
 dict(name='native_benchmark',native=True,lo=5000,hi=200000,plow=2000,dlow=10000,mult='main_like',veto=30,post=200000,shower=False),
 dict(name='wave_matched',lo=5000,hi=100000,plow=4000,dlow=10000,mult='all_source_records',veto=30,post=200000,shower=False),
 dict(name='wave_dt2us',lo=2080,hi=100000,plow=4000,dlow=10000,mult='all_source_records',veto=30,post=200000,shower=False),
 dict(name='wave_dt10us',lo=10000,hi=100000,plow=4000,dlow=10000,mult='all_source_records',veto=30,post=200000,shower=False),
 dict(name='wave_dt20us',lo=20000,hi=100000,plow=4000,dlow=10000,mult='all_source_records',veto=30,post=200000,shower=False),
 dict(name='wave_delayed4k',lo=5000,hi=100000,plow=4000,dlow=4000,mult='all_source_records',veto=30,post=200000,shower=False),
 dict(name='wave_veto123',lo=5000,hi=100000,plow=4000,dlow=10000,mult='all_source_records',veto=123,post=200000,shower=False),
 dict(name='wave_shower1ms',lo=5000,hi=100000,plow=4000,dlow=10000,mult='all_source_records',veto=30,post=1000000,shower=True),
]


def load(path):
    with np.load(path) as z:return {k:z[k] for k in z.files}


def run():
    manifest=DatasetManifest.read_json(OUT/'manifest.json')
    baseline=AnalysisConfig.read_json(BASE/'analysis_code/IBD/configs/day4_recorded_peak_or_exploratory.json')
    rows=json.loads((OUT/'inventory.json').read_text());dest=OUT/'sensitivity';dest.mkdir(exist_ok=True)
    (dest/'profiles.json').write_text(json.dumps(dict(profiles=PROFILES,shifts_ns=SHIFTS,block_ns=60000000000,
        code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        note='Exploratory equal-window shifts; unvalidated acceptance; waveform main charge is common first-100-sample DSP; no calibrated energy or PSD cut'),indent=2))
    summary=[];blocks=[];accepted_rows=[];hist={};dtedges=np.r_[2080,np.arange(5000,205000,5000)]
    for ix,(row,source,seg) in enumerate(zip(rows,manifest.files,manifest.segments)):
        stem=Path(row['path']).stem;a=load(OUT/'cache'/f'{stem}_scalar.npz');w=load(OUT/'cache'/f'{stem}_wave.npz')
        a['entry_index']=np.arange(len(a['EventID']),dtype='i8')
        a['local_ns']=((a['SyncTime_TTT']-a['SyncTime_TTT'][0])*8).astype('i8')
        a={k:np.asarray(a[k],dtype=dtype) for k,dtype in SCALAR_DTYPES.items()}
        acq=AcquisitionSettings.from_metadata(parameters=source.metadata['parameters'],strings=source.metadata['strings'],hardware=row['metadata']['hardware'])
        batch=ColumnBatch(seg,0,len(a['EventID']),a)
        prepared=prepare_batch(batch,baseline,FeatureBuilder(acq),source=source)
        original=prepared_columns(prepared)
        t=a['local_ns'];n=len(t);bid=t//60000000000;nb=int(bid[-1])+1
        q=w['q60'].sum(axis=1).astype('f8');wave_good=w['good']
        for profile in PROFILES:
            name=profile['name'];cfg=baseline.validated_replace(
                profile_name=name,dt_min_ns=profile['lo'],dt_max_ns=profile['hi'],
                prompt=baseline.prompt.validated_replace(low=profile['plow']),
                delayed=baseline.delayed.validated_replace(low=profile['dlow']),
                multiplicity=baseline.multiplicity.validated_replace(population=profile['mult'],
                    main_like_window=baseline.multiplicity.main_like_window if profile['mult']=='main_like' else None),
                veto=baseline.veto.validated_replace(ch2_threshold_adc=profile['veto'],ch3_threshold_adc=profile['veto'],post_ns=profile['post']))
            records=dict(original)
            if not profile.get('native'):
                records.update(qsum_adc_sample=q,energy_value=q,energy_status=np.where(wave_good,0,1).astype('u1'),main_pass=wave_good)
            tag=tag_codes(original['signal_ch2'],original['signal_ch3']).copy()
            if profile['veto']!=30:
                tag=np.where(tag==2,2,((a['PulseHeight_CH2']>=profile['veto'])|(a['PulseHeight_CH3']>=profile['veto'])).astype('u1'))
            if profile['shower']:
                tag[w['saturation']|(q>=100000)]=1
            records['tag']=tag
            ev=PairEvaluator(records,seg,cfg);left,right=ev.context_margins()
            counts=np.zeros((nb,len(SHIFTS)),dtype='i8');dh=np.zeros((len(SHIFTS),len(dtedges)-1),dtype='i8')
            for j,shift in enumerate(SHIFTS):
                p,d=pair_indices(t,cfg,shift);moved=t[d]-shift
                _,mask,context,extra=ev.evaluate_indices(p,d,delayed_ns=moved if shift else None)
                blocklo=bid[p]*60000000000;blockhi=np.minimum(blocklo+60000000000,int(t[-1])+1)
                covered=(bid[p]==bid[d])&(t[p]-left>=blocklo)&(moved+right<=blockhi)
                if shift:covered&=(t[d]-cfg.veto.post_ns>=blocklo)&(t[d]+cfg.veto.pre_ns+1<=blockhi)
                mask[~covered]|=2048
                mask,_=finish_graph(mask,p,d,n,cfg);ok=mask==0;p=p[ok];d=d[ok];dt=moved[ok]-t[p]
                counts[:,j]=np.bincount(bid[p],minlength=nb);dh[j]=np.histogram(dt,dtedges)[0]
                if name in ['wave_matched','wave_shower1ms']:
                    for k in range(len(p)):
                        accepted_rows.append(dict(profile=name,file_index=ix,file=row['file'],file_sha256=seg.file_sha256,tree_cycle=seg.tree_cycle,
                            shift_ns=shift,prompt_entry=int(p[k]),delayed_entry=int(d[k]),prompt_ttt=int(a['SyncTime_TTT'][p[k]]),
                            delayed_ttt=int(a['SyncTime_TTT'][d[k]]),dt_ns=int(dt[k]),prompt_q=float(records['energy_value'][p[k]]),delayed_q=float(records['energy_value'][d[k]]),
                            prompt_tail=float(1-w['q60'][p[k]].sum()/max(w['q220'][p[k]].sum(),1)),
                            delayed_tail=float(1-w['q60'][d[k]].sum()/max(w['q220'][d[k]].sum(),1)),
                            prompt_unix=row['metadata']['acquisition_start_unix_time']+t[p[k]]*1e-9))
            hist.setdefault(name,np.zeros_like(dh));hist[name]+=dh
            c=counts.sum(axis=0);ex=counts[:,0]-counts[:,1:].mean(axis=1)
            summary.append(dict(profile=name,file=row['file'],file_index=ix,group=row['group'],elapsed_s=seg.elapsed_ns*1e-9,
                                on=int(c[0]),off_total=int(c[1:].sum()),excess=float(c[0]-c[1:].mean()),block_variance=float(nb*np.var(ex,ddof=1))))
            for j,c in enumerate(counts):
                blocks.append(dict(profile=name,file_index=ix,block=j,counts=c.tolist(),exposure_s=min(60,(int(t[-1])-j*60000000000)*1e-9)))
        print(ix+1,row['file'],'done',flush=True)
    pq.write_table(pa.Table.from_pylist(accepted_rows),dest/'candidate_controls.parquet',compression='zstd')
    with (dest/'per_file.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(summary[0]));writer.writeheader();writer.writerows(summary)
    (dest/'blocks.json').write_text(json.dumps(blocks))
    np.savez_compressed(dest/'dt_histograms.npz',edges_ns=dtedges,**hist)
    aggregate=[]
    for p in PROFILES:
        s=[r for r in summary if r['profile']==p['name']];on=sum(r['on'] for r in s);off=sum(r['off_total'] for r in s);T=sum(r['elapsed_s'] for r in s)
        aggregate.append(dict(profile=p['name'],on=on,off_mean=off/4,excess=on-off/4,
            se_blocks=float(np.sqrt(sum(r['block_variance'] for r in s))),elapsed_s=T,excess_hz=(on-off/4)/T))
    (dest/'summary.json').write_text(json.dumps(aggregate,indent=2));print(json.dumps(aggregate,indent=2),flush=True)


if __name__=='__main__':run()
