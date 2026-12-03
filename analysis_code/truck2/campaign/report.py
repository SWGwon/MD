import base64,csv,datetime,hashlib,html,json,shutil,zipfile
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib import font_manager
from common import *

COL={'parking_1_run001':'#89939d','parking_1_mod_run004':'#c14953','parking_1_mod_run005':'#176b87','parking_2_mod_run007':'#d17a22'}
LABEL={'parking_1_run001':'A: run001','parking_1_mod_run004':'A: mod004','parking_1_mod_run005':'A: mod005','parking_2_mod_run007':'B: mod007'}
RATE_LABEL={'all':'All recorded events','clean30':'Main quality + veto30 rejection','timed300':'Strong time-matched veto tag','veto30':'Weak-threshold veto tag','lowtag':'Veto height 30–300 ADC','shortgap5':'Previous record <5 us','q0_4000':'Clean charge <4k','q4000_10000':'Clean charge 4–10k','q10000_30000':'Clean charge 10–30k','q30000_60000':'Clean charge 30–60k','q60000_100000':'Clean charge 60–100k','saturated':'Main saturation','both_timed300':'Both veto channels time matched'}

def vals(rows,key):return np.array([float(r[key]) for r in rows])
def xs(rows):return [datetime.datetime.fromtimestamp(float(r['start_unix'])+float(r['exposure_s'])/2,KST) for r in rows]
def table(headers,data):return '<table><tr>'+''.join('<th>'+html.escape(str(h))+'</th>' for h in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in row)+'</tr>' for row in data)+'</table>'
def fmtci(v):return f"{v[0]:+.2f} to {v[1]:+.2f}%"

