#!/usr/bin/env python3
"""Reproducible, identical waveform extraction for the two container_a liquids."""
import argparse
import hashlib
import json
import time
from pathlib import Path
import numpy as np
import uproot

RUNS = [
 ('0.1','Cs','Cs_10min_run005'),
 ('0.6','Cs','0.6GdLS/without_PE_Cs137_10min_run002'),
 ('0.1','Co60','Co60_10min_run002'),
 ('0.6','Co60','0.6GdLS/without_PE_Co60_10min_run007'),
 ('0.1','AmBe','AmBe_10min_run003'),
 ('0.6','AmBe','0.6GdLS/without_PE_AmBe_10min_run008'),
 ('0.1','Cf','Cf_1hour_run004'),
 ('0.6','Cf','0.6GdLS/without_PE_Cf_10min_run009'),
 ('0.1','background_candidate','without_PE_2nd_run011_part42'),
 ('0.6','background','0.6GdLS/without_PE_background_run001'),
]

def extract(w, native_baseline):
    n, _, length = w.shape
    peak = w.argmin(axis=2)
    pedestal = w[:,:,:100].mean(axis=2)
    native = w[:,:,:native_baseline].mean(axis=2)
    mn = w.min(axis=2)
    height = pedestal - mn
    qs = []
    for post in [20,100]:
        ix = peak[:,:,None] + np.arange(-10,post)[None,None,:]
        valid = (ix >= 0) & (ix < length)
        val = np.take_along_axis(w,np.clip(ix,0,length-1),axis=2)
        q = ((pedestal[:,:,None]-val)*valid).sum(axis=2)
        qs.append(q)
    valid60 = ((peak>=110)&(peak+20<=length)&(mn>1)&(height>0)&(qs[0]>0)).all(axis=1)
    coinc = np.abs(peak[:,0]-peak[:,1])<=10
    valid220 = valid60 & (peak+100<=length).all(axis=1)
    gate_n=np.minimum(peak+20,length)-np.maximum(peak-10,0)
    return dict(q60=qs[0].astype('f4'),q220=qs[1].astype('f4'),
                native_q60=(qs[0]+(native-pedestal)*gate_n).astype('f4'),
                baseline=pedestal.astype('f4'),rms=w[:,:,:100].std(axis=2).astype('f4'),
                height=height.astype('f4'),peak=peak.astype('u2'),
                good=valid60&coinc,good220=valid220&coinc,
                saturation=(mn<=1).any(axis=1),coinc=coinc)

