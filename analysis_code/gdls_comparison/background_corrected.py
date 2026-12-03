#!/usr/bin/env python3
"""Paired background subtraction and response/correlation checks for container_a.

0.1 background identity confirmed by the user on 2026-09-23. No event is
classified as a neutron by its charge alone. All rates use elapsed time.
"""
import csv
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.optimize import curve_fit, minimize_scalar
from scipy.special import erfc

BASE = Path('/home/sgwon/MD/data/container_a/comparison_0p1_vs_0p6')
OUT = BASE / 'background_corrected'
OUT.mkdir(exist_ok=True)
META = {(m['liquid'],m['source']):m for m in json.loads((BASE/'summary.json').read_text())}
LIQ = ['0.1','0.6']
SOURCES = ['Cs','Co60','AmBe','Cf']
COL = {'0.1':'#087F9C','0.6':'#E87932'}
DATA = {}
for liq in LIQ:
    for src in SOURCES+['background']:
        name = 'background_candidate' if (liq,src)==('0.1','background') else src
        m = META[liq,name]
        z = np.load(BASE/'cache'/f'{liq}_{name}.npz')
        t = z['ttt'].astype('i8')
        DATA[liq,src] = dict(q=z['q60'].sum(axis=1).astype('f8'),
            q220=z['q220'].sum(axis=1).astype('f8'), good=z['good'],
            good220=z['good220'], saturation=z['saturation'], coinc=z['coinc'],
            positive_channels=(z['q60']>0).all(axis=1),
            peak=z['peak'], height=z['height'], ttt=t,
            ts=(t-int(t[0]))*8e-9, T=m['elapsed_s'], meta=m)
        z.close()

plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False,
    'axes.edgecolor':'#AAB6C1','text.color':'#182D43','axes.labelcolor':'#394F65',
    'xtick.color':'#394F65','ytick.color':'#394F65','pdf.fonttype':42})

def writecsv(name,rows):
    with (OUT/name).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def selection(d, gate='q', quality='good'):
    if quality=='include_saturation':
        # Saturated integrals are censored lower estimates, never recovered energy.
        length=d['meta']['hardware']['record_length']
        return ((d['peak']>=110)&(d['peak']+20<=length)&(d['height']>0)).all(axis=1)&d['coinc']&d['positive_channels']
    return d['good220' if gate=='q220' else 'good']

def rawhist(d,edges,scale=1.,gate='q',quality='good'):
    g=selection(d,gate,quality)
    return np.histogram(d[gate][g]/scale,edges)[0]

def nethist(liq,src,edges,scale=1.,gate='q',quality='good'):
    d,b=DATA[liq,src],DATA[liq,'background']
    h,hb=rawhist(d,edges,scale,gate,quality),rawhist(b,edges,scale,gate,quality)
    return h/d['T']-hb/b['T'],h/d['T']**2+hb/b['T']**2

def band(liq,src,lo=0.,hi=np.inf,scale=1.,gate='q',quality='good',blocks=20):
    rr=[]
    for key in [src,'background']:
        d=DATA[liq,key];g=selection(d,gate,quality)&(d[gate]/scale>=lo)&(d[gate]/scale<hi)
        count=int(g.sum());r=count/d['T'];var=count/d['T']**2
        h=np.histogram(d['ts'][g],np.linspace(0,d['T'],blocks+1))[0]
        blockvar=float(np.var(h/(d['T']/blocks),ddof=1)/blocks)
        rr.append((r,var,blockvar,count))
    return dict(net_hz=rr[0][0]-rr[1][0],se_poisson_hz=np.sqrt(rr[0][1]+rr[1][1]),
        se_block_hz=np.sqrt(rr[0][2]+rr[1][2]),source_hz=rr[0][0],background_hz=rr[1][0],
        source_n=rr[0][3],background_n=rr[1][3])

def savefig(fig,name):
    fig.savefig(OUT/f'{name}.png',dpi=180,facecolor='white')
    fig.savefig(OUT/f'{name}.pdf',facecolor='white')
    plt.close(fig)

