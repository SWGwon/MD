import base64,csv,html,json,datetime
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.colors import LogNorm,TwoSlopeNorm
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib import font_manager
from analyze import OUT,OLD,SRC,GE,GB,DE,SE,arrays,save

def table(head,rows):return '<table><tr>'+''.join('<th>'+html.escape(str(v))+'</th>' for v in head)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'

def main():
 R=json.loads((OUT/'results.json').read_text());rows=json.loads((OUT/'inventory.json').read_text());Z=arrays(OUT/'aggregate.npz');S=R['scope'];C=R['response_comparisons']['late_A_to_B'];N=R['candidates'];tz=datetime.timezone(datetime.timedelta(hours=9))
 font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc';font_manager.fontManager.addfont(font);plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.unicode_minus':False})
 colors={'early':'#6aa5bc','A':'#176d89','B':'#de8734','driving':'#9044a1'};figures=[];pdf=PdfPages(OUT/'KPS_FIGURES.pdf')
 def figsave(fig,name,title,caption,role='main'):
  fig.tight_layout();fig.savefig(OUT/'figures'/(name+'.png'),dpi=190);fig.savefig(OUT/'figures'/(name+'.pdf'));pdf.savefig(fig);plt.close(fig);figures.append(dict(id=name,title=title,caption=caption,role=role,png='figures/'+name+'.png',pdf='figures/'+name+'.pdf'))
 def dt(x):return datetime.datetime.fromtimestamp(x,tz)
 def ratio(k):
  v=C[k];lo,hi=v['circular_4h_95CI'];return f"{v['difference']:+.2f}% (95% CI {lo:+.2f} to {hi:+.2f}%)"
 fig,ax=plt.subplots(figsize=(12.5,4.4));start=min(r['start_unix'] for r in rows);end=max(r['start_unix']+r['T_s'] for r in rows)
 for r in rows:
  y=2 if r['group'] in ['early','A'] else 1 if r['group']=='B' else .1
  ax.broken_barh([(mdates.date2num(dt(r['start_unix'])),r['T_s']/86400)],(y-.18,.36),facecolors=colors[r['group']])
 ax.axvspan(mdates.date2num(dt(end)),mdates.date2num(dt(start+14*86400)),color='#eeeeee',label='Planned / not in this snapshot')
 ax.axvline(mdates.date2num(dt(end)),color='gray',ls='--');ax.set_yticks([-.7,.1,1,2],['Site C: pending','Driving','Site B','Site A']);ax.set_ylim(-1.1,2.6);ax.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d',tz=tz));ax.set_xlabel('KST; planned coverage is schematic, not a confirmed site schedule')
 ax.set_title(f"Actual truck deployment: {S['observed_hours']:.1f} recorded hours, {S['records']:,} records")
 ax.text(.015,.02,'Driving: 541.7 s / 88,292 records; next recorded file starts after a 995 s gap',transform=ax.transAxes,fontsize=9);ax.legend(loc='upper right',fontsize=9)
 figsave(fig,'01_deployment','실제 트럭 운용: 확보 자료와 남은 취득을 구분','9/28 18:37–10/4 13:39 KST의 138개 ROOT, 기록 구간 합 136.37 h. A 정차 94.22 h, B 정차 42.00 h, 주행 9.03분이다. C 및 2주 전체는 아직 확보되지 않았다. 회색은 계획을 표현한 것이며 실제 취득·장소별 일정이 아니다. 주행 종료 시점 다음에 995초 기록 공백이 있어 전체 이동 중 무중단 취득을 주장하지 않는다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.8),gridspec_kw={'width_ratios':[1.5,1]})
 for key,style,label in [('clean_G50','o','Untagged G median'),('clean_G90','^','Untagged G 90th percentile')]:
  ref=C[key]['reference_mean']
  for group in ['early','A','driving','B']:
   rr=[r for r in rows if r['group']==group];axs[0].plot([dt(r['start_unix']+r['T_s']/2) for r in rr],[r['response'][key]/ref for r in rr],style,ms=3,color=colors[group],alpha=.8,label=(label if group=='A' else None))
 axs[0].axhline(1,color='gray',lw=1);axs[0].axvline(dt(next(r['start_unix'] for r in rows if r['group']=='driving')),color=colors['driving'],ls=':',label='Truck move')
 axs[0].set_ylim(.8,1.2);axs[0].set_ylabel('Ratio to stationary late-A mean');axs[0].xaxis.set_major_formatter(mdates.DateFormatter('%m/%d',tz=tz));axs[0].legend(fontsize=8);axs[0].grid(alpha=.2);axs[0].set_title('Fixed 0.8–1.2 scale; one point per file');axs[0].text(.02,.02,'Blue: site A; orange: site B; purple: driving',transform=axs[0].transAxes,fontsize=8)
 keys=['clean_G50','clean_G90','tagged_G50','tagged_G90'];labels=['Untagged G median','Untagged G 90th','Tagged G median','Tagged G 90th']
 for y,k in enumerate(keys):
  v=C[k];lo,hi=v['circular_4h_95CI'];axs[1].errorbar(v['difference'],y,xerr=[[v['difference']-lo],[hi-v['difference']]],fmt='o',color='#176d89',capsize=4)
 axs[1].set_yticks(range(4),labels);axs[1].invert_yaxis();axs[1].set_xlim(-10,10);axs[1].axvline(0,color='gray',ls=':');axs[1].set_xlabel('B / A − 1 [%], 95% block-bootstrap CI');axs[1].grid(axis='x',alpha=.2);axs[1].set_title('Median maintained; distribution not identical')
 figsave(fig,'02_response','주 전하 척도 유지와 분포 차이를 함께 제시','G=√(Q0Q1), peak[-20,+200)ns, first100 baseline. A 직전 정차 46개 1시간 파일 대 B 42개 파일; 시간별 분위수의 평균을 비교했다. 4파일 이동블록 bootstrap 5,000회. 주 중앙값 '+ratio('clean_G50')+'; 90백분위 '+ratio('clean_G90')+'. Tagged는 CH2/3≥300 ADC, 주 펄스와 ±100ns 일치의 조건부 태그이며 독립 뮤온 선속이 아니다. 자연 배경 스펙트럼의 차이는 검출기 이득 변화와 환경 변화가 섞여 있으므로 원인을 분리하지 못한다.')
 fig,axs=plt.subplots(1,2,figsize=(12,4.5))
 for ax,key,title in zip(axs,['clean','tagged'],['Untagged charge spectrum','Veto-tagged charge spectrum']):
  for group in ['A','B']:
   h=Z[group+'__'+key+'_spectrum'];ax.stairs(h/h.sum()/np.diff(SE)*1000,SE,label=group,color=colors[group],lw=1.5)
  ax.set(xscale='log',xlim=(500,150000),ylim=(0,None),xlabel='G220 [ADC sample]',ylabel='Fraction / 1000 ADC sample',title=title);ax.legend();ax.grid(alpha=.2)
 figsave(fig,'03_spectra','전하 스펙트럼의 실제 변화 크기','A/B를 각각 표시 범위 500–150000 안에서 면적 정규화했다. 세로축 0부터 시작하며 시간별 확대 축을 피했다. 중앙값의 안정성과 상위 전하 분포의 수 % 차이는 동시에 성립한다. 모양 차이를 모두 gain drift로 해석하거나, 겹쳐 보인다는 이유로 완전 불변이라고 해석하지 않는다.')
 h=Z['all__gamma_like_2d'][0];fig,ax=plt.subplots(figsize=(7.7,6.3));im=ax.pcolormesh(GE/1000,GE/1000,np.ma.masked_equal(h.T,0),norm=LogNorm(vmin=1,vmax=h.max()),cmap='viridis',rasterized=True)
 ax.set(xlim=(0,18),ylim=(0,18),xlabel='Prompt G220 [10³ ADC sample]',ylabel='Delayed G220 [10³ ADC sample]',title=f"IBD-like candidates: {N['all']['gamma_like']['on']:,} on-time pairs")
 ax.plot([2,16,16,2,2],[2,2,16,16,2],'--',color='black',lw=.9);fig.colorbar(im,ax=ax,label='Pairs / (500 ADC sample)²')
 ax.text(.02,.99,'Gamma-like prompt AND delayed\n5 ≤ Δt < 100 μs; isolation + recorded veto',transform=ax.transAxes,va='top',fontsize=10,bbox=dict(facecolor='white',alpha=.92,edgecolor='none'))
 ax.text(.02,.01,'Exploratory selection; background included; no MeV calibration',transform=ax.transAxes,fontsize=9,bbox=dict(facecolor='white',alpha=.9,edgecolor='none'))
 figsave(fig,'04_prompt_delayed_2d','발표의 후보 그림: prompt 대 delayed 2D 전하','주 표본 136,857 on-time쌍. 두 사건 모두 G220∈[2000,16000), 5≤Δt<100 μs, waveform QC, Co60 학습95백분위 이하의 평균 P40. 앞200μs–뒤200μs 안에 다른 기록 없음; CH2 또는 CH3≥30ADC 기록의 −20/+200μs veto; 공유 사건 배제. 점선은 분석 경계이며 물리적 에너지 피크가 아니다. 이 단계는 감마형 IBD-like 후보 선별이며 실제 IBD 검출 주장이 아니다.')
 fig,axs=plt.subplots(1,3,figsize=(15,4.5));hh=Z['all__gamma_like_2d'];off=hh[1:].mean(0);net=hh[0]-off;vmax=hh[0].max()
 for ax,yy,title in zip(axs,[hh[0],off,net],['On-time candidates','Mean of four shifted controls','On − shifted mean (diagnostic)']):
  norm=TwoSlopeNorm(vcenter=0,vmin=-max(abs(net.min()),abs(net.max())),vmax=max(abs(net.min()),abs(net.max()))) if title.startswith('On −') else LogNorm(vmin=1,vmax=vmax)
  im=ax.pcolormesh(GE/1000,GE/1000,yy.T if title.startswith('On −') else np.ma.masked_less_equal(yy.T,0),norm=norm,cmap='coolwarm' if title.startswith('On −') else 'viridis',rasterized=True);fig.colorbar(im,ax=ax,shrink=.8);ax.set(xlabel='Prompt G220 [10³ ADC sample]',ylabel='Delayed G220 [10³ ADC sample]',title=title)
 figsave(fig,'05_candidate_controls','후보 분포와 우연 일치 대조','1, 2, 5, 10 ms를 옮긴 동일 선택 대조의 평균 113,875.75쌍. 형식적 차이는 22,981.25±403.53쌍(공동60초 블록 변동의 통계 SE). 온타임과 대조의 prompt 가용 구간을 같게 했으나 veto·고립 선택 수용률 비는 미검증이다. 따라서 차감 그림은 상관 잔여 진단이며 IBD 신호 지도 또는 순수 중성자 지도라고 부르면 안 된다. 음의 bin도 보존했다.','backup')
 fig,axs=plt.subplots(1,2,figsize=(12.5,4.6));hh=Z['all__gamma_like_dt'];axs[0].stairs(hh[0],DE/1000,label='On-time',color=colors['A']);axs[0].stairs(hh[1:].mean(0),DE/1000,label='Shifted control mean',color=colors['B']);axs[0].set(xlabel='Δt [μs]',ylabel='Pairs / 5 μs',ylim=(0,None),title='Same selection, timing control');axs[0].legend()
 profiles=['broad','gamma_like','gamma_like_1ms'];xx=np.arange(3);axs[1].bar(xx-.18,[N['all'][p]['on'] for p in profiles],.36,label='On',color=colors['A']);axs[1].bar(xx+.18,[N['all'][p]['off_mean'] for p in profiles],.36,label='Shifted mean',color=colors['B']);axs[1].set_xticks(xx,['Broad G\n2–50k','Gamma-like\n2–16k','Gamma-like\n1 ms veto']);axs[1].set(ylabel='Selected pairs',title='Cut dependence retained');axs[1].legend()
 figsave(fig,'06_timing_and_cuts','후보의 시간 분포와 선택 의존성','기본 고립±200μs, Δt 5–100μs. broad는 양 끝 G2–50k, PSD 조건 없음. 주 gamma_like는 2–16k 안에서만 검증한 PSD 조건을 적용한다. 1ms veto로 강화하면 on은 줄지만 형식적 on−off는 오히려 커진다. 이 자체가 차감값을 물리적 IBD 수로 쓰기 어렵다는 확인이다. Dt를 단일 포획 수명으로 적합하지 않았다.','backup')
 fig,axs=plt.subplots(1,2,figsize=(12.5,4.8));hh=Z['all__broad_2d'][0];im=axs[0].pcolormesh(GB/1000,GB/1000,np.ma.masked_equal(hh.T,0),norm=LogNorm(vmin=1,vmax=hh.max()),cmap='viridis',rasterized=True);fig.colorbar(im,ax=axs[0]);axs[0].plot([2,16,16,2,2],[2,2,16,16,2],color='white',ls='--');axs[0].set(xlabel='Prompt G220 [10³ ADC sample]',ylabel='Delayed G220 [10³ ADC sample]',title='Broad isolated pairs: 326,780')
 validation=json.loads((SRC/'PSD_VALIDATION.json').read_text());cal=R['source_calibration'];x=np.arange(3)
 for j,name in enumerate(['Co60','Cs']):
  vv=[v for v in validation if v['source']==name];axs[1].plot(x,[100*(1-v['mean_high_fraction']) for v in vv],'o-',label='Co60 held-out' if name=='Co60' else 'Independent Cs')
 axs[1].axhline(95,color='gray',ls=':');axs[1].set_xticks(x,['2–4k','4–8k','8–16k']);axs[1].set(ylim=(80,100),xlabel='G220 stratum [ADC sample]',ylabel='Fraction below source PSD threshold [%]',title='Gamma-dominated source validation');axs[1].legend(fontsize=9);axs[1].grid(alpha=.2)
 figsave(fig,'07_source_and_broad','선원으로 정한 선택 범위와 넓은 전하 대조','Co60의 짝수30초 블록에서 정한 P40 문턱을 홀수 블록과 별도 Cs로 검증했다. 통과율은 약95%이며 순수 입자 정답이나 IBD 효율은 아니다. 16k 위는 PSD 검증 범위 밖이라 gamma_like에 넣지 않았고 넓은 2–50k 표본을 별도로 보존했다. AmBe/Cf에서 확인한 짧은 상관 성분을 시간 범위의 참고로 사용했으며 5μs 아래 제외분에 대한 IBD 효율은 계산하지 않았다.','backup')
 pdf.close();save(OUT/'figure_manifest.json',figures)
 def picture(f):return '<h2>'+f['title']+'</h2><img src="data:image/png;base64,'+base64.b64encode((OUT/f['png']).read_bytes()).decode()+'"><p>'+f['caption']+'</p>'
 response_rows=[[label,ratio(k)] for k,label in [('clean_G50','태그 없는 G 중앙값'),('clean_G90','태그 없는 G 90백분위'),('tagged_G50','태그된 G 중앙값'),('tagged_G90','태그된 G 90백분위')]]
 cand_rows=[[g,*[f"{N[g][p]['on']:,}" for p in ['broad','gamma_like','gamma_like_1ms']]] for g in ['early','A','driving','B','all']]
 body='''<h1>실제 트럭 탑재 검출기의 현장 운용과 IBD-like 후보 선별</h1><p>2026-10-06 분석 스냅샷 · 현재 자료는 9/28–10/4 · 전체 2주·3곳 캠페인은 진행 중</p>
<h2>발표를 구성할 세 가지 결론</h2><ol><li><b>실제 트럭에 검출기를 싣고 현장 자료를 취득했다.</b> 현재 136.37시간, 8,023만 기록이며 실제 주행으로 확인된 9.03분에도 88,292기록을 받았다.</li>
<li><b>장소 이동 전후 주 전하 척도의 재현성을 평가했다.</b> 현재 두 위치의 주 전하 중앙값 차이는 −0.21% (95% CI −0.48~+0.05%)다. 다만 상위 전하 및 태그된 사건 분포에는 수 % 차이가 있다. “2주간 3곳에서 모든 응답이 변하지 않았다”는 문장은 아직 관측으로 확정할 수 없다.</li>
<li><b>감마형 prompt–delayed IBD-like 후보 136,857쌍을 선별했다.</b> 2D 기하평균 전하 그림을 제시하고 우연 일치 대조를 함께 확인했다. 후보는 배경 포함 표본이며 IBD 검출 결과가 아니다.</li></ol>
<h2>현재 자료로 발표 가능한 수치</h2>'''+table(['응답 지표','B/A 변화와 95% 신뢰구간'],response_rows)+'''<p>주 비교는 A의 이동 직전 46시간 대 B 42시간이다. A 초기 자료를 포함하면 중앙값 변화는 −0.286% (95% CI −0.548~−0.029%)로, 작은 차이도 통계적으로 보인다. 이동 직전·직후 각6시간의 중앙값 변화는 −0.697% (−1.214~−0.179%)다. 비교 범위에 따라 결과가 달라지므로 “p&gt;0.05여서 불변”이라는 논리는 사용하지 않는다. 신뢰구간은 통계 변동의 평가이며 사전 동등성 허용오차를 정한 검정이 아니다.</p>
<p>상위 전하 +3.70%와 태그된 중앙값 +1.69%는 측정된 분포의 차이다. 배경 입사 방향·스펙트럼, 시간 변화, 채널 응답 등이 섞여 있고 위치와 날짜가 교락되어 있다. 이를 이동에 따른 검출기 손상이나 순수 이득 변화로 단정할 근거도 없다. u=½ln(Q0/Q1)의 중앙값 차이 −0.01817, P40의 4–8k 구간 평균 차이 +0.00313도 부록 수치에 보존했다.</p>
<h2>후보 선택과 선원의 역할</h2><p>전하는 모든 주요 선택과 그림에서 G220=√(Q0Q1), ADC sample이다. 두 채널 first100 baseline, peak−20~+200ns 적분, 양의 전하·비포화·적분창 완전 포함·채널 피크 일치를 요구했다. 종전 전하합 및 논문의 탐색적 MC→MeV 계수를 전용하지 않았다.</p>
<p>주 표본은 양 끝 G2–16k, Δt5–100μs, 두 펄스 평균 P40=mean(1−Q40/Q220)가 각 G구간의 Co60 학습95백분위 이하인 조건이다. 문턱은 2–4k:0.278064, 4–8k:0.263134, 8–16k:0.233747. 이는 감마 지배 표본에 맞춘 선택이지 전자/중성자의 완전 식별이 아니다. 중성자 반동의 긴 꼬리→감마 포획의 H→L 표본을 IBD 후보로 재명명하지 않았다.</p>
<p>선원은 검출기 중앙 윗면, 납 차폐만 사용했고 HDPE가 없었다(사용자 확인). Co60 학습·독립 Cs 검증과 AmBe/Cf의 짧은 지연 상관 성분을 사용했다. 이전 선원 분석에서 가까운 대조로 차감한 지연 초과는 AmBe7.97±0.16/s, Cf47.93±0.36/s이고, 2.08–100μs의 약97%가30μs 안에 있다. 이는 Gd 포획 수명이나 현재 선택의 IBD 효율 측정이 아니다. source의120Hz 변조 때문에 먼 시간창만 쓰면 감마 초과가 생기는 문제도 기존 검증에 반영되어 있다.</p>
<p>IBD 프레임워크의 pair 열거, veto, all-record multiplicity 및 공유 사건 제거를 재사용했다. 일반 AnalysisConfig의 DSP 계약은60ns로 고정되어 있어 220ns 기하평균 전하를 명시한 별도 adapter를 사용했다. 공식 에너지 교정·효율·S04 정규화 완료 bundle로 가장하지 않았다.</p>
<p>CH2 또는 CH3≥30ADC 기록의 −20/+200μs veto, prompt 이전200μs와 delayed 이후200μs까지 다른 기록이 없어야 하는 고립 조건, 공유 사건 배제를 적용했다. main trigger에 조건부인 veto 기록으로서 독립적인 모든 뮤온을 관측한 것은 아니다.</p>'''+table(['구간','넓은 후보 2–50k','주 gamma-like 2–16k','gamma-like + 1ms veto'],cand_rows)+'''<p>시간 이동1/2/5/10ms의 대조 평균은113,875.75쌍이고 형식적 잔여22,981.25±403.53쌍이다. 공동60초 블록 공분산을 포함한 통계 오차다. 가장자리 가용 prompt구간은 동일하게 맞췄지만 veto·고립 수용률 비 및 시간상관 배경은 미검증이다. 1ms veto에서는 잔여가25,258.5쌍으로 커진다. 따라서 어떤 차감 수치도 IBD 수나 유의도로 제시하지 않는다.</p>
<p>사용자 제공0.6/day를 그대로 유지한다고 가정한 규모만 비교하면14일≈8.4개, 현재 기록시간≈3.4개다. 새 G/PSD/고립 선택의 효율을 측정하지 않았고 장소별 예상률도 확정되지 않았으므로 이 수를 현재 후보 표본의 정확한 기대 IBD 수로 쓰지 않는다. 수십만 후보의 대부분이 배경이라는 해석과 일치한다.</p>
<h2>남은 1주가 들어오면 확정할 항목</h2><p>먼저 완결 파일과 위치·이동 시각을 기록한다. 동일한 전하, PSD, 시간창을 고정해 추가 자료에 적용하고 A/B/C 전체기간과 각 이동 직전·직후 비교를 모두 갱신한다. 중앙값·90백분위·태그된 전하·채널 비를 함께 확인한다. 과학적으로 허용할 응답 차이의 기준은 실험 목적과 요구 성능에서 정해야 하며 이번 수치를 보고 통과하도록 역으로 정하지 않는다. 변동이 남으면 수 % 차이를 포함한 정량 결론을 사용한다. C 자료가 들어오기 전에는 C 안정성 그림을 채우지 않는다.</p>
<h2>슬라이드 순서</h2><p>① 실제 트럭/검출기 사진과 운용 목적 → ② 확보·계획 구분 타임라인 → ③ 이동 전후 G 응답의 상대 변화 → ④ 선원으로 고정한 후보 선택 → ⑤ prompt–delayed 2D 전하 → ⑥ 세 문장 결론. 배경 원인·120Hz·CH0 baseline·중성자 방향성·시간 이동 수용률은 질문 대비 부록에 둔다. 실제 사진은 이 자료에서 확인하지 않았으므로 새로 만들어 넣지 않는다.</p>'''
 body+=''.join(picture(f) for f in figures)
 doc='<!doctype html><html lang="ko"><meta charset="utf-8"><title>KPS mobile detector interim analysis</title><style>body{font-family:sans-serif;max-width:1120px;margin:40px auto;line-height:1.65;color:#20303c}h1,h2{color:#176d89}img{max-width:100%}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{border:1px solid #ccd7de;padding:9px;text-align:left}th{background:#edf3f7}li{margin:12px 0}</style>'+body+'</html>'
 (OUT/'KPS_INTERIM_REPORT.html').write_text(doc,encoding='utf-8')

if __name__=='__main__':main()
