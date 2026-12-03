"""Independent source/summary/selection cross-checks for the campaign snapshot."""
import hashlib,json,sys
from collections import Counter
import numpy as np
import pyarrow.parquet as pq
import uproot
from common import *

def main():
 rows=inventory();fs=readcsv(OUT/'file_summary.csv');old=json.loads((OLD/'manifest.json').read_text());oldsha={Path(v['input_fingerprint']['path']).name:v['input_fingerprint']['sha256'] for v in old['files']}
 reused=0
 for row in rows:
  p=Path(row['path']);assert p.stat().st_size==row['bytes'] and p.stat().st_mtime_ns==row['mtime_ns']
  meta=json.loads((OUT/'cache'/(p.stem+'.json')).read_text())
  if row['old_cache_reusable']:assert meta['root_sha256']==oldsha[row['file']];reused+=1
 assert len(rows)==138 and reused==63
 conservation=[]
 for fname in ['time_60s.csv','time_300s.csv']:
  table=readcsv(OUT/fname)
  for f in fs:
   rr=[v for v in table if v['file']==f['file']]
   assert abs(sum(float(v['exposure_s']) for v in rr)-float(f['exposure_s']))<1e-6
   for key in ['entries','all','good','clean30','saturated','bad_timing','veto30','veto300','timed300','shortgap5']:assert sum(int(v[key]) for v in rr)==int(f[key]),(fname,f['file'],key)
  conservation.append(fname)
 for r in fs:
  assert int(r['veto30'])==int(r['lowtag'])+int(r['veto300'])
  assert int(r['veto30'])==int(r['timed30'])+int(r['untimed30'])
  assert int(r['timed300'])<=int(r['veto300'])
  assert sum(int(v) for k,v in r.items() if k.startswith('q') and '_' in k and k[1].isdigit())==int(r['clean30'])
 waveform=[]
 for idx in [0,62,63,94,95,96,117,137]:
  row=rows[idx]
  with np.load(OUT/'cache'/(Path(row['file']).stem+'.npz')) as zz:w={k:zz[k] for k in zz.files}
  error={k:0. for k in ['baseline','rms','q60','q220','height']};checked=0
  with uproot.open(row['path']) as f:
   tree=f['phys_tree']
   for start in [0,row['entries']//2,row['entries']-32]:
    a=tree.arrays(['EventID','SyncTime_TTT']+[f'Waveform_CH{c}' for c in range(4)],entry_start=start,entry_stop=start+32,library='np')
    assert np.array_equal(a['SyncTime_TTT'],w['ttt'][start:start+32])
    for j in range(32):
     for ch in range(4):
      v=a[f'Waveform_CH{ch}'][j].astype(float);ped=sum(v[:100])/100;peak=int(np.argmin(v));assert peak==w['peak'][start+j,ch]
      manual=dict(baseline=ped,rms=np.sqrt(sum((v[:100]-ped)**2)/100),height=ped-min(v))
      if ch<2:
       for key,post in [('q60',20),('q220',100)]:manual[key]=sum(ped-v[ii] for ii in range(max(0,peak-10),min(len(v),peak+post)))
      for key,value in manual.items():
       error[key]=max(error[key],abs(float(w[key][start+j,ch])-value))
       assert np.isclose(w[key][start+j,ch],value,rtol=2e-7,atol=.001),(row['file'],key,start+j,ch,value,w[key][start+j,ch])
     checked+=1
  waveform.append(dict(file=row['file'],records_checked=checked,max_abs_error=error));print('waveform',row['file'],flush=True)
 refs=[]
 for r in json.loads((OLD/'source_comparison/inputs.json').read_text()):
  if r['source'] not in ['AmBe','Cf','background']:continue
  with open(r['input'],'rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
  assert sha==r['sha256'];refs.append(dict(source=r['source'],sha256=sha,raw_unchanged=True))
 # Reconnect every saved baseline-profile selected on/off pair to original features.
 connected=0;bruteforce=[]
 for row in rows:
  stem=Path(row['file']).stem
  with np.load(OUT/'cache'/(stem+'.npz')) as zz:w={k:zz[k] for k in ['ttt','q60','good','height']}
  a=pq.read_table(OUT/'isolated'/(stem+'.parquet')).to_pydict();p=np.array(a['prompt_entry']);d=np.array(a['delayed_entry']);shift=np.array(a['shift_ns']);q=w['q60'].sum(axis=1).astype(float);t=((w['ttt']-w['ttt'][0])*8).astype('i8')
  assert np.array_equal(w['ttt'][p],a['prompt_ttt']) and np.array_equal(w['ttt'][d],a['delayed_ttt'])
  assert np.array_equal(t[d]-t[p]-shift,a['dt_ns']) and np.array_equal(q[p],a['prompt_q']) and np.array_equal(q[d],a['delayed_q'])
  meta=json.loads((OUT/'cache'/(stem+'.json')).read_text());assert set(a['file_sha256'])=={meta['root_sha256']};assert set(a['tree_cycle'])=={int(row['tree_cycle'].split(';')[-1])}
  assert np.all(w['good'][p]&w['good'][d]) and np.all((q[p]>=4000)&(q[p]<60000)&(q[d]>=10000)&(q[d]<100000))
  connected+=len(p)
  if row['index'] not in [0,63,95,96,137]:continue
  # Independent exhaustive candidate scan within the first 10 s, with 20 ms
  # extra source history so graph edges near the comparison boundary are kept.
  end=int(np.searchsorted(t,10020000000));tt=t[:end];qq=q[:end];good=w['good'][:end];tag=(w['height'][:end,2:]>=30).any(axis=1);tagt=tt[tag]
  def vetoed(tm):return bool(np.any((tagt>tm-200000)&(tagt<=tm+20000)))
  for sh in [0,1000000,2000000,5000000,10000000]:
   eligible=[]
   for i,ti in enumerate(tt):
    if not good[i] or not 4000<=qq[i]<60000 or tag[i] or vetoed(ti):continue
    for j in np.flatnonzero((tt-ti-sh>=5000)&(tt-ti-sh<100000)):
     td=int(tt[j]-sh)
     if i==j or not good[j] or not 10000<=qq[j]<100000 or tag[j]:continue
     if ti<200000 or td+200000>int(t[-1]):continue
     if sh and (tt[j]<200000 or tt[j]+20001>int(t[-1])):continue
     if vetoed(tt[j]) or vetoed(td):continue
     extra=[k for k in np.flatnonzero((tt>=ti-200000)&(tt<td+200000)) if k not in [i,j]]
     if extra:continue
     eligible.append((i,int(j)))
   degrees=Counter(k for pair in eligible for k in pair)
   expected={(i,j) for i,j in eligible if degrees[i]==degrees[j]==1 and tt[i]<10000000000}
   actual={(int(i),int(j)) for i,j,s in zip(p,d,shift) if s==sh and t[i]<10000000000}
   assert actual==expected,(row['file'],sh,actual^expected)
   bruteforce.append(dict(file=row['file'],shift_ns=sh,accepted_pairs=len(expected)))
  print('pair verification',row['file'],flush=True)
 verification=dict(status='passed',files=len(rows),events=sum(r['entries'] for r in rows),original_size_mtime_unchanged=True,reused_main_cache_full_ROOT_sha_matches=reused,time_bin_conservation=conservation,count_partitions_verified=True,independent_waveform_checks=waveform,source_original_RAW_hashes=refs,isolated_candidate_control_rows_reconnected=connected,independent_isolated_pair_checks=bruteforce,limitations=['No statement of DAQ dead time, absolute energy calibration, or physical event identity.','Time-bin tests conserve recorded spans, not measured hardware live time.'])
 (OUT/'verification.json').write_text(json.dumps(verification,indent=2));print(json.dumps({k:v for k,v in verification.items() if k not in ['independent_waveform_checks','independent_isolated_pair_checks']},indent=2))
if __name__=='__main__':main()
