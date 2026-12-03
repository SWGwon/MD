#!/usr/bin/env python3
"""Fold baseline/RMS by run age and inspect unchanged original waveforms."""
import csv,json,datetime
from pathlib import Path
import numpy as np
import uproot
from scipy.optimize import curve_fit
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability');DEST=OUT/'baseline_diagnostic';DEST.mkdir(exist_ok=True)

def write(p,rows):
    with p.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main():
    inv=json.loads((OUT/'inventory.json').read_text());byname={r['file']:r for r in inv};ts=list(csv.DictReader((OUT/'time_300s.csv').open()))
    full=[r for r in inv if r['metadata']['timing_summary']['elapsed_time_sec']>3500 and r['group']!='mod004']
    keys=['common_baseline0_median','common_baseline1_median','rms0_median','rms1_median']
    matrices={k:np.array([[float(s[k]) for s in ts if s['file']==r['file']] for r in full]) for k in keys}
    assert all(a.shape==(61,12) for a in matrices.values())
    folded=[];summary={};x=np.arange(12)*5+2.5
    for j in range(12):
        item=dict(age_low_min=j*5,age_high_min=(j+1)*5,n_files=61)
        for k,a in matrices.items():item.update({k:float(np.median(a[:,j])),k+'_p10':float(np.quantile(a[:,j],.1)),k+'_p90':float(np.quantile(a[:,j],.9))})
        folded.append(item)
    for k,a in matrices.items():
        within=a-a.mean(axis=1,keepdims=True);phase=within.mean(axis=0)
        explained=1-np.sum((within-phase)**2)/np.sum(within**2)
        delta=a[:,-1]-a[:,0]
        summary[k]=dict(first5_median=float(np.median(a[:,0])),last5_median=float(np.median(a[:,-1])),
            paired_change_median=float(np.median(delta)),paired_change_p10_p90=np.quantile(delta,[.1,.9]).tolist(),
            within_file_variance_explained_by_common_run_age=float(explained))
    def decay(t,c,A,tau):return c+A*np.exp(-t/tau)
    b,v=curve_fit(decay,x,np.median(matrices[keys[0]],axis=0),p0=[14682,16,15]);summary['folded_baseline_exponential']=dict(asymptote=b[0],amplitude=b[1],tau_minutes=b[2],note='descriptive median-curve fit; not a identified circuit time constant')
    raw=[];examples={};spectra={};freq=np.fft.rfftfreq(100,d=2e-9)/1e6
    for index in [0,12,19,40,48,49]:
        row=inv[index];stem=Path(row['path']).stem
        z=np.load(OUT/'cache'/f'{stem}_scalar.npz');t=(z['SyncTime_TTT'].astype('i8')-int(z['SyncTime_TTT'][0]))*8e-9
        n=len(t);q=z['Charge_CH0']+z['Charge_CH1'];h2=z['PulseHeight_CH2'];h3=z['PulseHeight_CH3']
        masks={'lowtag':(np.maximum(h2,h3)>=30)&(np.maximum(h2,h3)<300),'strongtag':np.maximum(h2,h3)>=1000}
        with uproot.open(row['path'],array_cache=None) as f:
            for age in [0,5,15,30,55]:
                first=int(np.searchsorted(t,age*60+20));last=min(first+2048,n)
                a=f['phys_tree'].arrays([f'Waveform_CH{c}' for c in range(4)],entry_start=first,entry_stop=last,library='np')
                waves=[np.stack(a[f'Waveform_CH{c}']).astype('f8') for c in range(4)]
                dtprev=np.r_[np.inf,np.diff(t)][first:last]
                select=(dtprev>.001)&(q[first:last]>=4000)&(q[first:last]<60000)
                assert select.sum()>100
                for ch,w in enumerate(waves):
                    r=dict(file=row['file'],file_index=index,age_min=age,channel=ch,entry_first=first,entry_stop=last,n_quiet=int(select.sum()))
                    for lo in [0,150,300]:
                        bline=w[select,lo:lo+100];rms=bline.std(axis=1);centered=bline-bline.mean(axis=1,keepdims=True)
                        ramp=(np.arange(100)-49.5);slope=centered@ramp/(ramp@ramp)
                        detrended=centered-slope[:,None]*ramp
                        odd_even=bline[:,::2].mean(axis=1)-bline[:,1::2].mean(axis=1)
                        r.update({f'mean_{lo}':float(np.median(bline.mean(axis=1))),f'rms_{lo}':float(np.median(rms)),
                            f'detrended_rms_{lo}':float(np.median(detrended.std(axis=1))),f'odd_even_abs_{lo}':float(np.median(abs(odd_even)))})
                        if lo==0:
                            # Discrete-period offsets diagnose coherent sample patterns, not physical noise by assumption.
                            phases=np.arange(100)%4;clean=centered.copy()
                            for phase in range(4):clean[:,phases==phase]-=centered[:,phases==phase].mean(axis=1,keepdims=True)
                            r['mod4_removed_rms']=float(np.median(clean.std(axis=1)))
                            power=np.mean(abs(np.fft.rfft(centered,axis=1))**2,axis=0)/100**2
                            spectra[f'{index}_{age}_{ch}']=power
                            r['peak_spectral_freq_MHz']=float(freq[1:][np.argmax(power[1:])])
                    raw.append(r)
                    if index==0 and age in [0,55] and ch in [0,1]:
                        # First qualifying unthinned source record in the small raw chunk.
                        pos=np.flatnonzero(select)[0];examples[f'{ch}_{age}']=dict(entry=first+int(pos),samples=w[pos].tolist())
                # Low/strong tag timing composition in the sampled original population.
        z.close();print(row['file'],flush=True)
    write(DEST/'run_age_fold.csv',folded);write(DEST/'raw_waveform_checks.csv',raw)
    np.savez_compressed(DEST/'baseline_spectra.npz',frequency_MHz=freq,**spectra)
    (DEST/'raw_examples.json').write_text(json.dumps(examples));(DEST/'summary.json').write_text(json.dumps(summary,indent=2))
    font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc';font_manager.fontManager.addfont(font)
    plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'axes.unicode_minus':False,'axes.spines.top':False,'axes.spines.right':False})
    fig,axs=plt.subplots(2,2,figsize=(11,8))
    for ax,key,label in zip(axs.flat,keys,['CH0 baseline [ADC]','CH1 baseline [ADC]','CH0 RMS [ADC]','CH1 RMS [ADC]']):
        a=matrices[key]
        for v in a:ax.plot(x,v,color='#176B87',alpha=.1,lw=.7)
        ax.plot(x,np.median(a,axis=0),'-o',color='#D97126',lw=2,label='61개 run 중앙값')
        ax.set(xlabel='각 run 시작 후 경과 시간 [분]',ylabel=label);ax.grid(alpha=.2);ax.legend(fontsize=8)
    axs[1,0].set_ylim(2.5,3.3);axs[1,1].set_ylim(2.5,3.3)
    fig.suptitle('흩어진 점의 원인: 매시간 반복되는 CH0 시작 후 변화\n1시간 완전한 일반 파일 61개, mod004와 짧은 part48 별도 제외')
    fig.tight_layout();fig.savefig(DEST/'run_age_fold.png',dpi=180);fig.savefig(DEST/'run_age_fold.pdf');plt.close(fig)
    fig,axs=plt.subplots(2,2,figsize=(11,7))
    for ch in [0,1]:
        for age,col in [(0,'#176B87'),(55,'#D97126')]:
            w=np.array(examples[f'{ch}_{age}']['samples']);w=w[:100]-w[:100].mean()
            axs[ch,0].plot(np.arange(100)*2,w,lw=.8,color=col,label=f'{age}분 구간')
            axs[ch,1].plot(freq[1:],spectra[f'0_{age}_{ch}'][1:],color=col,label=f'{age}분 구간')
        axs[ch,0].set(xlabel='파형 내 시간 [ns]',ylabel=f'CH{ch} baseline 제거 [ADC]',ylim=(-12,12));axs[ch,1].set(xlabel='주파수 [MHz]',ylabel='평균 이산 Fourier power [ADC²]',yscale='log');axs[ch,0].legend();axs[ch,1].legend()
        axs[ch,0].grid(alpha=.2);axs[ch,1].grid(alpha=.2)
    fig.suptitle('원본 파형 점검 — part01, 앞 200 ns, 이전 기록과 >1 ms인 신호 선택')
    fig.tight_layout();fig.savefig(DEST/'raw_noise_comparison.png',dpi=180);fig.savefig(DEST/'raw_noise_comparison.pdf');plt.close(fig)
    print(json.dumps(summary,indent=2),flush=True)

if __name__=='__main__':main()
