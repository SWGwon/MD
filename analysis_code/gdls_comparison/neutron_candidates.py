#!/usr/bin/env python3
"""Unique delayed-candidate extraction with equal-width accidental controls.

A candidate is a recorded later event, not a truth neutron. Event-level signed
weights estimate ensemble excesses; they are not probabilities of being neutrons.
"""
import csv,gzip,json
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
import background_corrected as a

OUT=a.BASE/'neutron_candidates';OUT.mkdir(exist_ok=True)
EDGES=np.arange(0,304000.,4000.)
ON=(260,12500)  # 2.08 <= dt < 100 us; 8 ns ticks
WIDTH=ON[1]-ON[0]
OFF=[(62500+k*WIDTH,62500+(k+1)*WIDTH) for k in range(10)]
N_BLOCKS=20

def counts(t,lo,hi):
    left=np.searchsorted(t,t-hi,side='right')
    right=np.searchsorted(t,t-lo,side='right')
    return right-left,left,right

def hist_cov(q,t,w,T):
    h=np.histogram(q,EDGES,weights=w)[0]/T
    blocks=np.histogram2d(t,q,bins=[np.linspace(0,T,N_BLOCKS+1),EDGES],weights=w)[0]/(T/N_BLOCKS)
    cov=np.cov(blocks,rowvar=False,ddof=1)/N_BLOCKS
    assert np.isclose(h.sum(),w.sum()/T,rtol=1e-10,atol=1e-9)
    assert np.allclose(cov,cov.T)
    return h,cov

def writecsv(path,rows):
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)

def normalized(y,cov):
    total=y.sum();assert total>0
    j=np.eye(len(y))/total-y[:,None]/total**2
    vc=j@cov@j.T
    f=y/total
    assert np.isclose(f.sum(),1.) and abs(vc.sum())<1e-10
    return f,vc

def savefig(fig,name):
    fig.savefig(OUT/f'{name}.pdf',facecolor='white')
    fig.savefig(OUT/f'{name}.png',dpi=180,facecolor='white')
    plt.close(fig)

