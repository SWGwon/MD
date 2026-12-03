#!/usr/bin/env python3
"""Separate acquisition-age response from campaign-time variation; immutable inputs."""
import base64, csv, datetime, hashlib, html, json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib import font_manager

OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability')
DEST=OUT/'temporal_followup'; DEST.mkdir(exist_ok=True)
KST=datetime.timezone(datetime.timedelta(hours=9))

def read(p):
    return list(csv.DictReader(p.open()))

def stamp(t):
    return datetime.datetime.fromtimestamp(float(t),KST).strftime('%m/%d %H:%M')

def writecsv(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def main():
    inv=json.loads((OUT/'inventory.json').read_text())
    ts=read(OUT/'time_300s.csv'); veto=read(OUT/'muon_stability/time_300s.csv')
    fs=read(OUT/'file_summary.csv'); vf=read(OUT/'muon_stability/file_summary.csv')
    assert len(ts)==len(veto) and len(fs)==len(vf)==len(inv)==63
    for a,b in zip(ts,veto):
        assert a['file']==b['file'] and float(a['start_unix'])==float(b['start_unix'])
        assert int(a['tagged_n'])==int(b['or30'])
    regular=[i for i,r in enumerate(inv) if r['group']!='mod004' and r['metadata']['timing_summary']['elapsed_time_sec']>3500]
    rows=[]
    for i in regular:
        a=[r for r in ts if int(r['file_index'])==i]
        b=[r for r in veto if int(r['file_index'])==i]
        assert len(a)==len(b)==12
        for j,(s,v) in enumerate(zip(a,b)):
            row=dict(file_index=i,group=inv[i]['group'],age_bin=j,start_unix=float(s['start_unix']),exposure_s=float(s['exposure_s']))
            for k in ['all_n','clean_n','short_gap_n','q0_4000_n','q4000_10000_n']:
                row[k]=float(s[k])/row['exposure_s']
            for k in ['or30','or300','timed_or30','low_only','untimed_only30']:
                row[k]=float(v[k])/row['exposure_s']
            for k in ['rms0_median','rms1_median','common_baseline0_median','common_baseline1_median']:
                row[k]=float(s[k])
            rows.append(row)
    assert len(rows)==732
    u=np.array([r['start_unix']+r['exposure_s']/2 for r in rows])
    hour=(u-u[0])/3600; clock=(u/3600+9)%24
    ages=np.array([r['age_bin'] for r in rows])
    # Sum-to-zero age effects: last age bin is minus the sum of the others.
    age_design=np.column_stack([(ages==j).astype(float)-(ages==11) for j in range(11)])
    X=np.column_stack([np.ones(len(rows)),hour-hour.mean(),np.sin(2*np.pi*clock/24),np.cos(2*np.pi*clock/24),
        [r['group']=='mod005' for r in rows],age_design])
    assert np.linalg.matrix_rank(X)==X.shape[1]
    fits={};age_summary={};age_curves={};corrected={}
    keys=['all_n','clean_n','short_gap_n','q0_4000_n','q4000_10000_n','or30','or300','timed_or30','low_only','untimed_only30','rms0_median','rms1_median','common_baseline0_median','common_baseline1_median']
    for key in keys:
        y=np.array([r[key] for r in rows]);b=np.linalg.lstsq(X,y,rcond=None)[0];e=y-X@b
        bread=np.linalg.inv(X.T@X); score=X*e[:,None]; meat=score.T@score
        # Bartlett covariance using actual wall-clock separations, maximum one hour.
        for lag in range(1,13):
            w=np.maximum(0,1-(u[lag:]-u[:-lag])/3600)
            cross=(score[lag:]*w[:,None]).T@score[:-lag];meat+=cross+cross.T
        cov=bread@meat@bread; amp=float(np.hypot(b[2],b[3]));g=b[2:4]/max(amp,1e-20)
        se=float(np.sqrt(max(0,g@cov[2:4,2:4]@g)))
        age_effect=np.r_[b[5:],-np.sum(b[5:])]
        corrected[key]=y-age_effect[ages]
        a=y.reshape(61,12); d=a[:,-1]-a[:,0]
        age_summary[key]=dict(first5_mean=float(a[:,0].mean()),last5_mean=float(a[:,-1].mean()),paired_mean_change=float(d.mean()),paired_SE=float(d.std(ddof=1)/np.sqrt(61)),adjusted_last_minus_first=float(age_effect[-1]-age_effect[0]))
        age_curves[key]=dict(mean=a.mean(axis=0).tolist(),sem=(a.std(axis=0,ddof=1)/np.sqrt(61)).tolist())
        fits[key]=dict(mean=float(y.mean()),amplitude=amp,HAC_se=se,amplitude_percent=100*amp/y.mean(),amplitude_se_percent=100*se/y.mean(),peak_hour_KST=float(np.arctan2(b[2],b[3])*24/(2*np.pi)%24),linear_per_hour=float(b[1]),mod005_offset=float(b[4]),age_effect=age_effect.tolist())
    hourly=[]
    for i,(r,a,b) in enumerate(zip(inv,fs,vf)):
        item=dict(file=r['file'],file_index=i,group=r['group'],start_unix=float(a['start_unix']),exposure_s=float(a['exposure_s']))
        for c in range(4):
            item[f'channel{c}_max_temperature_c']=r['metadata']['runtime_counters']['max_temperature_c'][c]
            item[f'channel{c}_offset_dac']=r['metadata']['channels'][c]['final_dc_offset_dac']
        for k in ['all_n','clean_n','short_gap_n','q0_4000_n']:
            item[k]=float(a[k])/item['exposure_s']
        for k in ['or30','or300','low_only','untimed_only30']:
            item[k]=float(b[k])/item['exposure_s']
        for k in ['rms0_median','rms1_median']:
            item[k]=float(a[k])
        hourly.append(item)
    writecsv(DEST/'hourly_metadata_and_rates.csv',hourly)
    corrs={}
    for group in ['run001','mod005']:
        hh=[r for r in hourly if r['group']==group and r['exposure_s']>3500]
        temp=np.array([r['channel0_max_temperature_c'] for r in hh]);one={}
        for key in ['rms0_median','rms1_median','all_n','or30','or300','low_only','untimed_only30']:
            y=np.array([r[key] for r in hh]);coef=np.polyfit(temp,y,1)
            one[key]=dict(n=len(hh),pearson_r=float(np.corrcoef(temp,y)[0,1]),first_difference_r=float(np.corrcoef(np.diff(temp),np.diff(y))[0,1]),slope_per_C=float(coef[0]))
        corrs[group]=one
    raw=read(OUT/'baseline_diagnostic/raw_waveform_checks.csv'); raw_changes=[]
    for s in raw:
        if int(s['age_min'])!=0: continue
        end=next(t for t in raw if t['file']==s['file'] and t['channel']==s['channel'] and int(t['age_min'])==55)
        raw_changes.append(dict(file=s['file'],channel=int(s['channel']),baseline_first=float(s['mean_0']),baseline_last=float(end['mean_0']),rms_first=float(s['rms_0']),rms_last=float(end['rms_0'])))
    writecsv(DEST/'raw_channel_start_end.csv',raw_changes)
    summary=dict(regular_files=61,regular_5min_bins=732,temperature_metadata='Per-run maximum ADC/channel temperature code in degrees C, NOT truck air temperature or within-run history',temperature_range_CH0=[min(r['channel0_max_temperature_c'] for r in hourly),max(r['channel0_max_temperature_c'] for r in hourly)],CH0_CH1_temperature_maxima_identical=all(r['channel0_max_temperature_c']==r['channel1_max_temperature_c'] for r in hourly),age_adjusted_fits=fits,paired_age_changes=age_summary,temperature_correlations=corrs,caveats=['24 h assumed, not an established period; only 2.7 days.', '61 regular full files used for simultaneous calendar and run-age model; mod004 and short part48 reported separately.', 'Counts are recorded rate, not dead-time-corrected physical flux.', 'Temperature maxima and correlations do not identify a causal mechanism.','Per-file medians are not interchangeable with means of 5-minute medians.'])
    (DEST/'summary.json').write_text(json.dumps(summary,indent=2))
    font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'; font_manager.fontManager.addfont(font)
    plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'axes.unicode_minus':False,'axes.spines.top':False,'axes.spines.right':False})
    fig,axs=plt.subplots(6,1,figsize=(12,14),sharex=True)
    for group,col in [('run001','#176b87'),('mod004','#c94242'),('mod005','#b16b21')]:
        hh=[r for r in hourly if r['group']==group and r['exposure_s']>3500]
        xx=[datetime.datetime.fromtimestamp(r['start_unix']+r['exposure_s']/2,KST) for r in hh]
        for ax,key in [(axs[0],'channel0_max_temperature_c'),(axs[1],'rms1_median'),(axs[2],'all_n'),(axs[4],'short_gap_n')]:
            ax.plot(xx,[r[key] for r in hh],'o-',color=col,ms=3,label=group)
    full=[r for r in hourly if r['exposure_s']>3500]
    for key,col,label in [('or30','#c94242','기존 veto ≥30 ADC'),('or300','#176b87','veto ≥300 ADC')]:
        mean=sum(r[key]*r['exposure_s'] for r in full)/sum(r['exposure_s'] for r in full)
        for group in ['run001','mod004','mod005']:
            hh=[r for r in full if r['group']==group]
            xx=[datetime.datetime.fromtimestamp(r['start_unix']+r['exposure_s']/2,KST) for r in hh]
            axs[3].plot(xx,[100*(r[key]/mean-1) for r in hh],'o-',ms=3,color=col,label=label if group=='run001' else None)
    for ax,lab in zip(axs,['CH0/CH1 최고 온도 [°C]\n각 run에 기록된 최대값','CH1 RMS [ADC]\n파일 중앙값','전체 기록률 [Hz]','veto-tag 평균 대비 [%]','직전 기록과 <5 μs [Hz]']):
        ax.set_ylabel(lab);ax.grid(alpha=.2)
    for group,col in [('run001','#176b87'),('mod005','#b16b21')]:
        for key,style,label in [('rms0_median','o-','CH0'),('rms1_median','s--','CH1')]:
            xx=[];yy=[]
            for i in regular:
                if inv[i]['group']!=group: continue
                mask=np.array([r['file_index']==i for r in rows])
                xx.append(datetime.datetime.fromtimestamp(u[mask].mean(),KST))
                yy.append(float(corrected[key][mask].mean()-fits[key]['mean']))
            axs[5].plot(xx,yy,style,ms=3,color=col,label=f'{group} {label}')
    axs[5].set_ylabel('run 경과시간 효과 제거 후\nRMS의 전체 평균 대비 [ADC]')
    axs[5].axhline(0,color='gray',lw=.6);axs[5].grid(alpha=.2);axs[5].legend(ncol=4,fontsize=8)
    axs[0].legend(ncol=3);axs[3].legend(ncol=2,fontsize=9)
    axs[-1].xaxis.set_major_locator(mdates.HourLocator(byhour=[0,12],tz=KST));axs[-1].xaxis.set_major_formatter(mdates.DateFormatter('%m/%d\n%H:%M',tz=KST))
    axs[-1].set_xlabel('한국시간 — 점은 1시간 파일 요약, 짧은 part48 제외')
    fig.suptitle('측정 전체 시간에 따른 변화 — 매 run 시작 효과와 구분\n온도는 digitizer 내부 최고값이며 트럭 실내 온도가 아님')
    fig.tight_layout();fig.savefig(DEST/'calendar_time.png',dpi=170);fig.savefig(DEST/'calendar_time.pdf');plt.close(fig)
    fig,axs=plt.subplots(2,2,figsize=(12,8));age=np.arange(12)*5+2.5
    for ch,col in [(0,'#176b87'),(1,'#d97126')]:
        for ax,key in [(axs[0,0],f'common_baseline{ch}_median'),(axs[0,1],f'rms{ch}_median')]:
            mean=np.array(age_curves[key]['mean']);ax.plot(age,mean-mean[0],'-o',color=col,label=f'CH{ch}')
    axs[0,0].set_ylabel('시작 5분 대비 baseline 변화 [ADC]');axs[0,1].set_ylabel('시작 5분 대비 RMS 변화 [ADC]')
    for ax in axs[0]:ax.set_xlabel('각 run 시작 후 [분]');ax.legend();ax.grid(alpha=.2)
    key='q0_4000_n';axs[1,0].errorbar(age,age_curves[key]['mean'],yerr=age_curves[key]['sem'],fmt='o-',color='#176b87',capsize=3)
    axs[1,0].set(xlabel='각 run 시작 후 [분]',ylabel='clean, Q <4,000 ADC·sample [Hz]',title='저전하 기록률도 run 안에서 증가 (61파일 평균 ±SEM)');axs[1,0].grid(alpha=.2)
    for group,col in [('run001','#176b87'),('mod005','#b16b21')]:
        hh=[r for r in hourly if r['group']==group and r['exposure_s']>3500]
        axs[1,1].scatter([r['channel0_max_temperature_c'] for r in hh],[r['rms1_median'] for r in hh],s=25,color=col,label=f"{group}: r={corrs[group]['rms1_median']['pearson_r']:.2f}")
    axs[1,1].set(xlabel='run 최고 채널 온도 [°C]',ylabel='CH1 RMS, 파일 중앙값 [ADC]',title='CH1은 매 run 변화가 작지만, 느린 온도 변화와 동반');axs[1,1].legend();axs[1,1].grid(alpha=.2)
    fig.tight_layout();fig.savefig(DEST/'restart_and_temperature.png',dpi=170);fig.savefig(DEST/'restart_and_temperature.pdf');plt.close(fig)
    def table(headers,data):
        return '<table><tr>'+''.join('<th>'+html.escape(h)+'</th>' for h in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in r)+'</tr>' for r in data)+'</table>'
    text='''<h1>CH0만 왜 달라지는가, 그리고 별도로 남는 시간 변화</h1>
<p>2026-10-02 · 영광 한빛 인근, 실외 트럭 내부. 09/28 18:37–10/01 10:52 KST.</p>
<p><b>CH0는 run 시작 후 baseline이 낮아지고 RMS가 증가한다. CH1에는 같은 크기의 재시작 패턴이 없지만, CH1도 전체 시간에 따라 변한다.</b> 특히 파일에 남아 있는 채널 최고 온도와 CH1 RMS가 함께 변한다. 이전 설명의 “CH1은 거의 일정”은 run 내부 반복 효과에 한정해야 한다.</p>
<h2>채널 차이: 확인한 것과 아직 모르는 것</h2>
<p>주 검출기 두 채널 모두 2 Vpp, 90% baseline target, 음극성, 15 mV trigger로 설정됐다. CH0만 다른 명목 설정을 사용한 것은 아니다. 각 채널 DC offset DAC의 최종 값은 독립 보정 결과이며, 서로 다른 값이라는 사실만으로 오류라고 판단할 수 없다. 로컬 DAQ에서는 매 시작 시 board reset → offset 초기값 설정 → baseline 보정 → threshold 설정을 수행한다. 3초 대기와 2 ADC 단기 안정성 검사는 약 15분 시정수의 느린 이동이 없다는 보장이 아니다. CH0 baseline의 반복 하락은 61파일에서 약 13 ADC, RMS 상승은 약 0.52 ADC다.</p>
<p>채널별 reset/offset 응답, digitizer 입력 회로와 연결된 PMT/HV·케이블의 응답 차이를 우선 후보로 본다. 아직 특정 부품을 진단한 결과는 아니다. 온도 최고값은 CH0와 CH1이 모든 파일에서 같지만, 채널별 감도 차이나 run 내부 온도 이력은 알 수 없다. “CH0만 온도가 올라서 그렇다”는 설명은 현재 기록으로 뒷받침되지 않는다. 제조사는 채널별 DC offset 조정을 명시한다(<a href="https://caen.it/products/dt5730-dt5730s/">CAEN 제품 사양</a>). 해당 장비의 특정 고장이나 회로 시정수를 이 사양에서 추론하지 않았다.</p>
<p><b>전체 4채널 중 CH0에만 생긴다는 뜻은 아니다.</b> 원파형 6파일 표본에서 CH2 RMS도 시작부터 55분까지 증가했다. 예를 들어 part01은 2.65→3.98 ADC다. CH2 baseline 방향과 CH0는 다르므로 동일 원인이라고 단정하지 않는다. CH3는 이 표본에서 잡음 수준 자체가 약 8 ADC다. 이것은 전체 사건의 채널 순도나 원인 분해를 대체하지 않는다.</p>
<h2>run 시작 효과를 함께 모형화한 느린 변화</h2>
<p>61개 완전한 일반 파일의 732개 5분 구간에 12개 run 경과시간 구간 효과, 선형 시간 추세, run 그룹 차이, 가정한 24시간 sin/cos를 동시에 적합했다. mod004와 짧은 part48은 공통모형에서 제외하되 전체 결과와 그림에는 별도로 표시한다(그림은 짧은 part48 제외). 오차는 실제 시각 간격을 이용한 1시간 Bartlett HAC다. 24시간 주기가 확정됐다는 뜻이 아니며, 반진폭은 평균에서 꼭대기까지의 크기다.</p>'''
    data=[]
    for key,label in [('all_n','전체 기록률'),('clean_n','기존 clean 선택'),('or30','기존 veto ≥30 ADC'),('or300','veto ≥300 ADC'),('timed_or30','veto ≥30 ADC, main ±100 ns'),('low_only','veto 30–300 ADC'),('short_gap_n','직전 기록과 <5 μs')]:
        r=fits[key];data.append([label,f"{r['mean']:.3f} Hz",f"{r['amplitude_percent']:.2f} ± {r['amplitude_se_percent']:.2f}%",f"{r['peak_hour_KST']:.1f}시"])
    text+=table(['지표','평균','24시간형 상대 반진폭','적합상 최대 시각 (KST)'],data)
    noise_data=[]
    for key,label in [('rms0_median','CH0 RMS'),('rms1_median','CH1 RMS'),('common_baseline0_median','CH0 baseline'),('common_baseline1_median','CH1 baseline')]:
        r=fits[key];noise_data.append([label,f"{r['amplitude']:.3f} ± {r['HAC_se']:.3f} ADC",f"{r['peak_hour_KST']:.1f}시"])
    text+=table(['잡음/기준선 지표','run 경과시간 효과와 분리한 24시간형 반진폭','적합상 최대 시각'],noise_data)
    text+='<p>CH0에도 run 경과시간 효과를 제거한 뒤 작은 느린 RMS 변화가 남는다(반진폭 약 0.025 ADC). 매 run 반복되는 약 0.52 ADC 상승보다 훨씬 작다. CH1 baseline의 일중 항은 오차보다 작아 최대 시각에 의미를 부여할 수 없다. 전체 측정 시각 그림의 맨 아래 패널은 run 경과시간 항만 제거한 것으로, run 그룹 차이와 장기 추세는 남겨 두었다.</p>'
    text+='''<p>전체 기록률은 오후에 높고 새벽에 낮아지는 완만한 모양이다. 시간당 값의 범위는 162.45–165.18 Hz다. 기존 veto-tag는 41.47–43.53 Hz이지만, 문턱을 높이거나 main과 시간 일치를 요구하면 큰 일중 변화가 줄어든다. 강한 tag에서도 작은 변화는 남는다. 이들은 main AND trigger에서 읽힌 조건부 tag이며 독립적 뮤온 flux가 아니다. run 경과시간 효과를 포함해도 이 큰 방향은 유지된다.</p>
<h2>새로 활용한 온도 기록</h2>
<p>metadata runtime_counters.max_temperature_c는 각 run 동안 digitizer에서 읽은 채널 온도의 최대값이다. CH0/CH1은 61–73°C 범위였다. 트럭 실내 공기 온도, PMT 온도, run 내부 온도 시계열은 아니다. 실외 트럭의 온도 영향을 직접 측정했다고 부를 수는 없다.</p>'''
    data=[]
    for key,label in [('rms1_median','CH1 RMS'),('rms0_median','CH0 RMS'),('all_n','전체 기록률'),('low_only','약한 veto 30–300 ADC'),('untimed_only30','시간 불일치 veto ≥30 ADC')]:
        data.append([label,f"{corrs['run001'][key]['pearson_r']:.3f}",f"{corrs['run001'][key]['first_difference_r']:.3f}",f"{corrs['mod005'][key]['pearson_r']:.3f}"])
    text+=table(['최고 온도와 비교한 지표','run001 47파일 r','run001 연속파일 차분 r','mod005 14파일 r'],data)
    text+='''<p>CH1 RMS는 run001 파일 중앙값 기준 약 2.858–2.897 ADC이며 온도와 r≈0.95로 동반 변한다. mod005에서는 2.837–2.851 ADC로 전체 수준이 낮아지고 그 안에서도 양의 온도 상관이 있다. run 그룹 경계와 낮/밤 조건이 섞여 있으므로 그룹 간 수준 차이를 특정 조작의 결과로 해석하지 않았다. 원래 run001에서 약한 veto와 전체 기록률도 온도와 동반하지만 mod005에서는 관계가 약해지거나 달라진다. 공통 시간 추세, 검출 효율, 대기 효과가 섞일 수 있어 상관계수를 인과 효과나 온도 보정 계수로 사용하지 않았다.</p>
<h2>저전하율과 짧은 사건 간격</h2>'''
    low=age_summary['q0_4000_n']
    text+=f'''<p>기존 clean 선택의 Q&lt;4,000 ADC·sample 기록률은 시작 5분 평균 {low['first5_mean']:.2f}→마지막 5분 {low['last5_mean']:.2f} Hz로 증가했다. 파일별 차이의 평균은 +{low['paired_mean_change']:.3f} Hz, SEM {low['paired_SE']:.3f} Hz다. 즉 저전하 변화의 일부는 CH0와 함께 매 run 반복된다. baseline 하락이 고정 threshold에 대한 유효 pulse 문턱을 바꿀 수 있지만, 이 상관만으로 trigger 효율 변화와 전하 분포 이동을 분리하지 못한다. 첫 보고서의 run-age 미보정 30분 변화 탐색 결과를 발전기 ON/OFF의 증거로 사용하면 안 된다.</p>'''
    text+='''<p>직전 기록과 5 μs 미만으로 떨어진 사건은 시간당 약 1.49–1.83 Hz로 변하고, mod004에서 높다. 이것은 DAQ가 기록한 짧은 간격 사건의 지표로서 neutron capture나 IBD 개수가 아니다. IBD 후보의 상관 초과를 신호라고 확정하지 않는 기존 결론은 그대로다.</p>
<h2>발전기와 원인 판별</h2>
<p>현재 확인된 것은 (1) 반복되는 채널 응답, (2) 낮/밤 형태의 느린 변화, (3) 일부 run 그룹에서의 수준 차이다. 발전기 가동 시각이 없어 특정 구간을 발전기 효과라고 연결할 수 없다. 기존 고정 50/60/100/120 Hz 위상 검사에서는 다중 비교 후 뚜렷한 성분을 찾지 못했지만, 이것은 발전기 영향 전체를 배제하는 검사가 아니다.</p>
<p>원인을 구분하는 직접적인 대조는 acquisition/reset 없이 파일만 나누어 재시작 곡선이 사라지는지 보는 것, 그리고 CH0/CH1 신호 입력을 교환해 현상이 입력 신호를 따라가는지 digitizer 채널에 남는지 보는 것이다. 데이터 취득 설정이나 하드웨어는 변경하지 않았다.</p>'''
    for name,title in [('calendar_time.png','전체 측정 시각에 따른 변화'),('restart_and_temperature.png','run 시작 효과와 온도 동반 변화')]:
        text+=f'<h2>{title}</h2><img alt="{title}" src="data:image/png;base64,'+base64.b64encode((DEST/name).read_bytes()).decode()+'">'
    doc='<!doctype html><html lang="ko"><meta charset="utf-8"><title>시간 변화 분리 분석</title><style>body{max-width:1100px;margin:40px auto;padding:0 24px;font:16px/1.75 sans-serif;color:#183642}h2{margin-top:36px}img{max-width:100%}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:9px;border-bottom:1px solid #ccc;text-align:left}</style>'+text+'</html>'
    (DEST/'report.html').write_text(doc,encoding='utf-8')
    verification=dict(status='passed',aligned_original_and_veto_time_bins=len(ts),fit_rows=len(rows),fit_design_rank=int(np.linalg.matrix_rank(X)),fit_design_columns=X.shape[1],fit_age_effect_sum_max_abs=max(abs(sum(r['age_effect'])) for r in fits.values()),source_sha256={str(p.relative_to(OUT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [OUT/'inventory.json',OUT/'time_300s.csv',OUT/'file_summary.csv',OUT/'muon_stability/time_300s.csv',OUT/'muon_stability/file_summary.csv',OUT/'baseline_diagnostic/raw_waveform_checks.csv']})
    (DEST/'verification.json').write_text(json.dumps(verification,indent=2))
    print(json.dumps({'fits':{k:{q:r[q] for q in ['mean','amplitude_percent','amplitude_se_percent','peak_hour_KST']} for k,r in fits.items()},'temperature_correlations':corrs,'low_charge_run_age':low},indent=2))

if __name__=='__main__': main()