def main():
    rows=[]
    for src in SOURCES:
        for liq in LIQ:
            r=band(liq,src)
            d,b=DATA[liq,src],DATA[liq,'background']
            rows.append(dict(source=src,liquid=liq,**r,
                gross_all_hz=len(d['q'])/d['T'],background_all_hz=len(b['q'])/b['T'],
                net_all_hz=len(d['q'])/d['T']-len(b['q'])/b['T'],
                se_net_all_hz=np.sqrt(len(d['q'])/d['T']**2+len(b['q'])/b['T']**2),
                saturated_fraction=float(d['saturation'].mean()),elapsed_s=d['T']))
    writecsv('net_rates.csv',rows)
    print('NET RATES',json.dumps(rows,indent=2),flush=True)
    bins=np.arange(0,402000,2000.)
    npz={'edges':bins}
    for src in SOURCES:
        for liq in LIQ:
            y,v=nethist(liq,src,bins)
            npz[f'{liq}_{src}_net_hz']=y;npz[f'{liq}_{src}_variance_hz2']=v
            assert np.isclose(y.sum(),band(liq,src,0,bins[-1])['net_hz'])
    np.savez_compressed(OUT/'background_subtracted_histograms.npz',**npz)
    fig,axs=plt.subplots(2,2,figsize=(13.333333,7.5))
    for ax,src in zip(axs.flat,SOURCES):
        lim={'Cs':40000,'Co60':100000,'AmBe':40000,'Cf':200000}[src]
        e=np.arange(0,402000,{'Cs':250,'Co60':500,'AmBe':500,'Cf':2000}[src])
        visible=[]
        for liq in LIQ:
            y,v=nethist(liq,src,e);den=band(liq,src)['net_hz']
            visible.extend((y/den)[e[:-1]<lim])
            ax.stairs(y/den,e,color=COL[liq],lw=1.6,label=f'{liq}% source - background')
        ax.set(xlim=(0,lim),xlabel='adc charge',ylabel='Normalized fraction')
        ax.set_yscale('symlog',linthresh=1e-4,linscale=.5)
        ax.set_ylim(min(-2e-5,min(visible)*1.25),max(visible)*1.4)
        ax.set_title(src,loc='left',fontweight='bold',fontsize=17)
        ax.legend(frameon=False,fontsize=10);ax.axhline(0,color='gray',lw=.6)
        ax.grid(axis='y',alpha=.18)
        ax.ticklabel_format(axis='x',style='plain',useOffset=False)
    fig.subplots_adjust(left=.083,right=.977,bottom=.085,top=.95,wspace=.23,hspace=.35)
    savefig(fig,'charge_spectra_normalized')
    fig,axs=plt.subplots(2,2,figsize=(13.333333,7.5))
    for i,src in enumerate(['AmBe','Cf']):
        for j in range(2):
            ax=axs[j,i]
            visible=[]
            fullvisible=[]
            for liq in LIQ:
                y,v=nethist(liq,src,bins)
                center=(bins[:-1]+bins[1:])/2
                window=(center>=40000)&(center<180000)
                visible.extend((y-np.sqrt(v))[window]);visible.extend((y+np.sqrt(v))[window])
                fullwindow=center<200000
                fullvisible.extend((y-np.sqrt(v))[fullwindow]);fullvisible.extend((y+np.sqrt(v))[fullwindow])
                ax.stairs(y,bins,color=COL[liq],lw=1.5,label=f'{liq}% source - background')
                ax.fill_between((bins[:-1]+bins[1:])/2,y-np.sqrt(v),y+np.sqrt(v),color=COL[liq],alpha=.14,step='mid')
            ax.set(xlim=(0,200000) if j==0 else (40000,180000),
                xlabel='adc charge',ylabel='Net counts / s / 2,000 ADC bin')
            if j==0:
                ax.set_yscale('symlog',linthresh=.03,linscale=.5)
                lowlim=min(-.03,min(fullvisible)*1.2);uplim=max(fullvisible)*1.7
                ax.set_ylim(lowlim,uplim)
                ax.set_yticks([tick for tick in [-.1,0,.1,1,10,100,1000,10000] if lowlim<=tick<=uplim])
            else:ax.set_ylim(min(-.05,min(visible)*1.15),max(visible)*1.15)
            ax.set_title(src if j==0 else f'{src} — high-charge region',loc='left',fontweight='bold')
            ax.axhline(0,color='gray',lw=.6);ax.legend(frameon=False,fontsize=10);ax.grid(alpha=.17)
    fig.subplots_adjust(left=.08,right=.977,bottom=.085,top=.95,wspace=.23,hspace=.37)
    savefig(fig,'AmBe_Cf_background_subtracted')
    # Fine gamma spectra for response-landmark assessment.
    fig,axs=plt.subplots(1,2,figsize=(13.333333,4.6))
    for ax,src in zip(axs,['Cs','Co60']):
        e=np.arange(0,80200,200.)
        for liq in LIQ:
            y,v=nethist(liq,src,e)
            ax.stairs(y,e,color=COL[liq],label=f'{liq}%',lw=1.6)
        ax.set(xlim=(0,30000 if src=='Cs' else 65000),ylim=(-.1,None),xlabel='adc charge',ylabel='Net counts / s / 200 ADC bin',title=src)
        ax.legend(frameon=False);ax.grid(alpha=.2)
    fig.tight_layout();savefig(fig,'gamma_net_fine')
    rows=[]
    for src in SOURCES:
        for lo,hi in [(0,4000),(4000,np.inf),(40000,80000),(80000,120000),(100000,150000),(150000,200000)]:
            a,b=[band(liq,src,lo,hi) for liq in LIQ]
            valid=a['net_hz']>3*a['se_poisson_hz'] and b['net_hz']>3*b['se_poisson_hz']
            ratio=b['net_hz']/a['net_hz'] if valid else np.nan
            rows.append(dict(source=src,low_adc=lo,high_adc=hi,net_0p1_hz=a['net_hz'],net_0p6_hz=b['net_hz'],
                ratio=ratio,se_0p1_hz=a['se_poisson_hz'],se_0p6_hz=b['se_poisson_hz']))
    writecsv('net_charge_bands.csv',rows)
    # Time stationarity and saturation checks, retained for auditing.
    rows=[]
    for (liq,src),d in DATA.items():
        for i,h in enumerate(np.histogram(d['ts'][d['good']],np.linspace(0,d['T'],21))[0]):
            rows.append(dict(liquid=liq,source=src,block=i,mid_time_s=(i+.5)*d['T']/20,selected_rate_hz=h/(d['T']/20)))
    writecsv('run_stability.csv',rows)
    print('Outputs:',OUT,flush=True)

if __name__=='__main__':main()
