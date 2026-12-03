#!/usr/bin/env python3
"""Veto threshold/channel/coincidence diagnostics; these are not pure muon tags."""
import csv,json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib import font_manager
import datetime

BASE=Path('/home/sgwon/MD');OUT=BASE/'results/truck2/20261002_time_stability'
DEST=OUT/'muon_stability';DEST.mkdir(exist_ok=True)
KST=datetime.timezone(datetime.timedelta(hours=9))

def write(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def fit(rows,key):
    rows=[r for r in rows if r['exposure_s']>250]
    u=np.array([r['start_unix']+r['exposure_s']/2 for r in rows]);hr=(u-u[0])/3600;clock=u/3600+9
    X=np.column_stack([np.ones(len(rows)),hr-hr.mean(),np.sin(2*np.pi*clock/24),np.cos(2*np.pi*clock/24),
        [r['group']=='mod004' for r in rows],[r['group']=='mod005' for r in rows]])
    y=np.array([r[key]/r['exposure_s'] for r in rows]);b=np.linalg.lstsq(X,y,rcond=None)[0];e=y-X@b
    score=X*e[:,None];meat=score.T@score;bread=np.linalg.inv(X.T@X)
    for lag in range(1,13):
        c=score[lag:].T@score[:-lag];meat+=(1-lag/13)*(c+c.T)
    cov=bread@meat@bread;amplitude=np.hypot(b[2],b[3]);g=b[2:4]/max(amplitude,1e-30)
    se=np.sqrt(g@cov[2:4,2:4]@g);mean=sum(r[key] for r in rows)/sum(r['exposure_s'] for r in rows)
    peak_hour=(np.arctan2(b[2],b[3])*24/(2*np.pi))%24
    return dict(mean_hz=mean,amplitude_hz=float(amplitude),amplitude_percent=float(100*amplitude/mean),
        amplitude_se_percent=float(100*se/mean),fitted_peak_hour_kst=float(peak_hour),
        coefficients=b.tolist(),note='24h assumed, linear trend and run offsets; 1h HAC; period not measured')

def main():
    inventory=json.loads((OUT/'inventory.json').read_text());rows=[];hourly=[]
    for ix,row in enumerate(inventory):
        z=np.load(OUT/'cache'/f"{Path(row['path']).stem}_scalar.npz")
        t=(z['SyncTime_TTT'].astype('i8')-int(z['SyncTime_TTT'][0]))*8e-9;n=len(t)
        h0,h1,h2,h3=[z[f'PulseHeight_CH{i}'] for i in range(4)]
        b0,b1,b2,b3=[z[f'Baseline_CH{i}'] for i in range(4)]
        p0,p1,p2,p3=[z[f'PulseStart_T0_CH{i}'] for i in range(4)]
        q=z['Charge_CH0']+z['Charge_CH1'];main_peak=(p0+p1)/2
        close2=abs(p2-main_peak)<=100;close3=abs(p3-main_peak)<=100
        masks={'all':np.ones(n,bool),'main_saturated':(b0-h0<=1)|(b1-h1<=1),'main_q100k':q>=100000}
        for cut in [30,60,123,300,1000,3000]:
            m2=h2>=cut;m3=h3>=cut
            masks.update({f'or{cut}':m2|m3,f'ch2_{cut}':m2,f'ch3_{cut}':m3,
                f'and{cut}':m2&m3,f'timed_or{cut}':(m2&close2)|(m3&close3),
                f'untimed_only{cut}':(m2|m3)&~((m2&close2)|(m3&close3))})
        masks.update(low_only=masks['or30']&~masks['or300'],both_timed300=(h2>=300)&(h3>=300)&(abs(p2-p3)<=20)&close2&close3,
                     main_sat_or300=masks['main_saturated']&masks['or300'],main_sat_not_or300=masks['main_saturated']&~masks['or300'])
        def summarize(lo,hi):
            l,r=np.searchsorted(t,[lo,hi]);r=n if hi>=t[-1] else r;s=slice(l,r)
            a=dict(file=row['file'],file_index=ix,group=row['group'],start_unix=row['metadata']['acquisition_start_unix_time']+lo,exposure_s=hi-lo)
            a.update({k:int(v[s].sum()) for k,v in masks.items()})
            for c,(h,b,p) in enumerate([(h2,b2,p2),(h3,b3,p3)],2):
                strong=(h[s]>=1000)&(h[s]<10000)&masks['main_saturated'][s]
                a[f'height{c}_strong_median']=float(np.median(h[s][strong]))
                a[f'baseline{c}_median']=float(np.median(b[s]))
                quiet=(h[s]<100)&(q[s]>=4000)&(q[s]<60000)
                a[f'height{c}_quiet_p95']=float(np.quantile(h[s][quiet],.95))
            return a
        for lo in np.arange(0,t[-1],300):rows.append(summarize(lo,min(lo+300,t[-1])))
        hourly.append(summarize(0,t[-1]));z.close();print(ix+1,row['file'],flush=True)
    write(DEST/'time_300s.csv',rows);write(DEST/'file_summary.csv',hourly)
    keys=list(masks);fits={key:fit(rows,key) for key in keys}
    summary=dict(fits=fits,tag_definition='Recorded CH2/CH3 pulse height at a main AND trigger; not independent muon flux',
        total_time_s=sum(r['exposure_s'] for r in hourly),notes=['Threshold/channel/timing selections have no truth purity or efficiency calibration.',
        'Strong-pulse medians are truncated conditional samples, not calibrated gain measurements.'])
    (DEST/'summary.json').write_text(json.dumps(summary,indent=2))
    font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc';font_manager.fontManager.addfont(font)
    plt.rcParams.update({'font.family':font_manager.FontProperties(fname=font).get_name(),'axes.unicode_minus':False,'axes.spines.top':False,'axes.spines.right':False})
    fig,axs=plt.subplots(4,1,figsize=(12,11),sharex=True)
    x=[datetime.datetime.fromtimestamp(r['start_unix']+r['exposure_s']/2,KST) for r in hourly]
    selections=[(['or30','or300','or1000'],['OR ≥30','OR ≥300','OR ≥1000']),
                (['ch2_300','ch3_300','and300'],['CH2 ≥300','CH3 ≥300','CH2 AND CH3 ≥300']),
                (['timed_or300','untimed_only300','both_timed300'],['main과 ±100 ns OR','시간 불일치 OR','CH2/3 및 main 시간 일치']),
                (['main_saturated','main_sat_or300','main_sat_not_or300'],['main 포화 전체','main 포화 + OR ≥300','main 포화 + OR <300'])]
    for ax,(kk,labels) in zip(axs,selections):
        for key,label in zip(kk,labels):
            mean=fits[key]['mean_hz'];y=np.array([r[key]/r['exposure_s'] for r in hourly]);ax.plot(x,100*(y/mean-1),'o-',ms=3,lw=1,label=f'{label} ({mean:.2f} Hz)')
        ax.axhline(0,color='gray',lw=.6);ax.grid(alpha=.2);ax.set_ylabel('평균 대비 변화 [%]');ax.legend(ncol=3,fontsize=8)
    axs[0].set_title('veto-tag 변화 진단 — 파일 평균, 물리적 뮤온율로 교정되지 않은 지표',loc='left')
    axs[-1].xaxis.set_major_locator(mdates.HourLocator(byhour=[0,12],tz=KST));axs[-1].xaxis.set_major_formatter(mdates.DateFormatter('%m/%d\n%H:%M',tz=KST));axs[-1].set_xlabel('한국시간')
    fig.tight_layout();fig.savefig(DEST/'threshold_channel_timing.png',dpi=180);fig.savefig(DEST/'threshold_channel_timing.pdf');plt.close(fig)
    for k in ['or30','or300','or1000','ch2_300','ch3_300','and300','timed_or300','untimed_only300','both_timed300','low_only','main_saturated','main_sat_or300','main_sat_not_or300']:
        print(k,fits[k],flush=True)

if __name__=='__main__':main()