def main():
 R=json.loads((OUT/'results.json').read_text());M=json.loads((OUT/'motion_results.json').read_text());curves=json.loads((OUT/'run_age_curves.json').read_text());rows=inventory();fs=readcsv(OUT/'file_summary.csv');five=readcsv(OUT/'time_300s.csv');ten=readcsv(OUT/'transition_10s.csv');phase=readcsv(OUT/'phase_tests.csv');V=R['validity'];ops=R['operations'];comp=R['site_comparison'];figdir=OUT/'figures'
 response=json.loads((OUT/'response_checks.json').read_text());isolated=json.loads((OUT/'isolated_results.json').read_text())
 font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc';font_manager.fontManager.addfont(font)
 plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.unicode_minus':False})
 pdf=PdfPages(OUT/'KPS_figures.pdf');figures=[]
 def save(fig,name,title,caption,claim):
  fig.tight_layout();fig.savefig(figdir/(name+'.png'),dpi=190);fig.savefig(figdir/(name+'.pdf'));pdf.savefig(fig);plt.close(fig);figures.append(dict(id=name,title=title,caption_ko=caption,permitted_claim=claim,png='figures/'+name+'.png',pdf='figures/'+name+'.pdf'))
 def clock(ax,interval=1):
  ax.xaxis.set_major_locator(mdates.DayLocator(interval=interval,tz=KST));ax.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d',tz=KST));ax.grid(alpha=.2)
 def plots(ax,key,as_rate=False,full=True):
  for ep in COL:
   rr=[r for r in fs if r['epoch']==ep and (not full or float(r['exposure_s'])>3500)]
   if not rr:continue
   y=vals(rr,key)/(vals(rr,'exposure_s') if as_rate else 1);ax.plot(xs(rr),y,'o-',ms=3,lw=1,color=COL[ep],label=LABEL[ep])
  ax.grid(alpha=.2)
 fig,axs=plt.subplots(4,1,figsize=(12,10),sharex=True)
 plots(axs[0],'all',True);plots(axs[1],'temp_max0');plots(axs[2],'rms1');plots(axs[3],'timed300',True)
 for ax,lab in zip(axs,['Recorded rate [Hz]','Run-maximum channel temperature [°C]','CH1 baseline RMS [ADC]','Strong timed veto-tag rate [Hz]']):ax.set_ylabel(lab);clock(ax);ax.axvline(datetime.datetime.fromtimestamp(rows[96]['start_unix'],KST),color='#b1414a',ls='--',lw=1)
 axs[0].legend(ncol=4,fontsize=9);axs[0].set_title('Field operation: parking A → driving → parking B',loc='left');axs[-1].set_xlabel('KST; dashed line: start at parking B; full hourly files shown')
 save(fig,'01_campaign','운용 전체 시간축','138개 파일의 전체 캠페인. 점은 완전한 1시간 파일 요약이며 짧은 파일은 이 그림에서 제외했다. 온도는 run 최고 채널 온도로 트럭 공기 온도가 아니다. 원래 주차 A의 run 그룹도 별도 표시한다.','두 주차 지점에서 실제 기록이 확보됐고, 장비 온도와 응답이 시간에 따라 변했다. 독립 뮤온 flux 또는 온도 인과 효과로 해석하지 않는다.')
 fig,axs=plt.subplots(4,1,figsize=(12,10),sharex=True)
 for index,label,color in [(94,'A: before driving','#176b87'),(95,'Driving, user identified','#b1414a'),(96,'B: after parking','#d17a22')]:
  rr=[r for r in ten if int(r['index'])==index and float(r['exposure_s'])>=9.5]
  for ax,key,rate in [(axs[0],'all',True),(axs[1],'baseline0',False),(axs[2],'rms0',False),(axs[3],'rms1',False)]:
   ax.plot(xs(rr),vals(rr,key)/(vals(rr,'exposure_s') if rate else 1),'.-',ms=3,lw=.7,color=color,label=label)
 for ax,lab in zip(axs,['Recorded rate [Hz]','CH0 baseline [ADC]','CH0 RMS [ADC]','CH1 RMS [ADC]']):
  ax.set_ylabel(lab);ax.grid(alpha=.2);ax.axvspan(datetime.datetime.fromtimestamp(rows[95]['start_unix'],KST),datetime.datetime.fromtimestamp(rows[95]['start_unix']+rows[95]['elapsed_s'],KST),color='#b1414a',alpha=.1)
 axs[0].legend(ncol=3,fontsize=8);axs[0].set_title('Relocation detail: 10-second summaries and a recorded acquisition gap',loc='left')
 axs[-1].set_xlim(datetime.datetime.fromtimestamp(rows[95]['start_unix']-600,KST),datetime.datetime.fromtimestamp(rows[96]['start_unix']+900,KST));axs[-1].xaxis.set_major_locator(mdates.MinuteLocator(byminute=[0,10,20,30,40,50],tz=KST));axs[-1].xaxis.set_major_formatter(mdates.DateFormatter('%H:%M',tz=KST));axs[-1].set_xlabel('October 2, 2026, KST; driving label from operator account; gap is not interpolated')
 save(fig,'02_relocation','이동 전·주행·정차 후 확대','주행 자료는 사용자 확인에 따라 part47로 분류했다. 각 점은 완전한 10초 요약이며 파일 끝의 짧은 나머지 bin은 그림에서 제외했다. 주행 파일 종료와 parking_2 시작 사이에 metadata 시각 기준 995초의 기록 공백이 있다. CH0 run 시작 효과를 주행 효과와 혼동하지 않도록 다음 그림에서 경과시간을 맞춘다.','주행으로 확인된 파일에서도 사건을 기록했다. 이동 전체를 무중단 관측했다고 주장하지 않는다.')
 controls=readcsv(OUT/'motion_age_matched.csv');fig,axs=plt.subplots(3,3,figsize=(12,10))
 kk=['all_hz','timed300_hz','good_hz','rms0','rms1','q50','saturated_fraction','bad_timing_fraction','rms0_gt5_fraction'];labs=['Recorded rate [Hz]','Strong timed veto [Hz]','Main quality rate [Hz]','CH0 RMS [ADC]','CH1 RMS [ADC]','Clean Q60 median [ADC·sample]','Main saturation [%]','Main timing failure [%]','CH0 RMS >5 ADC [%]']
 for ax,key,lab in zip(axs.flat,kk,labs):
  a=[float(r[key]) for r in controls if r['site']=='parking_1' and r['state']=='stationary'];b=[float(r[key]) for r in controls if r['site']=='parking_2' and r['state']=='stationary'];factor=100 if 'fraction' in key else 1
  ax.boxplot([np.array(a)*factor,np.array(b)*factor],positions=[1,3],widths=.5,whis=[5,95],showfliers=False);ax.plot(2,M['moving_sample'][key]*factor,'D',color='#b1414a',ms=7);ax.set_xticks([1,2,3],['A (46 runs)','Driving','B (42 runs)']);ax.set_ylabel(lab);ax.grid(axis='y',alpha=.2)
 fig.suptitle('Motion control: compare the same first 9 minutes of each acquisition')
 save(fig,'03_motion_controls','동일한 시작 후 9분의 주행·정차 비교','정차 A 46개, B 42개 run의 첫 540초와 주행 파일 첫 540초를 비교했다. 상자는 정차 run 중앙값·사분위수, 수염은 5–95 백분위수다. 주행은 단 한 파일이며 별도 신뢰구간/동등성 검정이 아니다. 온도 61–65°C의 A 대조도 motion_results.json에 제공한다.','단일 주행 구간의 기록률·잡음·품질을 일반 재시작 구간과 비교했다. 모든 속도·노면에서의 성능 검증으로 일반화하지 않는다.')
 fig,axs=plt.subplots(2,2,figsize=(12,8));age=np.arange(12)*5+2.5
 for ax,key in zip(axs.flat,['baseline0','baseline1','rms0','rms1']):
  for ep,cc in curves.items():
   y=np.array(cc[key]['median']);ax.plot(age,y-y[0],'-o',ms=3,color=COL[ep],label=LABEL[ep])
  ax.set(xlabel='Time since acquisition start [min]',ylabel=f'{key}: change from first 5 min [ADC]');ax.grid(alpha=.2);ax.legend(fontsize=8)
 fig.suptitle('Acquisition-start response across locations (full hourly runs)')
 save(fig,'04_restart_response','재시작 응답의 지점 간 재현','각 epoch에서 완전한 1시간 파일들을 시작 시각에 정렬했다. 각 5분 중앙값을 run들에 걸쳐 다시 중앙값으로 요약하고 처음 값 대비 차이를 표시한다. 온도·시각의 장기 변화와 별개로 나타나는 반복 패턴을 확인한다.','CH0 재시작 의존성의 지점 간 비교. 안정화 회로 또는 고장 부품을 특정한 결과는 아니다.')
 fig,axs=plt.subplots(1,2,figsize=(12,5))
 for ep,rr in [(ep,[r for r in fs if r['epoch']==ep and float(r['exposure_s'])>3500]) for ep in COL]:
  if len(rr)<5:continue
  x=vals(rr,'temp_max0');y=vals(rr,'rms1');axs[0].scatter(x,y,s=22,color=COL[ep],label=f"{LABEL[ep]} (r={R['temperature'][ep]['rms1']['r']:.2f})")
  axs[1].scatter(x,vals(rr,'lowtag')/vals(rr,'exposure_s'),s=22,color=COL[ep],label=LABEL[ep])
 axs[0].set(xlabel='Run-maximum channel temperature [°C]',ylabel='CH1 RMS [ADC]');axs[1].set(xlabel='Run-maximum channel temperature [°C]',ylabel='Weak veto-tag rate, 30–300 ADC [Hz]')
 for ax in axs:ax.grid(alpha=.2);ax.legend(fontsize=8)
 fig.suptitle('Environmental covariation: channel noise and weak veto tags')
 save(fig,'05_temperature','온도와 잡음·약한 veto 신호','점은 파일별 요약. CH0/CH1 최고 온도는 모든 해당 파일에서 동일하게 기록되며 센서의 채널별 독립성은 주장하지 않는다. 그룹 간 offset과 시간 경향이 섞여 있어 상관계수를 온도 보정 계수나 인과 효과로 사용하지 않는다.','실외 캠페인에서 온도와 일부 응답 지표의 동반 변화를 관측했다.')
 A=[r for r in fs if r['epoch']=='parking_1_mod_run005' and float(r['exposure_s'])>3500];B=[r for r in fs if r['epoch']=='parking_2_mod_run007'];spectra={};spectra_rows=[]
 for label,rr in [('A',A),('B',B)]:
  T=vals(rr,'exposure_s').sum();counts=[]
  for r in rr:
   with np.load(OUT/'per_file'/f"{Path(r['file']).stem}_hist.npz") as h:counts.append(h['q_clean30']);edges=h['q_edges']
  counts=np.array(counts);spectra[label]=counts.sum(axis=0)/T
 centers=(edges[1:]+edges[:-1])/2;mask=(centers>=4000)&(centers<=100000)
 fig,axs=plt.subplots(2,1,figsize=(11,8),sharex=True,gridspec_kw={'height_ratios':[2,1]})
 for label,color in [('A','#176b87'),('B','#d17a22')]:axs[0].stairs(spectra[label],edges,color=color,lw=1.6,label=label)
 ratio=np.divide(spectra['B'],spectra['A'],out=np.full_like(spectra['A'],np.nan),where=spectra['A']>0);axs[1].plot(centers[mask],ratio[mask],'.-',lw=1,ms=3,color='#6b4c9a');axs[1].axhline(1,color='gray',ls='--');axs[0].set(yscale='log',ylabel='Recorded rate [Hz / 1000 ADC·sample]',title='Common-waveform charge spectra: main quality and veto30 rejection');axs[0].legend();axs[1].set(xlabel='Q60(CH0)+Q60(CH1) [ADC·sample]',ylabel='B / A',xlim=(4000,100000))
 for ax in axs:ax.grid(alpha=.2)
 for i in range(len(centers)):spectra_rows.append(dict(q_low_adc_sample=int(edges[i]),q_high_adc_sample=int(edges[i+1]),A_hz=float(spectra['A'][i]),B_hz=float(spectra['B'][i]),B_over_A=float(ratio[i])))
 writecsv(OUT/'spectrum_comparison.csv',spectra_rows)
 save(fig,'06_charge_spectra','주차 위치별 전하 스펙트럼','첫 100 samples baseline과 공통 Q60로 모든 자료를 재처리했다. A는 주행 이전 mod005의 완전한 46파일, B는 42파일이다. 선원 에너지 교정이 없으므로 MeV가 아니다. 선은 각 bin 측정값이며 통계/계통오차 band나 동일 gain의 증거가 아니다.','동일 분석 선택에서 관측된 지점·기간별 스펙트럼 차이. 차이를 원자로 또는 특정 방사선 종류에 귀속하지 않는다.')
 keys=['all','clean30','timed300','lowtag','shortgap5','q0_4000','q4000_10000','q10000_30000','q30000_60000','q60000_100000']
 fig,ax=plt.subplots(figsize=(11,7))
 for i,key in enumerate(keys):
  r=comp[key];c=r['B_over_A_change_percent'];lo,hi=r['circular_2file_bootstrap_95pct'];ax.plot([lo,hi],[i+.12,i+.12],color='#176b87',lw=1.5);ax.plot(c,i+.12,'o',color='#176b87');ax.plot(r['matched_change_percent'],i-.12,'D',mfc='white',mec='#d17a22')
 ax.plot([],[],'o-',color='#176b87',label='Raw ratio: circular 2-file bootstrap 95% interval');ax.plot([],[],'D',mfc='white',mec='#d17a22',label='Matched temperature × clock-time (descriptive)');ax.axvline(0,color='gray',ls='--');ax.set_yticks(range(len(keys)),[RATE_LABEL[k] for k in keys]);ax.invert_yaxis();ax.set_xlabel('Change from A to B [%]');ax.grid(axis='x',alpha=.2);ax.legend(fontsize=8,loc='best');ax.set_title('Location/epoch comparison; each complete file covers the same run ages')
 save(fig,'07_site_comparison','지점·기간별 비율과 공통 조건 대조',f"파란 구간은 2파일(약 2시간) 원형 블록 bootstrap 95% 구간; 4파일 대조도 results.json에 있다. 빈 마름모는 최고 온도 2°C × 한국시간 6시간 구간의 공통 범위에 exposure를 맞춘 기술적 비교로 신뢰구간을 붙이지 않았다. A {R['matching_support_A_files']}파일, B {R['matching_support_B_files']}파일, 공통 가중치 {R['matching_common_weight_hours']:.1f}시간. 장소와 날짜의 혼동은 남는다.",'관측 차이가 알려진 조건 차이를 맞춘 뒤 얼마나 남는지 평가했다. 위치만의 인과 효과는 아니다.')
 with np.load(OUT/'pair_aggregate.npz') as z:P={k:z[k] for k in z.files}
 with np.load(OLD/'source_comparison/histograms.npz') as z:S={k:z[k] for k in z.files}
 edges=S['dt_edges'];xc=(edges[1:]+edges[:-1])/2
 fig,axs=plt.subplots(1,3,figsize=(15,4.8))
 for label,name,color in [('A','A_mod005_stationary_veto30','#176b87'),('B','B_mod007_veto30','#d17a22')]:
  for suffix,ls in [('on','-'),('off','--')]:axs[0].plot(xc,P[name+'_dt_'+suffix],ls,color=color,label=f'{label} {suffix}')
  y=P[name+'_dt_net'];err=np.sqrt(np.maximum(0,np.diag(P[name+'_dt_cov'])));axs[1].errorbar(xc,y,yerr=err,fmt='.',ms=3,lw=.7,color=color,label=label)
  norm=y[(edges[:-1]>=5)&(edges[1:]<=100)].sum();axs[2].plot(xc,y/norm,'-',lw=1.5,color=color,label=label)
 for src,color in [('AmBe_subtracted','#6d9343'),('Cf_subtracted','#9a6ab4')]:
  y=S[src+'_dt_net'];norm=y[(edges[:-1]>=5)&(edges[1:]<=100)].sum();axs[2].plot(xc,y/norm,'--',lw=1.3,color=color,label=src.split('_')[0]+' − source background')
 for ax in axs:ax.set_xlabel('Pair separation [us]');ax.set_xlim(2,150);ax.grid(alpha=.2);ax.legend(fontsize=8)
 axs[0].set(ylabel='All-pair rate [pairs/s/bin]',title='Same-window and shifted controls');axs[1].set(ylabel='On − shifted mean [pairs/s/bin]',title='Correlated residual (statistical errors)');axs[2].set(ylabel='Normalized residual per bin',title='Shape comparison to 0.6 GdLS sources')
 save(fig,'08_correlated_time','상관 사건 시간차와 중성자 소스 대조','모든 사건쌍 진단이며 기존 isolated IBD 후보 선택과 다르다. common Q60 4k–100k, Δt 2.08–200 μs, 기록된 veto30 전후 제외; 우연배경은 1/2/5/10 ms shifts 평균이다. 시간차 histogram은 이 넓은 전하 선택이며 pair_counts.csv의 prompt/delayed 비대칭 조건 계수와 다르다. 오른쪽은 5–100 μs 적분으로 정규화했다. 소스의 배치·차폐·veto 조건이 달라 순수 neutron/IBD 템플릿으로 쓰지 않는다.','시간 상관 성분과 source 형태의 공통점·차이. 지수 시정수를 곧바로 포획시간 또는 IBD 증거로 해석하지 않는다.')
 fig,axs=plt.subplots(1,2,figsize=(12,5));qe=S['q_edges'];qcenter=(qe[:-1]+qe[1:])/2
 for label,name,color in [('A','A_mod005_stationary_veto30','#176b87'),('B','B_mod007_veto30','#d17a22')]:
  for ax,key in zip(axs,['q_prompt','q']):
   y=P[name+'_'+key+'_net'];err=np.sqrt(np.maximum(0,np.diag(P[name+'_'+key+'_cov'])));ax.errorbar(qcenter,y,yerr=err,fmt='o-',ms=3,lw=1,color=color,label=label)
 for ax,lab in zip(axs,['Prompt Q60','Delayed Q60']):ax.set(xlabel=lab+' [ADC·sample]',ylabel='Pair excess [pairs/s/bin]');ax.grid(alpha=.2);ax.legend()
 fig.suptitle('Correlated-pair charge distributions, veto30; 5–100 us')
 save(fig,'09_pair_charge','상관 사건의 앞·뒤 전하 분포','시간차 5–100 μs, prompt Q 4k–60k, delayed Q 10k–100k의 모든쌍 진단이다. 우연배경 추정의 수용률과 계통오차는 검증되지 않았다. error bar는 시간 블록의 통계오차다.','IBD와 닮은 시간 선택에 남는 상관 배경의 전하 특성. 순수 IBD spectrum이라고 부르지 않는다.')
 fig,axs=plt.subplots(2,1,figsize=(12,7),sharex=True)
 for ep in COL:
  rr=[r for r in fs if r['epoch']==ep]
  y=(vals(rr,'native_veto30')-vals(rr,'veto30'))/vals(rr,'exposure_s');axs[0].plot(xs(rr),y,'.-',color=COL[ep],label=LABEL[ep]);axs[1].plot(xs(rr),100*vals(rr,'native_common_veto_disagree')/vals(rr,'all'),'.-',color=COL[ep])
 for ax in axs:clock(ax);ax.axvline(datetime.datetime.fromtimestamp(rows[63]['start_unix'],KST),color='black',ls='--',lw=1)
 axs[0].set(ylabel='Native − common veto30 [Hz]',title='Conversion control: scalar baselines used 411 or 150 samples');axs[0].legend(ncol=4,fontsize=8);axs[1].set(ylabel='Veto30 classification disagreement [%]',xlabel='KST; dashed line: first new basic-conversion file')
 save(fig,'10_conversion_control','변환 조건 차이의 대조','기존 63파일은 baseline 411 samples, 새 75파일은 150 samples로 ROOT scalar가 생성됐다. 파형 첫 100 samples를 모든 파일에 공통 적용한 결과를 본 분석의 기준으로 사용했다. 검출기 하드웨어 설정 변경과 ROOT 변환 설정 변경을 구분한다.','장소 비교 전에 전처리 차이를 통제했다. 그림의 native/common 차이는 전자계통 변화의 증거가 아니다.')
 fig,axs=plt.subplots(4,1,figsize=(12,11),sharex=True)
 for ax,key,israte,label in zip(axs,['shortgap5','saturated','rms1','asymmetry'],[True,True,False,False],['Previous record <5 us [Hz]','Main saturation rate [Hz]','CH1 RMS [ADC]','Median (Q0 − Q1)/(Q0 + Q1)']):
  for ep in ['parking_1_mod_run005','parking_2_mod_run007']:
   rr=[r for r in fs if r['epoch']==ep and float(r['exposure_s'])>3500]
   ax.plot(xs(rr),vals(rr,key)/(vals(rr,'exposure_s') if israte else 1),'o-',ms=4,lw=1,color=COL[ep],label=LABEL[ep])
  ax.set_ylabel(label);clock(ax);ax.axvline(datetime.datetime.fromtimestamp(rows[96]['start_unix'],KST),color='#b1414a',ls='--',lw=1)
 axs[0].legend();axs[0].set_title('Time trends and response changes: one relocation cannot isolate a site effect',loc='left');axs[-1].set_xlabel('KST; full hourly runs; dashed line: start of parked B acquisition')
 save(fig,'11_time_and_response','이동 전부터 이어진 시간 변화와 채널 응답 변화','짧은 사건 간격의 기록률은 정차 A에서도 시간에 따라 증가한다. 전하 비대칭도 사용자 확인 주행 파일보다 앞선 A 마지막 정차 파일에서 이미 변했다. 따라서 A/B 전체 평균 차이를 이동으로 생긴 급격한 변화로 해석하면 안 된다. 독립적인 기준 선원·LED 없이 배경 구성과 상대 gain 변화의 원인을 분리하지 못한다.','이동과 운용 환경을 포함한 시간에 따른 변화가 측정됐으며, 전체 기록률만으로 응답 불변을 주장할 수 없다.')
 fig,axs=plt.subplots(1,2,figsize=(12,5))
 profile_names=['common_isolated','common_dt20us','common_shower1ms'];labels=['Baseline: 5–100 us','Longer separation: 20–100 us','Main-shower + 1 ms veto']
 for group,color,offset,label in [('A_mod005_stationary','#176b87',-.08,'A'),('B_mod007','#d17a22',.08,'B')]:
  rr=[next(r for r in isolated['results'] if r['group']==group and r['profile']==p) for p in profile_names]
  axs[0].errorbar(np.arange(3)+offset,[r['excess_hz'] for r in rr],yerr=[r['stat_se_hz'] for r in rr],fmt='o',color=color,label=label)
  r=rr[0];axs[1].bar(np.arange(3)+offset*2,[r['on']/r['elapsed_s'],r['off_mean']/r['elapsed_s'],r['excess_hz']],width=.30,color=color,label=label)
 axs[0].set_xticks(np.arange(3),labels,rotation=15,ha='right');axs[0].set(ylabel='On − shifted mean [pairs/s]',title='Isolated selection sensitivity; statistical errors')
 axs[1].set_xticks(np.arange(3),['On-window','Shift mean','Residual']);axs[1].set(ylabel='Recorded pair rate [pairs/s]',title='Baseline isolated-pair diagnostic')
 for ax in axs:ax.legend();ax.grid(axis='y',alpha=.2)
 save(fig,'12_isolated_pairs','기존 IBD 프레임워크의 고립 사건쌍 탐색','PairEvaluator·shared-event graph를 사용해 main/veto 모두 공통 DSP로 처리했다. prompt Q 4k–60k, delayed 10k–100k, 전·후 200 μs에 다른 기록 없음, Δt 5–100 μs, 기록된 veto 전 20 μs·후 200 μs. 오류막대는 60초 블록의 통계오차. 강한 veto에서 on과 off가 다르게 변하므로 잔여 초과가 증가할 수도 있다. 우연배경 수용률·선택효율 보정 전의 탐색 결과다.','고립 선택 후에도 상관 성분이 남고 선택 및 대조 정의에 민감하다. 잔여값은 IBD 검출 또는 물리적 배경률이 아니다.')
 pdf.close();writecsv(OUT/'figure_manifest.csv',figures)
 # Report and slide handoff, with all numerical claims sourced from machine-readable outputs.
 T=V['recorded_hours'];wall=V['wall_hours'];motion_rec=rows[95]['entries'];motion_s=rows[95]['elapsed_s'];Aop=ops['parking_1_mod_run005'];Bop=ops['parking_2_mod_run007'];Afold=R['run_age']['parking_1_mod_run005'];Bfold=R['run_age']['parking_2_mod_run007'];dr=M['moving_sample'];ctl=M['comparisons']['A_temperature_61_65']
 phasebest=min(phase,key=lambda r:float(r['p_bonferroni']));phasepass=sum(float(r['p_bonferroni'])<.05 for r in phase)
 t=f'''<h1>이동형 GdLS 검출기 현장 운용: 주차 A → 주행 → 주차 B</h1><p>2026-10-06 분석 · 기존 10월 2일 결과를 확장. 현재 실제 자료는 2개 주차 위치와 1개 주행 파일이며, 계획됐던 세 번째 위치의 결과는 포함하지 않는다.</p>
<div class="lead"><b>핵심 실적:</b> {V['files']}개 파일, {V['records']:,}개 사건, 기록 구간 합 {T:.3f}시간. 사용자 확인 주행 파일에서 {motion_rec:,}개 사건을 {motion_s/60:.3f}분 동안 기록했고, 이후 parking_2에서 {Bop['recorded_hours']:.3f}시간 자료를 확보했다.</div>
<h2>1. 데이터와 운용 검증</h2>'''
 t+=table(['그룹','파일 수','기록 시간 [h]','사건 수','시작 KST','종료 KST'],[[LABEL[k],v['files'],f"{v['recorded_hours']:.3f}",f"{v['records']:,}",v['start_KST'],v['end_KST']] for k,v in ops.items()])
 t+=f'''<p>전체 벽시계 범위는 {wall:.3f}시간, 기록 구간 합/벽시계 범위는 {100*T/wall:.2f}%다. 이는 기록 coverage이며 hardware live time 또는 검출효율이 아니다. metadata에 readout error {V['readout_errors']}건, health read error {V['health_read_errors']}건이 기록돼 있고, 전 사건의 EventID·accepted-trigger counter는 파일 내부에서 연속적이었다. 기록된 trigger 사이의 최대 간격은 {V['max_inter_record_ms']:.1f} ms다. 이 결과로 trigger 이전의 미기록 사건 또는 dead time이 없었다고 결론 내리지 않는다.</p>
<p>138개 파일의 config hash와 digitizer serial은 각각 하나로 일치한다. 새 ROOT 75개는 basic 변환으로 acquisition metadata가 포함되지 않았지만, 변환 시 RAW SHA256·크기와 외장 디스크 run sidecar를 대조해 기록 시각·설정·온도를 복원했다. 첫/마지막 TTT와 사건 수도 맞는다. 원본 ROOT의 SHA256을 전 파일 계산했고, 전 사건의 공통 파형 처리 및 원래 charge 재구성을 확인했다. 최대로 남은 native charge 수치 차이는 {V['max_native_charge_reconstruction_error']:.5f} ADC·sample이다.</p>
<p><b>분석의 핵심 통제:</b> 기존 ROOT의 native baseline은 411 samples, 새 ROOT는 150 samples다. 직접 섞지 않고 모든 주 채널과 veto 채널을 첫 100 samples baseline으로 통일했다. 2 ns sample, 60 ns 및 220 ns 적분을 기존 공통 분석 코드로 계산했다. acquisition 설정 변경과 파일 변환 설정 변경은 다르다.</p>
<h2>2. 주행 중 취득과 이동 후 재개</h2>
<p>사용자는 10월 2일 저녁, parking_2 직전 약 10분 자료가 실제 주행 중 취득됐고 parking_2는 완전 정차 후 시작했다고 확인했다. 이에 따라 parking_1_mod_run005_part47을 주행 파일로 분류했다. 파일 시각은 19:01:49–19:10:50 KST, 파형 timestamp 기록 span은 {motion_s:.3f}초, 전체 기록률은 {motion_rec/motion_s:.3f} Hz다. 별도의 GPS/속도/진동 로그는 없다.</p>
<p>다음 parking_2 첫 기록 시작은 19:27:25 KST다. metadata 기준 파일 사이 {M['metadata_gap_to_first_parked_run_s']}초 공백이 있으므로 전체 이동을 무중단 측정했다고 표현하지 않는다. 도착 시각을 따로 알 수 없어 “도착 후 설치 소요시간”으로 이 공백을 해석하지 않는다.</p>
<p>주행 파일은 매 run 시작에 나타나는 CH0 변화를 포함한다. 아래 비교는 모두 시작 후 첫 540초를 사용한다. A 전체 46파일 대조와 온도 최고값 61–65°C의 A 대조를 함께 산출했다. 온도 최고값은 주행 중 실제 순간 온도를 뜻하지 않는다.</p>'''
 t+=table(['지표','주행 첫 9분','온도 범위가 비슷한 A 중앙값','A 5–95% 범위','대조 run 수'],[[k,f"{ctl[k]['driving']:.4f}",f"{ctl[k]['stationary_median']:.4f}",f"{ctl[k]['stationary_p05']:.4f}–{ctl[k]['stationary_p95']:.4f}",ctl[k]['controls']] for k in kk])
 t+='''<p><b>주행 중 관측된 품질 차이:</b> 전체 기록률과 강한 시간 일치 tag율은 정차 대조 분포 안에 있지만, 주행 첫 9분의 main quality율은 113.270 Hz로 A 대조 전체 46개보다 낮다. main 포화 비율은 25.235%로 A 중앙값 24.448%보다 0.788 percentage points 높고 B 대조 42개보다도 높다. clean Q60 중앙값은 14,117 ADC·sample로 A 중앙값 14,502보다 2.65% 낮다. CH0 RMS는 A 중앙값보다 2.24% 높고 CH1 RMS는 낮다. 이를 숨기고 “주행 영향 없음”으로 결론 내리면 안 된다. 각각 단일 주행 파일의 탐색적 관측이며 다중 비교를 보정한 유의성이나 진동의 인과 효과가 아니다.</p>'''
 t+='''<p>이 범위는 정차 run 간 변동을 보여주는 기술적 비교다. 단일 주행 구간으로 진동의 인과 효과, 모든 주행 조건의 안정성, 또는 주행·정차 성능의 통계적 동등성을 입증하지 않는다. 이동 중 실제 event acquisition을 수행했다는 운용 실적과 측정된 품질 지표를 함께 제시한다.</p>
<h2>3. 이동 전후 재시작 응답 및 온도</h2>'''
 t+=table(['지표','A mod005, 46 full runs','B mod007, 42 full runs'],[[k,f"{Afold[k]['first5_median']:.3f} → {Afold[k]['last5_median']:.3f}; Δmed={Afold[k]['paired_change_median']:+.3f}",f"{Bfold[k]['first5_median']:.3f} → {Bfold[k]['last5_median']:.3f}; Δmed={Bfold[k]['paired_change_median']:+.3f}"] for k in ['baseline0','baseline1','rms0','rms1','rms2','rms3']])
 t+=f'''<p>CH0 baseline 곡선의 경험적 지수 시정수는 A {Afold['CH0_descriptive_tau_min']:.2f}분, B {Bfold['CH0_descriptive_tau_min']:.2f}분이다. 특정 회로 RC 또는 물리적 입자 수명을 측정한 결과가 아니다. CH1 RMS와 run 최고 채널 온도의 상관계수는 A {R['temperature']['parking_1_mod_run005']['rms1']['r']:.3f}, B {R['temperature']['parking_2_mod_run007']['rms1']['r']:.3f}다. 그룹 offset·공통 시간 경향·온도 범위 차이가 있어 인과적 온도 계수로 전용하지 않는다.</p>
<h2>4. 주차 지점·기간별 배경</h2><p>주 비교는 최근 정차 A mod005의 완전한 46시간 파일과 B mod007의 42시간 파일이다. 초기 run001, mod004, 짧은 종료 파일, 주행 파일은 이 두 지점의 주 비교에서 제외하되 전체 캠페인에는 포함했다. 각 1시간 파일은 같은 run 경과시간을 모두 포함한다. 오차 구간은 시간 상관을 고려한 2파일 원형 블록 bootstrap 2,000회다. 4파일 민감도 구간도 함께 저장했다.</p>'''
 t+=table(['기록 지표','A [Hz]','B [Hz]','B/A 변화','2파일 bootstrap 95%','온도·시간대 매칭 후 변화'],[[RATE_LABEL[k],f"{comp[k]['A_hz']:.4f}",f"{comp[k]['B_hz']:.4f}",f"{comp[k]['B_over_A_change_percent']:+.2f}%",fmtci(comp[k]['circular_2file_bootstrap_95pct']),f"{comp[k]['matched_change_percent']:+.2f}%"] for k in keys])
 t+=f'''<p>매칭은 최고 온도 2°C × 한국시간 6시간의 공통 구간에서 작은 쪽 exposure를 공통 가중치로 사용했다. A {R['matching_support_A_files']}파일, B {R['matching_support_B_files']}파일이 해당하며 가중 exposure는 {R['matching_common_weight_hours']:.2f}시간이다. 매칭 수치는 기술적 대조로 별도 오차구간을 제시하지 않았다. 방문이 순차적이므로 날짜와 장소는 여전히 혼동되며, 원자로·지리 위치만의 효과라고 단정하지 않는다.</p>
<p>CH2/3 veto 지표는 main AND trigger가 기록된 순간에 읽은 조건부 tag다. strong timed는 높이 ≥300 ADC와 main peak ±100 ns를 요구한다. 이를 독립적인 지표면 뮤온 flux 또는 연속 veto 효율로 표시하면 안 된다. charge 스펙트럼의 차이도 배경 구성과 gain 변화를 독립 기준 없이 완전히 분해할 수 없다.</p>
 '''
 t+='<h3>시간 경향과 이동 전후 응답을 구분</h3><p>5 μs 이내 연속 사건의 전체 기간 평균은 B에서 16.76% 높지만, A 첫 12시간 1.665 Hz → A 마지막 12시간 1.912 Hz로 이동 전부터 증가했다. 이동 직전 4시간 1.937 Hz와 직후 4시간 1.954 Hz의 차이는 0.88%다. 전체 평균의 차이를 이동 때문에 갑자기 생긴 효과로 발표하면 안 된다.</p>'
 t+=table(['구간','전체 [Hz]','5 μs 이내 [Hz]','포화 [Hz]','CH1 RMS 중앙값','전하 비대칭 중앙값'],[[w['window'],f"{w['all_hz']:.3f}",f"{w['shortgap5_hz']:.4f}",f"{w['saturated_hz']:.3f}",f"{w['rms1_median']:.4f}",f"{w['asymmetry_median']:.5f}"] for w in response['time_windows']])
 t+=table(['파일 요약값의 평균','A','B','B−A','2파일 bootstrap 95% Δ'],[[k,f"{v['A_file_mean']:.5f}",f"{v['B_file_mean']:.5f}",f"{v['difference']:+.5f}",f"[{v['bootstrap_2file_95_delta'][0]:+.5f}, {v['bootstrap_2file_95_delta'][1]:+.5f}]"] for k,v in response['response'].items() if k in ['rms0','rms1','quiet_rms1','asymmetry','q50','q90']])
 t+='''<p>전하 비대칭은 clean 사건의 (Q0−Q1)/(Q0+Q1)이다. A −0.07038 → B −0.08763의 변화는 상대 채널 응답 또는 사건 위치·배경 구성 변화에 민감한 지표다. <b>이 비대칭 변화는 사용자 확인 주행 이전인 A 마지막 정차 파일(18:01–19:01)에서 이미 나타난다.</b> 따라서 이동이 변화를 일으켰다는 결론은 내리지 않는다. CH1 RMS는 2.8314 → 2.8765 ADC (+1.59%)이며, 직전 사건과 1 ms 이상 떨어지고 Q 4k–60k인 quiet 표본에서도 차이가 남는다. 온도·시간대 매칭 후에도 CH1 RMS와 비대칭 차이는 남지만 원인을 특정하지 못한다. 포화 기록률 +2.61%, main quality율 −0.77%도 함께 관측된다. <b>따라서 전체 기록률이 비슷하다는 사실을 gain·검출효율·모든 응답의 동일성으로 확장하지 않는다.</b></p>
 <h2>5. 상관 사건과 중성자 소스 비교</h2><p>기존 IBD 프레임워크의 pair 생성 및 shift 대조 구현을 재사용했다. 여기서는 모든 사건쌍에 대한 고정 진단을 수행했으며 기존 isolated wave_matched 후보와 다른 표본이다. 아래 숫자는 Δt 5–100 μs, prompt Q 4k–60k, delayed Q 10k–100k의 계수다. veto 제외는 기록된 tag 이전 20 μs·이후 200 μs이며 연속 뮤온 기록이 아니다. shifted 평균은 1/2/5/10 ms 대조이며 수용률·busy·고립 선택에 대한 물리 효율 보정으로 간주하지 않는다.</p>'''
 t+=table(['지점/선택','on','shift 평균','차이 [pairs/s]','블록 통계오차 [pairs/s]'],[[name,v['on'],f"{v['off_mean']:.2f}",f"{v['excess_hz']:.5f}",f"{v['stat_se_hz']:.5f}"] for name,v in R['pair_statistics'].items()])
 t+=table(['선택','경험적 τ [μs]','χ²/ndf','적합 p'],[[k,f"{v['tau_us']:.3f} ± {v['tau_stat_SE_us']:.3f}",f"{v['chi2']:.2f}/{v['ndof']}",f"{v['p_gof']:.3g}"] for k,v in R['empirical_pair_fits'].items() if 'tau_us' in v])
 t+='''<p>적합은 시간차 5–100 μs의 ‘짧은 지수 + 선형 연속 성분’이며 전체 시간 블록 공분산을 사용했다. 적합 p가 작으면 이 모형은 충분한 설명이 아니다. 선원 대조는 이전에 RAW SHA와 파형으로 검증한 0.6 AmBe·Cf·무선원 배경을 같은 DSP로 사용했다. 긴 꼬리, 전하 분포, veto 조건의 차이가 있으므로 neutron 또는 IBD의 식별로 바꾸지 않는다. 이 분석의 pair 초과분과 10월 2일 보고서의 약 29,252 isolated 초과쌍을 직접 섞지 않는다.</p>
 '''
 t+='<h3>고립 선택을 적용한 추가 탐색</h3><p>기존 IBD PairEvaluator와 shared-event graph를 직접 사용해 고립 사건쌍도 계산했다. main/veto 모두 공통 100 samples baseline을 사용했다. 기본 조건은 prompt Q 4k–60k, delayed 10k–100k, Δt 5–100 μs, prompt 전·delayed 후 200 μs 내 다른 기록 없음이다. 원래 native veto를 사용했던 이전 wave_matched와 선택이 달라 직접 동일 표본으로 비교하지 않는다. 네 shift를 같은 60초 블록에서 평가했다.</p>'
 t+=table(['구간','선택','on','shift 평균','초과','초과 [pairs/s]','통계 SE [pairs/s]'],[[r['group'],r['profile'],r['on'],f"{r['off_mean']:.2f}",f"{r['excess']:.2f}",f"{r['excess_hz']:.5f}",f"{r['stat_se_hz']:.5f}"] for r in isolated['results']])
 t+='<p>전체 기본 선택의 60,123.75 초과쌍은 IBD 수가 아니다. 시간 범위를 20–100 μs로 바꾸면 33,324.75로 감소하고, 포화·큰 main 신호까지 tag하며 veto를 1 ms로 늘리면 63,785.5로 증가한다. 마지막 경우 on은 줄지만 shifted control이 더 크게 줄어 차이가 증가한다. 이는 단순 subtraction의 선택·대조 수용률 의존성을 보여준다. 공식 프레임워크의 geometry/singles 정규화까지 검증한 최종 IBD 결과로 해석하지 않는다. 기본 선택의 모든 on/off 사건쌍을 원본 SHA·tree cycle·entry·TTT와 함께 보존했다.</p><h2>6. 주기 신호와 IBD 기대 규모</h2>'
 t+=f'''<p>각 파일의 전체·저전하·strong timed tag에서 고정 50/60/100/120 Hz 위상 검사를 수행했다. 총 {len(phase)}개 비교 후 Bonferroni p&lt;0.05인 항목은 {phasepass}개다. 가장 작은 보정 p는 {float(phasebest['p_bonferroni']):.4g}이다. 이는 알려진 고정 주파수 검사이며 주파수 drift나 간헐적 발전기 효과를 배제하지 않는다. 이상적 Poisson 가정도 사건 군집의 영향을 받을 수 있다.</p>
<p>현재 지점 A에서 효율 포함 예상 IBD는 0.6/day라는 사용자 입력을 사용한다. 모든 관측 위치에 같은 예상률이 적용된다는 가정하에 전체 {T/24:.3f}일의 기대치는 {T/24*.6:.2f}개다. B의 원자로 거리·가동 조건에 따른 실제 예상률은 확인하지 않았다. 현재 상관 배경을 IBD라고 판정하거나 절대 flux/상한을 제시하지 않는다.</p>
<h2>7. KPS에서 주장할 수 있는 것</h2>
<ol><li>동일 설정의 트럭 탑재 검출기를 두 주차 지점에서 실제 운용하고, 사용자 확인 주행 파일에서도 event data를 취득했다.</li><li>전체 사건의 시간·counter와 공통 파형 처리를 검증하고, 서로 다른 ROOT 변환 조건을 통제했다.</li><li>일반 재시작 응답과 주행 구간의 특성을 분리해 비교하고, 이동 후 응답과 배경의 변화를 수치화했다.</li><li>시간·온도와 함께 변하는 배경, 지점·기간별 스펙트럼, 상관 사건의 특성을 측정해 후속 IBD 탐색의 제약을 제시했다.</li></ol>
<p>허용되지 않는 확대: 세 지점 완료, 전체 이동 무중단 운용, dead time 0, 절대 gain 유지, 속도/진동 내성 일반화, 위치만의 인과 효과, 순수 뮤온율, 중성자/IBD 검출. 정확한 조건과 계통오차를 설명하면 현재 결과 자체가 현장 실증 발표의 근거가 된다.</p>
<p>선행 연구: <a href="https://arxiv.org/abs/1812.02163">MiniCHANDLER 현장 운용</a>, <a href="https://arxiv.org/abs/2505.05696">ROADSTR 검출기 성능·상관 배경</a>. 이 연구들은 발표 맥락이며 현재 장치의 성능이나 특정 배경 원인의 증거가 아니다.</p>
<h2>발표용 그림</h2>'''
 for f in figures:
  encoded=base64.b64encode((OUT/f['png']).read_bytes()).decode();t+=f'<h3>{f["id"]}: {f["title"]}</h3><img src="data:image/png;base64,{encoded}" alt="{f["title"]}"><p>{html.escape(f["caption_ko"])}</p>'
 document='<!doctype html><html lang="ko"><meta charset="utf-8"><title>이동형 GdLS 현장 운용 분석</title><style>body{max-width:1180px;margin:36px auto;padding:0 24px;font:16px/1.75 sans-serif;color:#193747}h1{line-height:1.35}h2{margin-top:36px}h3{margin-top:28px}.lead{padding:20px;background:#eaf3f5;border-left:5px solid #176b87}table{border-collapse:collapse;width:100%;font-size:13px;line-height:1.6}th,td{text-align:left;vertical-align:top;padding:9px;border-bottom:1px solid #cedadd}th{background:#edf3f5}img{max-width:100%}@media print{body{font-size:10pt;max-width:none;margin:0}h2,h3{break-after:avoid}tr,figure{break-inside:avoid}}</style>'+t+'</html>'
 (OUT/'analysis_report.html').write_text(document,encoding='utf-8')
 handoff=f'''CLAUDE HANDOFF — KPS slides, truck-mounted GdLS field deployment
분석 기준일: 2026-10-06
결과 폴더: {OUT}

발표 주제
트럭 탑재 GdLS 검출기의 실제 현장 운용, 주행 중 취득, 재배치 이후 응답과 배경 특성. IBD 발견을 발표의 전제로 두지 않는다. 장치의 질량·부피·Gd 농도의 정확한 단위·차폐 도면·현장 사진은 이 분석에서 제공받지 않았으므로 만들거나 추측하지 말 것. '0.6 GdLS' 표기만으로 0.6 wt% 등을 확정하지 말 것.

우선 읽을 파일
1. analysis_report.html: 전체 해석과 모든 그림을 포함한 자립형 보고서.
2. results.json: 검증 수치, 지점 비교, bootstrap 구간, pair fit.
3. motion_results.json 및 motion_context.json: 주행 식별 근거와 같은 run-age 대조.
4. figure_manifest.csv: 그림별 캡션과 허용되는 주장.
5. figures/*.pdf: 벡터 그림. figures/*.png: 슬라이드 삽입용.
6. KPS_figures.pdf: 그림 모음. 원본 그림의 숫자·축·단위를 유지할 것.

확정된 측정 범위
현재 데이터는 2개 주차 지점과 1개 주행 파일이다. 계획됐던 세 번째 장소는 포함하지 않는다.
전체 {V['files']}파일 / {V['records']:,}사건 / 기록 구간 {T:.3f}h ({T/24:.3f}days).
기록 시간 coverage {100*T/wall:.2f}%는 벽시계 대비 기록 구간 비율이며 DAQ live time이 아니다.
A mod005는 총 {Aop['recorded_hours']:.3f}h이며 주행 마지막 파일을 포함한다. 주 비교의 정차 A는 46개 완전한 1시간 파일만 사용했다.
B parking_2는 {Bop['recorded_hours']:.3f}h / 42파일. 사용자가 완전 정차 후 취득했다고 확인했다.
주행: parking_1_mod_run005_part47_prod.root, 10/02 19:01:49–19:10:50 KST, timestamp span {motion_s:.3f}s, {motion_rec:,}사건, 전체 기록률 {motion_rec/motion_s:.3f}Hz. 사용자 진술에 의한 파일 단위 주행 분류이며 GPS 타이밍은 없다.
다음 B 시작 19:27:25; 파일 사이 995s 기록 공백. 따라서 '운송 전체 무중단', '도착 즉시', '설치 소요시간 995s'라고 쓰지 말 것.

핵심 분석 통제
새 ROOT 75개는 기본 변환으로 native baseline 150 samples, 이전 63개는 411 samples. 모든 파일의 주·veto 채널 파형을 baseline 첫 100 samples로 통일했다. 전하 Q60/Q220는 기존 선원 분석과 같은 DSP다. 단위는 ADC·sample이며 에너지 MeV가 아니다.
새 ROOT의 시간/장비 metadata는 외장 디스크 sidecar에서 복원했다. ROOT 변환 RAW SHA·크기, sidecar config SHA, 첫/끝 TTT·사건 수 대조 및 전 사건 counter/charge 검증을 수행했다.
전 파일 취득 config hash와 serial 일치. Counter 누락/metadata readout error는 관측되지 않았지만, hardware busy/live time은 측정되지 않았다.

이동 중 측정 결과를 설명하는 규칙
먼저 03_motion_controls를 볼 것. 주행 첫 540s와 정차 run 첫 540s를 비교하여 CH0 시작 패턴을 맞췄다.
상자/수염은 정차 run 분포이며 주행 효과의 신뢰구간이나 동등성 검정이 아니다. 온도가 비슷한 A 대조는 다음 수치다.
'''
 for k in kk:
  v=ctl[k];handoff+=f"{k}: 주행 {v['driving']:.5f}, 정차 중앙값 {v['stationary_median']:.5f}, 정차 5–95% [{v['stationary_p05']:.5f}, {v['stationary_p95']:.5f}], N={v['controls']} run.\n"
 handoff+='\n장소/기간 비교: A mod005 full 46 runs vs B mod007 42 runs\n'
 for k in keys:
  v=comp[k];handoff+=f"{RATE_LABEL[k]}: A={v['A_hz']:.5f}Hz, B={v['B_hz']:.5f}Hz; raw change {v['B_over_A_change_percent']:+.3f}% [95% {fmtci(v['circular_2file_bootstrap_95pct'])}]; matched change {v['matched_change_percent']:+.3f}%.\n"
 handoff+=f'''매칭은 최고 온도 2°C × KST 6시간 공통 범위. A {R['matching_support_A_files']}파일, B {R['matching_support_B_files']}파일, 공통 가중치 {R['matching_common_weight_hours']:.2f}h. matched 값은 기술적 대조이며 CI 없음. 방문 시기와 장소는 여전히 혼동된다.

CH0 시작 응답
A baseline paired median change {Afold['baseline0']['paired_change_median']:+.3f} ADC, RMS {Afold['rms0']['paired_change_median']:+.4f} ADC.
B baseline paired median change {Bfold['baseline0']['paired_change_median']:+.3f} ADC, RMS {Bfold['rms0']['paired_change_median']:+.4f} ADC.
CH0 경험적 baseline τ: A {Afold['CH0_descriptive_tau_min']:.2f}min / B {Bfold['CH0_descriptive_tau_min']:.2f}min. 특정 회로의 시정수로 부르지 말 것.
CH1 RMS–최고 채널 온도 r: A {R['temperature']['parking_1_mod_run005']['rms1']['r']:.3f}, B {R['temperature']['parking_2_mod_run007']['rms1']['r']:.3f}. 온도는 공기 온도/PMT 온도가 아니며 run 최고값이다.

상관 사건
현재 보고서는 기존 framework의 all-pair + shifted-control 계산을 활용한 진단이다. 기존 10월 2일 isolated wave_matched에서 얻은 29,252쌍과 동일한 선택이 아니다. 두 숫자를 합치거나 같은 지표의 증가로 쓰지 말 것.
08번 시간차 histogram은 common Q 4k–100k all-pair, 2.08–200us. 09번 및 표의 계수는 5–100us, prompt 4k–60k, delayed 10k–100k 조건이다.
기록된 veto만 제외했으며 연속 뮤온 veto 효율은 모른다. Shift 대조 수용률, short-dt busy 등 계통오차 미검증. τ 적합은 지수+선형 continuum의 경험적 모형이며 goodness-of-fit를 숨기지 말 것. 물리 neutron capture τ, neutron 수, IBD 수로 변환 금지.
예상 selected IBD: A 0.6/day (사용자 확인, 검출·선택 효율 포함). 모든 위치가 같은 rate라고 가정할 때 전체 기대 {T/24*.6:.2f}개; B의 rate는 별도 확인되지 않았다.

권장 슬라이드 흐름 (발표 시간에 맞춰 통합)
1 장치·연구 목적: 트럭 탑재 실제 운용. 현장 사진/설계 사양은 사용자에게 받아 사용할 것.
2 운용 timeline: 01번 + 138파일/80M급 기록/두 장소/한 번의 주행. 세 지점 아님.
3 실제 주행 취득: 02,03번. 9.03분/88,292사건과 기록 공백을 같이 명시.
4 반복 재시작 및 이동 후 응답: 04번. CH0 응답의 수치와 원인 미확정.
5 환경 의존성: 05번. 온도와 잡음 동반 변화, 채널 온도 최고값의 한계.
6 지점/기간별 배경: 06,07번. 동일 DSP와 matching, 장소/시간 혼동.
7 상관 배경: 08 또는09번. IBD 탐색을 제한하는 배경 특성과 선원 대조.
8 결론: 운용 실적, 관측된 응답 특성, 확인된 한계와 다음 측정 개선.
보충: 10번 변환 조건 통제, 파일별 검증, pair fit표, 4h bootstrap 대조.

금지할 과장
IBD/원자로 신호 검출, 순수 중성자 계수율, 독립 뮤온 flux, dead time 0, 절대 gain 유지, 운송 전 과정 무중단, GPS로 확인한 이동 시간, 특정 진동/발전기/부품의 인과 효과, 세 지점 완료, 세계/국내 최초라는 확인되지 않은 주장.
범위를 제한한 표현은 가능: '두 지점 현장 운용 및 사용자 확인 주행 중 event acquisition', '동일 run-age 대조에서 측정한 품질 지표', '운용상 재시작·환경 의존성의 정량화', '지점·기간별 배경 및 상관 사건 특성'.

추가로 있으면 좋은 자료
현장 사진, 검출기 부피/질량·Gd 함량 단위·차폐/PMT 설명, 정확한 주차장 배치, GPS/출발·도착 시각, 발전기 로그, 같은 배치의 기준 source/LED 측정, 원자로별 거리·가동 상태. 현재 없는 것을 추측해서 채우지 말 것.

원본 데이터 및 이전 보고서 불변. 분석 코드는 /home/sgwon/MD/analysis_code/truck2/campaign. 핵심 표는 CSV/JSON으로 제공. 숫자는 results.json과 motion_results.json을 우선 기준으로 사용.
'''
 handoff+='''
추가 핵심 해석 — 슬라이드에서 빠뜨리지 말 것
11_time_and_response 및 response_checks.json / local_time_windows.csv를 반드시 함께 읽을 것.
1) short-gap 기록률의 B/A +16.76%는 순수한 이동 step이 아니다. A 첫12h 1.665 → 마지막12h 1.912 Hz로 이미 증가. A 마지막4h 1.937 → B 첫4h 1.954 Hz는 +0.88%에 그친다. 기간 평균 그림만 제시하면 해석이 왜곡된다.
2) CH1 RMS 파일 중앙값들의 평균: 2.8314 → 2.8765 ADC (+1.59%); B−A 0.04512 ADC, 블록 bootstrap 95% [0.03711, 0.05301]. quiet 표본에서도 남음.
3) clean 사건의 전하 비대칭 (Q0−Q1)/(Q0+Q1): 파일 중앙값 평균 −0.07038 → −0.08763; 차이 −0.01725 [95% −0.01884, −0.01566]. 온도·시간대 매칭 후 −0.01709. gain, 광학 응답, 배경 구성 등을 분리하지 못한다.
4) 포화 기록률 +2.61%, main quality율 −0.77%. 전체 rate와 강한 tag율이 비슷해도 “검출기 응답 불변”으로 쓰지 말 것.
5) 주행 9min 포화 25.235%, A 첫9min 대조 중앙값 24.448%; 주행은 A/B 모든 대조보다 높음. 주행 main quality 113.270Hz는 A 46개보다 낮음. clean Q60 중앙값 14,117 vs A 중앙값 14,502 (−2.65%). 단일 구간의 여러 지표를 본 탐색적 결과이며 진동 인과 효과 또는 보정된 통계 유의성은 아니다.
6) 03번은 이러한 지표를 모두 포함한 9개 패널로 제공했다. 기록률만 잘라내어 “무영향”을 주장하지 말 것.
7) 권장 슬라이드 6번에는 07번과 11번을 함께 사용하거나 둘로 나눌 것. 관측한 차이를 조사한 commissioning 성과가 발표의 중요한 부분이다.
8) 전하 비대칭은 A 마지막 정차 파일(10/02 18:01–19:01)에서 이미 낮아진다. 사용자 확인 주행 파일은 19:01 시작이므로 “주행 때문에 비대칭이 바뀌었다”는 해석은 금지. 마지막 1h를 추가한 local_time_windows.csv 확인.

추가 IBD 탐색 — 12_isolated_pairs
기존 IBD PairEvaluator와 graph 코드를 통해 main/veto 모두 공통 DSP를 적용한 고립 사건쌍을 분석했다. 이전 native-veto wave_matched와 다른 선택이다. 기본 Δt 5–100us, prompt 4k–60k, delayed 10k–100k, 전후200us 다른 기록 없음, 기록된 veto 전20us/후200us.
전체 on 214,701; shifted 평균 154,577.25; 잔여 60,123.75 ±496.76 (통계 SE), 0.12247 pairs/s. 이는 IBD 계수/유의성이 아니다.
A 기본 잔여 0.12105±0.00172 pairs/s, B 0.11464±0.00180 pairs/s (통계 SE만). 위치 인과 효과/IBD flux 비율로 쓰지 말 것.
dt20us 선택 잔여 33,324.75; main shower+1ms veto 잔여 63,785.5. 강한 veto에서 on과 off가 다르게 줄어 subtraction이 오히려 증가함. 수용률·선택효율을 검증하기 전 차이를 물리 성분으로 해석하지 말 것.
isolated_results.json / isolated_pairs.csv가 수치 기준. 로컬 isolated/*.parquet에는 baseline 선택의 모든 on/off 원본 참조 보존. 전달 ZIP에는 요약만 넣고 대용량 사건쌍 파일은 로컬 결과 폴더에 남긴다.
사용자의 selected IBD 0.6/day와 이 탐색 profile의 효율이 같다는 보장은 없다. nominal 기대 약3.41개는 측정 규모 설명용이며 이 profile의 정확한 S/B 계산이 아니다.
'''
 (OUT/'CLAUDE_HANDOFF.txt').write_text(handoff,encoding='utf-8')
 print('Saved report, figure book and handoff:',OUT)
if __name__=='__main__':main()
