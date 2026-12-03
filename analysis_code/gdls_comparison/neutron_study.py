#!/usr/bin/env python3
"""Exploratory pair-time and pulse-tail diagnostics; never truth neutron counts."""
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.optimize import curve_fit

BASE=Path('/home/sgwon/MD/data/container_a/comparison_0p1_vs_0p6')
OUT=BASE/'neutron_study';OUT.mkdir(exist_ok=True)
S=json.loads((BASE/'summary.json').read_text())
META={(x['liquid'],x['source']):x for x in S}
COLORS={'0.1':'#087F9C','0.6':'#E87932'}
EDGES=np.arange(0,1502,2.)
SOURCES=['AmBe','Cf','Cs','Co60']

def all_pairs(ttt,max_us=1500):
    """All distinct ordered-in-time pairs, not nearest-neighbour intervals."""
    t=np.asarray(ttt,dtype='i8'); delays=[]
    for k in range(1,len(t)):
        d=t[k:]-t[:-k];keep=d<max_us*125
        if not keep.any():break
        delays.append(d[keep]*.008)
    return np.concatenate(delays) if delays else np.array([])

def model(x,a,tau,b):return a*np.exp(-x/tau)+b

def evaluate(t,q,good,elapsed,threshold):
    selected=good&(q>=threshold)
    delay=all_pairs(t[selected]);hist,_=np.histogram(delay,EDGES)
    # 10--100 us signal window, late 500--1500 us accidental control.
    on=int(np.count_nonzero((delay>=10)&(delay<100)))
    off=int(np.count_nonzero((delay>=500)&(delay<1500)))
    alpha=.09;net=on-alpha*off
    result=dict(threshold_adc_sample=threshold,selected_n=int(selected.sum()),on_10_100=on,
        off_500_1500=off,accidental_estimate=alpha*off,excess_pairs_per_s=net/elapsed,
        counting_se_pairs_per_s=float(np.sqrt(on+alpha**2*off)/elapsed),
        interpretation='correlated pair excess, not neutron count; uncertainty ignores shared-event covariance')
    centers=(EDGES[:-1]+EDGES[1:])/2
    fits={}
    for lo in [6,10,20]:
        cut=(centers>=lo)&(centers<200)
        try:
            p,cov=curve_fit(model,centers[cut],hist[cut],p0=[max(hist[cut].max()-off/500,1),30,off/500],
                sigma=np.sqrt(np.maximum(hist[cut],1)),absolute_sigma=True,
                bounds=([0,1,0],[np.inf,1000,np.inf]),maxfev=20000)
            chi=float(np.sum((hist[cut]-model(centers[cut],*p))**2/np.maximum(hist[cut],1)))
            fits[str(lo)]=dict(a=float(p[0]),tau_us=float(p[1]),tau_se_us=float(np.sqrt(cov[1,1])),
                b=float(p[2]),chi2=chi,ndof=int(cut.sum()-3),note='phenomenological exponential; not identified as capture time')
        except (ValueError,RuntimeError) as exc:fits[str(lo)]={'error':str(exc)}
    result['fits']=fits
    return result,hist

all_results=[];hists={};tails={}
for src in SOURCES:
    for liquid in ['0.1','0.6']:
        tag=f'{liquid}_{src}';m=META[liquid,src]
        z=np.load(BASE/'cache'/f'{tag}.npz')
        q=z['q60'].sum(axis=1);qlong=z['q220'].sum(axis=1)
        with np.errstate(divide='ignore',invalid='ignore'):tail=1-q/qlong
        psd_good=z['good220']&(qlong>=10000)&(qlong<30000)
        tails[liquid,src]=tail[psd_good]
        result=dict(liquid=liquid,source=src,elapsed_s=m['elapsed_s'],
            psd_window_q220=[10000,30000],psd_n=int(psd_good.sum()),
            tail_quantiles=np.quantile(tail[psd_good],[.1,.5,.9,.99]).tolist(),selections=[])
        for threshold in [0,4000,10000]:
            r,h=evaluate(z['ttt'],q,z['good'],m['elapsed_s'],threshold)
            hists[liquid,src,threshold]=h
            result['selections'].append(r)
            print(tag,threshold,'excess Hz',round(r['excess_pairs_per_s'],3),
                  '+/-',round(r['counting_se_pairs_per_s'],3),'tau',r['fits']['10'],flush=True)
        all_results.append(result);z.close()
    (OUT/'exploratory_results.json').write_text(json.dumps(all_results,indent=2))

plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False})
fig,axs=plt.subplots(2,2,figsize=(13,8))
for ax,src in zip(axs.flat,SOURCES):
    for liquid in ['0.1','0.6']:
        h=hists[liquid,src,4000];time=META[liquid,src]['elapsed_s']
        off=h[250:750].sum()/500
        ax.stairs((h-off)/time/2,EDGES,color=COLORS[liquid],label=f'{liquid}GdLS',lw=1.5)
    ax.axhline(0,color='gray',lw=.7)
    ax.set(xlim=(0,200),xlabel='Pair delay (us)',ylabel='Excess pairs / s / us',title=src)
    ax.legend(frameon=False);ax.grid(alpha=.2)
fig.suptitle('Exploratory temporal correlation: Q >= 4,000; accidental control 500-1,500 us',fontsize=14)
fig.tight_layout();fig.savefig(OUT/'pair_time_comparison.png',dpi=160);fig.savefig(OUT/'pair_time_comparison.pdf');plt.close(fig)

fig,axs=plt.subplots(1,2,figsize=(13,4.8))
bins=np.linspace(-.12,.35,130)
for ax,liquid in zip(axs,['0.1','0.6']):
    for src,col in [('Cs','#999999'),('Co60','#444444'),('AmBe','#C85037'),('Cf','#377EC8')]:
        ax.hist(tails[liquid,src],bins=bins,density=True,histtype='step',color=col,label=src,lw=1.6)
    ax.set(xlabel='(Q220 - Q60) / Q220',ylabel='Normalized density',title=f'{liquid}GdLS; 10k <= Q220 < 30k')
    ax.legend(frameon=False);ax.grid(alpha=.2)
fig.tight_layout();fig.savefig(OUT/'tail_fraction_controls.png',dpi=160);fig.savefig(OUT/'tail_fraction_controls.pdf');plt.close(fig)
np.savez_compressed(OUT/'pair_histograms.npz',edges_us=EDGES,**{'_'.join(map(str,k)):v for k,v in hists.items()})
