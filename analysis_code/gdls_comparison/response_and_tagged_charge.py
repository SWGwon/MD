#!/usr/bin/env python3
"""Empirical response sensitivity and accidental/background-subtracted pair charge.

Neither gamma quantiles nor pair excess identify a pure Gd capture component.
The outputs explicitly preserve that distinction.
"""
import json
import numpy as np
import matplotlib.pyplot as plt
from background_corrected import BASE,OUT,DATA,LIQ,SOURCES,COL,nethist,band,writecsv,savefig

def quantiles(liq,src,gate='q'):
    e=np.arange(0,500100,100.)
    y,_=nethist(liq,src,e,gate=gate)
    cumulative=np.cumsum(y)
    # At the requested central quantiles the net spectrum is positive. Negative
    # high-charge bins are retained and are not rectified to fabricate counts.
    p=np.array([.1,.25,.5,.75,.9])
    result=[]
    for target in p*cumulative[-1]:
        j=int(np.flatnonzero(cumulative>=target)[0])
        prev=cumulative[j-1] if j else 0.
        assert y[j]>0
        result.append(e[j]+(target-prev)/y[j]*(e[j+1]-e[j]))
    return np.array(result)

def prior_counts(t,lo,hi):
    """All earlier partners with lo <= dt < hi, using 8 ns timestamp ticks."""
    return np.searchsorted(t,t-int(round(lo*125)),side='right')-np.searchsorted(t,t-int(round(hi*125)),side='right')

def tagged(d,edges,scale=1.,threshold=4000.,start=2.,off=(500.,1500.),blocks=20):
    g=d['good']&(d['q']/scale>=threshold)
    t=d['ttt'][g];q=d['q'][g]/scale;ts=d['ts'][g]
    on=prior_counts(t,start,100.);late=prior_counts(t,*off)
    alpha=(100.-start)/(off[1]-off[0]);w=on-alpha*late
    h=np.histogram(q,edges,weights=w)[0]
    hb=np.histogram2d(ts,q,bins=[np.linspace(0,d['T'],blocks+1),edges],weights=w)[0]
    rates=hb/(d['T']/blocks)
    covariance=np.cov(rates,rowvar=False,ddof=1)/blocks
    return dict(y=h/d['T'],cov=covariance,net=float(w.sum()/d['T']),
        se=float(np.std(np.sum(rates,axis=1),ddof=1)/np.sqrt(blocks)),
        on=int(on.sum()),off=int(late.sum()),alpha=alpha,block_rates=rates)

def nettag(liq,src,edges,scale=1.,threshold=4000.,start=2.,off=(500.,1500.),blocks=20):
    a=tagged(DATA[liq,src],edges,scale,threshold,start,off,blocks)
    b=tagged(DATA[liq,'background'],edges,scale,threshold,start,off,blocks)
    return dict(y=a['y']-b['y'],cov=a['cov']+b['cov'],net=a['net']-b['net'],
        se=np.hypot(a['se'],b['se']),source=a,background=b)

