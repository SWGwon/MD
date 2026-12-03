import json,sys
from pathlib import Path
import numpy as np
import uproot
from common import *
from precision import nearest,ON,OFF,DT
from psd_selection import flags
from autocorrelation import holdoff
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.background.core import pair_indices
from types import SimpleNamespace

def independent_charge(w):
 peak=w.argmin(2);baseline=w[:,:,:100].astype(float).mean(2);out=np.zeros((len(w),2))
 for i in range(len(w)):
  for c in range(2):
   k=int(peak[i,c]);lo=max(0,k-10);hi=min(w.shape[2],k+10);out[i,c]=(baseline[i,c]-w[i,c,lo:hi]).sum()
 return out

def main():
 checks=[];cal=json.loads((OUT/'PSD_THRESHOLDS.json').read_text())
 inventory=json.loads((OUT/'source_inventory.json').read_text());assert len(inventory['included'])==6 and len(inventory['excluded'])==3
 for row in inventory['included']:
  name=row['name'];w=read_source(name);m=json.loads(Path(row['path']+'.run.json').read_text());length=m['hardware']['record_length'];nc=m['hardware']['record_mask'].bit_count()
  dt=np.dtype([('ttt','<u8'),('id','<u4'),('length','<u4'),('mask','<u2'),('pattern','<u2'),('counter','<u4'),('wave','<u2',(nc,length))]);a=np.memmap(row['path'],dtype=dt,mode='r');ids=np.linspace(0,len(a)-1,64,dtype=int)
  assert np.allclose(independent_charge(a['wave'][ids,:2]),w['q40'][ids],rtol=1e-6,atol=.01)
  assert row['raw_digest_verified'] and row['counter_contiguous'];checks.append(dict(name=name,raw_q40_independent_records=len(ids)))
  # Exhaustive comparisons on actual source snippets, independent of the
  # searchsorted implementation and independent of the IBD pair enumerator.
  g,u,good=geometry(w);t=((w['ttt']-w['ttt'][0])*8).astype('i8');f,b,valid=flags(w,g,cal);sel=good&valid&holdoff(t)&(t<2000000000);tt=t[sel];ff=f[sel]
  for lo,hi in [ON,*OFF['near'],*OFF['mid'],*OFF['far']]:
   got,pr,cnt=nearest(tt,lo,hi);expected=np.array([np.count_nonzero((v-tt[:i]>=lo)&(v-tt[:i]<hi)) for i,v in enumerate(tt)])
   assert np.array_equal(cnt,expected);assert np.array_equal(got,expected>0)
  p,d=pair_indices(tt,SimpleNamespace(dt_min_ns=2080,dt_max_ns=2000000));category=2*ff[p].astype(int)+ff[d].astype(int)
  fast=np.zeros((4,len(DT)-1),int)
  for i,v in enumerate(tt):
   eligible=np.flatnonzero((v-tt[:i]>=2080)&(v-tt[:i]<2000000))
   for j in eligible:
    k=np.searchsorted(DT,(v-tt[j])*.001,side='right')-1
    if 0<=k<len(DT)-1:fast[2*int(ff[j])+int(ff[i]),k]+=1
  for k in range(4):assert np.array_equal(fast[k],np.histogram((tt[d[category==k]]-tt[p[category==k]])*.001,DT)[0])
  checks[-1].update(exhaustive_source_records=len(tt),all_equal_width_window_parity=True,all_four_PSD_ordering_categories=True)
 audit=json.loads((OUT/'waveform_audit_all.json').read_text());assert len(audit)==138 and sum(r['records'] for r in audit)==80238462
 assert all(r['all_common_features_exact_match'] for r in audit)
 for i in [0,49,94,95,96,137]:
  r=next(v for v in audit if v['index']==i);z=load(OUT/'cache'/('wave_'+r['name']+'.npz'))
  with uproot.open(r['path'],array_cache=None) as f:
   for start in [0,r['records']//2,r['records']-16]:
    a=f['phys_tree'].arrays(['Waveform_CH0','Waveform_CH1'],entry_start=start,entry_stop=start+16,library='np');wave=np.stack([np.stack(a['Waveform_CH0']),np.stack(a['Waveform_CH1'])],axis=1)
    assert np.allclose(independent_charge(wave),z['q40'][start:start+16],rtol=1e-6,atol=.01)
 results=json.loads((OUT/'PSD_RESULTS.json').read_text());assert results['scope']['truck_files']==138 and results['scope']['truck_records']==80238462
 rr=json.loads((OUT/'psd_inventory.json').read_text());assert len(rr)==144
 a=load(OUT/'psd_aggregate.npz');hist=np.zeros(len(DT)-1);cov=np.zeros((len(hist),len(hist)))
 for r in rr:
  z=load(OUT/'cache'/('psd_'+r['name']+'.npz'))
  assert np.allclose(z['direction'],z['HL']-z['LH'])
  assert np.allclose(z['direction_both'],z['HL_both']-z['LH_both'])
  if not r['source']:hist+=z['direction'];cov+=z['direction_cov']
 assert np.allclose(hist,a['all_truck__direction']) and np.allclose(cov,a['all_truck__direction_cov'])
 savejson(OUT/'verification.json',dict(status='passed',completed_sources=checks,raw_truck_records_reprocessed=80238462,truck_files_all_event_Q60_Q220_baseline_peak_parity=138,independent_truck_Q40_records=288,PSD_per_file_algebra_checks=144,full_campaign_direction_and_covariance_aggregation=True,limits='Validates input mapping, implementation and statistical arithmetic; not a truth-particle label, absolute efficiency calibration or a causal diagnosis of 120Hz modulation.'))
 print('Source and 138-file truck verification passed')
if __name__=='__main__':main()
