import base64,csv,html,json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.backends.backend_pdf import PdfPages
from common import *
from precision import DT,GE,PE,RGE
from fit_results import exponential

def table(head,rows):return '<table><tr>'+''.join('<th>'+html.escape(str(v))+'</th>' for v in head)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'
def writecsv(path,rows):
 with path.open('w',newline='',encoding='utf-8-sig') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main():
 R=json.loads((OUT/'precision_results.json').read_text());P=json.loads((OUT/'PSD_RESULTS.json').read_text());S=json.loads((OUT/'pulse_shape_results.json').read_text());F=json.loads((OUT/'rate_spectrum.json').read_text());V=json.loads((OUT/'PSD_VALIDATION.json').read_text());cal=json.loads((OUT/'PSD_THRESHOLDS.json').read_text());inventory=json.loads((OUT/'source_inventory.json').read_text())
 assert P['scope']['truck_files']==138
 Z=load(OUT/'precision_aggregate.npz');Q=load(OUT/'psd_aggregate.npz');sh=load(OUT/'pulse_shape_comparison.npz');spec=load(OUT/'rate_spectrum.npz');fits=load(OUT/'PSD_DIRECTION_FITS.npz')
 font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc';font_manager.fontManager.addfont(font);plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.unicode_minus':False})
 pdf=PdfPages(OUT/'SOURCE_PHYSICS_FIGURES.pdf');figures=[];color={'Cf':'#8256a4','AmBe':'#5d8528','Cs':'#8b8d8e','Co60':'#b77c33','Ba133':'#ad5062','A':'#146d87','B':'#d68532','all_truck':'#146d87'}
 def save(fig,name,title,caption):
  fig.tight_layout();fig.savefig(OUT/'figures'/(name+'.png'),dpi=180);fig.savefig(OUT/'figures'/(name+'.pdf'));pdf.savefig(fig);plt.close(fig);figures.append(dict(id=name,title=title,caption=caption,png='figures/'+name+'.png',pdf='figures/'+name+'.pdf'))
 def unique(n,mode='near'):return next(r for r in R['unique_rates'] if r['group']==n and r['control']==mode)
 def psd(n,k='HL',window='fast',control='near'):return next(r for r in P['rates'] if r['group']==n and r['category']==k and r['window']==window and r['control']==control)
 contrasts=[]
 for k in ['HL','direction','direction_both','direction_close_u']:
  a,b=psd('A',k),psd('B',k);ratio=b['net_pairs_Hz']/a['net_pairs_Hz'];se=ratio*np.hypot(a['stat_SE_Hz']/a['net_pairs_Hz'],b['stat_SE_Hz']/b['net_pairs_Hz']);contrasts.append(dict(category=k,A_pairs_per_h=3600*a['net_pairs_Hz'],A_stat_SE_per_h=3600*a['stat_SE_Hz'],B_pairs_per_h=3600*b['net_pairs_Hz'],B_stat_SE_per_h=3600*b['stat_SE_Hz'],B_over_A=ratio,ratio_stat_SE=se))
 savejson(OUT/'site_contrasts.json',contrasts)
 def rate(z,n,k):return z[n+'__'+k]/z[n+'__exposure_s']
 def cov(z,n,k):return z[n+'__'+k+'_cov']/z[n+'__exposure_s']**2
 def net(z,n,k):
  y=rate(z,n,k);C=cov(z,n,k)
  if n in ['Cf','AmBe','Cs','Co60','Ba133']:y-=rate(z,'background',k);C+=cov(z,'background',k)
  return y,C
 fig,axs=plt.subplots(1,2,figsize=(12,4.8))
 for ax,names in zip(axs,[['Cs','Co60','Ba133'],['AmBe','Cf']]):
  for j,(mode,label,c) in enumerate([('near','100–379 us controls','#146d87'),('mid','500–779 us controls','#62974b'),('far','5.00–5.28 ms controls','#bd643e')]):
   rr=[unique(n,mode) for n in names];ax.errorbar(np.arange(len(names))+(j-1)*.15,[r['net_Hz'] for r in rr],yerr=[r['stat_SE_Hz'] for r in rr],fmt='o',color=c,label=label,capsize=3)
  ax.set_xticks(np.arange(len(names)),names);ax.axhline(0,color='gray',lw=1);ax.set_ylabel('Net unique delayed records / s');ax.legend(fontsize=8);ax.grid(alpha=.2)
 axs[0].set_title('Gamma controls: sideband placement matters');axs[1].set_title('Neutron sources: robust short-delay excess')
 save(fig,'01_source_controls','대조창을 바꾸어 검증한 중성자 선원 초과','양쪽 사건 G220 2k–50k, 2.08–30 μs. 뒤 기록을 한 번만 세며, 같은 폭27.92 μs의 대조창10개를 차감한 뒤 무선원 배경을 차감했다. 가까운 대조에서는 Cs·Co60·Ba가 0과 양립하고 AmBe·Cf에는 초과가 남는다. far와 near의 차이는 같은 선택·같은 추정량에서 비교했다. 음의 차감값도 보존했다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.8))
 for n in ['Cs','Ba133','Cf','truck_49']:
  ac=load(OUT/'cache'/('ac_'+n+'.npz'));e=ac['edges'];x=(e[:-1]+e[1:])/2;dens=ac['hist'].sum(0)/ac['exposure']/np.diff(e);ref=(ac['selected']/ac['T_s'])**2*1e-6
  axs[0].plot(x/1000,dens/ref,lw=1,label=n,color=color.get(n,'#146d87'));axs[1].plot(spec[n+'_f'],spec[n+'_p_over_shot'],lw=1,label=n,color=color.get(n,'#146d87'))
 axs[0].set(xlim=(.5,25),ylim=(0,1.7),xlabel='Pair separation [ms]',ylabel='Pair density / stationary rate² reference',title='Milliseconds-scale rate structure');axs[0].axhline(1,color='gray',ls=':')
 axs[1].set(xlim=(110,130),yscale='log',ylim=(.5,None),xlabel='Rate-modulation frequency [Hz]',ylabel='Welch power / Poisson shot reference',title='120 Hz line in the source acquisition')
 for ax in axs:ax.legend(fontsize=9);ax.grid(alpha=.2)
 save(fig,'02_source_120Hz','선원 자료의 120 Hz 변조와 우연 일치 편향','250 μs 시간 bin, 10초 Welch 구간. 기록 시간표의 120 Hz 구조이며 핵종 수명이나 트럭 시간별 뮤온 변화가 아니다. 원인 장치·전원·발전기는 확인하지 못했다. 트럭 비교는 지정한 대표 파일이며 모든 주파수에 대한 상한 검증은 아니다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.8));pe=sh['tail40_edges'];px=(pe[:-1]+pe[1:])/2
 lines=[('Cf','fast_prompt','Cf prompt','#8256a4'),('Cf','fast_delayed','Cf delayed','#146d87'),('AmBe','fast_prompt','AmBe prompt','#5d8528'),('Co60','singles','Co60 gamma-dominated','#bd7b32')]
 for n,k,label,c in lines:
  key=n+'_'+k+'_tail40';axs[0].stairs(sh[key],pe,label=label,color=c,lw=1.5);se=np.sqrt(np.diag(sh[key+'_cov']));axs[0].fill_between(px,sh[key]-se,sh[key]+se,step='mid',color=c,alpha=.10,lw=0)
 for k,label,c in [('fast_prompt','Field fast prompt','#8256a4'),('fast_delayed','Field fast delayed','#146d87'),('singles','Field singles','#888888')]:
  key='field_subset_'+k+'_tail40';axs[1].stairs(sh[key],pe,label=label,color=c,lw=1.5);se=np.sqrt(np.diag(sh[key+'_cov']));axs[1].fill_between(px,sh[key]-se,sh[key]+se,step='mid',color=c,alpha=.10,lw=0)
 for ax in axs:ax.set(xlim=(-.05,.5),xlabel='Mean channel tail fraction P40 = 1 − Q40/Q220',ylabel='G-matched fraction / bin');ax.axhline(0,color='gray',lw=.7);ax.legend(fontsize=8);ax.grid(alpha=.2)
 axs[0].set_title('Neutron source: longer prompt pulse tail');axs[1].set_title('Representative truck waveforms: 6 files')
 save(fig,'03_pulse_shapes','중성자 선원의 앞·뒤 펄스 차이와 현장 재현','2–4k, 4–8k, 8–16k의 G 구간을 각각1/3로 맞췄다. 선원 초과의 앞 펄스 P40 평균은 Cf0.191, AmBe0.210, 뒤 펄스는0.135–0.138로 Co60·Cs 감마 지배 표본 약0.133–0.134와 가깝다. 오른쪽 파형 모양 상세 비교는 대표6파일이다. 이후 PSD 사건 선택·계수·시간분포는 전체138파일에 적용했다. 평균 차이가 사건별 완벽한 입자 분리를 뜻하지 않는다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.8))
 for ax,names,scale in [(axs[0],['Cs','Co60','AmBe','Cf'],1),(axs[1],['A','B','driving'],3600)]:
  for j,(k,label,c) in enumerate([('HL','High-tail → low-tail','#146d87'),('LH','Low-tail → high-tail','#b37b36')]):
   rr=[psd(n,k) for n in names];ax.errorbar(np.arange(len(names))+(j-.5)*.15,[v['net_pairs_Hz']*scale for v in rr],yerr=[v['stat_SE_Hz']*scale for v in rr],fmt='o',capsize=3,color=c,label=label)
  ax.set_xticks(np.arange(len(names)),names);ax.axhline(0,color='gray',lw=.7);ax.legend(fontsize=9);ax.grid(alpha=.2)
 axs[0].set(ylabel='Local-control-subtracted pairs / s',title='Source validation of time ordering');axs[1].set(ylabel='Local-control-subtracted pairs / hour',title='Field observations with the same PSD rule')
 save(fig,'04_time_ordering','긴 꼬리 앞 펄스 → 짧은 꼬리 뒤 펄스의 초과','H는 G 구간별 Co60 학습 표본의 P40 상위5% 문턱을 넘는 사건이며 L은 나머지다. 양 끝 G220 2k–16k, 2.08–30 μs;100–200 μs의 같은 PSD 범주를 폭 비례로 차감한다. AmBe·Cf와 현장 모두 H→L이 반대 순서보다 많다. 이는 중성자 산란–포획 해석을 지지하는 결합 특징이며 H 자체가 진실 중성자 표지는 아니다. 주행 구간은9.03분으로 통계가 작다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.8));e=fits['Cf_edges'];x=(e[:-1]+e[1:])/2;w=np.diff(e)
 for ax in axs:
  ax.errorbar(x,fits['Cf_data']/w,yerr=fits['Cf_stat_SE']/w,fmt='.',color='#146d87',label='Field H→L − L→H')
  for n in ['Cf','AmBe']:ax.stairs(fits[n+'_model']/w,e,color=color[n],label=n+' empirical fast shape + slow + constant')
  ax.axhline(0,color='gray',lw=.7);ax.set(xlabel='Pair separation [us]',ylabel='Directional pair excess / s / us');ax.legend(fontsize=8);ax.grid(alpha=.2)
 axs[0].set(xlim=(0,60),title='Short-delay directional excess');axs[1].set(xlim=(30,1000),title='Additional slow structure')
 visible=x>=30;upper=max((fits['Cf_data'][visible]/w[visible]+3*fits['Cf_stat_SE'][visible]/w[visible]).max(),1e-5);axs[1].set_ylim(-upper*.12,upper*1.15);axs[1].set_title('Additional slow structure (expanded y scale)')
 save(fig,'05_directional_time','시간 순서 비대칭의 선원 응답 대조','실측 neutron-source H→L−L→H 시간 모양을 템플릿으로 썼다. 별도 느린 지수와 상수 성분도 허용했으며 선원·현장 공분산을 함께 반영했다. 이 모형은 시간 모양의 일치성을 검사한다. 적합 진폭을 순수 중성자율이나 포획 효율로 환산하지 않는다. source의 중앙 윗면 입사와 현장 배경의 기하는 다르다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.8));x=(DT[:-1]+DT[1:])/2;wd=np.diff(DT);control=((DT[:-1]>=100)&(DT[1:]<=200)).astype(float)/100
 for n in ['Cf','AmBe']:
  y,C=net(Z,n,'dt_base');yy=y-wd*(control@y);norm=yy[(DT[:-1]>=2.08)&(DT[1:]<=100)].sum();axs[0].stairs(yy/norm/wd,DT,color=color[n],label=n)
 axs[0].set(xlim=(0,100),xlabel='Pair separation [us]',ylabel='Normalized source excess / us',title='About 97% of 2.08–100 us excess is below 30 us')
 for n in ['A','B']:
  y,C=net(Z,n,'dt_base');ft=R['time_fits'][n+'_base_100_1000'];yy=y-wd*ft['constant_density'];axs[1].errorbar(x,yy/wd,yerr=np.sqrt(np.diag(C))/wd,fmt='.',color=color[n],label=n);xx=np.linspace(100,1000,200);axs[1].plot(xx,ft['area']/ft['tau_us']*np.exp(-xx/ft['tau_us']),color=color[n])
 axs[1].set(xlim=(100,1000),ylim=(-.0003,.006),xlabel='Pair separation [us]',ylabel='Pair density above fitted constant / s / us',title='Field: separate slow tail near 150 us')
 for ax in axs:ax.axhline(0,color='gray',lw=.7);ax.legend();ax.grid(alpha=.2)
 save(fig,'06_source_and_slow_time','선원의 빠른 시간 구조와 현장의 느린 꼬리 구분','왼쪽은 선원 고유100–200 μs 대조와 무선원 배경 차감. AmBe97.8±1.5%, Cf96.94±0.34%가2.08–100 μs 초과 중30 μs 안에 있다(통계 SE). 오른쪽의 약150 μs는 전체 G-selected 현장 상관 꼬리의 경험적 시간척도다. 단일 지수는 선원의 전체 짧은 구조에도 적합하지 않으므로 정밀 포획시간 하나로 요약하지 않았다.')
 fig,ax=plt.subplots(figsize=(10,4.8))
 for n in ['AmBe','Cf','all_truck']:
  y,C=net(Z,n,'unique_near_Gd');norm=y.sum();ax.stairs(y/norm,GE,color=color[n],label=n,lw=1.5)
 ax.set(xlim=(0,50000),ylim=(0,None),xlabel='Delayed G220 [ADC·sample]',ylabel='Normalized signed excess / 2000 ADC·sample',title='Delayed geometric-charge response');ax.legend();ax.grid(alpha=.2)
 save(fig,'07_G_response','AmBe와 Cf의 일치하는 지연 G 분포','중복 없는 빠른 뒤 사건의 가까운 대조 차감 분포. 미리 정한5개 G 구간에서 AmBe 대 Cf의 모양 검정은 χ²/ndf=3.29/4,p=0.511이며 공유 무선원 배경 공분산도 반영했다. 현장 전체 빠른 초과는 이 분포와 동일하지 않다. 혼합 배경·입사 위치·입자 스펙트럼·응답 이식 차이가 있으므로 단일선원 모양만으로 현장 중성자 비율을 정하지 않았다.')
 fig,axs=plt.subplots(1,2,figsize=(12,4.8));names=['A','B']
 for ax,k,title in [(axs[0],'HL','High-tail → low-tail'),(axs[1],'direction','Directional excess: H→L − L→H')]:
  rr=[psd(n,k) for n in names];ax.bar(names,[r['net_pairs_Hz']*3600 for r in rr],yerr=[r['stat_SE_Hz']*3600 for r in rr],color=[color[n] for n in names],width=.55,capsize=4);ax.set(ylim=(0,None),ylabel='Pairs / hour',title=title);ax.grid(axis='y',alpha=.2)
 save(fig,'08_site_comparison','이동 전후 중성자에 민감한 상관쌍 비교','A46시간과 B42시간. 각 패널의 세로축은0에서 시작한다. 오차는 통계 SE이며 source threshold 이식·응답·환경 변화의 계통오차는 포함하지 않는다. 장소와 시간 순서를 분리하지 못하므로 관측 차이를 위치만의 효과로 해석하지 않는다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.8));rr=[psd('all_truck',k) for k in ['direction','direction_both','direction_close_u']]
 axs[0].bar(['Mean-P40 rule','Both PMTs high','|Δu| < 0.2'],[v['net_pairs_Hz']*3600 for v in rr],yerr=[v['stat_SE_Hz']*3600 for v in rr],color=['#146d87','#8256a4','#5d8528'],capsize=4,width=.6);axs[0].set(ylim=(0,None),ylabel='Directional excess pairs / hour',title='Robustness to stricter waveform / charge-ratio criteria')
 for j,n in enumerate(['Co60','Cs']):
  vr=[v for v in V if v['source']==n];axs[1].plot(np.arange(3),[v['mean_high_fraction']*100 for v in vr],'o-',label=n+(' held-out' if n=='Co60' else ' independent'))
 axs[1].set_xticks(np.arange(3),['2–4k','4–8k','8–16k']);axs[1].set(ylim=(0,10),xlabel='G220 stratum [ADC·sample]',ylabel='High-tail fraction in gamma-dominated records [%]',title='Validation of source-only 95th-percentile thresholds');axs[1].axhline(5,color='gray',ls='--');axs[1].legend(fontsize=9)
 for ax in axs:ax.grid(axis='y',alpha=.2)
 save(fig,'09_PSD_validation','독립 감마 대조와 두 PMT 조건 검증','Co60 학습에 쓰지 않은 블록에서 약4.9–5.0%, 독립 Cs에서 약4.7–5.6%가 평균 P40 문턱을 넘는다. 두 PMT 각각의95% 문턱을 모두 넘는 조건 및 기존 |Δu|<0.2에서도 현장 순서 비대칭을 점검했다. 더 엄격한 선택의 계수율이 작은 것은 선택 대상이 줄어들기 때문이며 세 표본을 같은 효율의 물리 flux로 비교하지 않는다.')
 pdf.close();writecsv(OUT/'figure_manifest.csv',figures);writecsv(OUT/'unique_rates.csv',R['unique_rates']);writecsv(OUT/'psd_rates.csv',P['rates'])
 h=psd('all_truck','HL');rev=psd('all_truck','LH');direction=psd('all_truck','direction');strict=psd('all_truck','direction_both');dr=psd('driving','HL');fitrows=P['directional_template_fits']
 body=f'''<h1>중성자 선원으로 검증한 이동형 검출기의 상관 배경</h1><p>2026-10-06 정밀 후속 분석 · G 기반 전하 · 전체 트럭 파형 재처리</p><div class="lead"><b>핵심 결론:</b> 중앙 윗면 AmBe·Cf에서 검증한 <b>긴 꼬리 앞 펄스 → 감마형 뒤 펄스</b>의 시간 순서 비대칭이 현장 자료에서도 관측된다. 이는 중성자 산란–포획과 일치하는 상관 배경의 증거다. 시간·파형·역순 대조·두 PMT 조건을 함께 사용했으며, 순수 중성자 개수·절대 flux·정밀 포획시간을 측정한 것은 아니다.</div>
<h2>1. 입력과 실제 측정 조건</h2><p>트럭138파일·80,238,462기록·관측 구간136.373시간의 CH0/CH1 원시 파형을 전부 다시 읽었다. 선원6개 완료 파일의4,291,886기록도 전부 처리하고 원본 RAW SHA256을 sidecar와 대조했다. 실패한 Ba133 partial3개는 제외했다. Ba 완료 파일은 이름의10분과 달리114.910초다.</p><p>사용자 확인: 선원은 <b>검출기 중앙 윗면</b>, <b>HDPE 없이 납 차폐만</b> 사용했다. 선원은 CH0/1만 저장하며 일부 record가520samples, 트럭은4채널1030samples다. 공통 first100samples baseline, peak 기준 Q40=−20~+20ns, Q220=−20~+200ns를 사용했다. 전하 축과 cut은 사건별 G=√(Q₀Q₁)다. MeV 교정은 적용하지 않았다. 두 채널 비율은 u=½ln(Q₀/Q₁)로 두며 cm 위치로 환산하지 않는다.</p>
<h2>2. 먼저 바로잡은 우연 일치 대조</h2><p>선원 취득 시간표에는120Hz 변조가 있다. Cs·Ba에서 특히 강하며, 대조창을5ms 부근에 놓으면 실제 짧은 지연과 다른 위상을 보게 된다. 같은 추정량에서 가까운 대조와 먼 대조를 비교해 이 편향을 확인했다. 가까운 대조로 바꾸면 감마선원의 빠른 초과는0과 양립하고 중성자 선원 초과는 유지된다. 이120Hz는 선원 측정의 ms 단위 구조이며, 이전 시간별 뮤온 변화나 발전기 영향의 원인 판정이 아니다.</p>'''
 body+=table(['선원','가까운 대조 순후보율 [s⁻¹]','통계 SE','5ms 대조 순후보율 [s⁻¹]'],[[n,f"{unique(n)['net_Hz']:.3f}",f"{unique(n)['stat_SE_Hz']:.3f}",f"{unique(n,'far')['net_Hz']:.3f}"] for n in ['Cs','Co60','Ba133','AmBe','Cf']])
 body+='''<p>위 표는 양 끝G220 2k–50k,2.08–30μs의 <b>중복 없는 뒤 기록</b>을 센 결과다. 가까운 대조는100μs부터 같은 폭27.92μs 창10개, 먼 대조는5ms부터10개다. 각각 자신의 우연 일치와 실제 무선원 배경을 차감한다. 음의 차감값을0으로 자르지 않는다. 다음 PSD 결과는 G 범위와 계수 단위가 다른 <b>사건쌍</b>이므로 수치를 혼용하지 않는다.</p>
<h2>3. 선원으로 확인한 파형 관측량</h2><p>P40=1−Q40/Q220은 peak 후20~200ns가 차지하는 전하 비율이다. 채널별 비율의 평균을 사용하고 G2–4k,4–8k,8–16k를 같은 비중으로 맞췄다. 중성자 선원의 상관쌍 앞 펄스는 꼬리가 길고 뒤 펄스는 감마 지배 표본과 가깝다. 파형 모양 상세 비교는 대표 트럭6파일, PSD 선택과 시간분포는 전체138파일이다.</p>'''
 body+=table(['표본','앞/뒤','P40 평균','통계 SE'],[[r['group'],r['label'],f"{r['mean_in_plotted_range']:.4f}",f"{r['stat_SE']:.4f}"] for r in S if r['feature']=='tail40' and r['label']!='slow_delayed'])
 body+='''<h2>4. 독립 검증한 PSD 조건과 현장 결과</h2><p>Co60의 짝수30초 블록으로 G 구간별 평균P40의95% 분위 문턱을 정하고, 홀수 블록 및 독립 Cs로 검증했다. 문턱은 현장 결과를 보고 최적화하지 않았다. H는 문턱보다 큰 꼬리, L은 나머지다. 양쪽 G220 2k–16k, 주 지연창2.08–30μs, 대조100–200μs다. 따라서 H→L은 반동형 앞 펄스와 감마형 뒤 펄스의 조합에 민감하지만, 개별 H가 순수 양성자·중성자라고 보장되지는 않는다.</p>'''
 body+=table(['G 범위 [ADC·sample]','평균 P40 문턱','CH0 95%','CH1 95%'],[[f"{v['G_low']:.0f}–{v['G_high']:.0f}",f"{v['mean95']:.4f}",f"{v['ch0_95']:.4f}",f"{v['ch1_95']:.4f}"] for v in cal['thresholds']])
 body+=f'''<p>전체 현장의 H→L 초과는 <b>{h['net_pairs_Hz']:.5f}±{h['stat_SE_Hz']:.5f}쌍/s</b>, 반대 순서는 <b>{rev['net_pairs_Hz']:.5f}±{rev['stat_SE_Hz']:.5f}쌍/s</b>다. 두 순서의 차이는 <b>{direction['net_pairs_Hz']:.5f}±{direction['stat_SE_Hz']:.5f}쌍/s</b>이며, 같은 사건 재사용의 공분산을 반영했다. 앞 펄스가 두 PMT 각각의95% 문턱을 모두 넘도록 해도 순서 차이는 <b>{strict['net_pairs_Hz']:.5f}±{strict['stat_SE_Hz']:.5f}쌍/s</b>로 남는다.</p>'''
 body+=table(['표본','H→L [쌍/s]','L→H [쌍/s]','순서 차이 [쌍/s]'],[[n,*[f"{psd(n,k)['net_pairs_Hz']:.5f} ± {psd(n,k)['stat_SE_Hz']:.5f}" for k in ['HL','LH','direction']]] for n in ['AmBe','Cf','Cs','Co60','Ba133','A','B','driving','all_truck']])
 body+='''<p>모든 오차는 블록 변동을 이용한 통계 SE다. 선원 반응을 현장에 이식하는 계통오차·PSD 진실 입자 효율·포획 선택효율·busy/live time 보정은 포함하지 않는다. 이 지표는 <b>선원으로 검증한 중성자에 민감한 상관쌍율</b>이며 절대 중성자율이 아니다. 긴 꼬리에는 다른 고이온화 입자나 복합 파형도 들어갈 수 있으므로 파형 하나만으로 입자를 확정하지 않는다.</p>
<h2>5. 시간 구조: 빠른 선원 성분과 현장 느린 성분</h2><p>선원 초과 중2.08–100μs 범위를 기준으로 AmBe97.8±1.5%,Cf96.94±0.34%가30μs 안에 있다. 한 개 지수로 선원 전체 시간 분포를 적합하면 여러 범위에서 적합도가 나쁘다. 따라서 약5–8μs의 값 하나를 정밀 중성자 포획시간으로 제시하지 않는다. 현장 전체 G-selected 분포의 느린 꼬리는 약150μs이며, 적합 범위를200–1500μs로 옮기면 약157–163μs로 변한다. 원인이 하나라고 가정할 수 없다.</p>
<p>전체 전하 선택 표본을 단일 neutron-source 시간 모양과 느린 지수만으로 모두 설명하는 모형은 전체 현장 자료에서 기각된다. 반면 파형 순서 차이 H→L−L→H를 따로 보면 선원 시간 모양과의 일치성을 더 직접 검사할 수 있다. 아래 p는 해당 경험적 모형의 통계적 적합도이며 입자 진실 확률이 아니다.</p>'''
 body+=table(['현장','빠른 실측 템플릿','χ²/ndf','p'],[[v['group'],v['source'],f"{v['chi2']:.2f}/{v['ndof']}",f"{v['p']:.3g}"] for v in fitrows])
 body+='<h2>6. 이동 전후 비교와 실제 주행 취득</h2><p>주 선택 H→L 관측률은 A53.05±1.36쌍/h,B51.60±1.44쌍/h이며 B/A=0.973±0.037(통계 SE)로 양립한다. 보조 선택을 모두 아래에 남긴다. 두 PMT를 각각 강하게 요구하는 표본은 더 큰 차이를 보이므로 모든 세부 표본이 완전히 불변하다고 주장하지 않는다. 입자별 PSD 효율과 기하·시간 변화를 보정하지 않은 선택 쌍율이다.</p>'
 body+=table(['선택','A [쌍/h]','B [쌍/h]','B/A'],[[v['category'],f"{v['A_pairs_per_h']:.2f} ± {v['A_stat_SE_per_h']:.2f}",f"{v['B_pairs_per_h']:.2f} ± {v['B_stat_SE_per_h']:.2f}",f"{v['B_over_A']:.3f} ± {v['ratio_stat_SE']:.3f}"] for v in contrasts])
 body+=f'''<p>A 비교 표본46시간,B42시간이며 장소와 시각의 효과는 분리하지 못한다. 주행은 사용자 확인에 따른 <code>parking_1_mod_run005_part47_prod.root</code>의541.66초·88,292기록이다. 주행 파일에서도 같은 H→L 선택의 실제 on창 <b>{dr['raw_on_pairs']:.0f}쌍</b>을 기록했고, 가까운 대조 추정은 <b>{dr['own_accidental_estimate_pairs']:.2f}쌍</b>이다. 짧은 구간이므로 주행 중 순수 중성자 수나 이동 효과를 확정하지 않는다. 다음 정차 취득까지 약995초 공백이 있어 전 이동 과정 무중단 취득도 주장하지 않는다.</p>
<p>예상 선택 후 IBD0.6/day를 전기간에 적용하면 약3.4건 규모다. 본 작업은 그 기여를 무시할 수 있는 현장 배경 분석으로 수행했다. 0건임을 증명한 것은 아니며, 새 PSD 선택에 원래 IBD 효율을 자동 적용하지 않는다. 이전 MC 에너지 결과는 검증되지 않은 다른 적분창·모형의 결과로, 현재도 G를 MeV로 환산하지 않는다.</p>
<h2>7. KPS 권장 결론</h2><blockquote>이동형 GdLS 검출기로 실제 주행 중 데이터를 취득했으며, 중성자·감마선원 대조로 정한 파형 조건을 현장 자료에 적용해 중성자 산란–포획과 일치하는 시간·파형 순서의 상관 배경을 관측했다.</blockquote>
<p>발표 순서: 운용/주행 실적 → 선원 기준의 앞·뒤 펄스 모양 → 독립 감마 검증 → 현장 H→L 순서 초과 → 두 PMT·전하비 조건 검증 → 이동 전후 비교. 120Hz 대조창 교정과150μs 꼬리의 미확정 기원은 방법·보충 슬라이드에 둔다. 작은 baseline/RMS 변화를 확대해 주된 물리 결론으로 삼지 않는다.</p>
<h2>8. 해석 근거와 검증</h2><p>PSD의 물리적 맥락은 <a href="https://arxiv.org/html/2211.07892v2">NEOS-II PSD 연구</a>의 양성자 반동과 전자 반동의 느린 광성분 차이 및 선원 기하·복합 펄스 한계와 일치한다. 그 논문의 수치·분리 성능·전하합·MeV 교정을 현재 검출기에 이식한 것은 아니다. PMT 후속 펄스 가능성은 <a href="https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/etd/PMT_handbook_v4E.pdf">Hamamatsu PMT handbook §4.3.8</a>에 따라 대안 원인으로 남기며, 여기서 그 원인을 측정했다고 주장하지 않는다.</p><p>원시 입력 해시, 전체 파형 기존값 일치, 독립 Q40 계산, 실제 선원 구간의 완전 열거와 searchsorted 일치, PSD4범주·순서 차이·공분산 합계 검증을 <code>verification.json</code>에 기록한다. source 원본 및 트럭 원본을 수정하지 않았다.</p><h2>그림</h2>'''
 for f in figures:body+=f'<h3>{f["id"]}: {f["title"]}</h3><img src="data:image/png;base64,{base64.b64encode((OUT/f["png"]).read_bytes()).decode()}"><p>{html.escape(f["caption"])}</p>'
 document='<!doctype html><html lang="ko"><meta charset="utf-8"><title>선원 검증 기반 현장 중성자 민감 상관 분석</title><style>body{max-width:1180px;margin:36px auto;padding:0 24px;font:16px/1.75 sans-serif;color:#173848}h1{line-height:1.4}h2{margin-top:34px}.lead,blockquote{background:#eaf4f4;padding:20px;border-left:5px solid #146d87}table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid #ccd8dc;padding:8px;text-align:left}th{background:#edf2f4}img{width:100%}</style>'+body+'</html>'
 (OUT/'SOURCE_PHYSICS_REPORT.html').write_text(document,encoding='utf-8')
 handoff=f'''KPS / Claude 인계 — 선원 검증을 추가한 정밀 물리 분석 (2026-10-06)

최신 기준: SOURCE_PHYSICS_REPORT.html / SOURCE_PHYSICS_FIGURES.pdf.
이전 truck2_physics 결과를 확장하고, 선원 gamma 잔차의 대조창 의존성을 바로잡음.

주장할 핵심:
실제 주행 취득을 실증하고, 선원으로 검증한 긴 꼬리 prompt → gamma형 delayed
순서의 현장 상관 초과를 관측. 중성자 산란–포획과 일치하는 배경의 증거.

측정 조건(사용자 확인): 모든 source는 검출기 중앙 윗면, 납 차폐, HDPE 없음.
Source completed6파일 4,291,886기록. Ba006은114.91초, failed partial3개 제외.
Truck138파일80,238,462기록의 CH0/1 파형을 전부 재처리. 관측구간136.373h.
상세 파형 모양 그림03은 대표6파일; PSD 선택 및 계수/시간분포는 전체138파일.

새 관측:
1.120Hz modulation이source,특히Cs/Ba에존재. 먼5ms대조는 편향가능.
  가까운대조+무선원차감 unique delayed2.08–30us 결과:
  AmBe7.969±0.164/s, Cf47.926±0.359/s.
  Cs−0.086±0.418/s,Co60−0.035±0.175/s,Ba−1.209±1.357/s.
  기존gamma잔차를 전부 입자/전자회로의 후속 반응으로 해석하지 말것.
2.G-matchedP40: Cf prompt0.191,AmBe prompt0.210; delayed0.135–0.138,
  gamma0.133–0.134. 전하와분포를같은조건으로맞춰도앞꼬리가김.
3.Co60짝수블록으로P40상위5%문턱결정. 홀수Co60 및 독립Cs로검증.
  H=high-tail,L=나머지. 양쪽G220[2k,16k),2.08–30us,100–200us대조.
  전현장H→L {h['net_pairs_Hz']:.6f}±{h['stat_SE_Hz']:.6f} pairs/s;
  L→H {rev['net_pairs_Hz']:.6f}±{rev['stat_SE_Hz']:.6f} pairs/s;
  차이 {direction['net_pairs_Hz']:.6f}±{direction['stat_SE_Hz']:.6f} pairs/s.
  두PMT각각high조건에서도방향차이 {strict['net_pairs_Hz']:.6f}±{strict['stat_SE_Hz']:.6f} pairs/s.
4.선원짧은초과중2.08–100us범위를기준으로약97%가30us이내.
  현장150us전체꼬리를같은단일Gd포획시간으로단정하지말것.
5.AmBe/Cf delayedG 모양은5개사전G구간에서chi2/ndf3.29/4,p=.511.
  현장전체빠른초과는단일선원G모양과같지않음. PSD로구분해서해석.
6.주H→L선택은A53.05±1.36쌍/h,B51.60±1.44쌍/h,B/A=.973±.037(stat).
  엄격두PMT방향차이선택은B/A=.756±.086이므로모든부분표본불변은주장금지.
  source방출률및PSD입자효율로정규화하지않은선택쌍율;site_contrasts.json참조.

주행파일: 541.66s,88,292기록. 같은PSD H→L on{dr['raw_on_pairs']:.0f}쌍,
가까운대조 {dr['own_accidental_estimate_pairs']:.2f}쌍. 개별진실neutron목록은아님.
다음정차취득까지995s공백; 무중단이동취득으로말하지말것.

권장슬라이드:운용/주행 →03source pulse →09독립검증 →04현장순서비대칭 →
05시간모양 →08A/B비교. 01/02대조창편향,06느린꼬리,07G는보충.

수치사용주의:
unique delayed/s 표와 PSD pairs/s 표는선택·분모·중복계수정의가다름.
H는진실neutron라벨이아님;alpha/복합펄스도가능. 순서·source·두PMT가함께근거.
PSD 분리의완전성,순수중성자수,절대flux,정밀capturetau,위치만의효과는미측정.
오차는블록통계SE. 소스기하/응답이식/particleefficiency 계통오차는별도.
전하량은G=sqrt(Q0Q1);MeV교정없음. MC를정식교정으로쓰지말것.
예상IBD0.6/day는본배경분석에서무시가능하되진실0건을증명한것은아님.
120Hz source구조를발전기나시간별muon주기의원인으로연결하지말것.

figure_manifest.csv에그림별선택/캡션,JSON/CSV에전체수치와적합도,
verification.json에검증,analysis_code에재현코드가있음.
'''
 (OUT/'CLAUDE_HANDOFF.txt').write_text(handoff,encoding='utf-8')
 print('Wrote source-informed report and nine figures')
if __name__=='__main__':main()
