import json
import numpy as np
from common import *
def main():
 rows=inventory();minutes=readcsv(OUT/'time_60s.csv');motion=rows[95];assert motion['file']=='parking_1_mod_run005_part47_prod.root'
 # Uniform 0--540 s comparison prevents the ordinary run-start curve masquerading as motion.
 control=[r for r in rows if (r['epoch']=='parking_1_mod_run005' or r['epoch']=='parking_2_mod_run007') and r['elapsed_s']>3500]
 out=[]
 for r in control+[motion]:
  with np.load(OUT/'cache'/f"{Path(r['path']).stem}.npz") as a:
   t=((a['ttt']-a['ttt'][0])*8).astype('i8')*1e-9;s=t<540;T=540;n=int(s.sum());q=a['q60'].sum(axis=1);h=a['height'];pk=a['peak'].astype('f8');tag=(h[:,2:]>=30).any(axis=1);timed=((h[:,2:]>=300)&(abs(pk[:,2:]-pk[:,:2].mean(axis=1)[:,None])<=50)).any(axis=1);quiet=(np.r_[np.inf,np.diff(t)]>.001)&(q>=4000)&(q<60000);quiet[0]=False
   d=dict(file=r['file'],index=r['index'],site=r['site'],state='driving' if r['index']==95 else 'stationary',start_unix=r['start_unix'],temp_max0=r['metadata']['runtime_counters']['max_temperature_c'][0],exposure_s=T,all_hz=n/T,good_hz=int((a['good']&s).sum())/T,clean_hz=int((a['good']&~tag&s).sum())/T,timed300_hz=int((timed&s).sum())/T,saturated_fraction=float(a['saturation'][s].mean()),bad_timing_fraction=float((~a['coinc'][s]).mean()),q50=float(np.median(q[s&a['good']&~tag])))
   for c in range(4):
    d[f'baseline{c}']=float(np.median(a['baseline'][s,c]));d[f'rms{c}']=float(np.median(a['rms'][s,c]));d[f'quiet_rms{c}']=float(np.median(a['rms'][s&quiet,c]));d[f'rms{c}_p99']=float(np.quantile(a['rms'][s,c],.99));d[f'rms{c}_gt5_fraction']=float((a['rms'][s,c]>5).mean())
   out.append(d)
 writecsv(OUT/'motion_age_matched.csv',out)
 moving=out[-1];sets={'A_all':[r for r in out if r['state']=='stationary' and r['site']=='parking_1'],'A_temperature_61_65':[r for r in out if r['state']=='stationary' and r['site']=='parking_1' and 61<=r['temp_max0']<=65],'B_all':[r for r in out if r['state']=='stationary' and r['site']=='parking_2']}
 compare={}
 for group,rr in sets.items():
  comp={}
  for k in ['all_hz','good_hz','clean_hz','timed300_hz','saturated_fraction','bad_timing_fraction','q50','baseline0','baseline1','rms0','rms1','rms2','rms3','quiet_rms0','quiet_rms1','rms0_p99','rms1_p99','rms0_gt5_fraction','rms1_gt5_fraction']:
   v=np.array([r[k] for r in rr]);comp[k]=dict(driving=moving[k],stationary_median=float(np.median(v)),stationary_p05=float(np.quantile(v,.05)),stationary_p95=float(np.quantile(v,.95)),driving_percent_difference_from_median=float((moving[k]/np.median(v)-1)*100),empirical_rank_fraction=float((v<=moving[k]).mean()),controls=len(v))
  compare[group]=comp
 result=dict(moving_file=motion['file'],classification=json.loads((OUT/'motion_context.json').read_text()),comparison_window_s=[0,540],recorded_events_whole_file=motion['entries'],moving_sample=moving,comparisons=compare,metadata_gap_to_first_parked_run_s=rows[96]['start_unix']-motion['metadata']['acquisition_end_unix_time'],interpretation='One user-identified driving file. Control envelopes describe stationary run-to-run variation, not a 95% equivalence test. No speed, vibration or GPS measurement. Fixed electronics settings; startup phase matched. Temperatures are per-file maxima, not instantaneous values.')
 (OUT/'motion_results.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
if __name__=='__main__':main()