def main():
    # Independent direct enumeration checks indexing and endpoint conventions.
    t=np.array([0,250,499,500,12499,12500,62500,187500],dtype='i8')
    for lo,hi in [(2,100),(4,100),(500,1500)]:
        expected=np.array([sum(lo*125<=int(v-u)<hi*125 for u in t[:i]) for i,v in enumerate(t)])
        assert np.array_equal(prior_counts(t,lo,hi),expected)
    rows=[];scales={}
    for gate in ['q','q220']:
        for src in ['Cs','Co60']:
            a,b=[quantiles(liq,src,gate) for liq in LIQ]
            for p,x,y in zip([.1,.25,.5,.75,.9],a,b):
                rows.append(dict(gate=gate,source=src,quantile=p,charge_0p1=x,charge_0p6=y,ratio=y/x))
            if gate=='q':scales[src]=float(b[2]/a[2])
    writecsv('gamma_response_quantiles.csv',rows)
    (OUT/'empirical_response_scales.json').write_text(json.dumps(scales,indent=2))
    print('Empirical median-alignment scales:',scales,flush=True)
    fig,axs=plt.subplots(1,2,figsize=(13.3333,4.5))
    for ax,src in zip(axs,['Cs','Co60']):
        s=scales[src];e=np.arange(0,80200,200.)
        for liq in LIQ:
            y,v=nethist(liq,src,e,scale=s if liq=='0.6' else 1)
            den=band(liq,src)['net_hz']
            ax.stairs(y/den,e,color=COL[liq],lw=1.6,label=f'{liq}%' + (f' / {s:.3f}' if liq=='0.6' else ''))
        ax.set(xlim=(0,23000 if src=='Cs' else 50000),xlabel='Scaled adc charge',ylabel='Normalized fraction',title=f'{src}: empirical horizontal alignment')
        ax.axhline(0,color='gray',lw=.6);ax.legend(frameon=False);ax.grid(alpha=.2)
    fig.tight_layout();savefig(fig,'gamma_response_alignment')
    # Vary horizontal response scale. This is a sensitivity study, not MeV calibration.
    rows=[];nominal={}
    for src in ['AmBe','Cf']:
        for scale in sorted(set(np.linspace(1,1.8,33).tolist()+list(scales.values()))):
            for lo,hi in [(4000,np.inf),(40000,80000),(80000,120000),(100000,150000)]:
                a=band('0.1',src,lo,hi);b=band('0.6',src,lo,hi,scale=scale)
                ratio=b['net_hz']/a['net_hz']
                se=np.hypot(b['se_poisson_hz']/a['net_hz'],ratio*a['se_poisson_hz']/a['net_hz'])
                rows.append(dict(source=src,scale_0p6=scale,low_reference_adc=lo,high_reference_adc=hi,
                    net_0p1_hz=a['net_hz'],net_0p6_hz=b['net_hz'],ratio=ratio,ratio_se_poisson=se))
                if lo==100000 and (scale==1 or scale in scales.values()):
                    nominal[src,str(scale)]=rows[-1];print('HIGH CHARGE',rows[-1],flush=True)
    writecsv('response_scale_sensitivity.csv',rows)
    fig,axs=plt.subplots(2,2,figsize=(13.3333,7.5))
    for i,src in enumerate(['AmBe','Cf']):
        e=np.arange(0,252000,2000.)
        ax=axs[0,i]
        center=(e[:-1]+e[1:])/2;window=(center>=40000)&(center<160000);visible=[]
        y,v=nethist('0.1',src,e)
        visible.extend(y[window])
        ax.stairs(y,e,color=COL['0.1'],lw=1.7,label='0.1%')
        for k,control in enumerate(['Co60','Cs']):
            scale=scales[control];y,v=nethist('0.6',src,e,scale)
            visible.extend(y[window])
            ax.stairs(y,e,color=COL['0.6'],lw=1.7,ls='-' if k==0 else '--',label=f'0.6% / {scale:.3f} ({control})')
        ax.set(xlim=(40000,160000),xlabel='Scaled adc charge',ylabel='Net counts / s / 2,000 ADC bin',title=src)
        ax.set_ylim(min(-.05,min(visible)*1.15),max(visible)*1.2)
        ax.axhline(0,color='gray',lw=.6);ax.legend(frameon=False,fontsize=10);ax.grid(alpha=.2)
        ax=axs[1,i]
        for lo,hi,color in [(40000,80000,'#666666'),(80000,120000,'#9467bd'),(100000,150000,'#C85037')]:
            rr=[r for r in rows if r['source']==src and r['low_reference_adc']==lo]
            x=np.array([r['scale_0p6'] for r in rr]);y=np.array([r['ratio'] for r in rr]);err=np.array([r['ratio_se_poisson'] for r in rr])
            ax.plot(x,y,color=color,label=f'{lo/1000:.0f}k–{hi/1000:.0f}k')
            ax.fill_between(x,y-err,y+err,color=color,alpha=.14)
        ax.axvspan(min(scales.values()),max(scales.values()),color=COL['0.6'],alpha=.13)
        ax.axhline(1,color='gray',lw=.9,ls='--');ax.set(xlim=(1,1.8),xlabel='Horizontal scale divisor for 0.6%',ylabel='Net rate ratio: 0.6% / 0.1%',title=f'{src}: charge-window sensitivity')
        ax.legend(frameon=False,fontsize=10);ax.grid(alpha=.2)
    fig.subplots_adjust(left=.08,right=.98,bottom=.085,top=.95,wspace=.24,hspace=.37)
    savefig(fig,'response_scale_sensitivity')
    # Longer integration and inclusion of censored saturation for rate sensitivity.
    rows=[]
    for src in SOURCES:
        for gate,quality in [('q','good'),('q220','good'),('q','include_saturation')]:
            for liq in LIQ:
                for lo,hi in [(0,np.inf),(4000,np.inf),(100000,150000)]:
                    rows.append(dict(source=src,liquid=liq,gate=gate,quality=quality,lo=lo,hi=hi,**band(liq,src,lo,hi,gate=gate,quality=quality)))
    writecsv('gate_saturation_sensitivity.csv',rows)
    # Supplement: charge distributions tagged with short time correlations,
    # with accidental AND real-background subtraction. All pairs, not neutrons.
    e=np.arange(0,304000,4000.);rows=[];saved={'edges':e};central={}
    for src in SOURCES:
        for liq in LIQ:
            for start in [2.,4.,6.,10.]:
                r=nettag(liq,src,e,start=start)
                rows.append(dict(source=src,liquid=liq,start_us=start,end_us=100.,threshold_adc=4000.,
                    scale_0p6=1.,off_start_us=500.,off_end_us=1500.,net_pairs_hz=r['net'],se_blocks_hz=r['se'],
                    source_excess_pairs_hz=r['source']['net'],background_excess_pairs_hz=r['background']['net']))
                if start==2:
                    central[liq,src]=r
                    saved[f'{liq}_{src}_net_pairs_hz']=r['y'];saved[f'{liq}_{src}_covariance']=r['cov']
            if src in ['AmBe','Cf']:
                for scale in [scales['Co60'],scales['Cs']] if liq=='0.6' else [1.]:
                    for off in [(500.,1500.),(2000.,3000.),(10000.,11000.)]:
                        r=nettag(liq,src,e,scale=scale,off=off)
                        rows.append(dict(source=src,liquid=liq,start_us=2.,end_us=100.,threshold_adc=4000.,
                            scale_0p6=scale,off_start_us=off[0],off_end_us=off[1],net_pairs_hz=r['net'],se_blocks_hz=r['se'],
                            source_excess_pairs_hz=r['source']['net'],background_excess_pairs_hz=r['background']['net']))
    writecsv('correlation_window_sensitivity.csv',rows)
    np.savez_compressed(OUT/'correlation_tagged_charge.npz',**saved)
    fig,axs=plt.subplots(2,2,figsize=(13.3333,7.5))
    for ax,src in zip(axs.flat,['AmBe','Cf','Cs','Co60']):
        for liq in LIQ:
            r=central[liq,src];y=r['y'];se=np.sqrt(np.maximum(np.diag(r['cov']),0))
            ax.stairs(y,e,color=COL[liq],lw=1.6,label=f'{liq}%')
            ax.fill_between((e[:-1]+e[1:])/2,y-se,y+se,color=COL[liq],alpha=.16,step='mid')
        ax.set(xlim=(0,160000),xlabel='Delayed adc charge',ylabel='Net pairs / s / 4,000 ADC bin',title=src)
        ax.axhline(0,color='gray',lw=.7);ax.grid(alpha=.2);ax.legend(frameon=False)
    fig.suptitle('Correlation-tagged charge: 2–100 us; accidental and real background subtracted',fontsize=14)
    fig.subplots_adjust(left=.08,right=.98,bottom=.08,top=.90,wspace=.23,hspace=.36)
    savefig(fig,'correlation_tagged_charge')
    print('TAGGED CENTRAL',[(k,v['net'],v['se']) for k,v in central.items()],flush=True)
    # PSD cross-check, in matched empirical charge range; direct distribution,
    # no fitted neutron peak and no extrapolated capture efficiency.
    te=np.linspace(-.15,.4,111);fig,axs=plt.subplots(1,2,figsize=(13.3333,4.7));rows=[]
    for ax,liq in zip(axs,LIQ):
        scale=quantiles('0.6','Co60','q220')[2]/quantiles('0.1','Co60','q220')[2] if liq=='0.6' else 1.
        for src,col in [('Cs','#aaaaaa'),('Co60','#444444'),('AmBe','#C85037'),('Cf','#377EC8')]:
            hs=[];vs=[]
            for key in [src,'background']:
                d=DATA[liq,key];g=d['good220']&(d['q220']/scale>=10000)&(d['q220']/scale<30000)
                tail=1-d['q'][g]/d['q220'][g]
                h=np.histogram(tail,te)[0];hs.append(h/d['T']);vs.append(h/d['T']**2)
            y=hs[0]-hs[1];v=vs[0]+vs[1];den=y.sum()
            ax.stairs(y/den,te,color=col,label=src,lw=1.5)
            rows.append(dict(liquid=liq,source=src,scale=scale,net_hz=float(den),net_high_tail_hz=float(y[te[:-1]>=.12].sum()),
                high_tail_se_hz=float(np.sqrt(v[te[:-1]>=.12].sum()))))
        ax.set(xlim=(-.1,.3),xlabel='(Q220 - Q60) / Q220',ylabel='Normalized net fraction',title=f'{liq}%: matched charge range')
        ax.legend(frameon=False);ax.grid(alpha=.2);ax.axhline(0,color='gray',lw=.6)
    fig.tight_layout();savefig(fig,'background_subtracted_psd_check');writecsv('psd_diagnostic.csv',rows)

if __name__=='__main__':main()
