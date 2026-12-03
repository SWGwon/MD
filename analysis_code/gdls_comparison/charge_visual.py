#!/usr/bin/env python3
"""Charge-only comparison, without timing cuts or neutron labels."""
import csv
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

BASE=Path('/home/sgwon/MD/data/container_a/comparison_0p1_vs_0p6')
OUT=BASE/'charge_peak_study';OUT.mkdir(exist_ok=True)
META={(m['liquid'],m['source']):m for m in json.loads((BASE/'summary.json').read_text())}
COL={'0.1':'#087F9C','0.6':'#E87932'}
EDGES=np.arange(0,262000,2000.)
DATA={};RATES={};COUNTS={}
for src in ['AmBe','Cf','Cs','Co60','background']:
    for liq in ['0.1','0.6']:
        if (liq,src) not in META:continue
        z=np.load(BASE/'cache'/f'{liq}_{src}.npz')
        q=z['q60'][z['good']].sum(axis=1);z.close()
        DATA[liq,src]=q
        COUNTS[liq,src]=np.histogram(q,EDGES)[0]
        RATES[liq,src]=COUNTS[liq,src]/META[liq,src]['elapsed_s']

plt.rcParams.update({'font.size':12,'axes.spines.top':False,'axes.spines.right':False,
    'axes.edgecolor':'#AAB6C1','text.color':'#182D43','axes.labelcolor':'#394F65',
    'xtick.color':'#394F65','ytick.color':'#394F65','pdf.fonttype':42})

def panel(ax,src,zoom=False):
    for liq in ['0.1','0.6']:
        ax.stairs(RATES[liq,src],EDGES,color=COL[liq],lw=1.8,label=f'{liq}GdLS')
    ax.set_title(src if not zoom else f'{src} — high-charge region',loc='left',fontsize=17,weight='bold')
    ax.set_xlabel('adc charge',fontsize=14)
    ax.set_ylabel('Counts / s / 2,000 ADC bin',fontsize=13)
    ax.ticklabel_format(axis='x',style='plain',useOffset=False)
    ax.legend(frameon=False,fontsize=12)
    ax.grid(axis='y',alpha=.22)
    if zoom:
        ax.set_xlim(40000,180000)
        ax.set_ylim(0,3.2 if src=='AmBe' else 6.2)
        ax.set_xticks([40000,80000,120000,160000])
    else:
        ax.set_yscale('log');ax.set_xlim(0,200000)
        ax.set_ylim(.01,10000 if src=='AmBe' else 100)
        ax.set_xticks([0,50000,100000,150000,200000])
        if src=='AmBe':
            # Set the limit from the real first-bin content, so the large low-Q
            # population is not clipped while assessing possible capture bumps.
            ax.set_ylim(.01,1.7*max(RATES['0.1',src].max(),RATES['0.6',src].max()))

fig,axs=plt.subplots(2,2,figsize=(13.333333,7.5))
for k,src in enumerate(['AmBe','Cf']):
    panel(axs[0,k],src);panel(axs[1,k],src,True)
fig.subplots_adjust(left=.080,right=.970,bottom=.080,top=.95,wspace=.235,hspace=.36)
fig.savefig(OUT/'AmBe_Cf_charge_only.pdf')
fig.savefig(OUT/'AmBe_Cf_charge_only.png',dpi=180)
plt.close(fig)

# Independent gamma controls: same charge definition and same exposure scaling.
fig,axs=plt.subplots(1,2,figsize=(13.333333,4.8))
for ax,src in zip(axs,['Cs','Co60']):
    for liq in ['0.1','0.6']:
        ax.stairs(RATES[liq,src],EDGES,color=COL[liq],label=f'{liq}GdLS',lw=1.8)
    ax.set(xlim=(0,180000),yscale='log',ylim=(.01,1000),xlabel='adc charge',ylabel='Counts / s / 2,000 ADC bin')
    ax.set_xticks([0,40000,80000,120000,160000])
    ax.set_title(src,loc='left',fontsize=17,weight='bold');ax.legend(frameon=False);ax.grid(alpha=.2)
