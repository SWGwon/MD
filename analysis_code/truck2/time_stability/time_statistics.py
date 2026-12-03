#!/usr/bin/env python3
"""Descriptive nonstationarity, HAC harmonic fit, and multiplicity-adjusted scans."""
import csv,json
from pathlib import Path
import numpy as np
from scipy.stats import chi2,norm
OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability')

def read(name):return list(csv.DictReader((OUT/name).open()))
def values(rows,key):return np.array([float(r[key]) for r in rows])

def main():
    minute=read('time_60s.csv');five=read('time_300s.csv');files=read('file_summary.csv')
    full=[r for r in minute if float(r['exposure_s'])>50];f=[r for r in five if float(r['exposure_s'])>250]
    T=values(full,'exposure_s');T5=values(f,'exposure_s');u=values(f,'start_unix')+T5/2
    hr=(u-u[0])/3600;clock=u/3600+9
    X=np.column_stack([np.ones(len(f)),hr-hr.mean(),np.sin(2*np.pi*clock/24),np.cos(2*np.pi*clock/24),
                       [r['group']=='mod004' for r in f],[r['group']=='mod005' for r in f]])
    metrics=['all','clean','tagged','saturated','short_gap','q0_4000','q4000_10000','q10000_30000','q30000_60000','q60000_100000']
    results={};scans=[]
    same=np.array([full[i]['file']==full[i-1]['file'] for i in range(1,len(full))])
    for key in metrics:
        count=values(full,key+'_n');rate=count/T;mean=count.sum()/T.sum()
        dispersion=float(np.mean(np.diff(rate)[same]**2)/(2*mean/60))
        pearson=float(np.sum((count-mean*T)**2/(mean*T)))
        y=values(f,key+'_n')/T5;b=np.linalg.lstsq(X,y,rcond=None)[0];e=y-X@b
        bread=np.linalg.inv(X.T@X);score=X*e[:,None];meat=score.T@score
        # Bartlett HAC, one hour; this is an exploratory regression, not a known period search.
        for lag in range(1,13):
            cross=score[lag:].T@score[:-lag];meat+=(1-lag/13)*(cross+cross.T)
        cov=bread@meat@bread
        amplitude=float(np.hypot(b[2],b[3]));g=b[2:4]/max(amplitude,1e-20)
        ampse=float(np.sqrt(g@cov[2:4,2:4]@g))
        file_rate=values(files,key+'_n')/values(files,'exposure_s')
        group={}
        for name in ['run001','mod004','mod005']:
            rr=[r for r in files if r['group']==name];group[name]=float(values(rr,key+'_n').sum()/values(rr,'exposure_s').sum())
        results[key]=dict(mean_hz=mean,file_rate_min_hz=float(file_rate.min()),file_rate_max_hz=float(file_rate.max()),
            file_peak_to_peak_percent=float(100*np.ptp(file_rate)/mean),minute_difference_dispersion=dispersion,
            constant_poisson_pearson=pearson,ndof=len(full)-1,ideal_poisson_p=float(chi2.sf(pearson,len(full)-1)),
            exploratory_24h_amplitude_hz=amplitude,amplitude_HAC_se_hz=ampse,amplitude_percent=100*amplitude/mean,
            group_hz=group,regression_coefficients=b.tolist())
        # 30 min before/after scan within a physical group, no unobserved gaps > 30s.
        for j in range(6,len(f)-6):
            sub=f[j-6:j+6]
            if len({r['group'] for r in sub})!=1 or np.any(np.diff(u[j-6:j+6])>340):continue
            # Detrend the fitted slow 24h+linear component; group intercept cancels.
            residual=e[j-6:j+6];delta=float(residual[6:].mean()-residual[:6].mean())
            se=np.sqrt(max(dispersion,1)*mean*(1/1800+1/1800))
            z=delta/se;scans.append(dict(metric=key,start_unix=float(u[j]-150),delta_hz=delta,z=float(z),p=float(2*norm.sf(abs(z)))))
    for s in scans:s['p_bonferroni']=min(1,s['p']*len(scans))
    scans.sort(key=lambda x:x['p'])
    noise={}
    for key in ['rms0_median','rms1_median','rms0_p99','rms1_p99','wave_charge_median','tail_clean_median','common_baseline0_median','common_baseline1_median']:
        if key in f[0]:
            val=values(f,key);noise[key]=dict(min=float(val.min()),max=float(val.max()),median=float(np.median(val)),
                min_start_unix=float(u[val.argmin()]-150),max_start_unix=float(u[val.argmax()]-150))
    result=dict(metrics=results,noise=noise,change_scan_trials=len(scans),change_scan_top20=scans[:20],
        caveats=['Generator ON/OFF log unavailable; no causal identification.',
                 'Poisson stationarity test is only an ideal null; clustered triggers invalidate literal Poisson significance.',
                 '24h harmonic plus linear drift and run-group offsets; 1h HAC; only 2.7 days, no established daily periodicity.',
                 '30min scan is exploratory, dispersion corrected and Bonferroni adjusted; slow-model uncertainty and drift may remain.'])
    (OUT/'time_statistics.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))

if __name__=='__main__':main()
