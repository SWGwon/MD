"""Independent candidate enumeration and provenance / aggregate invariants."""
import hashlib,json
import numpy as np
import pyarrow.parquet as pq
from analyze import OUT,OLD,SRC,BASE,arrays,getdata,save,SHIFTS

def manual(t,good,g,low,tags,shift,profile,start,stop):
 """Scalar search, no IBD evaluator or pair_indices; half-open cuts explicit."""
 hi=16000 if profile=='gamma_like' else 50000
 valid=good&(g>=2000)&(g<hi)&(low if profile=='gamma_like' else True)
 found=[]
 for p in np.flatnonzero((t>=start-200000)&(t<stop+200000)&valid):
  tp=int(t[p]);block=tp//60000000000;blo=block*60000000000;bhi=min(blo+60000000000,int(t[-1]))
  if tp<blo+200000 or tp+10000000+100000+200000>bhi:continue
  if np.searchsorted(tags,tp+20000,side='right')>np.searchsorted(tags,tp-200000,side='right'):continue
  for d in range(np.searchsorted(t,tp+shift+5000),np.searchsorted(t,tp+shift+100000)):
   if p==d or not valid[d]:continue
   original=int(t[d]);td=original-shift
   if original//60000000000!=block:continue
   if original>=t[-1]:continue
   if any(np.searchsorted(tags,x+20000,side='right')>np.searchsorted(tags,x-200000,side='right') for x in [original,td]):continue
   ml,mr=tp-200000,td+200000
   extras=np.searchsorted(t,mr)-np.searchsorted(t,ml)-int(ml<=tp<mr)-int(ml<=original<mr)
   if extras>0:continue
   found.append((int(p),int(d)))
 degree={}
 for p,d in found:degree[p]=degree.get(p,0)+1;degree[d]=degree.get(d,0)+1
 return {(p,d) for p,d in found if degree[p]==degree[d]==1 and start<=t[p]<stop}

def main():
 rr=json.loads((OUT/'inventory.json').read_text());inv=json.loads((OLD/'inventory.json').read_text());R=json.loads((OUT/'results.json').read_text());assert len(rr)==138
 proofs=[]
 for r in inv:
  path=BASE/'data/truck2'/r['file'];assert path.stat().st_size==r['bytes'] and path.stat().st_mtime_ns==r['mtime_ns']
 for profile in ['gamma_like','broad']:
  on=pq.read_table(OUT/(profile+'_on_candidates.parquet')).to_pydict();assert len(on['dt_ns'])==R['candidates']['all'][profile]['on']
  assert all(5000<=d<100000 for d in on['dt_ns']);assert all(s==0 for s in on['shift_ns'])
  assert all((d-p)*8==v for d,p,v in zip(on['delayed_ttt'],on['prompt_ttt'],on['dt_ns']))
  refs=set()
  for f,p,d in zip(on['file'],on['prompt_entry'],on['delayed_entry']):
   assert (f,p) not in refs and (f,d) not in refs;refs.update([(f,p),(f,d)])
  Z=arrays(OUT/'aggregate.npz');assert Z['all__'+profile+'_2d'][0].sum()==len(on['dt_ns']);assert Z['all__'+profile+'_dt'][0].sum()==len(on['dt_ns'])
 for i in [0,49,94,95,96,137]:
  row=inv[i];w,g,good,psd,u,low,strong=getdata(row);t=((w['ttt']-w['ttt'][0])*8).astype('i8');tags=t[(w['height'][:,2:]>=30).any(1)]
  for profile in ['gamma_like','broad']:
   table=pq.read_table(OUT/'cache'/(BASE.joinpath(row['file']).stem+'_'+profile+'.parquet')).to_pydict()
   pp=np.array(table['prompt_entry']);dd=np.array(table['delayed_entry']);ss=np.array(table['shift_ns'])
   # Every retained row in each sampled file: independently recompute values.
   assert np.array_equal(g[pp],table['prompt_G']);assert np.array_equal(g[dd],table['delayed_G'])
   assert np.array_equal(t[dd]-t[pp]-ss,table['dt_ns']);assert all(x==rr[i]['root_sha256'] for x in table['file_sha256'])
   for start in [10_000_000_000,int(t[-1]//2)]:
    stop=start+20_000_000_000
    for shift in SHIFTS:
     expected=manual(t,good,g,low,tags,int(shift),profile,start,stop)
     select=(ss==shift)&(t[pp]>=start)&(t[pp]<stop);actual=set(zip(pp[select].tolist(),dd[select].tolist()))
     assert actual==expected,(i,profile,int(shift),len(actual),len(expected),actual^expected)
     proofs.append(dict(index=i,profile=profile,shift_ns=int(shift),core_start_ns=start,core_duration_s=20,accepted=len(actual)))
 result=dict(status='passed',raw_fingerprints_checked=138,full_raw_sha_recheck='Not repeated: raw hashes and all waveform feature parity inherited from prior verified campaign/source analyses; current size+mtime checked.',all_on_candidates_unique_and_ttt_consistent=True,all_histograms_match_candidate_tables=True,independent_scalar_enumeration=proofs,independent_checks=len(proofs),sampled_files=[0,49,94,95,96,137],source_calibration_sha256=hashlib.sha256((SRC/'PSD_THRESHOLDS.json').read_bytes()).hexdigest())
 save(OUT/'verification.json',result);print('Passed:',len(proofs),'independent selection windows')

if __name__=='__main__':main()