fig.tight_layout();fig.savefig(OUT/'gamma_charge_controls.pdf');fig.savefig(OUT/'gamma_charge_controls.png',dpi=150);plt.close(fig)

# Only the explicitly named 0.6 background is subtracted. The unconfirmed
# 0.1 file is not treated as a background, so this is not a two-liquid net ratio.
fig,axs=plt.subplots(1,2,figsize=(13.333333,4.8))
centers=(EDGES[:-1]+EDGES[1:])/2
for ax,src in zip(axs,['AmBe','Cf']):
    y=RATES['0.6',src]-RATES['0.6','background']
    ts=META['0.6',src]['elapsed_s'];tb=META['0.6','background']['elapsed_s']
    err=np.sqrt(COUNTS['0.6',src]/ts**2+COUNTS['0.6','background']/tb**2)
    ax.stairs(y,EDGES,color=COL['0.6'],label='0.6GdLS source - background',lw=1.5)
    ax.errorbar(centers,y,yerr=err,fmt='none',ecolor=COL['0.6'],alpha=.3,lw=.8)
    ax.set(xlim=(40000,180000),ylim=(-.15,1.4 if src=='AmBe' else 4.6),xlabel='adc charge',ylabel='Net counts / s / 2,000 ADC bin')
    ax.set_title(src,loc='left',fontsize=17,weight='bold');ax.axhline(0,color='gray',lw=.6)
    ax.legend(frameon=False,fontsize=11);ax.grid(alpha=.2)
fig.tight_layout();fig.savefig(OUT/'0p6_background_subtracted.pdf');fig.savefig(OUT/'0p6_background_subtracted.png',dpi=150);plt.close(fig)

rows=[]
for src in ['AmBe','Cf','Cs','Co60']:
    for lo,hi in [(40000,80000),(80000,120000),(100000,150000),(150000,200000)]:
        values=[]
        for liq in ['0.1','0.6']:
            q=DATA[liq,src];values.append(np.count_nonzero((q>=lo)&(q<hi))/META[liq,src]['elapsed_s'])
        rows.append(dict(source=src,q_low=lo,q_high=hi,rate_0p1_hz=values[0],rate_0p6_hz=values[1],ratio=values[1]/values[0]))
with (OUT/'charge_band_rates.csv').open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

lines=['# Charge 분포만으로 본 AmBe·Cf 비교','',
'이번 비교는 시간차 선택, prompt/delayed 태깅, 시간분포 피팅을 사용하지 않았다. 기존 공통 60 ns 적분과 품질선별 후의 두 채널 합산 전하만 사용했다.','',
'## 직접 보이는 결과','',
'- 전하 범위를 넓혀 확인하면 두 선원 모두 0.6GdLS의 높은 전하 쪽 분포가 더 크고 더 멀리 이어진다.',
'- 현재 분포에서는 감마 연속분포와 분리된 독립적인 좁은 중성자 포획 피크를 뚜렷하게 식별하기 어렵다. 높은 전하 쪽은 넓은 어깨와 감소하는 꼬리 형태다.',
'- 따라서 “고전하 사건 증가”는 관측할 수 있으나, 이를 바로 “중성자 피크의 높이/면적 증가”라고 명명하지 않았다.',
'',
'## 보기 쉬운 비교 방식','',
'`AmBe_Cf_charge_only.pdf/png`는 위쪽에 넓은 전하 범위(로그 y축), 아래쪽에 40,000–180,000 ADC·sample 구간(선형 y축)을 표시한다. 두 액체 모두 2,000 ADC·sample 폭의 같은 bin을 쓰고, 각 런의 경과시간으로만 나누어 `counts/s/bin`으로 표시했다. 면적을 1로 맞추지 않으므로 관측 사건 수 차이가 보인다.','',
'이전 요청의 Normalized fraction 그래프는 분포 모양 비교용이다. 전체 사건 수 증가를 보여주려면 이번처럼 측정 시간으로 정규화한 스펙트럼이 필요하다.','',
'## 숫자로 확인한 한 예','',
'아래 100,000≤Q<150,000 구간은 높은 전하 쪽 차이를 설명하기 위한 사후 구간이며, 중성자 선택창 또는 MeV 구간으로 보정된 영역이 아니다. 배경 차감 전의 관측값이다.','',
'|선원|0.1GdLS (Hz)|0.6GdLS (Hz)|비율|','|---|---:|---:|---:|']
for src in ['AmBe','Cf']:
    r=next(r for r in rows if r['source']==src and r['q_low']==100000)
    lines.append(f"|{src}|{r['rate_0p1_hz']:.3f}|{r['rate_0p6_hz']:.3f}|{r['ratio']:.2f}|")
