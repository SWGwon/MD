#!/usr/bin/env python3
"""Match the observed minimum inter-trigger interval as a sensitivity check.

Applied to every recorded trigger BEFORE charge cuts. This cannot recover
unrecorded events or supply a measured hardware live time.
"""
import json
import numpy as np
import matplotlib.pyplot as plt
import background_corrected as a
from response_and_tagged_charge import nettag,quantiles

def holdoff_mask(t,us,mode='nonparalyzable'):
    ticks=int(round(us*125))
    if mode=='paralyzable':return np.r_[True,np.diff(t)>=ticks]
    keep=np.zeros(len(t),dtype=bool);last=int(t[0])-ticks
    for i,x in enumerate(t):
        if x-last>=ticks:keep[i]=True;last=x
    return keep

def main():
    t=np.array([0,100,200,300,400,500])
    assert np.array_equal(holdoff_mask(t,2.08),[1,0,0,1,0,0])
    assert np.array_equal(holdoff_mask(t,2.08,'paralyzable'),[1,0,0,0,0,0])
    original={k:dict(d) for k,d in a.DATA.items()}
    masks={};gaprows=[];rows=[];pairrows=[]
    for (liq,src),d in original.items():
        delta=np.diff(d['ttt'])*.008
        gaprows.append(dict(liquid=liq,source=src,record_length=d['meta']['hardware']['record_length'],
            min_gap_us=float(delta.min()),n_gap_under_2p08_us=int(np.sum(delta<2.08)),
            n_raw=len(delta)+1))
    a.writecsv('observed_trigger_gaps.csv',gaprows)
    for h,mode in [(2.08,'nonparalyzable'),(2.08,'paralyzable'),(4.,'nonparalyzable'),(10.,'nonparalyzable')]:
        for k,d in original.items():
            m=holdoff_mask(d['ttt'],h,mode)
            a.DATA[k]=dict(d,good=d['good']&m,good220=d['good220']&m)
            if h==2.08 and mode=='nonparalyzable':masks['_'.join(k)]=m
        for src in a.SOURCES:
            for liq in a.LIQ:
                r=a.band(liq,src)
                rows.append(dict(source=src,liquid=liq,holdoff_us=h,mode=mode,**r))
                if src in ['AmBe','Cf']:
                    for start in [2.08,4.,10.]:
                        rr=nettag(liq,src,np.arange(0,304000,4000.),start=start)
                        pairrows.append(dict(source=src,liquid=liq,holdoff_us=h,mode=mode,start_us=start,
                            net_pairs_hz=rr['net'],se_blocks_hz=rr['se']))
    a.writecsv('common_holdoff_rates.csv',rows)
    a.writecsv('common_holdoff_pairs.csv',pairrows)
    np.savez_compressed(a.OUT/'common_holdoff_masks.npz',**masks)
    for k,d in original.items():
        m=masks['_'.join(k)];a.DATA[k]=dict(d,good=d['good']&m,good220=d['good220']&m)
    # Same four-panel format and labels requested by the user, with matched gaps.
    fig,axs=plt.subplots(2,2,figsize=(13.333333,7.5))
    for ax,src in zip(axs.flat,a.SOURCES):
        lim={'Cs':40000,'Co60':100000,'AmBe':40000,'Cf':200000}[src]
        e=np.arange(0,402000,{'Cs':250,'Co60':500,'AmBe':500,'Cf':2000}[src])
        visible=[]
        for liq in a.LIQ:
            y,v=a.nethist(liq,src,e);den=a.band(liq,src)['net_hz']
            visible.extend((y/den)[e[:-1]<lim])
            ax.stairs(y/den,e,color=a.COL[liq],lw=1.6,label=f'{liq}% source - background')
            assert np.isclose(y.sum(),den)
        ax.set(xlim=(0,lim),xlabel='adc charge',ylabel='Normalized fraction')
        ax.set_yscale('symlog',linthresh=1e-4,linscale=.5)
        ax.set_ylim(min(-2e-5,min(visible)*1.25),max(visible)*1.4)
        ax.set_title(src,loc='left',fontweight='bold',fontsize=17)
        ax.legend(frameon=False,fontsize=10);ax.axhline(0,color='gray',lw=.6);ax.grid(axis='y',alpha=.18)
        ax.ticklabel_format(axis='x',style='plain',useOffset=False)
    fig.subplots_adjust(left=.083,right=.977,bottom=.085,top=.95,wspace=.23,hspace=.35)
    a.savefig(fig,'charge_spectra_normalized_common_holdoff')
    # Net per-time charge spectra, including horizontal-scale sensitivity.
    scales={src:float(quantiles('0.6',src)[2]/quantiles('0.1',src)[2]) for src in ['Cs','Co60']}
    (a.OUT/'empirical_response_scales_common_holdoff.json').write_text(json.dumps(scales,indent=2))
    e=np.arange(0,252000,2000.);x=(e[:-1]+e[1:])/2
    fig,axs=plt.subplots(2,2,figsize=(13.33333,7.5));bandrows=[]
    for i,src in enumerate(['AmBe','Cf']):
        for j in range(2):
            ax=axs[j,i];visible=[]
            curves=[('0.1',1.,'0.1%','-'),('0.6',1.,'0.6%','-')] if j==0 else [
                ('0.1',1.,'0.1%','-'),('0.6',scales['Co60'],f"0.6% / {scales['Co60']:.3f} (Co60)",'-'),
                ('0.6',scales['Cs'],f"0.6% / {scales['Cs']:.3f} (Cs)",'--')]
            for liq,scale,label,ls in curves:
                y,v=a.nethist(liq,src,e,scale)
                ax.stairs(y,e,color=a.COL[liq],lw=1.6,ls=ls,label=label)
                err=np.sqrt(v)
                ax.fill_between(x,y-err,y+err,color=a.COL[liq],alpha=.08,step='mid')
                window=(x>=40000)&(x<180000)
                visible.extend((y-err)[window]);visible.extend((y+err)[window])
            ax.set(xlim=(40000,180000),ylim=(min(-.05,min(visible)*1.1),max(visible)*1.16),
                xlabel='adc charge' if j==0 else 'Scaled adc charge',ylabel='Net counts / s / 2,000 ADC bin',
                title=src if j==0 else f'{src}: gamma-scale sensitivity')
            ax.legend(frameon=False,fontsize=10);ax.axhline(0,color='gray',lw=.6);ax.grid(alpha=.18)
        for scale in [1.,scales['Co60'],scales['Cs']]:
            lo,hi=100000,150000
            v1=a.band('0.1',src,lo,hi);v6=a.band('0.6',src,lo,hi,scale)
            bandrows.append(dict(source=src,scale_0p6=scale,low_reference_adc=lo,high_reference_adc=hi,
                net_0p1_hz=v1['net_hz'],net_0p6_hz=v6['net_hz'],ratio=v6['net_hz']/v1['net_hz']))
    fig.subplots_adjust(left=.08,right=.98,bottom=.085,top=.95,wspace=.24,hspace=.37)
    a.savefig(fig,'matched_acceptance_charge')
    a.writecsv('common_holdoff_high_charge.csv',bandrows)
    pe=np.arange(0,304000,4000.);centers=(pe[:-1]+pe[1:])/2
    fig,axs=plt.subplots(2,2,figsize=(13.3333,7.5));pairbands=[]
    for ax,src in zip(axs.flat,['AmBe','Cf','Cs','Co60']):
        for liq in a.LIQ:
            r=nettag(liq,src,pe,start=2.08)
            se=np.sqrt(np.maximum(np.diag(r['cov']),0))
            ax.stairs(r['y'],pe,color=a.COL[liq],lw=1.6,label=f'{liq}%')
            ax.fill_between(centers,r['y']-se,r['y']+se,color=a.COL[liq],alpha=.16,step='mid')
            pairbands.append(dict(source=src,liquid=liq,scale=1.,net_pairs_hz=r['net'],se_blocks_hz=r['se']))
            if src in ['AmBe','Cf'] and liq=='0.6':
                for scale in scales.values():
                    rr=nettag(liq,src,pe,scale=scale,start=2.08)
                    pairbands.append(dict(source=src,liquid=liq,scale=scale,net_pairs_hz=rr['net'],se_blocks_hz=rr['se']))
        ax.set(xlim=(0,160000),xlabel='Delayed adc charge',ylabel='Net pairs / s / 4,000 ADC bin',title=src)
        ax.axhline(0,color='gray',lw=.7);ax.grid(alpha=.2);ax.legend(frameon=False)
    fig.suptitle('Common 2.08 us holdoff; 2.08–100 us pairs; accidental and real background subtracted',fontsize=13)
    fig.subplots_adjust(left=.08,right=.98,bottom=.08,top=.90,wspace=.23,hspace=.36)
    a.savefig(fig,'correlation_tagged_charge_common_holdoff')
    a.writecsv('common_holdoff_pair_response.csv',pairbands)
    print('COMMON HOLDOFF RATES',[(r['source'],r['liquid'],r['net_hz']) for r in rows if r['holdoff_us']==2.08 and r['mode']=='nonparalyzable'],flush=True)
    print('COMMON HOLDOFF HIGH CHARGE',bandrows,flush=True)
    for k,d in original.items():a.DATA[k]=d

if __name__=='__main__':main()