def process(base,out,liquid,source,stem):
    tag=f'{liquid}_{source}'
    dest=out/'cache'/f'{tag}.npz'
    if dest.exists():
        print('cached',tag,flush=True)
        return json.loads((out/'cache'/f'{tag}.json').read_text())
    start=time.monotonic()
    meta_path=base/f'{stem}.dat.run.json'
    m=json.loads(meta_path.read_text())
    length=m['hardware']['record_length']; mask=m['hardware']['record_mask']
    raw=base/f'{stem}.dat'; root=base/f'{stem}_prod.root'
    pieces={}; sha=hashlib.sha256(); n=0; validation={}
    def add(w,ttt,ids):
        nonlocal n
        r=extract(w,m['hardware']['dsp_baseline_samples'])
        r.update(ttt=ttt.copy(),event_id=ids.copy())
        for k,v in r.items(): pieces.setdefault(k,[]).append(v)
        n+=len(ttt)
    if raw.exists():
        dt=np.dtype([('ttt','<u8'),('id','<u4'),('length','<u4'),('mask','<u2'),('pattern','<u2'),('counter','<u4'),('wave','<u2',(mask.bit_count(),length))])
        assert dt.itemsize==m['raw_event_bytes']
        assert raw.stat().st_size==dt.itemsize*m['recorded_events']
        with raw.open('rb') as f:
            while data:=f.read(dt.itemsize*8192):
                sha.update(data); a=np.frombuffer(data,dtype=dt)
                assert np.all(a['length']==length) and np.all(a['mask']==mask)
                assert np.array_equal(a['id'],np.arange(n,n+len(a)))
                add(a['wave'][:,:2],a['ttt'],a['id'])
        assert sha.hexdigest()==m['raw_output_sha256'],str(raw)
        validation['raw_sha256_verified']=True
        used=raw
    else:
        used=root
        with root.open('rb') as f:
            while data:=f.read(16*1024*1024): sha.update(data)
        with uproot.open(root) as f:
            tree=f['phys_tree']; assert tree.num_entries==m['recorded_events']
            assert json.loads(str(f['RunMetadata']))==m
            for a in tree.iterate(['Waveform_CH0','Waveform_CH1','SyncTime_TTT','EventID'],step_size=8192,library='np'):
                w=np.stack([np.stack(a[f'Waveform_CH{c}']) for c in [0,1]],axis=1)
                add(w,a['SyncTime_TTT'],a['EventID'])
        validation['root_embedded_metadata_matches_sidecar']=True
    arrays={k:np.concatenate(v) for k,v in pieces.items()}
    assert n==m['recorded_events']
    assert np.all(np.diff(arrays['ttt'].astype('i8'))>0)
    timing=m['timing_summary']
    assert int(arrays['ttt'][0])==timing['first_extended_ttt']
    assert int(arrays['ttt'][-1])==timing['last_extended_ttt']
    if root.exists():
        with uproot.open(root) as f:
            a=f['phys_tree'].arrays(['Charge_CH0','Charge_CH1','SyncTime_TTT'],entry_stop=1000,library='np')
        expected=np.stack([a['Charge_CH0'],a['Charge_CH1']],axis=1)
        error=float(np.max(np.abs(arrays['native_q60'][:len(expected)]-expected)))
        assert np.allclose(arrays['native_q60'][:len(expected)],expected,rtol=2e-6,atol=0.02),error
        assert np.array_equal(arrays['ttt'][:len(expected)],a['SyncTime_TTT'])
        validation['native_charge_vs_existing_root_first_1000_max_abs_error']=error
    np.savez_compressed(dest,**arrays)
    good=arrays['good']; q=arrays['q60'][good].sum(axis=1)
    qlong=arrays['q220'][arrays['good220']].sum(axis=1)
    elapsed=timing['elapsed_time_sec']
    ts=(arrays['ttt'].astype('i8')-int(arrays['ttt'][0]))*8e-9
    time_counts,_=np.histogram(ts,bins=np.linspace(0,elapsed,11))
    result=dict(liquid=liquid,source=source,stem=stem,path=str(used),sha256=sha.hexdigest(),
        metadata_sha256=hashlib.sha256(meta_path.read_bytes()).hexdigest(),
        records=n,elapsed_s=elapsed,gross_hz=n/elapsed,gross_poisson_se_hz=np.sqrt(n)/elapsed,
        selected_n=int(good.sum()),selected_hz=float(good.sum()/elapsed),
        selected_fraction=float(good.mean()),saturated_n=int(arrays['saturation'].sum()),
        q60_quantiles=dict(zip(['p10','p25','p50','p75','p90','p99'],np.quantile(q,[.1,.25,.5,.75,.9,.99]).tolist())),
        q220_quantiles=dict(zip(['p10','p25','p50','p75','p90','p99'],np.quantile(qlong,[.1,.25,.5,.75,.9,.99]).tolist())),
        q60_mean=float(q.mean()),baseline_mean=arrays['baseline'].mean(axis=0).tolist(),
        baseline_rms_median=np.median(arrays['rms'],axis=0).tolist(),
        channel_q60_medians=np.median(arrays['q60'][good],axis=0).tolist(),
        ten_time_bin_rates_hz=(time_counts/(elapsed/10)).tolist(),
        hardware=m['hardware'],channels=m['channels'],validation=validation,
        lost_events=m['lost_events'])
    (out/'cache'/f'{tag}.json').write_text(json.dumps(result,indent=2))
    print(tag, 'N',n,'rate',round(n/elapsed,3),'Q50',round(float(np.median(q)),2),
          'Q90',round(float(np.quantile(q,.9)),2),'good',round(float(good.mean()),5),
          'seconds',round(time.monotonic()-start,1),flush=True)
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--base',type=Path,default=Path('/home/sgwon/MD/data/container_a'))
    p.add_argument('--out',type=Path,default=Path('/home/sgwon/MD/data/container_a/comparison_0p1_vs_0p6'))
    args=p.parse_args();(args.out/'cache').mkdir(parents=True,exist_ok=True)
    results=[process(args.base,args.out,*run) for run in RUNS]
    (args.out/'summary.json').write_text(json.dumps(results,indent=2))

if __name__=='__main__':main()
