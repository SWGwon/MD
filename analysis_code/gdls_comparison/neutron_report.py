#!/usr/bin/env python3
"""Summarize exploratory neutron-sensitive observables without neutron labels."""
import csv
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

OUT=Path('/home/sgwon/MD/data/container_a/comparison_0p1_vs_0p6/neutron_study')
data=json.loads((OUT/'exploratory_results.json').read_text())
meta={(d['liquid'],d['source']):d for d in data}
hists=np.load(OUT/'pair_histograms.npz')
edges=hists['edges_us'];centers=(edges[:-1]+edges[1:])/2
colors={'0.1':'#087F9C','0.6':'#E87932'}

rows=[]
for src in ['AmBe','Cf','Cs','Co60']:
    for threshold in [0,4000,10000]:
        for lo in [2,4,6,10,20]:
            for liq in ['0.1','0.6']:
                d=meta[liq,src];h=hists[f'{liq}_{src}_{threshold}'];s=d['elapsed_s']
                signal=(centers>=lo)&(centers<100);late=(centers>=500)&(centers<1500)
                a=(100-lo)/1000;on=int(h[signal].sum());off=int(h[late].sum())
                rows.append(dict(source=src,liquid=liq,charge_threshold=threshold,
                    dt_min_us=lo,dt_max_us=100,raw_pairs=on,late_control_pairs=off,
                    accidental_pairs=a*off,excess_pairs_per_s=(on-a*off)/s,
                    naive_counting_se_per_s=float(np.sqrt(on+a*a*off)/s)))