def main():
    # Verify exact boundary inclusion and absence of self-pairs by enumeration.
    t=np.array([0,100,259,260,500,12499,12500,62500,74740,184900],dtype='i8')
    for lo,hi in [ON,*OFF]:
        got,_,_=counts(t,lo,hi)
        expected=[sum(lo<=int(v-u)<hi for u in t[:i]) for i,v in enumerate(t)]
        assert np.array_equal(got,expected)
    hold=np.load(a.OUT/'common_holdoff_masks.npz')
    results={};runrows=[];exports={}
    for src in ['AmBe','Cf','background','Cs','Co60']:
        for liq in a.LIQ:
            d=a.DATA[liq,src];mask=hold[f'{liq}_{src}']
            assert len(mask)==len(d['q']) and np.all(np.diff(d['ttt'][mask])>=260)
            selected=np.flatnonzero(d['good']&mask&(d['q']>=4000.))
            t=d['ttt'][selected];q=d['q'][selected];ts=d['ts'][selected]
            on,left,right=counts(t,*ON)
            off_hits=np.zeros(len(t),dtype='i2');off_pairs=np.zeros(len(t),dtype='i4')
            for lo,hi in OFF:
                n,_,_=counts(t,lo,hi)
                off_hits+=(n>0);off_pairs+=n
            candidate=on>0
            w=candidate.astype('f8')-off_hits/len(OFF)
            y,cov=hist_cov(q,ts,w,d['T'])
            h_on=np.histogram(q[candidate],EDGES)[0]/d['T']
            h_off=np.histogram(q,EDGES,weights=off_hits/len(OFF))[0]/d['T']
            assert np.allclose(y,h_on-h_off,atol=1e-10)
            # Legacy all-pairs estimator cross-check against the previous analysis.
            late,_,_=counts(t,62500,187500)
            legacy=(on.sum()-.09792*late.sum())/d['T']
            results[liq,src]=dict(y=y,cov=cov,on=h_on,off=h_off,legacy=legacy)
            runrows.append(dict(source=src,liquid=liq,elapsed_s=d['T'],selected_events=len(q),
                unique_on_candidates=int(candidate.sum()),on_pairs=int(on.sum()),
                off_candidate_window_hits=int(off_hits.sum()),
                on_candidates_hz=float(h_on.sum()),accidental_candidates_hz=float(h_off.sum()),
                source_minus_accidental_hz=float(y.sum()),se_blocks_hz=float(np.sqrt(cov.sum())),
                legacy_all_pair_excess_hz=float(legacy)))
            if src in ['AmBe','Cf','background']:
                cache_name='background_candidate' if (liq,src)==('0.1','background') else src
                z=np.load(a.BASE/'cache'/f'{liq}_{cache_name}.npz')
                eventid=z['event_id'][selected].astype('i8')
                qch=z['q60'][selected]
                z.close()
                prompt_idx=np.maximum(right-1,0)
                nearest_id=np.where(candidate,eventid[prompt_idx],-1)
                nearest_q=np.where(candidate,q[prompt_idx],np.nan)
                nearest_dt=np.where(candidate,(t-t[prompt_idx])*.008,np.nan)
                with np.errstate(divide='ignore',invalid='ignore'):
                    tail=1.-q/d['q220'][selected]
                tail=np.where(d['good220'][selected],tail,np.nan)
                relevant=candidate|(off_hits>0)
                tag=f"{liq.replace('.','p')}_{src}"
                np.savez_compressed(OUT/f'{tag}_tagged_events.npz',
                    event_id=eventid[relevant],raw_record_index=selected[relevant],
                    ttt=t[relevant],relative_time_s=ts[relevant],q60_sum=q[relevant],
                    q60_ch0=qch[relevant,0],q60_ch1=qch[relevant,1],
                    q220_sum=d['q220'][selected][relevant],tail_fraction=tail[relevant],
                    is_on_candidate=candidate[relevant],on_partner_count=on[relevant],
                    off_window_hits=off_hits[relevant],statistical_weight=w[relevant],
                    per_second_weight=w[relevant]/d['T'],
                    nearest_prompt_event_id=nearest_id[relevant],
                    nearest_prompt_q60=nearest_q[relevant],nearest_prompt_dt_us=nearest_dt[relevant],
                    elapsed_s=d['T'],background_component=(src=='background'))
                # Candidate-only listing; controls are also required for subtraction.
                fields=['event_id','relative_time_s','q60_sum','q60_ch0','q60_ch1',
                    'nearest_prompt_event_id','nearest_prompt_q60','nearest_prompt_dt_us',
                    'on_partner_count','off_window_hits']
                with gzip.open(OUT/f'{tag}_candidates.csv.gz','wt',newline='',encoding='utf-8') as f:
                    writer=csv.writer(f);writer.writerow(fields)
                    for i in np.flatnonzero(candidate):
                        writer.writerow([int(eventid[i]),f'{ts[i]:.9f}',f'{q[i]:.3f}',
                            f'{qch[i,0]:.3f}',f'{qch[i,1]:.3f}',int(nearest_id[i]),
                            f'{nearest_q[i]:.3f}',f'{nearest_dt[i]:.3f}',int(on[i]),int(off_hits[i])])
                assert len(np.unique(eventid[candidate]))==int(candidate.sum())
                exports[tag]=dict(cache=str(a.BASE/'cache'/f'{liq}_{cache_name}.npz'),
                    original_input=d['meta']['path'],original_sha256=d['meta']['sha256'],
                    candidate_csv=f'{tag}_candidates.csv.gz',weighted_events=f'{tag}_tagged_events.npz')
            print(liq,src,'unique candidates',int(candidate.sum()),'source minus accidental',round(y.sum(),4),flush=True)
    hold.close()
    writecsv(OUT/'run_counts.csv',runrows)
    final={};rows=[];binrows=[];archive={'edges_adc':EDGES}
    old=list(csv.DictReader((a.OUT/'common_holdoff_pair_response.csv').open(encoding='utf-8-sig')))
    for src in a.SOURCES:
        for liq in a.LIQ:
            s,b=results[liq,src],results[liq,'background']
            y=s['y']-b['y'];cov=s['cov']+b['cov']
            legacy=s['legacy']-b['legacy']
            ref=next(float(r['net_pairs_hz']) for r in old if r['source']==src and r['liquid']==liq and float(r['scale'])==1.)
            assert np.isclose(legacy,ref,rtol=1e-10,atol=1e-9),(src,liq,legacy,ref)
            r=dict(source=src,liquid=liq,net_unique_candidates_hz=float(y.sum()),
                se_blocks_hz=float(np.sqrt(cov.sum())),source_minus_accidental_hz=float(s['y'].sum()),
                background_minus_accidental_hz=float(b['y'].sum()),legacy_all_pair_hz=float(legacy))
            rows.append(r);final[liq,src]=dict(y=y,cov=cov)
            tag=f'{liq}_{src}';archive[f'{tag}_net_candidates_hz']=y;archive[f'{tag}_covariance']=cov
            if src in ['AmBe','Cf']:
                f,fc=normalized(y,cov);final[liq,src].update(f=f,fc=fc)
                archive[f'{tag}_normalized_fraction']=f;archive[f'{tag}_fraction_covariance']=fc
                for j in range(len(y)):
                    binrows.append(dict(source=src,liquid=liq,charge_low=EDGES[j],charge_high=EDGES[j+1],
                        source_on_hz=s['on'][j],source_accidental_hz=s['off'][j],
                        background_on_hz=b['on'][j],background_accidental_hz=b['off'][j],
                        net_unique_candidates_hz=y[j],se_blocks_hz=np.sqrt(max(cov[j,j],0)),
                        normalized_fraction=f[j],fraction_se=np.sqrt(max(fc[j,j],0))))
    writecsv(OUT/'candidate_rates.csv',rows);writecsv(OUT/'candidate_charge_bins.csv',binrows)
    np.savez_compressed(OUT/'candidate_charge_histograms.npz',**archive)
    plt.rcParams.update({'font.size':12,'axes.titleweight':'bold','axes.titlesize':17,
        'axes.labelsize':13,'legend.fontsize':11,'axes.spines.top':False,'axes.spines.right':False})
    centers=(EDGES[:-1]+EDGES[1:])/2
    def panel(ax,src,shape=False):
        visible=[]
        for liq in a.LIQ:
            r=final[liq,src];y=r['f'] if shape else r['y'];cv=r['fc'] if shape else r['cov']
            se=np.sqrt(np.maximum(np.diag(cv),0))
            ax.stairs(y,EDGES,color=a.COL[liq],lw=1.7,label=f'{liq}% GdLS')
            ax.fill_between(centers,y-se,y+se,step='mid',color=a.COL[liq],alpha=.16)
            show=centers<200000;visible.extend((y-se)[show]);visible.extend((y+se)[show])
        ax.set(xlim=(0,200000),xlabel='adc charge',
            ylabel='Normalized fraction' if shape else 'Net candidates / s / 4,000 ADC bin')
        ax.set_ylim(min(0,min(visible))*1.2-max(visible)*.015,max(visible)*1.12)
        ax.set_title(src,loc='left');ax.axhline(0,color='#7C8790',lw=.7)
        ax.grid(alpha=.18);ax.legend(frameon=False);ax.ticklabel_format(axis='x',style='plain',useOffset=False)
        ax.set_xticks([0,40000,80000,120000,160000,200000]);ax.tick_params(labelsize=10)
    fig,axs=plt.subplots(2,2,figsize=(13.333333,7.5))
    for i,src in enumerate(['AmBe','Cf']):
        panel(axs[0,i],src,True);panel(axs[1,i],src,False)
    fig.subplots_adjust(left=.085,right=.976,bottom=.08,top=.95,wspace=.24,hspace=.36)
    savefig(fig,'neutron_candidate_charge')
    for shape,name in [(False,'neutron_candidate_charge_rate'),(True,'neutron_candidate_charge_shape')]:
        fig,axs=plt.subplots(1,2,figsize=(13.333333,4.6))
        for ax,src in zip(axs,['AmBe','Cf']):panel(ax,src,shape)
        fig.subplots_adjust(left=.085,right=.976,bottom=.17,top=.91,wspace=.24)
        savefig(fig,name)
    # Gamma controls are rate-only: a near-zero net distribution cannot be
    # normalized into a meaningful probability distribution.
    fig,axs=plt.subplots(1,2,figsize=(13.333333,4.6))
    for ax,src in zip(axs,['Cs','Co60']):panel(ax,src,False)
    fig.subplots_adjust(left=.085,right=.976,bottom=.17,top=.91,wspace=.24)
    savefig(fig,'gamma_control_candidates')
    metadata=dict(candidate_definition='unique recorded delayed event with at least one earlier selected partner',
        q60_threshold_both_events=4000.,common_holdoff_us=2.08,on_window_us=[2.08,100.],
        off_windows_us=[[lo*.008,hi*.008] for lo,hi in OFF],off_average_weight=.1,
        quality='common 60ns sum charge, first100sample baseline; non-saturated coincident CH0/CH1; see analyze.py',
        time_tick_ns=8,normalization='elapsed time, not measured hardware live time',
        stat_method='20 equal-duration blocks per run; source and own-background covariance added; Jacobian for normalized fractions',
        retained_negative_bins=True,no_absolute_energy_calibration=True,no_truth_neutron_labels=True,
        exports=exports)
    (OUT/'selection.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    lines=['# 중성자 후보 charge 분포','',
        'AmBe·Cf에서 시간적으로 연관된 뒤쪽 사건을 후보로 추출했다. 확정된 중성자 목록 또는 순수 Gd 포획 표본은 아니다.','',
        '## 선택 및 배경 차감','',
        '1. 모든 기록에 공통2.08 µs 최소 간격(nonparalyzable holdoff)을 적용한 뒤 기존 공통 파형 품질선별을 적용한다.',
        '2. 앞·뒤 사건 모두 CH0+CH1의60 ns 적분 charge가4,000 ADC·sample 이상이어야 한다.',
        '3. 앞 사건과 시간차2.08≤Δt<100 µs인 뒤 사건을 후보로 삼는다. 같은 뒤 사건에 여러 앞 사건이 연결되어도 **한 번만** 센다.',
        '4. 폭97.92 µs의 먼 시간창10개(500–1479.2 µs)에서 같은 방식으로 후보 여부를 세고 평균해 우연한 겹침을 추정한다. 여러 파트너가 있는 사건을 중복계수하지 않기 위해 단순한 넓은 off-window 쌍 수 대신 동일 폭 창을 쓴다.',
        '5. 각 농도의 무선원 배경에도 동일한 절차를 적용하고, 측정 시간당 계수율로 선원에서 차감한다.0.1% 배경은 사용자가 확인한 without_PE_2nd_run011_part42다.','',
        '각 사건의 통계적 가중치는 `w = I(on창에 앞 사건 존재) − (앞 사건이 존재하는 off창 수)/10`이다. 최종 bin은 `Σw_source/T_source − Σw_background/T_background`. 음수 잔차를0으로 자르지 않았다. 가중치는 사건별 중성자 확률이 아니다.','',
        '## 결과','',
        '|선원|농도|배경 차감 후보 계수율 (s⁻¹)|20블록 표준오차|','|---|---:|---:|---:|']
    for r in rows:
        lines.append(f"|{r['source']}|{r['liquid']}%|{r['net_unique_candidates_hz']:.3f}|{r['se_blocks_hz']:.3f}|")
    lines += ['',
        '이전 결과는 모든 앞·뒤 사건쌍을 세어 pairs/s로 표시했다. 이번 그림은 뒤 사건을 한 번만 세므로 값이 다르다. 이전 방식도 재계산하여 기존 결과와 일치함을 확인했으며 candidate_rates.csv에 비교값을 보존했다.','',
        '주 그림의 위쪽은 전체 순후보 계수율로 나눈 `Normalized fraction`, 아래쪽은 실제 `Net candidates/s/bin`이다. x축은 `adc charge`, bin폭은4,000 ADC·sample이다. 표시범위 밖을 포함한 전체 히스토그램으로 정규화했다. 음영은 블록 공분산에서 구한1표준오차이며, 정규화 분모의 변동도 반영했다.','',
        '**4,000의 하한은 선택 조건이다. 그 경계 근처의 높아진 bin을 중성자 에너지 피크라고 해석하면 안 된다.** 감마 응답의 농도별 이동을 보정하지 않은 실제 ADC 좌표이며, 두 곡선의 차이가 바로 중성자 효율 차이는 아니다. 현재 분포는 IBD delayed 선택창 연구의 후보 분포로 사용할 수 있지만, 포획 순도·선원/IBD 차이를 검증해야 한다.','',
        '## 추출 파일','',
        '- `neutron_candidate_charge.pdf/png`: AmBe·Cf의 모양과 시간당 계수율을 비교한4개 그래프.',
        '- `neutron_candidate_charge_rate.pdf/png`, `neutron_candidate_charge_shape.pdf/png`: 각각2개 패널의 확대용 그림.',
        '- `gamma_control_candidates.pdf/png`: 동일 추출을 적용한 Cs·Co60 대조군.',
        '- `candidate_charge_bins.csv`: 선원 on/off·배경 on/off·최종 차감·정규화 분포와 오차.',
        '- `candidate_charge_histograms.npz`: bin 배열과 전체 공분산.',
        '- `0p1_AmBe_candidates.csv.gz` 등: on창에 실제 들어간 중복 없는 후보 사건 목록. EventID와 원래 파일의 연결은 selection.json에 기록. 이 목록 자체에는 아직 우연배경과 선원 감마 등이 들어 있다.',
        '- `*_tagged_events.npz`: on후보와off대조 사건을 모두 포함. 이 파일의per_second_weight를 charge별로 합하고 같은 농도background 파일을 빼면 순분포를 재현할 수 있다. source의on목록만으로는 배경 차감 분포를 재현할 수 없다.',
        '- `selection.json`: 정확한 선택·가중치·입력 파일·SHA256.',
        '- 재현: `/home/sgwon/MD/analysis_code/IBD/.venv/bin/python /home/sgwon/MD/analysis_code/gdls_comparison/neutron_candidates.py`.','']
    (OUT/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    print('FINAL',json.dumps(rows,indent=2),flush=True)
    print(OUT/'neutron_candidate_charge.pdf',flush=True)

if __name__=='__main__':main()