lines+=['',
'이 고정 ADC 구간의 비율은 중성자 효율 비가 아니다. Cs와 Co60에서도 0.6의 분포가 높은 전하 쪽으로 이동하므로, 전체 광응답의 변화만으로도 같은 ADC 구간의 사건 수가 크게 달라질 수 있다. `gamma_charge_controls.pdf/png`에서 같은 방식으로 확인할 수 있다.','',
'## 포획 피크를 확정하기 어려운 이유','',
'Gd 포획은 합계 약8 MeV의 여러 감마선을 방출한다. 이 에너지가 검출기에 모두 남지 않으면 전하가 낮고 넓게 분포하며, 작은 검출기에서는 감마선의 탈출 때문에 포획 신호 검출이 어려워질 수 있다. 따라서 8 MeV가 반드시 이 자료에서 좁은 단일 charge 피크로 보이는 것은 아니다. [NEOS GdLS 연구](https://arxiv.org/pdf/1511.05551), [Fisher et al., NIM A 646 (2011)](https://s3.cern.ch/inspire-prod-files-6/6989019ececf61dad2edf3d50ad401f7)','',
'이 데이터의 높은 전하 분포에 감마 탈출이 얼마나 기여하는지는 별도 응답 모델로 확인해야 한다. 여기서는 물리적으로 가능한 설명으로만 제시하며, 현재 히스토그램에서 그 원인을 분리해 측정한 것은 아니다.','',
'명시적인 0.6 배경을 차감한 확대 그림도 `0p6_background_subtracted.pdf/png`에 별도로 저장했다. 0.1의 배경 후보 파일은 정체가 확인되지 않아 차감에 사용하지 않았으므로, 배경 차감 후 두 액체의 중성자 피크 면적 비는 제시하지 않는다. 포화 제거와 전하 선택효율도 남아 있다.','',
'시간 정보를 전혀 사용하지 않고 중성자 포획 성분의 면적을 정량화하려면, 액체별 감마 에너지 응답을 맞춘 뒤 검증된 배경/감마/포획 응답으로 스펙트럼을 분해해야 한다. 현재 그림만으로 고전하 성분 전부를 중성자로 세지는 않았다.','',
'## 파일','',
'- `AmBe_Cf_charge_only.pdf/png`: 전하만 사용한 주 비교 그림.',
'- `gamma_charge_controls.pdf/png`: Cs·Co60 대조 그림.',
'- `0p6_background_subtracted.pdf/png`: 확인된 0.6 배경을 뺀 고전하 분포.',
'- `charge_band_rates.csv`: 여러 전하 구간의 시간 정규화 계수율.',
'- 재현 코드: `/home/sgwon/MD/analysis_code/gdls_comparison/charge_visual.py`.',
'- 기존 요약 PPT/PDF와 시간 분석 결과는 수정하지 않았다.','']
(OUT/'charge_only_report.md').write_text('\n'.join(lines),encoding='utf-8')
print(OUT/'AmBe_Cf_charge_only.pdf')
