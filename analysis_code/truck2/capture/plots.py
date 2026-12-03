import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm,TwoSlopeNorm
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib import font_manager
from common import *

def main():
 R=json.loads((OUT/'results.json').read_text());A=arrays(OUT/'aggregate.npz');M=arrays(OUT/'CAPTURE_MODEL.npz');C=json.loads((OUT/'GAMMA_PSD.json').read_text());GE=A['G_edges'];DT=A['DT_edges'];width=np.diff(DT);x=(DT[:-1]+DT[1:])/2
 near=((DT[:-1]>=100)&(DT[1:]<=379.2)).astype(float);fast=((DT[:-1]>=2.08)&(DT[1:]<=30)).astype(float);subtract=np.eye(len(x))-np.outer(width,near)/279.2
 font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc';font_manager.fontManager.addfont(font);plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.unicode_minus':False})
 palette={'Cf':'#76509b','AmBe':'#398849','field':'#176d89','off':'#d98b31'};figures=[];pdf=PdfPages(OUT/'CAPTURE_FIGURES.pdf')
 def finish(fig,name,title,caption,role='validation',tight=True):
  if tight:fig.tight_layout()
  fig.savefig(OUT/'figures'/(name+'.png'),dpi=190);fig.savefig(OUT/'figures'/(name+'.pdf'));pdf.savefig(fig);plt.close(fig);figures.append(dict(id=name,title=title,caption=caption,role=role,png='figures/'+name+'.png',pdf='figures/'+name+'.pdf'))
 def matrix(group,label='gamma_capture',kind='on'):return A[group+'__'+label+'_G2_'+kind]
 def nettime(group):
  k=group+'__gamma_capture';E=A[group+'__exposure_s'];y=A[k+'_dt']/E;cov=A[k+'_dt_cov']/E**2
  if group!='field':
   E2=A['background__exposure_s'];y-=A['background__gamma_capture_dt']/E2;cov+=A['background__gamma_capture_dt_cov']/E2**2
  return subtract@y,subtract@cov@subtract.T
 fig,axs=plt.subplots(1,2,figsize=(12.5,4.8))
 im=axs[0].pcolormesh(M['G_edges']/1000,M['P_edges'],M['likelihood'].T,cmap='viridis',vmin=0,vmax=5,rasterized=True);fig.colorbar(im,ax=axs[0],label='Capture-reference / background density')
 gx=(M['G_edges'][:-1]+M['G_edges'][1:])/2000;px=(M['P_edges'][:-1]+M['P_edges'][1:])/2;axs[0].contour(gx,px,M['likelihood'].T,levels=[float(M['threshold'])],colors='white',linewidths=1.4)
 for b in C['bands']:axs[0].plot([b['low']/1000,b['high']/1000],[b['mean95']]*2,'r-',lw=1);axs[0].plot([b['low']/1000,b['high']/1000],[b['mean01']]*2,'r-',lw=1)
 axs[0].set(xlabel='Delayed charge [10³ ADC sample]',ylabel='Mean channel P40',ylim=(-.06,.32),title='Delayed-only source score; no Δt input')
 for key,label,c in [('signal_density','Cf tagged-capture training shape',palette['Cf']),('background_density','Source-free gamma-like singles','#888888')]:axs[1].stairs(M[key].sum(1),M['G_edges']/1000,label=label,color=c,lw=1.5)
 axs[1].stairs((M['signal_density']*M['accepted']).sum(1),M['G_edges']/1000,label='Retained capture-template mass',color=palette['field'],fill=True,alpha=.25)
 axs[1].axvline(16,color='gray',ls=':',label='Previous delayed upper cut');axs[1].set(xlabel='Delayed charge [10³ ADC sample]',ylabel='Probability / 2000 ADC sample',ylim=(0,None),title='Old 2–16k window missed the enriched region');axs[1].legend(fontsize=8);axs[1].grid(alpha=.2)
 finish(fig,'01_source_selection','선원에서 고정한 delayed 포획 후보 기준','Cf 짝수30초 블록의 긴 꼬리 prompt 뒤 감마형 delayed에서 시간 대조와 무선원 배경을 차감해 참조 분포를 만들었다. Co60 짝수 블록으로 G2–50k의 감마형 PSD 범위를 정했다. 흰 선은 전하·PSD 우도비 문턱, 빨간 선은 감마형 범위다. 문턱은 평활한 참조 질량의 약50%를 남기며 배경 참조 약16.4%를 남긴다. 분류에 현장 자료·평가 사건의 Δt·prompt 전하는 사용하지 않았다. 확률/순도/IBD 효율을 뜻하지 않는다.')
 fig,axs=plt.subplots(1,2,figsize=(12,4.4))
 for ax,names,title in [(axs[0],['Cs','Co60','Ba133'],'Gamma-source null checks'),(axs[1],['AmBe','Cf'],'Independent neutron-source checks')]:
  vals=[R['profiles'][n]['gamma_capture'] for n in names];ax.errorbar(np.arange(len(names)),[v['background_subtracted_net_fast_Hz'] for v in vals],yerr=[v['background_subtracted_SE_Hz'] for v in vals],fmt='o',capsize=5,color=palette['field']);ax.axhline(0,color='gray',lw=1);ax.set_xticks(np.arange(len(names)),names);ax.set(xlim=(-.5,len(names)-.5),ylabel='Source − background excess [pairs/s]',title=title);ax.grid(alpha=.2)
 finish(fig,'02_source_validation','학습에 쓰지 않은 자료로 선택 검증','모든 표본에 동일한 gamma-like prompt→capture-like delayed 조건과2.08–30μs 창을 적용했다.100–379.2μs 대조를 폭 비율0.1로 차감하고 별도 무선원 배경도 차감했다. Cf·Co60·무선원은 홀수30초 블록만 사용했다. Cs·Co60·Ba는0과 양립하고 AmBe·Cf에는 초과가 남는다. 이는 선원에서 포획에 민감한 선택임을 지지하며 모든 현장 후보의 개별 정체를 확정하지 않는다.')
 fig,axs=plt.subplots(1,3,figsize=(15,4.6));maximum=matrix('field','time_only').max()
 for ax,profile,title in zip(axs,['time_only','gamma_gamma','gamma_capture'],['Time + quality + recorded veto','Gamma-like prompt AND delayed','Gamma prompt → capture-like delayed']):
  h=matrix('field',profile);im=ax.pcolormesh(GE/1000,GE/1000,np.ma.masked_less_equal(h.T,0),norm=LogNorm(vmin=1,vmax=maximum),cmap='viridis',rasterized=True);ax.set(xlim=(0,50),ylim=(0,50),xlabel='Prompt charge [10³ ADC sample]',ylabel='Delayed charge [10³ ADC sample]',title=title+'\n'+f'{int(h.sum()):,} pairs');fig.colorbar(im,ax=ax,shrink=.8)
 finish(fig,'03_selection_progression','단순 시간 선택에서 포획 후보 선택으로','세 패널은 같은2.08–30μs 창·관측 구간·veto·전하 범위·색 범위를 사용한다. 가운데는 감마형 PSD만 추가하고 오른쪽은 delayed의 선원 우도 기준을 추가했다. 낮은 전하 쌍이 사라진 부분은 선택 효과이다. 오른쪽에 생긴 띠 자체를 새로운 물리적 피크의 관측이라고 해석하지 않는다.')
 h=matrix('field');fig,ax=plt.subplots(figsize=(7.8,6.6));im=ax.pcolormesh(GE/1000,GE/1000,np.ma.masked_less_equal(h.T,0),norm=LogNorm(vmin=1,vmax=h.max()),cmap='viridis',rasterized=True);fig.colorbar(im,ax=ax,label='Pairs / (2000 ADC sample)²')
 ax.set(xlim=(0,50),ylim=(0,50),xlabel='Prompt charge [10³ ADC sample]',ylabel='Delayed charge [10³ ADC sample]',title=f'Gamma prompt → capture-like delayed\n{int(h.sum()):,} on-time candidate pairs')
 ax.axhline(16,color='gray',ls=':',lw=1);ax.text(.02,.015,'Source-trained delayed selection; 2.08 ≤ Δt < 30 μs\nCapture-sensitive candidates, background included',transform=ax.transAxes,fontsize=9,bbox=dict(facecolor='white',alpha=.94,edgecolor='none'))
 finish(fig,'04_prompt_delayed_2d','요청한 prompt charge 대 delayed charge 2D 히스토그램','prompt는 선원으로 정한 감마형 PSD, delayed는 감마형 PSD와 Cf 포획 참조 우도 기준을 함께 만족한다. G=√(Q0Q1),220ns 적분이며 전하합/MeV를 쓰지 않는다.점선16k 아래가 비는 것은 선원에서 고정한 cut의 결과이다. 기존 프레임워크의 시간 열거와 기록 veto를 재사용했다. 주 표본은 all ordered pairs로서 추가 all-record 고립 조건은 적용하지 않았다. 고립 표본은 별도 파일로 보존한다.','main')
 fig,axs=plt.subplots(1,3,figsize=(15,4.6));on=matrix('field');off=matrix('field',kind='near')*.1;net=on-off;vm=np.max(abs(net))
 for ax,yy,title,isnet in zip(axs,[on,off,net],['On-time','Near-time control × 0.1','Signed on − near control'],[False,False,True]):
  norm=TwoSlopeNorm(vmin=-vm,vcenter=0,vmax=vm) if isnet else LogNorm(vmin=1,vmax=on.max());im=ax.pcolormesh(GE/1000,GE/1000,yy.T if isnet else np.ma.masked_less_equal(yy.T,0),norm=norm,cmap='coolwarm' if isnet else 'viridis',rasterized=True);fig.colorbar(im,ax=ax,shrink=.8);ax.set(xlabel='Prompt charge [10³ ADC sample]',ylabel='Delayed charge [10³ ADC sample]',title=title)
 finish(fig,'05_2d_controls','포획 후보 2D의 시간 대조와 차감 결과','동일한 prompt/delayed 역할 조건에서100–379.2μs를 대조로 사용했다.2.08–30μs의 창 폭 비율은0.1이다.대조에도 선택 경계가 동일하게 나타나므로 띠의 존재만으로 포획을 판정하면 안 된다.음의 차감 bin을 보존했다.현장 대조에는 느린 상관 사건이 섞일 수 있어 잔여는 포획에 민감한 상관 초과이며 순수 중성자/IBD 수가 아니다.')
 fig,axs=plt.subplots(1,2,figsize=(13,4.7));k='field__gamma_capture';yy=A[k+'_dt'];cc=A[k+'_dt_cov'];baseline=near@yy/279.2
 for ax in axs:
  ax.stairs(yy/width,DT,color=palette['field'],label='Gamma → capture candidates');ax.errorbar(x,yy/width,yerr=np.sqrt(np.maximum(np.diag(cc),0))/width,fmt='.',ms=3,color=palette['field'],alpha=.6);ax.axhline(baseline,color=palette['off'],ls='--',label='Local 100–379.2 μs density');ax.set(xlabel='Prompt-to-delayed Δt [μs]',ylabel='Candidate pairs / μs');ax.grid(alpha=.2);ax.legend(fontsize=8)
 axs[0].set(xlim=(0,100),ylim=(0,None),title='Capture-candidate time spectrum: short interval');axs[1].set(xlim=(0,2000),yscale='log',title='Longer interval and correlated background')
 finish(fig,'06_capture_time_1d','요청한 capture-time 후보 1D 히스토그램','2D에 사용한 동일한 전하·PSD·veto 조건으로 Δt 창만2.08–2000μs까지 열었다.분류 점수에 Δt를 넣지 않았으므로 짧은 시간 구조를 분류기가 직접 강제하지 않는다.가변 bin 폭으로 나눈 쌍/μs를 표시하며 raw counts도NPZ/CSV에 보존한다.2.08μs 아래는 공통 기록창/holdoff 때문에 평가하지 않는다.단일 지수 수명을 강제하지 않았으며 순수 Gd capture lifetime 측정으로 부르지 않는다.','main')
 fig,axs=plt.subplots(1,2,figsize=(13,4.7))
 for name in ['Cf','AmBe','field']:
  y,cov=nettime(name);norm=fast@y;J=np.eye(len(y))/norm-np.outer(y,fast)/norm**2;covn=J@cov@J.T;shape=y/norm
  for ax in axs:
   ax.stairs(shape/width,DT,label=name+(' held-out' if name=='Cf' else ''),color=palette[name],lw=1.3)
  axs[0].errorbar(x,shape/width,yerr=np.sqrt(np.maximum(np.diag(covn),0))/width,fmt='.',color=palette[name],ms=3,alpha=.5)
 for ax in axs:ax.set(xlabel='Prompt-to-delayed Δt [μs]',ylabel='Normalized excess / μs');ax.axhline(0,color='gray',lw=.8);ax.legend(fontsize=9);ax.grid(alpha=.2)
 axs[0].set(xlim=(0,30),title='Compare the shape with neutron sources');axs[1].set(xlim=(30,200),title='Residual long-time structure')
 finish(fig,'07_time_source_comparison','선원과 현장의 시간 모양 비교','가까운 시간 대조를 차감하고 각 표본의2.08–30μs 적분을1로 맞췄다.선원에는 무선원 배경 차감도 적용했다.같은 면적이라는 사실은 정규화로 정한 것이므로 검증 대상은 시간 모양이다.오차는 같은 source/sideband 사건의 공분산과 정규화 상관을 포함한 블록 통계이다.현장 전체가 단일 순수 포획 성분이라는 가정은 하지 않는다.')
 fig,axs=plt.subplots(1,2,figsize=(12.5,4.8))
 for ax,name in zip(axs,['Cf','AmBe']):
  h=matrix(name);im=ax.pcolormesh(GE/1000,GE/1000,np.ma.masked_less_equal(h.T,0),norm=LogNorm(vmin=1,vmax=h.max()),cmap='viridis',rasterized=True);fig.colorbar(im,ax=ax,shrink=.8);ax.set(xlim=(0,50),ylim=(0,50),xlabel='Prompt charge [10³ ADC sample]',ylabel='Delayed charge [10³ ADC sample]',title=name+(' held-out' if name=='Cf' else ' independent')+f': {int(h.sum()):,} pairs')
 finish(fig,'08_source_prompt_delayed','독립 중성자 선원의 동일한 prompt–delayed 선택','현장과 동일한 전하·PSD·우도·2.08–30μs 조건이다.단,선원에는 veto채널이 기록되지 않아 현장 기록 veto를 적용할 수 없다.기록창은2.08μs holdoff로 맞췄으나 절대효율 동등성을 주장하지 않는다.좁은 delayed 피크가 아니라 넓은 분포가 나타난다는 사실도 실측 선원 결과이다.')
 # Remove only the delayed capture-score condition; retain gamma PSD, QC,
 # veto, the original G range and the original short timing window.
 before=matrix('field','gamma_gamma');after=matrix('field','gamma_capture')
 assert np.all(after<=before)
 assert int(before.sum())==R['profiles']['field']['gamma_gamma']['on_fast']
 assert int(after.sum())==R['profiles']['field']['gamma_capture']['on_fast']
 norm=LogNorm(vmin=1,vmax=max(before.max(),after.max()))
 def charge_panel(ax,h,title):
  im=ax.pcolormesh(GE/1000,GE/1000,np.ma.masked_less_equal(h.T,0),norm=norm,cmap='viridis',rasterized=True)
  ax.set(xlim=(0,50),ylim=(0,50),xlabel='Prompt charge [10³ ADC sample]',ylabel='Delayed charge [10³ ADC sample]',title=title+f'\n{int(h.sum()):,} on-time pairs')
  ax.text(.02,.015,'Gamma PSD retained; 2.08 ≤ Δt < 30 μs',transform=ax.transAxes,fontsize=9,bbox=dict(facecolor='white',alpha=.94,edgecolor='none'))
  return im
 fig,ax=plt.subplots(figsize=(7.8,6.6));im=charge_panel(ax,before,'Before delayed capture-score cut');fig.colorbar(im,ax=ax,label='Pairs / (2000 ADC sample)²')
 finish(fig,'09_prompt_delayed_before_capture_cut','delayed 포획 점수 cut 적용 전 2D','delayed의 포획 참조 우도 조건만 제거했다. 양끝 감마형 PSD·waveform QC·기록 veto·2.08–30μs 시간창과 기본G2–50k 범위는 유지한다. 기존과 같은184파일의206,161쌍이다. 기본2k 하한 아래까지 복원한 완전 무선택 그림은 아니다.','main')
 fig,axs=plt.subplots(1,2,figsize=(13.4,6.1),layout='constrained')
 for ax,h,title in zip(axs,[before,after],['Before delayed capture-score cut','After delayed capture-score cut']):im=charge_panel(ax,h,title)
 fig.colorbar(im,ax=axs,label='Pairs / (2000 ADC sample)²',shrink=.85)
 finish(fig,'10_prompt_delayed_before_after','동일한 색 범위로 비교한 cut 전후','왼쪽206,161쌍, 오른쪽82,805쌍. 양쪽 bin·축·색 눈금이 동일하다. 제외된123,356쌍 중120,260쌍은 delayed G<16k에 있고3,096쌍은 그 위 영역에 있다. 이 cut은 전하와PSD의 결합 점수이므로 단순한 수평선 절단과 완전히 같지는 않다.',tight=False)
 np.savez_compressed(OUT/'before_capture_cut_histograms.npz',G_edges=GE,before=before,after=after,removed=before-after)
 save(OUT/'before_capture_cut_check.json',dict(before_pairs=int(before.sum()),after_pairs=int(after.sum()),removed_pairs=int((before-after).sum()),before_below_delayed_16k=int(before[:,GE[1:]<=16000].sum()),after_below_delayed_16k=int(after[:,GE[1:]<=16000].sum()),only_removed_condition='delayed capture-reference likelihood threshold',unchanged_conditions='Gamma-like PSD on both ends, common QC, recorded veto, 2.08–30 us, G 2–50k, same 184-file snapshot',same_binning_and_color_scale=True,all_after_bins_are_subset_of_before=True))
 pdf.close();save(OUT/'figure_manifest.json',figures)
 # Export exact bin-integrated counts and covariance for independent plotting.
 import csv
 with (OUT/'capture_time_histogram.csv').open('w',newline='',encoding='utf-8-sig') as f:
  wr=csv.writer(f);wr.writerow(['dt_low_us','dt_high_us','field_raw_pairs','field_block_SE','local_control_expected','signed_residual'])
  for lo,hi,v,se in zip(DT[:-1],DT[1:],yy,np.sqrt(np.maximum(np.diag(cc),0))):wr.writerow([lo,hi,v,se,baseline*(hi-lo),v-baseline*(hi-lo)])

if __name__=='__main__':main()
