import base64,csv,datetime,hashlib,html,json,zipfile
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib import font_manager,colors
from analyze import BASE,OUT,PREV,DT,GE,DU,PE
from statistics import writecsv

def table(headers,rows):return '<table><tr>'+''.join('<th>'+html.escape(str(h))+'</th>' for h in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'

def main():
 R=json.loads((OUT/'results.json').read_text());rows=json.loads((OUT/'file_summary.json').read_text());sensitivity=json.loads((OUT/'sensitivity.json').read_text());figdir=OUT/'figures'
 with np.load(OUT/'aggregate.npz') as zz:H={k:zz[k] for k in zz.files}
 def h(group,key):return H[group+'__'+key]
 def rate(group,key):return h(group,key)/h(group,'T_s')
 font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc';font_manager.fontManager.addfont(font);plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.unicode_minus':False})
 figures=[];pdf=PdfPages(OUT/'PHYSICS_FIGURES.pdf');col={'A':'#176b87','B':'#cd7929','all_truck':'#176b87','Cf_net':'#865ba6','AmBe_net':'#62872e','Cs_net':'#888888','Co60_net':'#a44f58'}
 def save(fig,name,title,caption):
  fig.tight_layout();fig.savefig(figdir/(name+'.png'),dpi=180);fig.savefig(figdir/(name+'.pdf'));pdf.savefig(fig);plt.close(fig);figures.append(dict(id=name,title=title,caption=caption,png='figures/'+name+'.png',pdf='figures/'+name+'.pdf'))
 x=(DT[1:]+DT[:-1])/2;width=np.diff(DT);gx=(GE[1:]+GE[:-1])/2
 fig,ax=plt.subplots(figsize=(11,5))
 for name in ['A','B']:ax.stairs(rate(name,'no_tag_G'),GE,color=col[name],lw=1.6,label=name)
 ax.set(xlim=(0,60000),ylim=(0,None),xlabel='G220 = √(Q220,0 × Q220,1) [ADC·sample]',ylabel='Recorded events / s / 2000 ADC·sample',title='Field background: geometric-mean charge spectra');ax.legend();ax.grid(alpha=.2)
 save(fig,'01_G_spectrum','기하평균 전하로 본 현장 배경','모든 사건에서 두 채널 전하가 양수이고 공통 파형 품질을 통과해야 한다. 강한 시간 일치 veto와 같은 기록의 사건은 제외했다. 단순합 전하 cut은 없다. G는 사건별 계산이며 MeV 교정값이 아니다. A/B를 같은 0 시작 세로축에 겹쳤다.')
 fig,axs=plt.subplots(1,2,figsize=(13,5))
 for name in ['A','B']:
  y=rate(name,'pair_dt_net')/width;err=np.sqrt(np.diag(h(name,'pair_dt_cov')))/h(name,'T_s')/width
  for ax in axs:ax.errorbar(x,y,yerr=err,fmt='.',lw=.7,color=col[name],label=name)
  fit=R['fits'][name+'_pair_long_100_1000'];a,tau,c=fit['parameters'];xx=np.linspace(100,1000,200);axs[1].plot(xx,a/tau*np.exp(-xx/tau)+c,color=col[name],lw=1.4,label=f'{name}: tail τ={tau:.1f} us')
 axs[0].set(xlim=(0,100),ylim=(0,None),title='Short-time correlation',xlabel='Pair separation [us]',ylabel='Pair excess / s / us');axs[1].set(xlim=(0,1000),ylim=(0,.013),title='Slow correlated tail; fit only 100–1000 us',xlabel='Pair separation [us]',ylabel='Pair excess / s / us')
 for ax in axs:ax.legend(fontsize=9);ax.grid(alpha=.2)
 save(fig,'02_time_scales','짧은 시간 성분과 약 150 μs의 상관 꼬리','G220 2k–50k의 사건쌍에서 5/10/20/50 ms shifted 대조 평균을 뺐다. 세로축은 bin 폭으로 나눈 밀도다. 100–1000 μs의 지수+상수 적합에서 A τ=148.50±2.39 μs, B 149.24±2.46 μs(통계 SE)를 얻는다. 이는 상관 꼬리의 경험적 시간척도이며 특정 입자의 수명·포획시간을 식별한 결과는 아니다. 5–1000 μs 두 지수 모형은 전체 표본을 충분히 설명하지 못한다.')
 fig,axs=plt.subplots(1,2,figsize=(13,5));name='all_truck';n=h(name,'tag_tags')
 for key,ls,label,c in [('on','-','After observed tag','#176b87'),('off','--','Shifted control','#c97b2b'),('pre',':','Before tag (mirrored)','#777777')]:axs[0].stairs(h(name,'tag_dt_'+key)/n*1000/width,DT,color=c,ls=ls,lw=1.5,label=label)
 axs[0].set(xlim=(0,500),ylim=(0,None),xlabel='|Time from observed strong tag| [us]',ylabel='Events / 1000 selected tags / us',title='Delayed activity follows observed strong tags');axs[0].legend(fontsize=9)
 for name in ['A','B']:
  n=h(name,'tag_tags');axs[1].stairs(h(name,'tag_g_net')/n*1000,GE,color=col[name],label=name,lw=1.5)
 axs[1].set(xlim=(0,50000),ylim=(0,None),xlabel='Delayed G220 [ADC·sample]',ylabel='Excess / 1000 tags / 2000 ADC·sample',title='Delayed charge, 5–200 us after a tag');axs[1].legend()
 for ax in axs:ax.grid(alpha=.2)
 save(fig,'03_tagged_delayed','관측된 강한 veto-tag 뒤의 지연 사건','다른 강한 tag와 ±4 ms 떨어진 tag를 사용했다. main trigger에 조건부인 관측 tag 기준이며 입사 뮤온 수가 아니다. 각 tag 뒤 5–200 μs의 G-selected 사건 수에서 같은 tag를 5/10/20/50 ms 옮긴 대조를 차감했다. 전체 1000 tag당 14.838±0.064 추가 사건(통계 SE); 각 shift 결과는 14.811–14.886이다. 앞쪽 대조도 함께 보여 시간 방향의 비대칭을 검사했다.')
 fig,ax=plt.subplots(figsize=(10,5));mult=h('all_truck','tag_multiplicity');n=h('all_truck','tag_tags');xx=np.arange(1,7)
 ax.bar(xx-.18,mult[0,1:]/n*1000,width=.36,color='#176b87',label='5–200 us after tag');ax.bar(xx+.18,mult[1:5,1:].mean(0)/n*1000,width=.36,color='#c97b2b',label='Shifted control');ax.set_xticks(xx,['1','2','3','4','5','≥6']);ax.set(ylim=(0,None),xlabel='Number of selected delayed records per tag window',ylabel='Windows / 1000 selected tags',title='Delayed-event multiplicity after an observed strong tag');ax.legend();ax.grid(axis='y',alpha=.2)
 save(fig,'04_multiplicity','강한 tag 뒤 다중 사건 발생','동일한 tag별 5–200 μs 창에서 G-selected 기록 수를 셌다. 2개 이상인 창은 1000 tag당 3.136개, shifted 대조는 0.218개다. 단순한 우연 일치보다 군집성이 강하다. 신호를 중성자로 확정하거나 neutron multiplicity/생성률로 바꾸지는 않는다. 0개인 창은 이 그림에서 생략했으며 전체 분모에는 포함했다.')
 fig,axs=plt.subplots(1,3,figsize=(15,4.8));ux=(DU[:-1]+DU[1:])/2
 for i,(win,label) in enumerate([('short','5–30 us'),('medium','30–200 us'),('long','200–1000 us')]):
  for name in ['A','B']:
   y=h(name,'pair_'+win+'_du_net');norm=h(name,'pair_counts_net')[i];axs[i].stairs(y/norm,DU,color=col[name],label=name,lw=1.5)
  name='all_truck';y=h(name,'pair_'+win+'_du_off');norm=h(name,'pair_counts_off')[i];axs[i].stairs(y/norm,DU,color='#777777',ls='--',label='Shifted pairs',lw=1.2)
  axs[i].set(xlim=(-2,2),xlabel='Δu = ½ ln[(Q0/Q1)delayed / (Q0/Q1)prompt]',ylabel='Fraction / Δu bin',title=label);axs[i].axhline(0,color='gray',lw=.6);axs[i].legend(fontsize=9);axs[i].grid(alpha=.2)
 save(fig,'05_position_correlation','앞·뒤 사건의 채널 전하비 상관','u=½ln(Q0/Q1)는 위치에 민감한 지표다. 모든 비율은 G220 선택의 같은 사건쌍에서 계산했다. |Δu|<0.2인 상관 초과의 비율은 A에서 약 30.4%(5–30 μs),25.6%(30–200 μs),25.3%(200–1000 μs)이고 우연 일치 대조는 약12.3%다. 정규화 분모는 표시 범위 밖을 포함한다. 위치 cm·위치 분해능이나 같은 물리 지점의 확정 판정으로 쓰지 않는다. 고정 상대 gain의 공통 offset은 Δu에서 상쇄된다.')
 fig,axs=plt.subplots(1,2,figsize=(12,5));n='all_truck';T=h(n,'T_s')
 for ax,key,edges,label in [(axs[0],'jointG',GE,'G220 [ADC·sample]'),(axs[1],'jointU',np.linspace(-2,2,81),'u = ½ ln(Q0/Q1)')]:
  v=h(n,'pair_'+key+'_net')/T;lim=max(abs(v.min()),v.max());im=ax.pcolormesh(edges,edges,v.T,cmap='RdBu_r',vmin=-lim,vmax=lim,rasterized=True);fig.colorbar(im,ax=ax,label='Pair excess / s / 2D bin');ax.set(xlabel='Prompt '+label,ylabel='Delayed '+label)
 axs[0].set(xlim=(0,50000),ylim=(0,50000),title='Prompt–delayed geometric charge');axs[1].set(title='Prompt–delayed charge-ratio structure')
 save(fig,'06_pair_maps','시간 상관 사건의 2차원 구조','5–200 μs의 실제 사건쌍에서 shifted 쌍을 차감했다. 음의 잔차를 자르지 않고 같은 발산형 색척도로 표시했다. 단순합이나 독립 에너지 교정은 사용하지 않았다. 2차원 구조는 배경 구성의 진단이며 특정 방사성 핵종 또는 IBD 식별이 아니다.')
 fig,axs=plt.subplots(1,3,figsize=(15,5))
 for name,label in [('all_truck','Field'),('Cf_net','Cf − background'),('AmBe_net','AmBe − background'),('Cs_net','Cs − background')]:
  T=h(name,'T_s');dt=h(name,'pair_dt_net')/T;norm=dt[(DT[:-1]>=5)&(DT[1:]<=200)].sum();axs[0].stairs(dt/norm/width,DT,color=col[name],label=label,lw=1.3)
  gn=h(name,'pair_short_gdelayed_net');pn=h(name,'pair_short_psddelayed_net');count=h(name,'pair_counts_net')[0]
  axs[1].stairs(gn/count,GE,color=col[name],lw=1.3,label=label);axs[2].stairs(pn/count,PE,color=col[name],lw=1.3,label=label)
 axs[0].set(xlim=(0,200),ylim=(-.002,None),xlabel='Pair separation [us]',ylabel='Normalized excess / us',title='Correlation-time shape');axs[1].set(xlim=(0,50000),xlabel='Delayed G220 [ADC·sample]',ylabel='Fraction / G bin',title='Delayed charge, 5–30 us');axs[2].set(xlim=(-.25,.75),xlabel='Mean channel tail fraction: 1 − Q60/Q220',ylabel='Fraction / shape bin',title='Pulse-shape proxy, 5–30 us')
 for ax in axs:ax.axhline(0,color='gray',lw=.7);ax.legend(fontsize=8);ax.grid(alpha=.2)
 save(fig,'07_source_controls','중성자·감마선원으로 상관 성분을 대조','같은 G 정의와 선택을 source/background에 적용했다. 선원 고유 shifted 대조와 실제 무선원 배경을 모두 차감했고 기록 최소 간격을 2.08 μs로 맞췄다. source와 field의 실제 기하·효율은 다르다. 특히 Cs/Co60에서도 잔차가 남으므로 상관 초과나 비슷한 전하 모양만으로 neutron을 식별할 수 없다. 펄스 모양은 검증된 입자 식별기가 아니다.')
 old=list(csv.DictReader((PREV/'file_summary.csv').open(encoding='utf-8-sig')));old={r['file'].removesuffix('.root'):r for r in old};ar=[r for r in rows if r['group']=='A'];refG=np.mean([r['G_median'] for r in ar]);refHz=sum(int(old[r['name']]['all']) for r in ar)/sum(r['T_s'] for r in ar)
 fig,ax=plt.subplots(figsize=(11,4.5))
 tz=datetime.timezone(datetime.timedelta(hours=9))
 for name,marker in [('A','o'),('B','s')]:
  rr=[r for r in rows if r['group']==name];tt=[datetime.datetime.fromtimestamp(r['start_unix'],tz) for r in rr];ax.plot(tt,[r['G_median']/refG for r in rr],marker+'-',color=col[name],ms=3,label=name+' G median / A mean');ax.plot(tt,[int(old[r['name']]['all'])/r['T_s']/refHz for r in rr],':',color=col[name],label=name+' rate / A mean')
 ax.axhline(1,color='gray',lw=1);ax.set(ylim=(.8,1.2),ylabel='Ratio to A reference',xlabel='Acquisition date (KST)',title='Supporting stability view: common ±20% scale');ax.legend(ncol=2,fontsize=9);ax.grid(alpha=.2)
 save(fig,'08_stability_context','작은 변화를 과장하지 않는 보조 안정성 그림','전체 기록률과 사건별 G220 분포 중앙값을 A 기준값에 대한 비율로 보여준다. 두 지표에 동일한 0.8–1.2 세로축을 사용했다. 세로축을 수%만 잘라 안정성 변화가 크게 보이던 이전 표현을 대체한다. 이것은 입자 종류나 절대 에너지 척도의 불변성을 증명하는 그림이 아니다.')
 paper=Path('/home/sgwon/MD-single-module');ep=paper/'output/validation/tuned-mc-paper/20260914T142600+0900/energy_results.json';mp=paper/'output/validation/mono-energy-scan/20260914T155601+0900/results.json';e=json.loads(ep.read_text());mc=json.loads(mp.read_text());em=e['MC_energy_diagnostics']['1.02']['edep']['ROI'];ee=np.array([v['energy_MeV'] for v in mc['rows']]);gg=np.array([v['nominal']['mean'] for v in mc['rows']]);err=np.array([v['nominal']['mean_SE'] for v in mc['rows']])
 fig,ax=plt.subplots(figsize=(10,5));ax.errorbar(ee,gg,yerr=err,fmt='o-',color='#72578e');ax.set(xlabel='Generated central-electron energy [MeV]',ylabel='MC geometric charge G [reference PE]',title='Archived reference MC — not a calibration of the truck data',xlim=(0,10),ylim=(0,None));ax.grid(alpha=.2)
 save(fig,'09_MC_reference','보관된 탐색적 MC 에너지 결과','논문 디렉토리의 중앙 단색 전자 MC 결과를 그대로 표시했다. nominal 0.1% GdLS 실측을 대상으로 조정된 모형의 고정520 ns 적분·기준PE 단위다. 현재0.6GdLS 자료의 220 ns 적분·gain·광학 반응에 대한 이식 검증이 없어 field 자료의 MeV 축으로 사용하지 않았다. 중앙 Cs의 k_MC=33.70 PE/MeV 역시 검증된 실측 교정은 아니다.')
 pdf.close();writecsv(OUT/'figure_manifest.csv',figures)
 audit=dict(manuscript=str(paper/'main.tex'),definition='eventwise G=sqrt(a*b), both charges positive; current manuscript gate 520ns fixed and first40 baseline',reference_k_MC_PE_per_MeV=em['k_MC_PE_per_MeV'],reference_k_stat_SE=em['k_MC_statistical_SE'],reference_physical_calibration=e['physical_calibration'],reference_MC_result=str(ep),central_electron_MC_result=str(mp),energy_axis_applied_to_truck=False,reasons=['Current extraction uses a different integration/baseline prescription (220ns peak gate vs 520ns fixed gate).','The original nominal 0.1% module model and present 0.6GdLS response are not automatically interchangeable.','No validated current gain/optical response transfer or measured energy calibration was found.','Reference MC reports nonlinearity and data-model disagreements, not an accepted universal PE/MeV calibration.'],manuscript_sha256=hashlib.sha256((paper/'main.tex').read_bytes()).hexdigest(),reference_results_sha256=hashlib.sha256(ep.read_bytes()).hexdigest(),mono_results_sha256=hashlib.sha256(mp.read_bytes()).hexdigest())
 (OUT/'MC_CALIBRATION_AUDIT.json').write_text(json.dumps(audit,indent=2));tag=R['tag_results']['all_truck'];a=R['fits']['A_pair_long_100_1000'];b=R['fits']['B_pair_long_100_1000']
 t='''<h1>현장 배경의 시간·위치·다중성: G 기반 물리 관측량</h1><p>2026-10-06 수정 분석. 이전 단순 전하합 기반의 전하·후보 선택은 이 보고서의 물리 결론에 사용하지 않는다. 원본 자료와 이전 보고서는 이력으로 보존했다.</p>
<div class="lead"><b>주요 관측:</b> 강한 veto-tag 이후의 지연 사건과 다중 사건 초과, 약150 μs의 느린 시간 상관, 사건쌍의 채널 전하비 상관을 측정했다. 이들은 단순한 장비 일관성 지표보다 배경 발생 과정을 직접 제약한다. 입자·핵종의 최종 식별은 아직 아니다.</div>
<p><b>자료 범위:</b> 영광 한빛 원자로 근처 실외 트럭의 0.6GdLS 자료 138파일, 80,238,462기록, 파일별 관측 구간 합계136.373시간이다. A/B 비교는 이동 직전 A의46파일·46.000시간과 완전 정차 이후 B의42파일·42.000시간을 사용했다. 전체 통합 결과에는 초기 A의49파일·48.223시간과 주행1파일·0.150시간도 포함한다. A/B는 장소와 측정 시각이 함께 바뀌므로 차이를 위치만의 효과로 해석하지 않는다.</p>
<p>사용자가 주행 중 취득했다고 확인한 파일은 <code>parking_1_mod_run005_part47_prod.root</code>로, 10월2일19:01:49–19:10:50 KST, 541.66초·88,292기록이다. 다음 B 파일까지 약995초의 기록 공백이 있어 이동 전후 무중단 취득을 주장하지 않는다. 시간은 관측 구간이며 DAQ dead time을 보정한 live time이 아니다. 사건쌍 대조는 각 약60초 블록 끝52 ms를 공통 제외하며, 표시율의 분모는 전체 관측 구간이다(주 표본에서 경계 손실 약0.087%).</p>
<h2>1. 전하 관측량 수정</h2><p>논문은 같은 사건 집합에서 단순합보다 위치 의존성이 작았던 사건별 <b>G=√(Q₀Q₁)</b>를 우선 관측량으로 선택했다. 이번 계산은 전하 축·선택 모두 G로 바꾸고 단순합 cut을 쓰지 않았다. 첫100 samples baseline, main peak 기준 −20~+200 ns의 Q220을 사용하며 두 채널 전하가 양수여야 한다. 이는 논문의 고정520 ns 적분창을 그대로 복제한 결과가 아니다. 60 ns G 및 G 하한 변화도 대조했다. 주 사건쌍 선택은 2,000≤G220&lt;50,000 ADC·sample이며 에너지 MeV cut이 아니다.</p>
<h2>2. 가장 직접적인 물리 관측: 강한 tag 뒤의 지연 활동</h2>'''
 t+=f'''<p>다른 관측 strong tag와 ±4 ms 떨어진 <b>{int(tag['tag_tags']):,}개 tag</b>를 기준으로 뒤쪽 사건을 셌다. strong tag는 CH2/3 높이≥300 ADC, main 평균 peak±100 ns 조건이며 main trigger에 조건부다. tag 뒤 5–200 μs에는 shifted 대조보다 <b>1000 tag당 {tag['tag_yield5_200_per1000']:.3f}±{tag['tag_yield5_200_SE_per1000']:.3f}개의 사건</b>이 추가된다(통계 SE). 이는 사건 수/tag이지 확률이나 입사 뮤온당 중성자 수가 아니다.</p>
<p>같은 시간창에 2개 이상 지연 기록이 있는 경우는 <b>1000 tag당 {tag['tag_multiplicity2plus_on_per1000']:.3f}개</b>, shifted 대조는 <b>{tag['tag_multiplicity2plus_off_per1000']:.3f}개</b>다. 따라서 강한 tag 이후 다중 사건 군집이 존재한다. neutron shower, 산란·포획, 전자계통의 후속 신호 등을 분리하려면 파형·선원·효율 검증이 더 필요하다. 앞쪽 대조와 네 shift도 별도 보존했다.</p>'''
 t+=table(['기간','추가 사건 /1000 tag','통계 SE','2개 이상 창 /1000 tag','shifted 대조'],[[name,f"{v['tag_yield5_200_per1000']:.3f}",f"{v['tag_yield5_200_SE_per1000']:.3f}",f"{v['tag_multiplicity2plus_on_per1000']:.3f}",f"{v['tag_multiplicity2plus_off_per1000']:.3f}"] for name,v in R['tag_results'].items()])
 t+='''<h2>3. 약150 μs의 느린 상관 성분</h2><p>시간차를 기존200 μs에서2 ms까지 확장했다. 5/10/20/50 ms의 shifted 대조를 공통 경계에서 차감하고, 100–1000 μs의 잔여 꼬리를 지수+상수로 요약했다. 아래 τ는 <b>상관 꼬리의 시간척도</b>다. 지금 바로 중성자 포획시간, Bi–Po 수명 또는 뮤온 수명으로 이름 붙일 수 없다.</p>'''
 t+=table(['기간','τ [μs]','통계 SE [μs]','χ²/ndf','p'],[[name,f"{fit['tau_us']:.2f}",f"{fit['tau_stat_SE_us']:.2f}",f"{fit['chi2']:.2f}/{fit['ndof']}",f"{fit['p_gof']:.3f}"] for name,fit in [('A',a),('B',b)]])
 t+='<p>G220 하한을1k/4k로 바꾸거나 G60으로 바꾸어도 느린 꼬리 τ는 약148–150 μs로 유지된다. 다만 적합 범위를30 μs까지 낮추거나 veto 선택을 바꾸면 약137–150 μs까지 달라진다. 약7 μs의 빠른 구조도 있지만 두 지수만으로 전체 시간 분포를 충분히 설명하지 못한다. 따라서 작은 통계오차를 원인 식별 또는 전체 모형 오차로 제시하지 않는다.</p>'
 t+=table(['기간','선택 대조','100–1000 μs τ','통계 SE','p'],[[v['group'],v['profile'],f"{v['slow_fit']['tau_us']:.2f}",f"{v['slow_fit']['tau_stat_SE_us']:.2f}",f"{v['slow_fit']['p_gof']:.3f}"] for v in sensitivity])
 t+='''<h2>4. 사건쌍의 위치에 민감한 상관</h2><p>각 사건의 u=½ln(Q₀/Q₁), 사건쌍의 Δu=u_delayed−u_prompt를 계산했다. 고정된 상대 gain offset은 Δu에서 상쇄된다. 가까운 시간의 실제 상관 초과가 우연 일치 쌍보다 Δu=0 부근에 더 모인다. 이는 시간뿐 아니라 양단 광신호의 비율에도 상관이 있다는 독립적인 관측이다. 실제 위치로의 교정, multi-site 반응과 광수송 검증이 없으므로 cm나 공간 분해능으로 환산하지 않는다.</p>'''
 t+=table(['기간','Δt 구간','상관 초과 [pairs/s]','|Δu|<0.2 초과 비율','통계 SE','우연 일치 비율'],[[r['group'],r['window'],f"{r['net_hz']:.4f}",f"{100*r['close_delta_u_fraction']:.2f}%",f"{100*r['close_fraction_stat_SE']:.2f} pp",f"{100*r['off_close_fraction']:.2f}%"] for r in R['correlations'] if r['group'] in ['A','B'] and r['profile']=='pair'])
 t+='''<h2>5. 선원 대조와 원인 식별의 현재 범위</h2><p>같은 G 처리로 기존0.6 AmBe/Cf/무선원 및 Cs/Co60을 재계산했다. 중성자 선원에서는 짧은 시간 상관이 뚜렷하고, 현장 자료에는 긴 꼬리가 더 크게 남는다. 전하·펄스 모양·시간 분포를 함께 제공하지만, Cs/Co60에서도 잔차가 관측된다. 따라서 단순 차감 잔여 전체를 순수 neutron으로 세지 않는다. 특히 일부 source의 차감 비율은 배경 상쇄 때문에0–1 밖으로 나갈 수 있어 확률로 해석하지 않았다.</p>
<p>이전 고립 선택의60,123.75 잔여쌍은 단순합 기반 선택의 역사적 결과다. 이번G 분석의 표본과 혼합하거나 새로운 neutron/IBD 수로 사용하지 않는다. 이번 작업은 현장 배경의 물리 특성을 우선 측정했고, G 기반 최종 IBD 효율·입자 식별은 확정하지 않았다.</p>
<h2>6. 보관된 MC 에너지 결과를 확인한 결론</h2>'''
 t+=f'''<p>중앙 Cs 탐색 결과에서 λ=1.02 기준 <b>k_MC={em['k_MC_PE_per_MeV']:.3f}±{em['k_MC_statistical_SE']:.3f} PE/MeV</b>를 찾았다. 결과 파일은 physical_calibration=NOT_VALIDATED로 명시한다. 중앙 전자0.1–10 MeV의 별도 MC 곡선도 보존되어 있다. 이 곡선은 현재 검출기의 MeV 교정으로 채택된 결과가 아니다.</p><p>논문은 첫40 samples baseline·고정520 ns gate·기준PE 단위를 쓰며, 현재 계산은 첫100 samples baseline·peak 정렬220 ns gate·ADC·sample이다. 명목0.1% 모듈에 조정된 광학·전자응답과 현재0.6GdLS의 반응도 자동으로 같지 않다. 이 차이를 검증하기 전에는 탐색 계수를 그대로 나누어 MeV를 찍지 않는다. <code>MC_CALIBRATION_AUDIT.json</code>에 실제 파일 경로·수치·해시를 남겼고 MC 참조곡선을 별도 그림으로 제공했다.</p>
<h2>7. 발표 구성과 표시 원칙</h2><p>주 내용은 실제 주행 취득 → 강한 tag 뒤의 지연·다중 사건 → 시간척도 → 사건쌍 전하비 상관 → 중성자·감마선원 대조 순서가 적절하다. 안정성은 보조 한 장으로, 작은 차이를 눈으로 과장하지 않도록 같은0.8–1.2 비율축에 그렸다. 좁은 baseline/RMS 확대 그림을 발표의 물리 결론으로 사용하지 않는다.</p>
<p>참고 맥락: <a href="https://arxiv.org/html/2505.05696v2">ROADSTR 논문</a>은 시간·에너지·위치·PSD를 함께 이용해 상관 배경을 식별한 사례다. 검출 물질·분할·교정이 달라 이 장치의 수치나 식별 성능을 현재GdLS에 옮긴 것은 아니다. G 정의의 직접 근거는 사용자가 지정한 로컬 <code>MD-single-module/main.tex</code>다.</p><h2>그림</h2>'''
 for f in figures:
  data=base64.b64encode((OUT/f['png']).read_bytes()).decode();t+=f'<h3>{f["id"]}: {f["title"]}</h3><img src="data:image/png;base64,{data}"><p>{html.escape(f["caption"])}</p>'
 document='<!doctype html><html lang="ko"><meta charset="utf-8"><title>G 기반 현장 배경 물리 분석</title><style>body{max-width:1180px;margin:36px auto;padding:0 24px;font:16px/1.75 sans-serif;color:#183849}h1{line-height:1.4}h2{margin-top:36px}.lead{padding:20px;background:#edf5f5;border-left:5px solid #176b87}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:9px;text-align:left;border-bottom:1px solid #cad8dc}th{background:#edf2f4}img{width:100%}</style>'+t+'</html>'
 (OUT/'PHYSICS_REPORT.html').write_text(document,encoding='utf-8')
 handoff='''CLAUDE HANDOFF — revised physical-observable analysis, 2026-10-06

사용자 수정사항: 단순 전하합을 주 관측량으로 사용하지 않는다. 논문의 event-wise
G=sqrt(Q0*Q1)를 따른다. 작은 안정성 변화를 확대축으로 과장하지 않는다.
이 디렉토리의 PHYSICS_REPORT.html, results.json, figure_manifest.csv를 우선할 것.
이전 보고서의 S 기반 전하 spectrum, 전하 비대칭 비교 및 IBD cut 결과는 이 새
G 분석의 결과로 재사용하지 말 것. 운용 시간/원시 사건 수/주행 실적은 여전히 유효.

새 핵심 관측
1. 강한 기록 tag 13,149,199개 중, 뒤5–200us에 shifted 대조 대비 1000tag당
   14.838±0.064개의 추가 사건(통계 SE). 각 shift 결과14.811–14.886.
   이는 조건부 관측 tag당 사건 수다. 뮤온당 neutron yield나 확률이 아님.
2. 같은 시간창에2개 이상 사건: 1000tag당3.136개, shifted대조0.218개.
   실제 뒤쪽의 군집성이 우연 일치보다 크다. 입자 종류는 식별하지 못함.
3. 상관 꼬리100–1000us 적합: A tau148.50±2.39us(p=.107), B149.24±2.46us
   (p=.371). G 하한 및60/220ns gate대조에서도 약148–150us. fit 범위/veto에
   따라137–150us로 달라짐. “상관 꼬리 시간척도”로 표기; capture time, 핵종
   수명으로 확정 금지. 짧은 약7us 구조도 있으나 두 지수는 전체를 설명 못함.
4. u=.5ln(Q0/Q1), delta_u=u_d-u_p. |delta_u|<.2인 초과쌍 비율은 A에서
   짧은5–30us30.4%,30–200us25.6%,200–1000us25.3%; 우연대조약12.3%.
   시간과 양단 전하비에 함께 상관이 있다. 위치cm나 공간 분해능은 미교정.
5. 같은 G 정의로AmBe/Cf/Cs/Co60및실배경 재계산. source 단독측정에도 잔차가
   있어 순수neutron template/계수로 단정하지 않는다. PSD proxy도 입자ID아님.

전하 정의
G220: 각 채널 첫100samples baseline, peak정렬−20~+200ns 적분의 기하평균.
두 채널 양전하, 기존 mainquality220 통과. Pair G220 [2000,50000) ADC·sample.
단순합cut없음. G60과G220하한1k/4k민감도도 계산했다. Gate는 논문의 고정520ns와
다르며, 논문의 위치균일성 수치5.45%를 현재 자료에 그대로 적용하지 말 것.

MC를 실제로 확인함
MD-single-module/output/validation/tuned-mc-paper/20260914T142600+0900/
energy_results.json의lambda1.02 중앙Cs k_MC=33.69785±0.08441 PE/MeV.
physical_calibration=NOT_VALIDATED. 중앙 단색전자0.1–10MeV 곡선도 찾음.
현재0.6GdLS의 광학/gain 및 적분창 차이를 검증하지 않았으므로 MeV축으로 쓰지
않았다. MC_CALIBRATION_AUDIT.json과09_MC_reference는 이 확인의 근거다.

권장 슬라이드
실제 주행9.03min/88,292사건과총136.37h/80,238,462사건 →
03tag 뒤 지연신호 및04다중성 →02상관시간척도 →05공간민감 전하비상관 →
07선원대조 →06Gprompt-delayed구조(선택) → 결론:현장상관배경의 특성 측정.
안정성08은 보조1장; 작은RMS변화를 주 결론으로 강조하지 말 것.
09MC는 보충. 01G는 전하스펙트럼이며 MeV에너지스펙트럼이라고 부르지 말 것.

자료 범위/운용 해석
A/B 주 비교: 이동 직전A46파일·46.00h, 이동후정차B42파일·42.00h.
전체 통합값은 초기A49파일·48.223h와 주행1파일·9.03min도 포함한다.
주행 분류는 사용자 확인에 근거하며 GPS 판정은 아니다. 주행파일 다음B 취득까지
약995초 공백이 있어 이동 전후 무중단 취득은 주장하지 않는다. 관측 구간136.37h는
DAQ dead time 보정 live time이 아니다. 장소와 측정 시각의 효과는 분리되지 않았다.

IBD/순수neutron/특정방사성핵종/전자회로원인/절대flux/위치만의 효과는확정하지 않음.
물리 기원을 더 좁히려면 파형형태, source 및 반응모형/efficiency를 함께검증.
새 그림은PNG와vectorPDF, 모음PHYSICS_FIGURES.pdf. 모든수치/감도/검증은JSON.
'''
 (OUT/'CLAUDE_HANDOFF.txt').write_text(handoff,encoding='utf-8')
 print('Saved',OUT)
if __name__=='__main__':main()