with (OUT/'window_scan.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

plt.rcParams.update({'font.size':13,'axes.spines.top':False,'axes.spines.right':False})
fig,axs=plt.subplots(1,2,figsize=(13.333333,5))
for ax,src in zip(axs,['AmBe','Cf']):
    for liq in ['0.1','0.6']:
        d=meta[liq,src];h=hists[f'{liq}_{src}_4000'];late=h[250:750].sum()/500
        ax.stairs((h-late)/d['elapsed_s']/2,edges,color=colors[liq],label=f'{liq}GdLS',lw=1.8)
    ax.set(xlim=(2,120),ylim=(-.04,1.4) if src=='AmBe' else (-.2,7.5),
        xlabel='Time separation (µs)',ylabel='Accidental-subtracted pairs / s / µs')
    ax.set_title(src,loc='left',fontsize=18,weight='bold')
    ax.legend(frameon=False);ax.axhline(0,color='gray',lw=.7);ax.grid(alpha=.18)
fig.subplots_adjust(left=.085,right=.985,bottom=.15,top=.91,wspace=.23)
fig.savefig(OUT/'neutron_time_comparison.pdf');fig.savefig(OUT/'neutron_time_comparison.png',dpi=180)
plt.close(fig)

lines=['# AmBe·Cf 중성자 관련 시간 상관: 예비 비교','',
'현재 데이터로 Gd 농도 변화에 민감한 시간 상관은 비교할 수 있다. 실제로 두 선원 모두 0.6GdLS의 상관 신호가 더 짧은 시간에 집중된다. 다만 이 분석은 입자 식별을 확정한 중성자 개수가 아니라, 우연 동시계수를 뺀 **상관 사건쌍**을 측정한다.','',
'## 관측된 시간 척도','',
'두 사건 모두 기존 품질선별을 통과하고 Q60 합≥4,000 ADC·sample인 경우, 10≤Δt<200 µs 분포를 `A exp(-Δt/τ)+B`로 근사했다.','',
'|선원|0.1GdLS 감쇠시간 τ (µs)|0.6GdLS 감쇠시간 τ (µs)|',
'|---|---:|---:|']
for src in ['AmBe','Cf']:
    fits=[next(x for x in meta[l,src]['selections'] if x['threshold_adc_sample']==4000)['fits']['10'] for l in ['0.1','0.6']]
    lines.append(f"|{src}|{fits[0]['tau_us']:.2f}|{fits[1]['tau_us']:.2f}|")
lines+=['','이 변화는 Gd 농도 증가로 포획이 빨라지는 해석과 일치한다. 그러나 위 τ는 **단일 지수함수로 근사한 상관 신호의 감쇠시간**이며, 확정된 평균 포획시간이 아니다. 열화 과정, 다른 포획 성분, 선택효율, 장비 재트리거 영향 및 Cf의 여러 중성자가 만드는 사건쌍 등이 섞일 수 있다.','',
'fit 시작점을 6/10/20 µs로 바꾸면 τ 범위는 AmBe 0.1: 24.0–27.0 µs, 0.6: 5.7–11.1 µs; Cf 0.1: 26.0–27.7 µs, 0.6: 6.0–8.4 µs다. 특히 0.6의 단일 지수 모델에는 긴 꼬리와 모델 의존성이 남는다. 회귀에서 얻은 작은 통계오차만으로 정확도를 표현하지 않았다.','',
'## 사건 수는 시간창에 민감하다','',
'다음은 두 사건의 Q60 합≥4,000, 우연 동시계수 차감 후의 관측 사건쌍/s다. **배경 중성자 차감 및 검출효율 보정 전**이며, 사건쌍 하나를 중성자 하나로 대응시킬 수 없다.','',
'|선원|시간창 µs|0.1GdLS (pairs/s)|0.6GdLS (pairs/s)|비율 0.6/0.1|',
'|---|---|---:|---:|---:|']
for src in ['AmBe','Cf']:
    for lo in [2,4,6,10]:
        a=[next(r for r in rows if r['source']==src and r['charge_threshold']==4000 and r['dt_min_us']==lo and r['liquid']==l)['excess_pairs_per_s'] for l in ['0.1','0.6']]
        lines.append(f'|{src}|{lo}–100|{a[0]:.3f}|{a[1]:.3f}|{a[1]/a[0]:.3f}|')
lines+=['',
'2–100 µs라는 관측 창에서는 AmBe 상관 사건쌍이 약27% 증가하고 Cf는 약5% 감소한다. 그러나 10 µs부터 세면 0.6 신호의 상당 부분을 제외하므로 두 선원 모두 감소처럼 보인다. 따라서 이 비율을 곧바로 “중성자 검출이 몇 % 증가했다”라고 사용할 수 없다.',
'',
'0.1과 0.6에서 기록 길이가 다르고 최단 사건 간격 부근에 수집 비효율이 보인다. 2 µs보다 짧은 구간을 외삽해 전체 개수를 보정하는 것은 현재 단계에서 시행하지 않았다. 같은 ADC 문턱도 두 액체의 신호 크기 차이 때문에 같은 물리 에너지 또는 효율을 뜻하지 않는다.',
'',
'## PSD 및 감마 선원 대조','',
'기존 공통 적분으로 `tail fraction=(Q220−Q60)/Q220`를 계산했다. Q220=10,000–30,000 ADC·sample 구간에서 AmBe/Cf와 Cs/Co-60의 분포가 크게 겹쳐, 이 단일 게이트 정의로 별도의 중성자 군집을 확정하기 어렵다. 이는 최적화된 다른 PSD 게이트까지 불가능하다는 뜻은 아니다.',
'',
'또한 Gd 포획은 감마선으로 관측되므로, 포획 신호 그 자체를 PSD로 외부 감마와 구분할 수는 없다. PSD는 먼저 산란한 중성자의 반동 양성자 신호를 구별하는 보조 정보이고, 뒤따르는 포획과의 시간 상관을 함께 사용해야 한다. [Fisher et al., NIM A 646 (2011)](https://s3.cern.ch/inspire-prod-files-6/6989019ececf61dad2edf3d50ad401f7)',
'',
'Cs/Co-60에서도 더 작은 시간 상관이 보인다. 이는 주변 중성자와 기기 효과 등을 포함할 수 있으므로, 우연 동시계수 차감만으로 선원 유래 중성자가 순수하게 분리됐다고 보지 않았다. 이 대조군은 선원 없는 배경의 대체물이 아니다.',
'',
'## 계산 방법과 한계','',
'- 8개 공통 선원 런의 전체 캐시 기록을 사용했다. 기존 좋은 사건 선별(양 채널 동시 피크, 적분창 유효, 양의 전하, 하단 포화 제외)을 적용했다.',
'- 0<Δt<1500 µs 안에 있는 **모든 시간순 사건쌍**을 계산했다. 최근접 사건 간격에 지수함수를 맞춰 전체 계수율의 영향을 포획시간으로 잘못 읽는 방법을 사용하지 않았다.',
'- TTT의 1 tick=8 ns를 적용했다. histogram bin은 2 µs다.',
'- 500–1500 µs 지연 구간의 평균을 단위 시간당 우연 쌍 밀도로 보고 관측 창 폭에 맞게 차감했다. 같은 런의 늦은 시간 구간이어서 이전 질문의 미확인 배경 파일을 차감한 것은 아니다. 이 구간에서도 물리적 장시간 상관이 남으면 추정에 편향이 생길 수 있다.',
'- 같은 사건이 여러 쌍에 들어갈 수 있다. CSV의 naive counting error는 이 공분산을 무시한 참고값이며 완전한 불확도가 아니다.',
'- Cf에서는 한 핵분열에서 나온 여러 중성자로 여러 사건쌍이 생길 수 있다. 쌍의 개수는 포획 중성자 개수와 다르다.',
'- 농도별 신호 크기/에너지 보정, 배경의 정체 확인, 짧은 지연의 획득 효율, 포화·선별 효율이 필요하다. 선원 세기 및 조사 조건은 사용자 설명에 따라 같은 것으로 전제했다.',
'',
'## 해석','',
'현재 가장 분명하게 보이는 것은 **0.6GdLS의 훨씬 짧은 중성자 관련 시간 상관**이다. 증가율을 구하려면 물리적으로 맞춘 에너지 선택, 반동–포획 식별, 우연 및 실제 배경 제거, 짧은 시간창에서 잃은 사건의 효율 보정을 거쳐야 한다. 현재 자료만으로 그 보정의 정확한 크기가 모두 검증되지는 않았다.',
'',
'Gd 농도와 포획시간의 관련성, 액체섬광체의 tail/total PSD 방법은 [NEOS GdLS 제작·특성 연구](https://arxiv.org/pdf/1511.05551)를 참고했다. 문헌의 시간·에너지 값은 이 검출기의 보정값으로 사용하지 않았다.',
'',
'## 산출물','',
'- `neutron_time_comparison.pdf/png`: AmBe·Cf 상관 시간 분포.',
'- `pair_time_comparison.pdf/png`: Cs·Co60를 포함한 네 선원 대조.',
'- `tail_fraction_controls.pdf/png`: 파형 꼬리 비율 대조.',
'- `window_scan.csv`: 전하 문턱 0/4,000/10,000 및 시간창 변화 비교.',
'- `exploratory_results.json`, `pair_histograms.npz`: 회귀·분포 원자료.',
'- 재현 코드: `analysis_code/gdls_comparison/neutron_study.py`, `neutron_report.py`.',
'- 기존 요약 PPT/PDF는 수정하지 않았다.','']
(OUT/'neutron_comparison_report.md').write_text('\n'.join(lines),encoding='utf-8')
print(OUT/'neutron_comparison_report.md')
