import json
import numpy as np
from common import *
from statistics import block_weights

def main():
 fs=readcsv(OUT/'file_summary.csv');A=[r for r in fs if r['epoch']=='parking_1_mod_run005' and float(r['exposure_s'])>3500];B=[r for r in fs if r['epoch']=='parking_2_mod_run007']
 def v(rr,key):return np.array([float(r[key]) for r in rr])
 def cell(r):return (int(float(r['temp_max0']))//2*2,int(((float(r['start_unix'])+float(r['exposure_s'])/2)/3600+9)%24)//6*6)
 cells={cell(r) for r in A}&{cell(r) for r in B};rng=np.random.default_rng(8616);wa=np.array([block_weights(len(A),rng,2) for _ in range(3000)]);wb=np.array([block_weights(len(B),rng,2) for _ in range(3000)])
 response={}
 for key in ['rms0','rms1','rms2','rms3','quiet_rms0','quiet_rms1','baseline0','baseline1','asymmetry','q50','q90','effective_threshold0_adc','effective_threshold1_adc']:
  a=v(A,key);b=v(B,key);aa=[];bb=[];ww=[]
  for c in cells:
   ar=[r for r in A if cell(r)==c];br=[r for r in B if cell(r)==c];aa.append(v(ar,key).mean());bb.append(v(br,key).mean());ww.append(min(len(ar),len(br)))
  d=wb@b/len(b)-wa@a/len(a)
  response[key]=dict(A_file_mean=float(a.mean()),B_file_mean=float(b.mean()),difference=float(b.mean()-a.mean()),bootstrap_2file_95_delta=np.quantile(d,[.025,.975]).tolist(),matched_difference=float(np.average(bb,weights=ww)-np.average(aa,weights=ww)),interpretation='Comparison of file summary statistics; not a calibrated gain or equivalent response test.')
 timewindows=[]
 for name,rr in [('A_first12h',A[:12]),('A_last12h',A[-12:]),('A_last4h',A[-4:]),('A_penultimate1h',A[-2:-1]),('A_last1h',A[-1:]),('B_first1h',B[:1]),('B_first4h',B[:4]),('B_first12h',B[:12]),('B_last12h',B[-12:])]:
  T=v(rr,'exposure_s').sum();d=dict(window=name,files=len(rr),start_KST=stamp(float(rr[0]['start_unix'])),end_KST=stamp(float(rr[-1]['start_unix'])+float(rr[-1]['exposure_s'])))
  for key in ['all','good','saturated','timed300','shortgap5']:d[key+'_hz']=float(v(rr,key).sum()/T)
  for key in ['rms1','asymmetry','q50','temp_max0']:d[key+'_median']=float(np.median(v(rr,key)))
  timewindows.append(d)
 result=dict(response=response,time_windows=timewindows,temporal_interpretation='Short-gap rate already rises during stationary A. Full-epoch A/B difference must not be presented as a motion-triggered step. Charge asymmetry also begins changing in the last stationary A file before the user-identified driving file. CH1 noise and charge asymmetry differ between epochs, but without repeated references and motion/environment logs their origin is not uniquely identified.')
 (OUT/'response_checks.json').write_text(json.dumps(result,indent=2));writecsv(OUT/'local_time_windows.csv',timewindows)
 print(json.dumps(result,indent=2))
if __name__=='__main__':main()
