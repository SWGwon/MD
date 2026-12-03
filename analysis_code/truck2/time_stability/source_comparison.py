#!/usr/bin/env python3
"""Common-waveform all-pair diagnostics against existing 0.6 GdLS controls."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from scipy.optimize import curve_fit
BASE=Path('/home/sgwon/MD');OUT=BASE/'results/truck2/20261002_time_stability'
REF=BASE/'data/container_a/comparison_0p1_vs_0p6'
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.background.core import pair_indices
from ibd_analysis.selection.veto import window_membership

EDGES=dict(dt=np.r_[2.08,np.arange(5,205,5)],q=np.arange(0,105000,5000),tail=np.linspace(-.2,.6,41))
SHIFTS=[0,1000000,2000000,5000000,10000000]

def load(p):
    with np.load(p) as z:return {k:z[k] for k in z.files}

def calculate(w,T,hold=None,vetoed=None,block_s=60):
    all_t=((w['ttt']-w['ttt'][0])*8).astype('i8');q=w['q60'].sum(axis=1)
    good=w['good']&(q>=4000)&(q<100000)
    if hold is not None:good&=hold
    if vetoed is not None:good&=~vetoed
    select=np.flatnonzero(good);t=all_t[select];q=q[select]
    tail=1-w['q60'][select].sum(axis=1)/np.maximum(w['q220'][select].sum(axis=1),1)
    tail[~w['good220'][select]]=np.nan
    nb=max(2,int(np.ceil(T/block_s)));block_ns=int(np.ceil(T/nb*1e9))
    cfg=SimpleNamespace(dt_min_ns=2080,dt_max_ns=200000)
    result={};counts=np.zeros((nb,5),dtype='i8')
    for key,edges in EDGES.items():result[key]=np.zeros((nb,5,len(edges)-1))
    result['q_prompt']=np.zeros((nb,5,len(EDGES['q'])-1))
    for k,shift in enumerate(SHIFTS):
        p,d=pair_indices(t,cfg,shift);dt=(t[d]-t[p]-shift)*1e-3
        bid=np.minimum(all_t[select[p]]//block_ns,nb-1)
        # Both endpoints in the same block; keep a common 10.2ms end margin for all controls.
        ok=(t[d]//block_ns==bid)&(t[p]<(bid+1)*block_ns-10200000)&(t[p]<int(T*1e9)-10200000)
        p=p[ok];d=d[ok];dt=dt[ok];bid=bid[ok]
        result['dt'][:,k]=np.histogram2d(bid,dt,[np.arange(nb+1),EDGES['dt']])[0]
        sel=(dt>=5)&(dt<100)&(q[p]<60000)&(q[d]>=10000)
        counts[:,k]=np.bincount(bid[sel],minlength=nb)
        for key,value in [('q',q[d]),('q_prompt',q[p]),('tail',tail[d])]:
            edges=EDGES['q'] if key=='q_prompt' else EDGES[key]
            result[key][:,k]=np.histogram2d(bid[sel],value[sel],[np.arange(nb+1),edges])[0]
    output={'elapsed_s':T,'on_count':int(counts[:,0].sum()),'off_mean':float(counts[:,1:].sum()/4)}
    for key,h in result.items():
        net=h[:,0]-h[:,1:].mean(axis=1)
        output[key+'_on']=h[:,0].sum(axis=0)/T;output[key+'_off']=h[:,1:].sum(axis=(0,1))/(4*T)
        output[key+'_net']=net.sum(axis=0)/T
        output[key+'_cov']=np.atleast_2d(np.cov(net,rowvar=False,ddof=1))*nb/T**2
    return output


def run():
    dest=OUT/'source_comparison';dest.mkdir(exist_ok=True);results={};inputs=[]
    masks=load(REF/'background_corrected/common_holdoff_masks.npz')
    for src in ['AmBe','Cf','background','Cs','Co60']:
        w=load(REF/'cache'/f'0.6_{src}.npz');m=json.loads((REF/'cache'/f'0.6_{src}.json').read_text())
        T=m['elapsed_s'];results[src]=calculate(w,T,hold=masks[f'0.6_{src}'],block_s=T/20)
        inputs.append(dict(source=src,input=m['path'],sha256=m['sha256'],cache=str(REF/'cache'/f'0.6_{src}.npz')))
        print(src,results[src]['on_count'],results[src]['off_mean'],flush=True)
    rows=json.loads((OUT/'inventory.json').read_text())
    truck={'truck_all':[],'truck_veto':[]}
    for row in rows:
        stem=Path(row['path']).stem;w=load(OUT/'cache'/f'{stem}_wave.npz');a=load(OUT/'cache'/f'{stem}_scalar.npz')
        t=((w['ttt']-w['ttt'][0])*8).astype('i8');tag=(a['PulseHeight_CH2']>=30)|(a['PulseHeight_CH3']>=30)
        veto=window_membership(t,t[tag],20000,200000)
        truck['truck_all'].append(calculate(w,t[-1]*1e-9))
        truck['truck_veto'].append(calculate(w,t[-1]*1e-9,vetoed=veto))
        print(row['file'],flush=True)
    for name,items in truck.items():
        T=sum(r['elapsed_s'] for r in items);r=dict(elapsed_s=T,on_count=sum(r['on_count'] for r in items),off_mean=sum(r['off_mean'] for r in items))
        for key in items[0]:
            if key.endswith('_cov'):r[key]=sum(x[key]*(x['elapsed_s']/T)**2 for x in items)
            elif key.endswith(('_on','_off','_net')):r[key]=sum(x[key]*x['elapsed_s']/T for x in items)
        results[name]=r
    for src in ['AmBe','Cf','Cs','Co60']:
        r=results[src];b=results['background'];net={}
        for key in r:
            if key.endswith('_net'):net[key]=r[key]-b[key]
            elif key.endswith('_cov'):net[key]=r[key]+b[key]
        results[src+'_subtracted']=net
    archive={f'{key}_edges':value for key,value in EDGES.items()};fits={}
    for name,r in results.items():
        archive.update({f'{name}_{key}':value for key,value in r.items()})
        edges=EDGES['dt'];sel=(edges[:-1]>=10)&(edges[1:]<=100)
        y=r['dt_net'][sel];sigma=np.sqrt(np.maximum(np.diag(r['dt_cov'])[sel],1e-12))
        def model(x,area,tau):return area*(np.exp(-x[0]/tau)-np.exp(-x[1]/tau))
        try:
            popt,pcov=curve_fit(model,np.array([edges[:-1][sel],edges[1:][sel]]),y,p0=[max(y.sum(),.01)*2,15],
                               sigma=sigma,absolute_sigma=True,bounds=([0,1],[np.inf,500]))
            chi=float(np.sum(((y-model(np.array([edges[:-1][sel],edges[1:][sel]]),*popt))/sigma)**2))
            fits[name]=dict(tau_us=float(popt[1]),tau_fit_se=float(np.sqrt(pcov[1,1])),chi2=chi,ndof=len(y)-2,
                           caveat='Descriptive 10-100us single exponential fit; diagonal block errors; no pure capture attribution')
        except (ValueError,RuntimeError) as e:fits[name]=dict(error=str(e))
    np.savez_compressed(dest/'histograms.npz',**archive)
    (dest/'fits.json').write_text(json.dumps(fits,indent=2));(dest/'inputs.json').write_text(json.dumps(inputs,indent=2))
    print(json.dumps(fits,indent=2),flush=True)


if __name__=='__main__':run()
