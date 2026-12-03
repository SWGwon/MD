#!/usr/bin/env python3
"""Standalone Korean HTML report, multipage PDF and reusable figure artifacts."""
import base64,csv,datetime,html,json,textwrap
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib import font_manager
from scipy.stats import pearsonr
from fit_components import model as component_model

OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability');KST=datetime.timezone(datetime.timedelta(hours=9))
FONT='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
font_manager.fontManager.addfont(FONT)
plt.rcParams.update({'font.family':font_manager.FontProperties(fname=FONT).get_name(),'font.size':10,'axes.unicode_minus':False,
                     'axes.spines.top':False,'axes.spines.right':False,'figure.dpi':110,'savefig.dpi':170})
COL={'run001':'#176B87','mod004':'#D97126','mod005':'#6953A2'}

def read(name):return list(csv.DictReader((OUT/name).open()))
def val(rows,k):return np.array([float(r[k]) for r in rows])
def date(t):return datetime.datetime.fromtimestamp(float(t),KST)
def stamp(t):return date(t).strftime('%m/%d %H:%M:%S')
def table(headers,rows):return '<table><tr>'+''.join('<th>'+html.escape(str(h))+'</th>' for h in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in row)+'</tr>' for row in rows)+'</table>'


def main():
    inventory=json.loads((OUT/'inventory.json').read_text());stats=json.loads((OUT/'time_statistics.json').read_text())
    fs=read('file_summary.csv');ts=read('time_300s.csv');minutes=read('time_60s.csv')
    sensitivity=json.loads((OUT/'sensitivity/summary.json').read_text());bg=json.loads((OUT/'ibd_framework/background.json').read_text())
    ibd=json.loads((OUT/'ibd_framework/result.json').read_text());reference=np.load(OUT/'source_comparison/histograms.npz')
    onoff=bg['backgrounds'][0];T=sum(r['metadata']['timing_summary']['elapsed_time_sec'] for r in inventory);N=sum(r['entries'] for r in inventory)
    outfig=OUT/'figures';outfig.mkdir(exist_ok=True);figures=[];pdf=PdfPages(OUT/'analysis_report.pdf')
    def save(fig,name,title):
        fig.savefig(outfig/f'{name}.png',bbox_inches='tight');fig.savefig(outfig/f'{name}.pdf',bbox_inches='tight');pdf.savefig(fig,bbox_inches='tight');plt.close(fig);figures.append((name,title))
    def decorate(ax):
        ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0,12],tz=KST));ax.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d\n%H:%M',tz=KST))
        ax.grid(alpha=.2)
        for i in [48,49]:ax.axvline(date(inventory[i]['metadata']['acquisition_start_unix_time']),color=COL[inventory[i]['group']],ls='--',lw=.8)
    def times(ax,key,rate=True):
        for g in COL:
            sub=[r for r in ts if r['group']==g];x=[date(float(r['start_unix'])+float(r['exposure_s'])/2) for r in sub]
            y=val(sub,key)/(val(sub,'exposure_s') if rate else 1)
            ax.plot(x,y,'.',ms=2.5,alpha=.5,color=COL[g],label=g)
            sub=[r for r in fs if r['group']==g];x=[date(float(r['start_unix'])+float(r['exposure_s'])/2) for r in sub]
            y=val(sub,key)/(val(sub,'exposure_s') if rate else 1)
            ax.plot(x,y,'o-',lw=1,ms=3,color=COL[g])
        decorate(ax)
    fig,axes=plt.subplots(4,1,figsize=(12,10),sharex=True)
    for ax,key,label in zip(axes,['all_n','clean_n','tagged_n','q0_4000_n'],['전체 기록률 [Hz]','품질 + 같은 기록 veto 제외 [Hz]','CH2 또는 CH3 ≥ 30 ADC [Hz]','품질·veto 제외, Q < 4,000 [Hz]']):
        times(ax,key);ax.set_ylabel(label)
    axes[0].legend(ncol=3,loc='upper right');axes[0].set_title('시간 변화 — 점: 5분, 연결한 큰 점: 파일 평균 (한국시간)',loc='left');axes[-1].set_xlabel('실제 관측 구간으로 정규화; DAQ live time은 미측정')
    fig.tight_layout();save(fig,'01_time_rates','전체·선별·veto·저전하 계수율')
    fig,axes=plt.subplots(4,1,figsize=(12,10),sharex=True)
    for ax,key,label in zip(axes,['common_baseline0_median','common_baseline1_median','rms0_median','rms1_median'],['CH0 baseline [ADC]','CH1 baseline [ADC]','CH0 baseline RMS [ADC]','CH1 baseline RMS [ADC]']):
        times(ax,key,False);ax.set_ylabel(label)
    axes[0].set_title('모든 주 검출기 파형 재계산 — 첫 100 samples baseline',loc='left');fig.tight_layout();save(fig,'02_waveform_stability','Baseline과 잡음의 시간 변화')
    fig,axes=plt.subplots(3,1,figsize=(12,8),sharex=True)
    for ax,key,label in zip(axes,['wave_charge_median','tail_clean_median','asymmetry_clean_median'],['전하 중앙값 [ADC·sample]','(Q220 − Q60) / Q220 중앙값','(Q0 − Q1) / (Q0 + Q1) 중앙값']):
        times(ax,key,False);ax.set_ylabel(label)
    axes[0].set_title('선별 사건 분포 변화 — 전하는 에너지 교정값이 아님',loc='left');fig.tight_layout();save(fig,'03_signal_shape','전하·파형 꼬리·채널 비대칭')
    fig,axes=plt.subplots(2,2,figsize=(12,8));dt=reference['dt_edges'];cent=(dt[:-1]+dt[1:])/2
    for ax,source in zip(axes[0],['AmBe_subtracted','Cf_subtracted']):
        for name,label,color in [(source,source.split('_')[0]+' − 무선원 배경','#D97126'),('truck_veto','truck2, 기록된 veto 적용','#176B87')]:
            y=reference[name+'_dt_net'];sel=(dt[:-1]>=5)&(dt[1:]<=100);norm=y[sel].sum()
            jac=np.eye(len(y))/norm-np.outer(y,sel.astype(float))/norm**2
            err=np.sqrt(np.maximum(np.diag(jac@reference[name+'_dt_cov']@jac.T),0))
            ax.errorbar(cent[sel],(y/norm)[sel],yerr=err[sel],fmt='.-',ms=3,lw=1,label=label,color=color)
        ax.set(xlim=(5,100),ylim=(-.02,.7),xlabel='시간차 [μs]',ylabel='5–100 μs 순성분 적분으로 정규화');ax.legend(fontsize=8);ax.grid(alpha=.2)
    for ax,key,label in [(axes[1,0],'q','뒤 사건 전하 [ADC·sample]'),(axes[1,1],'tail','뒤 사건 (Q220 − Q60) / Q220')]:
        edges=reference[key+'_edges']
        for name,caption,color in [('AmBe_subtracted','AmBe','#D97126'),('Cf_subtracted','Cf','#6953A2'),('truck_veto','truck2','#176B87')]:
            y=reference[name+'_'+key+'_net'];ax.stairs(y/y.sum(),edges,label=caption,color=color,lw=1.7)
        ax.axhline(0,color='gray',lw=.5);ax.set(xlabel=label,ylabel='순분포 / 적분');ax.legend();ax.grid(alpha=.2)
    axes[1,1].set_xlim(-.08,.2)
    fig.suptitle('0.6 GdLS 선원 대조 — 우연배경 차감, 고유 중성자·순수 IBD 표본이 아님')
    fig.tight_layout();save(fig,'04_neutron_references','AmBe·Cf 시간차·전하·파형 꼬리 대조')
    dh=np.load(OUT/'sensitivity/dt_histograms.npz');edges=dh['edges_ns']/1000;cent=(edges[:-1]+edges[1:])/2
    fig,axes=plt.subplots(2,2,figsize=(12,8))
    for ax,name in zip(axes[0],['native_benchmark','wave_matched']):
        h=dh[name];ax.stairs(h[0],edges,label='동시 시간창');ax.stairs(h[1:].mean(axis=0),edges,label='4개 shifted 대조 평균')
        ax.set(xlabel='시간차 [μs]',ylabel='사건쌍 / bin',title=name);ax.legend();ax.grid(alpha=.2)
    for name,label in [('wave_matched','5–100 μs, 파형·고립 선택'),('wave_shower1ms','큰 main 신호 포함 1 ms veto')]:
        h=dh[name];axes[1,0].stairs(h[0]-h[1:].mean(axis=0),edges,label=label)
    axes[1,0].set(xlim=(0,100),xlabel='시간차 [μs]',ylabel='동시 − shifted 평균');axes[1,0].legend(fontsize=8);axes[1,0].grid(alpha=.2)
    names=[r['profile'] for r in sensitivity];y=np.arange(len(names));ex=np.array([r['excess_hz'] for r in sensitivity]);se=np.array([r['se_blocks']/T for r in sensitivity])
    axes[1,1].errorbar(ex,y,xerr=se,fmt='o',color='#176B87');axes[1,1].set_yticks(y,names,fontsize=8);axes[1,1].set_xlabel('우연배경 차감 초과 [pairs/s], 통계 오차만');axes[1,1].grid(alpha=.2)
    fig.tight_layout();save(fig,'05_ibd_controls','IBD 탐색 시간창과 선택 민감도')
    perfile=read('sensitivity/per_file.csv');fig,axes=plt.subplots(2,1,figsize=(12,7),sharex=True)
    for ax,name in zip(axes,['native_benchmark','wave_matched']):
        sub=[r for r in perfile if r['profile']==name]
        x=[date(float(fs[int(r['file_index'])]['start_unix'])+float(r['elapsed_s'])/2) for r in sub];y=val(sub,'excess')/val(sub,'elapsed_s');se=np.sqrt(val(sub,'block_variance'))/val(sub,'elapsed_s')
        ax.errorbar(x,y,yerr=se,fmt='o',ms=3,label=name);ax.set_ylabel('초과 사건쌍 [Hz]');ax.legend();decorate(ax)
    fig.suptitle('상관 초과분의 시간 변화 — 같은 폭 shifted 대조 사용, 수용률 계통오차 미포함');fig.tight_layout();save(fig,'06_pair_time_stability','후보 초과분의 시간 변화')
    component_fits=json.loads((OUT/'source_comparison/component_fits.json').read_text())
    fig,axes=plt.subplots(1,2,figsize=(12,4.7));sel=(dt[:-1]>=5)&(dt[1:]<=100);x=np.array([dt[:-1][sel],dt[1:][sel]])
    for ax,name in zip(axes,['truck_all','truck_veto']):
        fit=next(r for r in component_fits if r['dataset']==name and r['fit_range_us']==[5,100]);b=np.array(fit['parameters'])
        y=reference[name+'_dt_net'][sel];err=np.sqrt(np.diag(reference[name+'_dt_cov'])[sel])
        ax.errorbar(cent[sel],y,yerr=err,fmt='.',color='#176B87',label='우연배경 차감');ax.plot(cent[sel],component_model(x,*b),color='#202D35',label='합계 모형')
        ax.plot(cent[sel],component_model(x,b[0],b[1],0,0),'--',color='#D97126',label='짧은 지수 성분');ax.plot(cent[sel],component_model(x,0,b[1],b[2],b[3]),':',color='#6953A2',label='완만한 성분 (가정)')
        ax.set(xlabel='시간차 [μs]',ylabel='모든 pair 초과 / s / 5 μs bin',title=f"{name}: τ={fit['tau_us']:.2f}±{fit['tau_se_us']:.2f} μs\nχ²/ndf={fit['chi2']:.1f}/{fit['ndof']}");ax.grid(alpha=.2);ax.legend(fontsize=8)
    fig.tight_layout();save(fig,'07_short_component','짧은 상관 성분의 탐색적 분리')
    start=inventory[0]['metadata']['acquisition_start_unix_time'];end=inventory[-1]['metadata']['acquisition_end_unix_time']
    phase=read('phase_tests.csv');best=min(phase,key=lambda r:float(r['p_poisson']))
    st=stats['metrics'];overall=N/T
    rows=[]
    for key,label in [('all','전체'),('clean','품질·동일 기록 veto 제외'),('tagged','기록된 veto tag'),('q0_4000','저전하 Q < 4,000')]:
        r=st[key];rows.append([label,f"{r['mean_hz']:.3f}",f"{r['file_rate_min_hz']:.3f}–{r['file_rate_max_hz']:.3f}",f"{r['amplitude_percent']:.2f}%"])
    noise=stats['noise'];s0=next(r for r in sensitivity if r['profile']=='wave_matched')
    body=f'''<h1>truck2 · 0.6 GdLS 분석</h1><p class="subtitle">2026-10-02 분석 · {stamp(start)}–{stamp(end)} KST · {len(inventory)}파일 · {N:,}사건 · {T/3600:.3f}시간</p>
<div class="finding"><b>시간 변화는 있다. 발전기 원인 여부는 미확인이다.</b><p>파일 평균 전체 기록률은 162.450–165.184 Hz로 약 1.67%의 최대–최소 차이를 보인다. 저전하·veto·baseline에도 서로 다른 변화가 있다. 발전기 ON/OFF 기록이 없어 가동·비가동 비교를 할 수 없다.</p>
<b>IBD는 확인되지 않았다. 우연배경을 넘는 상관 사건쌍은 존재한다.</b><p>파형 기반 강화 선택에서 {s0['on']:,}쌍, shifted 우연배경 평균 {s0['off_mean']:,.2f}쌍, 차이 {s0['excess']:,.2f} ± {s0['se_blocks']:.2f}쌍이다. 이 오차는 블록 통계 오차만이다. 중성자·뮤온·기기 배경 및 선택 수용률을 분리하지 못했으므로 차이를 IBD 수 또는 검출 유의도로 해석하지 않는다.</p></div>
<h2>1. 데이터와 시간축</h2><p>원본 ROOT는 수정하지 않았다. 최신 phys_tree cycle만 읽고, 전 파일 SHA256·embedded metadata/config hash, 36,643,703개 사건의 정수 TTT·EventID·trigger counter를 검증했다. 파일 내부 시간 역전·중복 timestamp·counter 누락은 0이다. 63개 파일의 두 주 검출기 파형을 모두 재추출하고 원래 60 ns charge와 전수 대조했다.</p>
<p>시간축은 metadata의 acquisition_start_unix_time + (TTT − first_TTT) × 8 ns이다. 벽시계 anchor는 초 단위이며 NTP 정확도는 검증하지 않았다. 파일마다 TTT가 재시작하므로 파일 간 IBD pairing은 금지했다. 일반 part 사이 약 17초 공백과 run 사이 공백은 분모에서 제외했다. 전체 벽시계 범위는 {(end-start)/3600:.3f}시간, 실제 기록 구간 합은 {T/3600:.3f}시간이다. DAQ busy/live-time scaler가 없어 dead time 보정은 하지 않았다. lost_events=0은 미기록 트리거가 없다는 뜻이 아니다.</p>
<p>구성 파일 hash와 trigger 조건은 모두 동일하다(주 채널 CH0 AND CH1, 15 mV, 1030 samples, 2 ns/sample). 다만 매 part 시작 시 자동 DC offset·threshold 보정 readback 값은 약간 달라진다. mod라는 이름의 물리적 변경 의미, HV·차폐·발전기 기록은 미확인이다.</p>
<h2>2. 시간 변화</h2>{table(['지표','평균 Hz (거의 1분 bin)','파일 평균 범위 Hz','24시간형 변동 진폭 / 평균'],rows)}
<p>5분·1분 시간표와 파일 평균을 모두 저장했다. 주 검출기 품질 조건은 양 채널 양의 전하, 비포화, 완전한 적분창, peak 차이 ≤20 ns이다. 표의 clean은 동일 기록의 CH2/3 ≥30 ADC만 제외하며, IBD의 전후 시간 veto와는 다르다. 전하 단위는 ADC·sample이고 MeV가 아니다. 파일 평균 범위에는 13.4분짜리 마지막 run001 part도 포함한다.</p>
<p>24시간형 항은 선형 추세와 run 그룹 offset을 함께 둔 탐색 회귀 결과다. 오차는 1시간 HAC로 평가했지만 자료가 약 2.7일뿐이라 일주기를 확정하지 않는다. 전체의 반진폭은 {st['all']['exploratory_24h_amplitude_hz']:.3f} ± {st['all']['amplitude_HAC_se_hz']:.3f} Hz, veto-tag의 반진폭은 {st['tagged']['exploratory_24h_amplitude_hz']:.3f} ± {st['tagged']['amplitude_HAC_se_hz']:.3f} Hz이다. 전체 변화 상당 부분이 veto-tag 변화와 함께 나타난다. 기압·온도·환경 배경 로그가 없어 원인을 정하지 않았다.</p>
<p>30분 전후 변화 스캔은 10개 계수 지표, 총 {stats['change_scan_trials']:,}회 비교를 함께 Bonferroni 보정했고 1분 차분으로 과산포를 보정했다. 모델 오차가 남는 탐색 결과다. 아래 시각을 발전기 로그와 대조할 수 있다. 파일 경계와 겹친 결과는 자동 보정·재시작 영향도 확인해야 한다.</p>'''
    scanrows=[]
    for r in stats['change_scan_top20'][:8]:
        near=min(abs(r['start_unix']-v['metadata']['acquisition_start_unix_time']) for v in inventory)
        scanrows.append([stamp(r['start_unix']),r['metric'],f"{r['delta_hz']:+.3f}",f"{r['p_bonferroni']:.4g}",'part 시작과 일치' if near<2 else f'가장 가까운 시작 {near/60:.1f}분'])
    body+=table(['KST','지표','전후 차이 Hz','보정 p (탐색)','파일 경계'],scanrows)
    body+=f'''<p>파형 첫 100 samples의 5분별 RMS 중앙값: CH0 {noise['rms0_median']['min']:.2f}–{noise['rms0_median']['max']:.2f} ADC, CH1 {noise['rms1_median']['min']:.2f}–{noise['rms1_median']['max']:.2f} ADC. CH0 baseline은 CH1보다 변동이 크다. 변화가 있는 것은 분명하지만 발전기와의 동시성은 확인되지 않았다. 9/30 19:00–20:00 mod004의 저전하율과 전하 중앙값도 별도 취급해야 한다.</p>
<p>50·60·100·120 Hz, 63파일, 전체·저전하·중간전하 3집단의 {len(phase)}개 위상 검정을 수행했다. 가장 작은 보정 전 p는 {float(best['p_poisson']):.4g}; 다중검정 후 유의한 주기는 없다. 정확히 해당 주파수에 대한 이상적 Poisson-null 검사이며 발전기 주파수 변동·비주기 잡음까지 배제하지 않는다.</p>
<h2>3. 기존 IBD 프레임워크 전체 실행</h2><p>기존 recorded_peak_or_isolated_exploratory 설정을 변경하지 않고 63파일에 실행했다. prompt [2,000,60,000), delayed [10,000,100,000) ADC·sample, Δt [5,200) μs, CH2 OR CH3 ≥30 ADC, veto 앞 20 / 뒤 200 μs, 앞뒤 200 μs main-like isolation과 공유 사건 배제를 적용했다. 이 설정은 DAY4의 탐색 기준이며 새 액체의 MeV 교정·검출효율로 검증된 값은 아니다.</p>
{table(['항목','결과'],[['관측 기하·rate 보정 비교의 on',f"{onoff['on_count']:,}"],['4개 shifted 대조 합계',f"{onoff['off_count']:,}"],['기하·singles 정규화 α',f"{onoff['alpha']:.8f}"],['우연배경 차감 상관 초과',f"{onoff['excess']:,.2f} ± {np.sqrt(onoff['variance']):.2f}"],['분석 노출 (기록된 veto 제외)',f"{bg['exposure']['analysis_exposure_s']:.3f} s"],['reverse 대조',f"{bg['backgrounds'][1]['off_count']:,}"],['muon-tagged 대조',f"{bg['backgrounds'][2]['off_count']:,}"],['post-muon 대조',f"{bg['backgrounds'][3]['off_count']:,}"]])}
<p>프레임워크는 1·2·5·10 ms shifted 대조, 반대 시간 순서, veto-tag 동반, tag 이후 대조를 동일 evaluator로 평가한다. 60초 블록 내 singles와 veto 기하로 α를 계산하고 2,000회 파일별 층화 공동 블록 bootstrap으로 통계 공분산을 반영했다. 이 오차에는 미검증 on/off isolation 수용률과 trigger dead time 계통오차가 없다. veto 채널은 main trigger가 난 기록에서만 읽혀 독립적인 연속 뮤온 이력이 아니다.</p>
<h2>4. 선원·파형 기반 추가 시도</h2><p>기존 0.6 GdLS의 AmBe·Cf·무선원 배경·Cs·Co60 캐시를 활용했다. truck2도 같은 첫 100 samples baseline, peak 전 20 / 후 40 ns의 Q60, 후 200 ns까지의 Q220를 전수 재계산했다. 선원 데이터의 짧은 기록 길이를 고려해 기존 2.08 μs 공통 holdoff를 적용했다. CH0/1 peak 일치와 비포화를 요구했다. 선원의 고계수율·배치·차폐·veto 관측 조건이 다르므로 절대 효율이나 완전한 IBD 템플릿으로 전용하지 않았다.</p>
<p>동일 주 채널 조건의 모든 pair Δt 분포에서 10–100 μs 초과 중 50–100 μs가 차지하는 비율은 AmBe(무선원 차감) 약 1.6%, Cf 약 3.6%, truck2 veto 후 약 41.2%다. 즉 truck2 초과의 대부분을 선원의 짧은 포획형 시간 성분 하나로 설명할 수 없다. 단일 지수 적합은 truck2에서 χ²/ndf≈935/16으로 실패했다. 그 적합의 τ≈68 μs를 포획 수명으로 보고하지 않는다. 전하·파형 꼬리 분포만으로도 입자 종류가 확정되지 않아 임의의 PSD 컷으로 순도를 만들지 않았다.</p>
<p>추가 선택은 모든 기록을 isolation 모집단으로 사용하고, prompt 4,000–60,000 / delayed 10,000–100,000 ADC·sample, Δt 5–100 μs, 같은 4개 shift로 시작했다. 모든 profile을 아래에 공개했으며 가장 유리한 결과를 IBD 발견으로 선택하지 않았다.</p>'''
    body+='<p>선원 대조의 Δt 그림은 양 사건 Q∈[4,000,100,000), Δt∈[2.08,200) μs인 모든 pair로 만들었다. 전하·꼬리 그림은 그중 prompt Q&lt;60,000, delayed Q≥10,000, Δt∈[5,100) μs를 쓴다. truck_veto는 기록된 CH2/3 tag 전 20 / 후 200 μs의 양 endpoint를 제외한다. 선원에는 같은 veto 관측 정보가 없으며, 이 그림에는 고립 조건을 적용하지 않았다. 정규화된 Δt 오차에는 분모와 분자의 공분산을 포함했다.</p>'
    cf=next(r for r in component_fits if r['dataset']=='truck_veto' and r['fit_range_us']==[5,100])
    body+=f'''<p><b>짧은 상관 성분도 남아 있다.</b> 긴 꼬리를 완만한 직선 성분으로 두고 5–100 μs를 ‘짧은 지수 + 완만한 성분’으로 적합하면, veto 후 τ={cf['tau_us']:.2f} ± {cf['tau_se_us']:.2f} μs, χ²/ndf={cf['chi2']:.1f}/{cf['ndof']}가 나온다. 짧은 모형 성분의 5–100 μs 적분은 {cf['short_component_5_100_hz']:.4f} ± {cf['short_component_5_100_se_hz']:.4f} pairs/s (블록 공분산 통계오차)다. 이는 몇 μs 규모의 성분이 있음을 보여주지만, 직선 배경 가정·선원과의 조건 차이·afterpulse/중성자 배경을 포함한 계통오차는 미정이다. 이 값을 포획 중성자 수 또는 IBD 수로 바꾸지 않는다. 10–100 및 5–150 μs 적합 결과도 component_fits.json에 공개했다.</p>'''
    body+=table(['선택','on','우연배경 평균','차이 ± 블록 통계오차','초과 Hz'],[[r['profile'],f"{r['on']:,}",f"{r['off_mean']:,.2f}",f"{r['excess']:,.2f} ± {r['se_blocks']:.2f}",f"{r['excess_hz']:.5f}"] for r in sensitivity])
    body+='''<p>wave_dt2us/10us/20us는 시간창 하한만, wave_delayed4k는 delayed 하한만, wave_veto123은 veto 높이만 바꾼다. wave_shower1ms는 veto 이후 창을 1 ms로 늘리고 주 채널 포화 또는 Q≥100,000도 tag로 넣는다. 강화 veto에서 초과가 단조 감소하지 않는 것은 shifted 대조의 veto·isolation 수용률이 같이 바뀌기 때문일 수 있다. 따라서 표의 같은 폭 차감값은 탐색 진단이며 검출효율 보정 후 물리 계수율이 아니다. native_benchmark의 63파일 on/off 정수 계수는 공식 프레임워크의 블록 대조와 전수 일치함을 별도로 검증한다.</p>
<p><b>현재 결론:</b> 시간상 연관된 사건은 분명히 존재하지만 IBD로 식별하지 못했다. 중성자와 연관된 성분이 일부 섞였을 가능성은 남으며, 우연배경 차감만으로 이를 IBD와 구분할 수 없다. 원자로 거리·가동/정지 대조, 해당 설치의 에너지 교정, 검증된 capture/PSD 효율, 연속 뮤온 정보가 없으므로 순수 IBD 수·유의도·flux 또는 절대 검출효율 상한을 제시하지 않는다. 이 한계는 IBD가 0개라는 의미도 아니다.</p>
<h2>5. 결과를 더 좁히는 데 필요한 기록</h2><p>우선 발전기 시작·정지 시각을 주면 저장된 1분·5분 표와 직접 맞춰 같은 시간대 전후를 비교할 수 있다. mod의 변경 사항, 검출기 온도·기압·HV·전원 변경 로그가 있으면 재시작 효과와 환경 변화를 분리할 수 있다. IBD는 원자로와의 거리/가동 상태, 차폐와 대응하는 무선원·원자로 OFF 자료가 핵심이다.</p>
<p>해석 참고: <a href="https://arxiv.org/abs/1509.05610">Nucifer Collaboration, PRD 93, 112006 (2016)</a>은 reactor ON/OFF 및 배경 평가를 이용한다. <a href="https://arxiv.org/abs/2109.06506">Chen et al., PRD 104, 092006 (2021)</a>은 중성자·감마 상관 배경이 IBD를 흉내낼 수 있음을 다룬다. 여기서 특정 배경 원인이 관측됐다는 증거로 사용하지 않았다.</p>
<h2>산출물과 재현</h2><p>analysis_report.pdf: 요약·그림 묶음. time_60s.csv / time_300s.csv / file_summary.csv: 시간표. sensitivity/candidate_controls.parquet: 파형 선택 후보와 대조 사건의 원본 파일·entry·정수 TTT·전하. ibd_framework/: 기존 GUI로 다시 열 수 있는 전체 결과·후보 목록·cutflow·배경 대조. manifest.json: 전 파일 SHA256과 metadata. verification.json: 전수 일치 검증. 재현 스크립트는 /home/sgwon/MD/analysis_code/truck2/time_stability/ 에 있다.</p>'''
    for name,title in figures:
        encoded=base64.b64encode((outfig/f'{name}.png').read_bytes()).decode();body+=f'<h2>{title}</h2><img alt="{title}" src="data:image/png;base64,{encoded}">'
    doc='<!doctype html><html lang="ko"><meta charset="utf-8"><title>truck2 분석</title><style>body{max-width:1100px;margin:40px auto;padding:0 24px;font:16px/1.75 sans-serif;color:#183642}h1,h2{line-height:1.3}h2{margin-top:38px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:9px;border-bottom:1px solid #d9e3e8;text-align:left}th{background:#edf4f7}.finding{background:#eef5f7;padding:24px;border-left:5px solid #176b87}.subtitle{color:#61717c}img{max-width:100%;height:auto}</style>'+body+'</html>'
    (OUT/'analysis_report.html').write_text(doc,encoding='utf-8')
    # A concise Korean summary page also makes the figure PDF self-contained.
    fig=plt.figure(figsize=(11.7,8.3));fig.text(.06,.93,'truck2 · 0.6 GdLS — 분석 결론',fontsize=22,weight='bold')
    paragraphs=[f'{stamp(start)}–{stamp(end)} KST | {N:,} events | {T/3600:.3f} h | 63 ROOT files',
        '1. 시간 변화는 확인된다. 전체 파일 평균은 162.450–165.184 Hz (최대–최소 약 1.67%).\n   발전기 ON/OFF 기록이 없어 원인은 정하지 못했다. 50/60/100/120 Hz 유의한 위상 신호는 없다.',
        '2. 저전하 변화 일부는 매시간 재시작 경계와 일치한다. CH0 baseline/RMS 변동도 존재한다.\n   실제 발전기 시간, mod 변경 내용, 온도·기압·HV 기록과 대조해야 한다.',
        f'3. 파형·고립 선택: on {s0["on"]:,}, shifted 평균 {s0["off_mean"]:,.2f}, 차이 {s0["excess"]:,.2f} ± {s0["se_blocks"]:.2f}.\n   상관 초과분이며 IBD 수·검출 유의도가 아니다. 오차는 블록 통계 오차만 포함한다.',
        '4. AmBe·Cf 대조를 사용했고, 시간창·전하·veto·큰 신호 이후 veto를 바꾸어 분석했다.\n   truck2 시간차 분포는 선원의 짧은 성분보다 긴 꼬리가 크다. IBD는 확인되지 않았다.',
        '방법: 전 파일 SHA256/시간/counter 검증, 전 사건 CH0/1 파형 재추출, 기존 IBD framework 전체 실행.\n   전하: ADC·sample, MeV 교정 없음. 기록 구간으로 정규화, DAQ live time 미측정.',
        '전체 조건·수치·검증·참고문헌: 같은 폴더 analysis_report.html\n   시간표 CSV, 원본 entry가 연결된 후보/대조 Parquet, GUI 재열기용 ibd_framework/ 제공.']
    y=.86
    for p in paragraphs:fig.text(.06,y,p,fontsize=11,va='top',linespacing=1.7);y-=.11
    pdf.savefig(fig);plt.close(fig);pdf.close()
    summary=dict(records=N,elapsed_s=T,mean_recorded_hz=overall,framework=onoff,waveform_profile=s0,
                 time_change=True,generator_causality='unidentified',ibd_identified=False,
                 report_html=str(OUT/'analysis_report.html'),report_pdf=str(OUT/'analysis_report.pdf'))
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
